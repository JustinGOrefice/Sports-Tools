"""The drafts of the owner's leagues, read from Sleeper and graded on the season's results.

Sleeper's documented draft calls give each of a league's drafts and every pick made in it.
The points are worked out here, from nflverse's statistics for the finished weeks under
the league's own scoring: Sleeper's matchups only hold the players a team had, and a draft
is graded against players nobody picked as well.

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from sports_tools.projections.models import POSITIONS, Dataset
from sports_tools.review.draft import (
    DraftSummary,
    GradedPick,
    Outcome,
    Pick,
    grade_draft,
    summarize,
)
from sports_tools.review.season import NO_TEAM
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup, find_roster
from sports_tools.sleeper.models import (
    DYNASTY_LEAGUE_TYPE,
    Draft,
    DraftPick,
    League,
    Player,
    ScoringSettings,
    User,
)

NO_DRAFT = "Sleeper lists no draft for this league."
UNFINISHED = "This draft has not finished."
AUCTION = "This was an auction draft. Prices are not reviewed yet."
NO_PICKS = "Your team made no pick in this draft."
NO_WEEKS_SINCE = "No week has finished since this draft, so there is nothing to grade it on."


@dataclass(frozen=True)
class DraftReview:
    draft: Draft
    # The picks the owner's team made, in the order they were made, the ones it traded for
    # among them. Empty when the draft is not reviewed.
    picks: tuple[GradedPick, ...] = ()
    # None when the draft is not reviewed.
    summary: DraftSummary | None = None
    # Whether the league's rosters carried over into this draft. Then the players on them
    # were not there to pick, and only the players picked later and that year's undrafted
    # rookies count as still on the board.
    carried_over: bool = False
    # Why the draft is not reviewed, when it is not.
    skipped: str | None = None
    # The weeks the picks are graded on, when the draft ended after the season had begun
    # and the weeks before it do not count. Empty when every finished week counts.
    late_weeks: Sequence[int] = ()
    # The picks that began as the owner's team's and were made by another team, after a
    # trade: what was taken with what he gave up.
    traded_away: tuple[GradedPick, ...] = ()


@dataclass(frozen=True)
class TeamDrafts:
    entry: LeagueLineup
    drafts: tuple[DraftReview, ...] = ()
    # Why there is nothing to review, when there is not.
    skipped: str | None = None


@dataclass(frozen=True)
class DraftsReview:
    season: int
    # The finished weeks the picks are graded on, in order. Empty when there is none.
    weeks: Sequence[int]
    teams: Sequence[TeamDrafts]


@dataclass(frozen=True)
class Results:
    """What the picks are graded on, shared by every league."""

    dataset: Dataset
    season: int
    # The finished weeks counted, in order.
    weeks: Sequence[int]
    # How many seasons a player drafted as a rookie that year has behind him now, which
    # is how Sleeper's player list tells that year's rookies from everyone else.
    rookie_years: int = 0


def rookie_years(client: SleeperClient, season: int) -> int:
    """How many seasons a player who was a rookie in `season` has behind him now.

    Sleeper counts a player's seasons from the one he was a rookie in.
    """
    return max(int(client.state().season) - season, 0)


def weeks_since(draft: Draft, results: Results) -> list[int]:
    """The finished weeks that kicked off after the draft was over.

    A draft held once the season is under way is graded on the weeks after it only: what
    a player scored before he was picked says nothing about the pick. A week counts when
    Sleeper gives the draft no time, or the schedule gives the week's games none.
    """
    return weeks_after(draft.ended, results)


def weeks_after(moment: datetime | None, results: Results) -> list[int]:
    """The finished weeks whose first game kicked off after `moment`.

    Every finished week when `moment` is None. A week whose games the schedule gives no
    time counts.
    """
    if moment is None:
        return list(results.weeks)
    first: dict[int, datetime] = {}
    for game in results.dataset.schedule.games:
        if game.season == results.season and game.kickoff is not None:
            first[game.week] = min(first.get(game.week, game.kickoff), game.kickoff)
    return [week for week in results.weeks if week not in first or first[week] > moment]


def season_outcomes(
    results: Results, scoring: ScoringSettings, players: Mapping[str, Player]
) -> dict[str, Outcome]:
    """What each player with statistics in the weeks graded has scored under `scoring`."""
    weeks = set(results.weeks)
    outcomes = {}
    for player_id, logs in results.dataset.logs.items():
        played = [log for log in logs if log.season == results.season and log.week in weeks]
        if not played:
            continue
        listed = players.get(player_id)
        # Sleeper's position, when it is one the statistics follow, and else nflverse's.
        position = listed.position if listed and listed.position in POSITIONS else None
        outcomes[player_id] = Outcome(
            player_id=player_id,
            name=listed.name if listed else f"Unknown player {player_id}",
            position=position or results.dataset.positions.get(player_id, ""),
            points=round(sum(scoring.points(log.stats) for log in played), 2),
            games=len(played),
        )
    return outcomes


def roster_name(roster_id: int) -> str:
    """The name a team's picks go under."""
    return f"roster {roster_id}"


def drafter_of(pick: DraftPick) -> str:
    """The team a pick was made for.

    A pick counts for the roster it went to. Sleeper also gives the user who entered it,
    who can be a co-owner or the commissioner, so that only stands in when the pick names
    no roster.
    """
    if pick.roster_id is not None:
        return roster_name(pick.roster_id)
    return pick.picked_by or "nobody"


def board_pick(
    pick: DraftPick,
    teams: int,
    players: Mapping[str, Player],
    outcomes: Mapping[str, Outcome],
    first_owner: int | None = None,
) -> Pick:
    """A pick as the grading reads it, with what the player went on to score.

    `first_owner` is the roster the pick's column of the draft board began with. Sleeper
    leaves a traded pick in that column, so a pick made there by another roster was
    traded.
    """
    traded = None not in (first_owner, pick.roster_id) and first_owner != pick.roster_id
    listed = players.get(pick.player_id)
    name = listed.name if listed else pick.metadata.name or f"Unknown player {pick.player_id}"
    # His position when he was picked, which Sleeper keeps with the pick.
    position = pick.metadata.position or (listed.position if listed else None)
    outcome = None
    if position in POSITIONS:
        scored = outcomes.get(pick.player_id)
        # A player the statistics follow who has none for these weeks did not play.
        outcome = Outcome(
            player_id=pick.player_id,
            name=name,
            position=position,
            points=scored.points if scored else 0.0,
            games=scored.games if scored else 0,
        )
    return Pick(
        pick_no=pick.pick_no,
        round=pick.round,
        slot=(pick.pick_no - 1) % teams + 1,
        drafter=drafter_of(pick),
        name=name,
        position=position,
        outcome=outcome,
        keeper=bool(pick.is_keeper),
        traded_from=roster_name(first_owner) if traded and first_owner is not None else None,
    )


def carries_rosters_over(league: League) -> bool:
    """Whether the league's teams came into this season's draft with players already."""
    return league.settings.type == DYNASTY_LEAGUE_TYPE and league.previous_league_id is not None


def _teams(draft: Draft, league: League, picks: Sequence[DraftPick]) -> int:
    """How many picks a round of the draft has."""
    counted = len({pick.roster_id for pick in picks})
    return draft.settings.teams or league.total_rosters or counted or 1


@dataclass(frozen=True)
class LeagueResults:
    """What one league's picks are graded on."""

    players: Mapping[str, Player]
    # What each player with statistics has scored under the league's rules.
    outcomes: Mapping[str, Outcome]
    # See `Results.rookie_years`.
    rookie_years: int = 0
    # The players taken in any of the league's finished drafts. A player another draft
    # took was on a roster, or was kept for that draft, so he was on no other board.
    taken: Collection[str] = ()


def review_draft(
    draft: Draft,
    picks: Sequence[DraftPick],
    league: League,
    owner: Sequence[str],
    scored: LeagueResults,
) -> DraftReview:
    """Grade one finished draft and pick out the owner's part of it.

    `draft` should come from the call for one draft, which says which roster each column
    of the board began with: without that no pick is known to have been traded. `owner`
    holds the names the owner's picks can go under: the name of his roster, and his user
    id for a draft whose picks name no roster.
    """
    carried_over = carries_rosters_over(league)
    teams = _teams(draft, league, picks)
    board = [
        board_pick(pick, teams, scored.players, scored.outcomes, draft.first_owner(pick.draft_slot))
        for pick in picks
    ]
    drafted = {pick.player_id for pick in picks}

    def available(player_id: str) -> bool:
        if player_id in drafted or player_id in scored.taken:
            return False
        if not carried_over:
            return True
        listed = scored.players.get(player_id)
        return listed is not None and listed.years_exp == scored.rookie_years

    undrafted = [player for player_id, player in scored.outcomes.items() if available(player_id)]
    graded = grade_draft(board, undrafted)
    # The teams that made a pick, and the teams that had one to begin with and traded it.
    teams_on_board = {
        name for pick in graded for name in (pick.pick.drafter, pick.pick.traded_from)
    }
    drafter = next((name for name in owner if name in teams_on_board), None)
    if drafter is None:
        return DraftReview(draft, carried_over=carried_over, skipped=NO_PICKS)
    return DraftReview(
        draft,
        picks=tuple(pick for pick in graded if pick.pick.drafter == drafter),
        summary=summarize(graded, drafter),
        carried_over=carried_over,
        traded_away=tuple(pick for pick in graded if pick.pick.traded_from == drafter),
    )


def review_team(
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    results: Results,
) -> TeamDrafts:
    """The owner's part of each draft of one league."""
    league = entry.league
    roster = find_roster(client.rosters(league.league_id), user.user_id)
    if entry.lineup is None or roster is None:
        return TeamDrafts(entry, skipped=NO_TEAM)
    drafts = client.drafts(league.league_id)
    if not drafts:
        return TeamDrafts(entry, skipped=NO_DRAFT)
    owner = (roster_name(roster.roster_id), user.user_id)
    # Every finished draft's picks, an auction's too: a league can hold a draft for its
    # veterans and another for its rookies, and a player one took was not left for the other.
    picked = {
        draft.draft_id: client.draft_picks(draft.draft_id) for draft in drafts if draft.is_complete
    }
    taken = {pick.player_id for picks in picked.values() for pick in picks}
    reviews = []
    for draft in drafts:
        weeks = weeks_since(draft, results)
        if not draft.is_complete:
            reviews.append(DraftReview(draft, skipped=UNFINISHED))
        elif draft.is_auction:
            reviews.append(DraftReview(draft, skipped=AUCTION))
        elif not weeks:
            reviews.append(DraftReview(draft, skipped=NO_WEEKS_SINCE))
        else:
            since = replace(results, weeks=weeks)
            scored = LeagueResults(
                players,
                season_outcomes(since, league.scoring, players),
                results.rookie_years,
                taken,
            )
            # Only the call for one draft says which roster each column began with.
            board = client.draft(draft.draft_id)
            review = review_draft(board, picked[draft.draft_id], league, owner, scored)
            late = weeks if len(weeks) < len(results.weeks) else ()
            reviews.append(replace(review, late_weeks=tuple(late)))
    return TeamDrafts(entry, tuple(reviews))


def review_drafts(
    client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], results: Results
) -> DraftsReview:
    """Review the owner's picks in each league's drafts.

    With no finished week to grade them on, no draft is reviewed.
    """
    if not results.weeks:
        return DraftsReview(results.season, results.weeks, [])
    players = client.players()
    teams = [review_team(client, user, entry, players, results) for entry in lineups]
    return DraftsReview(results.season, results.weeks, teams)
