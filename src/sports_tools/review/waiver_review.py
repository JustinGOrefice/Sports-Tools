"""The waiver moves of the owner's leagues, read from Sleeper and graded on what followed.

Sleeper's documented transactions call gives each week's waiver claims and free-agent
moves, complete and failed, with the players added and dropped and the bid. Its matchups
give what every player on a team scored each week and who was in its lineup, and which
players were on a roster that week, so the free agents of the week are everyone else. Those
lists leave out the reserve and taxi lists, so a player stashed there is found from the
later week he is listed again, with no claim or free-agent move putting him there.
nflverse's statistics give what a player scored wherever he played, under the league's
own rules.

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from sports_tools.review.draft import Outcome
from sports_tools.review.draft_review import Results, season_outcomes
from sports_tools.review.season import NO_TEAM
from sports_tools.review.trade_review import (
    LeagueWeeks,
    describe,
    lineup_credit,
    member_names,
    outcome_of,
    team_names,
    weeks_in_play,
)
from sports_tools.review.transactions import involving, later, league_transactions, let_go
from sports_tools.review.waivers import Dropped, Move, Pickup, WaiversSummary, summarize
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup, find_roster
from sports_tools.sleeper.models import League, Player, Transaction, User

NO_MOVES = "Sleeper lists no waiver claim or free-agent move of your team's in the weeks read."


@dataclass(frozen=True)
class TeamWaivers:
    entry: LeagueLineup
    # The owner's roster. None when he has no team in the league.
    roster: int | None = None
    # His team's moves, complete and failed, in the order they went through.
    moves: tuple[Move, ...] = ()
    # The name of each team in the league, by roster.
    names: Mapping[int, str] = field(default_factory=dict)
    summary: WaiversSummary | None = None
    # Why there is nothing to review, when there is not.
    skipped: str | None = None
    # The last week the team was in, when the league then put it out. Nothing later is
    # graded.
    out_after: int | None = None


@dataclass(frozen=True)
class WaiversReview:
    season: int
    # The finished weeks the moves are graded on, in order. Empty when there is none.
    weeks: Sequence[int]
    teams: Sequence[TeamWaivers]


def rostered_in(lineups: LeagueWeeks, week: int) -> frozenset[str] | None:
    """Every player on a roster in a week, as Sleeper's matchups show them.

    None when the week's matchups were not read, or list no players.
    """
    sides = lineups.matchups.get(week)
    if not sides:
        return None
    players = frozenset(player for side in sides for player in side.players)
    return players or None


def stashed_in(
    lineups: LeagueWeeks, listed: Mapping[int, Sequence[Transaction]], week: int
) -> frozenset[str]:
    """The players on a roster in a week that Sleeper's list of it leaves out.

    A week's list holds the active roster, not the reserve and taxi lists. A player listed
    in a later week whom no claim or free-agent move put there between the two was on that
    roster all along, so he was not a free agent in the week.
    """
    claimed: set[str] = set()
    stashed: set[str] = set()
    for following in sorted(number for number in lineups.matchups if number > week):
        for transaction in listed.get(following, ()):
            if transaction.is_completed_move:
                claimed.update(transaction.adds)
        on_rosters = rostered_in(lineups, following)
        if on_rosters is not None:
            stashed.update(on_rosters - claimed)
    return frozenset(stashed)


def compare_to_free_agents(
    pickup: Pickup, free: frozenset[str] | None, outcomes: Mapping[str, Outcome]
) -> Pickup:
    """Set a pickup against the free agents of his position that week, by what they scored.

    `free` holds the players on nobody's roster that week, or None when that is not known.
    """
    if free is None or pickup.since is None:
        return pickup
    better = [
        outcome
        for player_id, outcome in outcomes.items()
        if player_id in free
        and player_id != pickup.player_id
        and outcome.position == pickup.since.position
        and outcome.points > pickup.since.points
    ]
    return replace(
        pickup,
        outscored_by=len(better),
        best_available=max(better, key=lambda outcome: outcome.points, default=None),
    )


def winning_claim(
    transaction: Transaction, listed: Mapping[int, Sequence[Transaction]]
) -> Transaction | None:
    """The claim that took a player this failed claim asked for, in the same week."""
    week = transaction.leg
    if week is None:
        return None
    wanted = set(transaction.adds)
    return next(
        (
            other
            for other in listed.get(week, [])
            if other.type == transaction.type
            and other.is_complete
            and wanted & set(other.adds)
            and other.transaction_id != transaction.transaction_id
        ),
        None,
    )


@dataclass(frozen=True)
class LeagueContext:
    """What every move of one league is graded with."""

    league: League
    roster_id: int
    players: Mapping[str, Player]
    results: Results
    lineups: LeagueWeeks
    listed: Mapping[int, Sequence[Transaction]]

    @property
    def out_after(self) -> int | None:
        """The last week the owner's team was in, when the league then put it out."""
        return self.lineups.last_week(self.roster_id)


def free_agents_when(
    transaction: Transaction,
    week: int,
    outcomes: Mapping[str, Outcome],
    context: LeagueContext,
) -> frozenset[str] | None:
    """The free agents of the week as the move went through, or None when not known.

    Everyone not on a roster in the week is free, counting the players stashed on reserve
    or taxi lists, whom the week's lists leave out. The matchups show the rosters once the
    week's moves were made, so the players this move dropped count as free and the ones it
    added do not, and the moves that went through later in the week are undone: what they
    added was still free, and what they dropped was still on a roster.
    """
    on_rosters = rostered_in(context.lineups, week)
    if on_rosters is None:
        return None
    stashed = stashed_in(context.lineups, context.listed, week)
    free = (frozenset(outcomes) - on_rosters - stashed) | frozenset(transaction.drops)
    for other in context.listed.get(week, ()):
        if other.is_completed_move and later(other, transaction):
            free = (free | frozenset(other.adds)) - frozenset(other.drops)
    return free


def grade_move(transaction: Transaction, context: LeagueContext) -> Move:
    """One move, with what the players added and dropped did next."""
    league, players, results = context.league, context.players, context.results
    out_after = context.out_after
    weeks = weeks_in_play(transaction.made, results, out_after)
    outcomes = season_outcomes(replace(results, weeks=weeks), league.scoring, players)
    failed = transaction.is_failed_claim
    week = transaction.leg or 0
    free = free_agents_when(transaction, week, outcomes, context)
    adds = []
    for player_id in transaction.adds:
        name, position = describe(player_id, players)
        pickup = Pickup(player_id, name, position, outcome_of(player_id, name, position, outcomes))
        if not failed:
            until = let_go(context.listed, player_id, context.roster_id, transaction)
            given = lineup_credit(player_id, context.roster_id, weeks, context.lineups, until)
            pickup = replace(
                pickup,
                started=given.started,
                rostered=given.rostered,
                weeks_started=given.weeks_started,
                weeks_rostered=given.weeks_rostered,
            )
            pickup = compare_to_free_agents(pickup, free, outcomes)
        adds.append(pickup)
    drops = []
    for player_id in transaction.drops:
        name, position = describe(player_id, players)
        since = outcome_of(player_id, name, position, outcomes)
        drops.append(Dropped(player_id, name, position, since))
    winner = winning_claim(transaction, context.listed) if failed else None
    return Move(
        transaction_id=transaction.transaction_id,
        kind=transaction.type,
        week=transaction.leg,
        made=transaction.made,
        weeks=tuple(weeks),
        adds=tuple(adds),
        drops=tuple(drops),
        bid=transaction.bid,
        failed=failed,
        notes=transaction.notes if failed else None,
        winning_bid=winner.bid if winner else None,
        winner=winner.roster_ids[0] if winner and winner.roster_ids else None,
        out_after=out_after,
    )


def review_team(
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    results: Results,
) -> TeamWaivers:
    """The owner's waiver claims and free-agent moves in one league."""
    league = entry.league
    rosters = client.rosters(league.league_id)
    roster = find_roster(rosters, user.user_id)
    if entry.lineup is None or roster is None:
        return TeamWaivers(entry, skipped=NO_TEAM)
    listed = league_transactions(client, league, results.weeks)
    found = [
        transaction
        for transaction in involving(listed, roster.roster_id)
        if transaction.is_completed_move or transaction.is_failed_claim
    ]
    if not found:
        return TeamWaivers(entry, roster.roster_id, skipped=NO_MOVES)
    lineups = LeagueWeeks(
        league, {week: client.matchups(league.league_id, week) for week in results.weeks}
    )
    context = LeagueContext(league, roster.roster_id, players, results, lineups, listed)
    moves = tuple(grade_move(transaction, context) for transaction in found)
    return TeamWaivers(
        entry,
        roster.roster_id,
        moves,
        team_names(rosters, member_names(client, league), roster.roster_id),
        summarize(moves),
        out_after=context.out_after,
    )


def review_waivers(
    client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], results: Results
) -> WaiversReview:
    """Review the players the owner's team picked up and dropped in each league.

    With no finished week to grade them on, no move is reviewed.
    """
    if not results.weeks:
        return WaiversReview(results.season, results.weeks, [])
    players = client.players()
    teams = [review_team(client, user, entry, players, results) for entry in lineups]
    return WaiversReview(results.season, results.weeks, teams)
