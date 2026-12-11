"""How far projections have missed, which gives each new projection its spread.

A projection source is run against past weeks, using only what was known before each one,
and its projected points are compared with what the players scored. The spread for a new projection
is the typical miss for the same position and a similar projection size.

This is version 1 of the confidence figures in ROADMAP.md. The Phase 7 backtest checks its
calibration, and `SPREAD_SCALE` holds what that check found.
"""

import bisect
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sports_tools.projections.base import ProjectionSource
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.sleeper.models import ScoringSettings

# The upper edges of the projection-size groups, in fantasy points. The last group is open.
BUCKET_EDGES = (5.0, 10.0, 15.0, 20.0)

# The fewest past projections a group needs before its own spread is used.
MIN_SAMPLES = 30

# The spread when there is too little history to measure one, in fantasy points.
DEFAULT_SPREAD = 6.0

# The first week of a season to test against, so every projection has some games behind it.
FIRST_TEST_WEEK = 4

# How much wider every spread is than the typical miss it is measured from. The start/sit
# calls of the 2025 and 2026 seasons fitted best with every spread 6% wider than the
# typical miss: `sports-tools backtest`, run on 2026-12-10.
#
# The fit rests on the weeks replayed, not on the number of calls. Those two seasons are
# 31 finished weeks, which cannot tell a setting near 0.98 from one near 1.17. The same
# measure over the 2016 to 2026 seasons, 188 weeks, came out between 1.07 and 1.08, with
# 1.02 to 1.12 fitting about as well: measured with the backtest's code on 2026-12-11. So
# 1.06 stands. The backtest reports the setting that fits best and the range around it,
# and a later run should move this figure only when it falls outside that range.
SPREAD_SCALE = 1.06


@dataclass(frozen=True)
class Sample:
    """One past projection and what the player then scored."""

    position: str
    projected: float
    actual: float


def _typical_miss(misses: Sequence[float]) -> float:
    return math.sqrt(sum(miss * miss for miss in misses) / len(misses))


class SpreadModel:
    """The typical miss (root mean square) by position and projection size.

    A spread is that typical miss times `scale`, which is `SPREAD_SCALE` unless given.
    """

    def __init__(self, samples: Iterable[Sample], scale: float = SPREAD_SCALE) -> None:
        self.scale = scale
        by_group: dict[tuple[str, int], list[float]] = defaultdict(list)
        by_position: dict[str, list[float]] = defaultdict(list)
        everything: list[float] = []
        for sample in samples:
            miss = sample.actual - sample.projected
            by_group[(sample.position, self._bucket(sample.projected))].append(miss)
            by_position[sample.position].append(miss)
            everything.append(miss)
        self.samples = len(everything)
        self._by_group = {
            key: _typical_miss(misses)
            for key, misses in by_group.items()
            if len(misses) >= MIN_SAMPLES
        }
        self._by_position = {
            key: _typical_miss(misses)
            for key, misses in by_position.items()
            if len(misses) >= MIN_SAMPLES
        }
        self._overall = (
            _typical_miss(everything) if len(everything) >= MIN_SAMPLES else DEFAULT_SPREAD
        )

    @staticmethod
    def _bucket(projected: float) -> int:
        return bisect.bisect_right(BUCKET_EDGES, projected)

    def spread(self, position: str, projected: float) -> float:
        """One standard deviation around a projection, in fantasy points."""
        return self.scale * self.typical_miss(position, projected)

    def typical_miss(self, position: str, projected: float) -> float:
        """How far projections like this one have missed, before `scale` widens it.

        A size group with too little history borrows from the nearest group of the same
        position that has enough, then from the whole position, then from every position.
        """
        bucket = self._bucket(projected)
        nearest_first = sorted(
            range(len(BUCKET_EDGES) + 1), key=lambda other: (abs(other - bucket), other)
        )
        for other in nearest_first:
            group = self._by_group.get((position, other))
            if group is not None:
                return group
        return self._by_position.get(position, self._overall)


def backtest_weeks(schedule: Schedule, season: int, week: int) -> list[tuple[int, int]]:
    """The finished weeks before this one, this season and last, that can be tested."""
    weeks = {
        (game.season, game.week)
        for game in schedule.games
        if game.played
        and game.season >= season - 1
        and game.week >= FIRST_TEST_WEEK
        and (game.season, game.week) < (season, week)
    }
    return sorted(weeks)


def backtest(
    source: ProjectionSource,
    results: Dataset,
    scoring: ScoringSettings,
    weeks: Iterable[tuple[int, int]],
) -> list[Sample]:
    """Project each past week with `source`, and pair it with the result in `results`.

    The source must project each week from only what was known before it. Only players
    who then played are counted, because a projection assumes the player plays.
    """
    samples = []
    for season, week in weeks:
        for player_id, projection in source.project_week(season, week).items():
            played = next(
                (log for log in results.logs.get(player_id, ()) if log.when == (season, week)),
                None,
            )
            if played is not None:
                samples.append(
                    Sample(
                        projection.position,
                        scoring.points(projection.stats),
                        scoring.points(played.stats),
                    )
                )
    return samples
