"""The trades of the owner's leagues, read from Sleeper and graded on what followed.

Sleeper's documented transactions call gives each week's trades, with the players each
roster got and gave up, the picks that changed hands and any waiver budget sent. Its
matchups give what every player on a team scored each week and who was in its lineup,
which says what each side got from a trade. nflverse's statistics give what a player
scored wherever he played, under the league's own rules.

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from sports_tools.projections.models import POSITIONS
from sports_tools.review.draft import Outcome
from sports_tools.review.draft_review import Results, season_outcomes, weeks_after
from sports_tools.review.season import NO_TEAM, counts
from sports_tools.review.trades import Moved, Released, Trade, TradesSummary, summarize
from sports_tools.review.transactions import involving, league_transactions, let_go
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup, find_roster
from sports_tools.sleeper.models import (
    Draft,
    DraftPick,
    League,
    Matchup,
    Player,
    Roster,
    Transaction,
    User,
)

NO_TRADES = "Sleeper lists no trade of your team's in the weeks read."


@dataclass(frozen=True)
class TeamTrades:
    entry: LeagueLineup
    # The owner's roster. None when he has no team in the league.
    roster: int | None = None
    # His team's trades, in the order they went through.
    trades: tuple[Trade, ...] = ()
    # The name of each team in the league, by roster.
    names: Mapping[int, str] = field(default_factory=dict)
    summary: TradesSummary | None = None
    # Why there is nothing to review, when there is not.
    skipped: str | None = None
    # The last week the team was in, when the league then put it out. Nothing later is
    # graded.
    out_after: int | None = None


@dataclass(frozen=True)
class TradesReview:
    season: int
    # The finished weeks the trades are graded on, in order. Empty when there is none.
    weeks: Sequence[int]
    teams: Sequence[TeamTrades]


def team_names(
    rosters: Sequence[Roster], members: Mapping[str, str], roster_id: int
) -> dict[int, str]:
    """Each team's name, by roster: the owner's own team is "your team"."""
    names = {}
    for roster in rosters:
        if roster.roster_id == roster_id:
            names[roster.roster_id] = "your team"
            continue
        name = members.get(roster.owner_id or "")
        names[roster.roster_id] = name or f"team {roster.roster_id}"
    return names


def member_names(client: SleeperClient, league: League) -> dict[str, str]:
    """Each member's team name, or else display name, by user id."""
    return {
        member.user_id: member.team_name or member.display_name or member.user_id
        for member in client.league_users(league.league_id)
    }


def owner_trades(listed: Mapping[int, Sequence[Transaction]], roster_id: int) -> list[Transaction]:
    """The completed trades the owner's roster was in, in the order they went through."""
    found = involving(listed, roster_id)
    return [transaction for transaction in found if transaction.is_completed_trade]


@dataclass(frozen=True)
class LeagueWeeks:
    """Sleeper's matchups for a league's finished weeks."""

    league: League
    matchups: Mapping[int, Sequence[Matchup]]

    def side(self, roster_id: int, week: int) -> Matchup | None:
        """A roster's side of a week, when it is a lineup the team had a reason to set.

        None for a week before the team had players, after it was eliminated, or in the
        playoffs without a game. In a league that drops a team each week, Sleeper empties
        the roster of a team that is out and shows players for it again once the league is
        over, so nothing after a team's first empty week counts.
        """
        fielded = False
        for number in sorted(self.matchups):
            mine = next(
                (item for item in self.matchups[number] if item.roster_id == roster_id), None
            )
            # A side with no players marks the team out. A week with no side for it, as
            # Sleeper answers for a week it has nothing on, says nothing either way.
            if mine is not None and fielded and not mine.players:
                return None
            fielded = fielded or (mine is not None and bool(mine.players))
            if number == week:
                if mine is None or not counts(self.league, mine, week):
                    return None
                return mine
        return None

    def last_week(self, roster_id: int) -> int | None:
        """The last week a team was in, when Sleeper then shows it without players.

        None when the team has players in every week read that has a side for it.
        """
        last = None
        for number in sorted(self.matchups):
            mine = next(
                (item for item in self.matchups[number] if item.roster_id == roster_id), None
            )
            if mine is None:
                continue
            if mine.players:
                last = number
            elif last is not None:
                return last
        return None


def weeks_in_play(moment: datetime | None, results: Results, out_after: int | None) -> list[int]:
    """The finished weeks after `moment` in which the owner's team was still in the league.

    Once a team is out, nothing that follows counts for it on any measure.
    """
    weeks = weeks_after(moment, results)
    return weeks if out_after is None else [week for week in weeks if week <= out_after]


@dataclass(frozen=True)
class Credit:
    """What a player gave a team's lineup in some weeks, and how many weeks he was there.

    A week counts as on the roster when Sleeper's matchups list him on it. They leave out
    the reserve and taxi lists, so a week on IR does not count.
    """

    started: float = 0.0
    rostered: float = 0.0
    weeks_started: int = 0
    weeks_rostered: int = 0


def lineup_credit(
    player_id: str,
    roster_id: int,
    weeks: Sequence[int],
    lineups: LeagueWeeks,
    until: int | None = None,
) -> Credit:
    """A player's points in a team's lineup and on its roster, in the weeks given.

    `until` is the week the team let him go, from which nothing counts: a week he is not
    listed on the roster before it, such as one on IR, does not end the count.
    """
    started = rostered = 0.0
    weeks_started = weeks_rostered = 0
    for week in weeks:
        if until is not None and week >= until:
            break
        side = lineups.side(roster_id, week)
        if side is None or player_id not in side.players:
            continue
        points = side.players_points.get(player_id, 0.0)
        rostered += points
        weeks_rostered += 1
        if player_id in side.starters:
            started += points
            weeks_started += 1
    return Credit(round(started, 2), round(rostered, 2), weeks_started, weeks_rostered)


def credit(
    moved: Moved, weeks: Sequence[int], lineups: LeagueWeeks, until: int | None = None
) -> Moved:
    """What a player gave the team that got him, in the weeks given, until it let him go."""
    given = lineup_credit(moved.player_id, moved.receiver, weeks, lineups, until)
    return replace(
        moved,
        started=given.started,
        rostered=given.rostered,
        weeks_started=given.weeks_started,
        weeks_rostered=given.weeks_rostered,
    )


def outcome_of(
    player_id: str, name: str, position: str | None, outcomes: Mapping[str, Outcome]
) -> Outcome | None:
    """What a player scored, or None when the statistics do not follow his position.

    A player they follow who has no statistics for the weeks did not play.
    """
    if position not in POSITIONS:
        return None
    scored = outcomes.get(player_id)
    return Outcome(
        player_id=player_id,
        name=name,
        position=position,
        points=scored.points if scored else 0.0,
        games=scored.games if scored else 0,
    )


def describe(player_id: str, players: Mapping[str, Player]) -> tuple[str, str | None]:
    """A player's name and position from Sleeper's list, or a stand-in for one not in it."""
    listed = players.get(player_id)
    if listed is None:
        return f"Unknown player {player_id}", None
    return listed.name, listed.position


@dataclass(frozen=True)
class Drafted:
    """The picks of the league's draft for this season, by the place each began as."""

    draft: Draft
    # Each pick by its season, its round and the roster it began with.
    picks: Mapping[tuple[str, int, int], DraftPick]


def drafted_picks(client: SleeperClient, league: League) -> Drafted | None:
    """The league's own draft for its season, when it has been held and was not an auction.

    A pick that changed hands is named by the roster it began with, and Sleeper's call for
    one draft says which column of the board each roster began with.
    """
    if league.draft_id is None:
        return None
    draft = client.draft(league.draft_id)
    if not draft.is_complete or draft.is_auction or draft.season != league.season:
        return None
    places = {}
    for pick in client.draft_picks(draft.draft_id):
        first = draft.first_owner(pick.draft_slot)
        if first is not None:
            places[(league.season, pick.round, first)] = pick
    return Drafted(draft, places)


@dataclass(frozen=True)
class LeagueContext:
    """What every trade of one league is graded with."""

    league: League
    # The owner's roster.
    roster_id: int
    players: Mapping[str, Player]
    results: Results
    lineups: LeagueWeeks
    drafted: Drafted | None = None
    # Every transaction of the league by week, to see when a team let a player go again.
    listed: Mapping[int, Sequence[Transaction]] = field(default_factory=dict)

    @property
    def out_after(self) -> int | None:
        """The last week the owner's team was in, when the league then put it out."""
        return self.lineups.last_week(self.roster_id)


def _later(first: datetime | None, second: datetime | None) -> datetime | None:
    moments = [moment for moment in (first, second) if moment is not None]
    return max(moments, default=None)


def grade_trade(transaction: Transaction, context: LeagueContext) -> Trade:
    """One trade, with what each player in it gave the team that got him."""
    league, players, results = context.league, context.players, context.results
    out_after = context.out_after
    weeks = weeks_in_play(transaction.made, results, out_after)
    outcomes = season_outcomes(replace(results, weeks=weeks), league.scoring, players)
    others = set(transaction.roster_ids)
    moved: list[Moved] = []
    for player_id, receiver in transaction.adds.items():
        sender = transaction.drops.get(player_id)
        if sender is None:
            # A player added with nobody listed as giving him up: in a trade between two
            # teams he came from the other one.
            rest = others - {receiver}
            if len(rest) != 1:
                continue
            sender = rest.pop()
        name, position = describe(player_id, players)
        since = outcome_of(player_id, name, position, outcomes)
        played = Moved(player_id, name, position, sender, receiver, since)
        until = let_go(context.listed, player_id, receiver, transaction)
        moved.append(credit(played, weeks, context.lineups, until))
    released = []
    for player_id, roster in transaction.drops.items():
        if player_id in transaction.adds:
            continue
        name, position = describe(player_id, players)
        since = outcome_of(player_id, name, position, outcomes)
        released.append(Released(player_id, name, position, roster, since))
    unused = []
    drafted = context.drafted
    for pick in transaction.draft_picks:
        made = drafted.picks.get((pick.season, pick.round, pick.roster_id)) if drafted else None
        if drafted is None or made is None or None in (pick.owner_id, pick.previous_owner_id):
            unused.append(pick)
            continue
        # The player taken with the pick counts from the later of the trade and the draft.
        after = weeks_in_play(_later(transaction.made, drafted.draft.ended), results, out_after)
        scored = season_outcomes(replace(results, weeks=after), league.scoring, players)
        name, listed = describe(made.player_id, players)
        name = made.metadata.name or name
        position = made.metadata.position or listed
        player = Moved(
            made.player_id,
            name,
            position,
            pick.previous_owner_id or 0,
            pick.owner_id or 0,
            outcome_of(made.player_id, name, position, scored),
            pick=pick,
        )
        until = let_go(context.listed, made.player_id, player.receiver, transaction)
        moved.append(credit(player, after, context.lineups, until))
    return Trade(
        transaction_id=transaction.transaction_id,
        week=transaction.leg,
        made=transaction.made,
        rosters=tuple(transaction.roster_ids),
        weeks=tuple(weeks),
        moved=tuple(moved),
        released=tuple(released),
        picks=tuple(unused),
        budget=tuple(transaction.waiver_budget),
        out_after=out_after,
    )


def review_team(
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    results: Results,
) -> TeamTrades:
    """The owner's trades in one league."""
    league = entry.league
    rosters = client.rosters(league.league_id)
    roster = find_roster(rosters, user.user_id)
    if entry.lineup is None or roster is None:
        return TeamTrades(entry, skipped=NO_TEAM)
    listed = league_transactions(client, league, results.weeks)
    found = owner_trades(listed, roster.roster_id)
    if not found:
        return TeamTrades(entry, roster.roster_id, skipped=NO_TRADES)
    lineups = LeagueWeeks(
        league, {week: client.matchups(league.league_id, week) for week in results.weeks}
    )
    this_season = any(
        pick.season == league.season for transaction in found for pick in transaction.draft_picks
    )
    context = LeagueContext(
        league,
        roster.roster_id,
        players,
        results,
        lineups,
        drafted_picks(client, league) if this_season else None,
        listed,
    )
    trades = tuple(grade_trade(transaction, context) for transaction in found)
    return TeamTrades(
        entry,
        roster.roster_id,
        trades,
        team_names(rosters, member_names(client, league), roster.roster_id),
        summarize(trades, roster.roster_id),
        out_after=context.out_after,
    )


def review_trades(
    client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], results: Results
) -> TradesReview:
    """Review the trades the owner's team made in each league.

    With no finished week to grade them on, no trade is reviewed.
    """
    if not results.weeks:
        return TradesReview(results.season, results.weeks, [])
    players = client.players()
    teams = [review_team(client, user, entry, players, results) for entry in lineups]
    return TradesReview(results.season, results.weeks, teams)
