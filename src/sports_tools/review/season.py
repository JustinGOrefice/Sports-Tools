"""A season of the owner's lineups, reviewed league by league.

For each league the finished weeks are replayed under its own scoring, which gives what the
tool would have projected for every player who went on to play. Sleeper's matchups then
give the lineup the owner set each week and what every player on the team scored.

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sports_tools.backtest.replay import finished_weeks, replay_season
from sports_tools.projections.models import Dataset, GameLog
from sports_tools.projections.sources import source_factory
from sports_tools.review.lineups import Idle, WeekReview, review_week
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup, find_roster
from sports_tools.sleeper.models import League, Matchup, Player, User

NO_TEAM = "You have no team in this league."
BEST_BALL = (
    "This is a best-ball league. Sleeper picks the lineup, so there is no start/sit decision "
    "to review."
)
NO_WEEKS = "No finished week has a lineup of yours to review."


@dataclass(frozen=True)
class TeamReview:
    entry: LeagueLineup
    weeks: tuple[WeekReview, ...]
    # Why there is nothing to review, when there is not.
    skipped: str | None = None


@dataclass(frozen=True)
class SeasonReview:
    season: int
    # The finished weeks looked at, in order.
    weeks: Sequence[int]
    # The projection source the tool's lineups came from, by its name.
    source: str
    teams: Sequence[TeamReview]


def team_that_week(
    logs: Sequence[GameLog], season: int, week: int, listed: str | None
) -> str | None:
    """The team a player was on in a week he has no statistics for.

    The team of his last game before it that season, or else of his first game after it.
    With no game that season, `listed`: the team Sleeper has him on now.
    """
    earlier = [log.team for log in logs if log.season == season and log.week < week]
    if earlier:
        return earlier[-1]
    later = [log.team for log in logs if log.season == season and log.week > week]
    return later[0] if later else listed


def idle_players(
    matchup: Matchup, players: Mapping[str, Player], dataset: Dataset, season: int, week: int
) -> Idle:
    """The players on a team with no statistics for a week, apart by whether their team played.

    A bye is in the schedule before the week, where nothing here says beforehand that a
    player whose team played would not.

    The statistics do not follow everyone: a team defence has none, and neither has a
    player who has yet to play. Such a player is on a bye when the team Sleeper lists him
    on had no game, as the weekly commands work it out. He is never counted as not having
    played, because without statistics there is no telling.
    """
    byes: set[str] = set()
    absent: set[str] = set()
    for player_id in (*matchup.starters, *matchup.players):
        listed = players[player_id].team if player_id in players else None
        logs = dataset.logs.get(player_id)
        if logs is None:
            if listed is not None and dataset.schedule.game_for(season, week, listed) is None:
                byes.add(player_id)
            continue
        if any(log.when == (season, week) for log in logs):
            continue
        team = team_that_week(logs, season, week, listed)
        on_bye = team is not None and dataset.schedule.game_for(season, week, team) is None
        (byes if on_bye else absent).add(player_id)
    return Idle(byes=byes, absent=absent)


def counts(league: League, matchup: Matchup, week: int) -> bool:
    """Whether a week's lineup was one the owner had a reason to set.

    A team with no players did not exist yet, or has been eliminated. In the league's
    playoff weeks a team without a game has a bye or is out, and its lineup decides
    nothing. A regular-season week counts with or without an opponent, because some
    leagues have none.
    """
    if not matchup.players:
        return False
    # Sleeper gives 0 to a league without playoffs.
    start = league.settings.playoff_week_start or 0
    in_playoffs = 0 < start <= week
    return matchup.matchup_id is not None or not in_playoffs


def _opponent(matchups: Sequence[Matchup], mine: Matchup) -> Matchup | None:
    """The other roster in the same game. None when the week has no opponent."""
    if mine.matchup_id is None:
        return None
    return next(
        (
            other
            for other in matchups
            if other.matchup_id == mine.matchup_id and other.roster_id != mine.roster_id
        ),
        None,
    )


@dataclass(frozen=True)
class Past:
    """The finished weeks to review, and what replaying them takes."""

    dataset: Dataset
    season: int
    # Every finished week of the season, in order.
    finished: Sequence[int]
    # The weeks to review: all of them, or the one asked for. Empty when there is none.
    weeks: Sequence[int]
    # The projection source the tool's lineups come from, by its name.
    source: str


def past_weeks(dataset: Dataset, season: int, source: str, week: int | None = None) -> Past:
    """The finished weeks of a season, to review them all or only the one asked for."""
    finished = finished_weeks(dataset.schedule, season)
    weeks = [number for number in finished if week is None or number == week]
    return Past(dataset, season, finished, weeks, source)


def review_team(
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    past: Past,
) -> TeamReview:
    """The owner's lineups in one league, week by week."""
    league = entry.league
    roster = find_roster(client.rosters(league.league_id), user.user_id)
    if entry.lineup is None or roster is None:
        return TeamReview(entry, (), NO_TEAM)
    if league.settings.best_ball:
        return TeamReview(entry, (), BEST_BALL)
    dataset, season = past.dataset, past.season
    replayed = replay_season(dataset, season, league.scoring, source=source_factory(past.source))
    projected = {
        week.week: {player.player_id: player for player in week.players} for week in replayed
    }
    reviews = []
    # Whether the team has had players in an earlier week.
    fielded = False
    for week in past.finished:
        if week > max(past.weeks, default=0):
            break
        matchups = client.matchups(league.league_id, week)
        mine = next((item for item in matchups if item.roster_id == roster.roster_id), None)
        if mine is not None and fielded and not mine.players:
            # The team has been eliminated. Sleeper empties its roster, and whatever it
            # shows for the weeks after that was not a lineup the owner set.
            break
        fielded = fielded or (mine is not None and bool(mine.players))
        if mine is None or week not in past.weeks or not counts(league, mine, week):
            continue
        reviews.append(
            review_week(
                league,
                week,
                mine,
                players,
                projected.get(week, {}),
                idle=idle_players(mine, players, dataset, season, week),
                opponent=_opponent(matchups, mine),
            )
        )
    return TeamReview(entry, tuple(reviews), None if reviews else NO_WEEKS)


def review_season(
    client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], past: Past
) -> SeasonReview:
    """Review the lineups the owner set in each league.

    With no finished week to look at, no team is reviewed.
    """
    if not past.weeks:
        return SeasonReview(past.season, past.weeks, past.source, [])
    players = client.players()
    teams = [review_team(client, user, entry, players, past) for entry in lineups]
    return SeasonReview(past.season, past.weeks, past.source, teams)
