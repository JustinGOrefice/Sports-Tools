"""Replays past weeks: what the tool would have projected, and what then happened.

Each week is projected from only what was known before it. The data is first cut down to
the season and the one before, which is all the weekly commands load, so a replayed week
gets the projection and the spread those commands would have shown at the time.

Two things are known here that were not known then. Only players who went on to play are
kept, because a projection assumes the player plays, and each is placed on the team he
played for. The betting lines are the ones nflverse holds now, which are closing lines.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable

from sports_tools.backtest.models import GradedPlayer, WeekReplay
from sports_tools.projections.base import ProjectionSource
from sports_tools.projections.models import Dataset, GameLog, Schedule
from sports_tools.projections.outlook import Projector
from sports_tools.projections.scoring import score
from sports_tools.sleeper.models import ScoringSettings

# Builds the projection source to test from the data it may see. The baseline when None.
SourceFactory = Callable[[Dataset], ProjectionSource]


def season_window(dataset: Dataset, season: int) -> Dataset:
    """The dataset with only `season` and the one before it."""
    keep = (season - 1, season)
    logs = {}
    for player_id, player_logs in dataset.logs.items():
        kept = [log for log in player_logs if log.season in keep]
        if kept:
            logs[player_id] = kept
    positions = {player_id: dataset.positions[player_id] for player_id in logs}
    games = [game for game in dataset.schedule.games if game.season in keep]
    return Dataset(logs, positions, Schedule(games), dataset.unmatched)


def finished_weeks(schedule: Schedule, season: int, first_week: int = 1) -> list[int]:
    """The weeks of a season, from `first_week`, in which every game has been played."""
    played: dict[int, list[bool]] = defaultdict(list)
    for game in schedule.games:
        if game.season == season and game.week >= first_week:
            played[game.week].append(game.played)
    return sorted(week for week, games in played.items() if all(games))


def _results(dataset: Dataset, season: int) -> dict[int, dict[str, GameLog]]:
    """What each player did in each week of a season, by week and player id."""
    results: dict[int, dict[str, GameLog]] = defaultdict(dict)
    for player_id, logs in dataset.logs.items():
        for log in logs:
            if log.season == season:
                results[log.week][player_id] = log
    return results


def replay_season(
    dataset: Dataset,
    season: int,
    scoring: ScoringSettings,
    *,
    first_week: int = 1,
    source: SourceFactory | None = None,
) -> list[WeekReplay]:
    """Each finished week of a season as the tool would have projected it under `scoring`."""
    window = season_window(dataset, season)
    projector = Projector(window, source=source(window) if source else None)
    results = _results(window, season)
    weeks = []
    for week in finished_weeks(window.schedule, season, first_week):
        played = results.get(week, {})
        teams: dict[str, str | None] = {player_id: log.team for player_id, log in played.items()}
        projections = projector.source.project_week(season, week, teams)
        spreads = projector.spread_model(scoring, season, week)
        players = []
        for player_id, log in sorted(played.items()):
            projection = projections.get(player_id)
            if projection is None:
                continue  # nothing to go on, such as a player's first game in two seasons
            scored = score(projection, scoring, spreads)
            players.append(
                GradedPlayer(
                    season=season,
                    week=week,
                    player_id=player_id,
                    position=projection.position,
                    team=log.team,
                    opponent=log.opponent,
                    projected=scored.mean,
                    spread=scored.sd,
                    actual=scoring.points(log.stats),
                    games=projection.games,
                )
            )
        weeks.append(WeekReplay(season, week, tuple(players)))
    return weeks


def replay(
    dataset: Dataset,
    seasons: Iterable[int],
    scoring: ScoringSettings,
    *,
    first_week: int = 1,
    source: SourceFactory | None = None,
) -> list[WeekReplay]:
    """The finished weeks of each season, oldest first."""
    return [
        week
        for season in sorted(set(seasons))
        for week in replay_season(dataset, season, scoring, first_week=first_week, source=source)
    ]
