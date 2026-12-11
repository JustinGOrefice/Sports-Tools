"""The scores a backtest reports: calibration of the calls and accuracy of the projections.

Calibration asks whether a stated confidence means what it says: of the calls labelled 70%,
about 70% should have been right. The calls are grouped into bands of stated confidence,
and each band's share of right calls is set against the average confidence stated in it.

Calls from one week are not independent: the same players appear on many made-up teams,
and one unusual game moves them all. So the margin of error on each band treats a week,
not a call, as the unit that varies.

The confidence also rests on a link between two players in the same game, which is
measured from every such pair who could have met in a call.
"""

import bisect
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from sports_tools.backtest.models import GradedCall, GradedPair, GradedPlayer
from sports_tools.lineup.confidence import chance_to_outscore
from sports_tools.projections.models import POSITIONS

# The edges of the confidence bands. The first band is the coin flips.
BAND_EDGES = (0.5, 0.55, 0.6, 0.7, 0.8, 0.9, 1.0)

# What a guess of 50% on every call scores. A lower score is better.
EVEN_BRIER = 0.25
EVEN_LOG_LOSS = math.log(2.0)

# The widest and the narrowest the spreads are tried at, as a multiple of what they are.
SCALE_LOW, SCALE_HIGH = 0.25, 4.0

# Two standard errors either way, which covers about 95% of what chance alone does.
_MARGIN_ERRORS = 1.96

# The fewest weeks a band needs before a margin of error is given.
_MIN_WEEKS = 2

# A probability is kept this far from 0 and 1 so that its logarithm exists.
_TINY = 1e-9

_GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0
_SEARCH_STEPS = 40


class Verdict(StrEnum):
    IN_LINE = "in line"
    TOO_CONFIDENT = "too confident"
    TOO_CAUTIOUS = "too cautious"
    TOO_FEW = "too few weeks to say"


@dataclass(frozen=True)
class Band:
    """The calls whose stated confidence fell in one range, and how they turned out."""

    low: float
    high: float
    calls: int
    # The average confidence stated.
    stated: float
    # The share of the calls that were right.
    right: float
    # The 95% margin of error on the difference, by week. None with too few weeks.
    margin: float | None

    @property
    def difference(self) -> float:
        """How much more often the calls were right than they said they would be."""
        return self.right - self.stated

    @property
    def verdict(self) -> Verdict:
        if self.margin is None:
            return Verdict.TOO_FEW
        if abs(self.difference) <= self.margin:
            return Verdict.IN_LINE
        return Verdict.TOO_CONFIDENT if self.difference < 0 else Verdict.TOO_CAUTIOUS


def summarize(calls: Sequence[GradedCall], low: float = 0.0, high: float = 1.0) -> Band | None:
    """The calls as one band. None when there are none."""
    if not calls:
        return None
    count = len(calls)
    stated = sum(call.confidence for call in calls) / count
    right = sum(call.outcome for call in calls) / count
    return Band(low, high, count, stated, right, _margin(calls, right - stated))


def _margin(calls: Sequence[GradedCall], difference: float) -> float | None:
    """The 95% margin of error on a band's difference, with each week as one unit."""
    return _weekly_margin(
        ((call.when, call.outcome - call.confidence - difference) for call in calls), len(calls)
    )


def _weekly_margin(
    residuals: Iterable[tuple[tuple[int, int], float]], count: float
) -> float | None:
    """The 95% margin of error on an average over `count`, with each week as one unit.

    Each residual is how far one item sat from the average, with the week it came from.
    None with too few weeks.
    """
    by_week: dict[tuple[int, int], float] = defaultdict(float)
    for when, residual in residuals:
        by_week[when] += residual
    weeks = len(by_week)
    if weeks < _MIN_WEEKS:
        return None
    variance = weeks / (weeks - 1) * sum(total * total for total in by_week.values())
    return _MARGIN_ERRORS * math.sqrt(variance) / count


def bands(calls: Iterable[GradedCall], edges: Sequence[float] = BAND_EDGES) -> list[Band]:
    """The calls grouped by stated confidence, lowest band first. Empty bands are left out.

    A confidence below the first edge counts in the first band and one at the last edge in
    the last.
    """
    grouped: dict[int, list[GradedCall]] = defaultdict(list)
    inner = edges[1:-1]
    for call in calls:
        grouped[bisect.bisect_right(inner, call.confidence)].append(call)
    found = (summarize(grouped[index], edges[index], edges[index + 1]) for index in sorted(grouped))
    return [band for band in found if band is not None]


def brier_score(calls: Sequence[GradedCall]) -> float | None:
    """The average squared distance between the confidence and the result. 0 is perfect."""
    if not calls:
        return None
    return sum((call.confidence - call.outcome) ** 2 for call in calls) / len(calls)


def _loss(chance: float, outcome: float) -> float:
    chance = min(max(chance, _TINY), 1.0 - _TINY)
    return -(outcome * math.log(chance) + (1.0 - outcome) * math.log(1.0 - chance))


def log_loss(calls: Sequence[GradedCall]) -> float | None:
    """The average surprise at the results, which punishes a confident miss hardest."""
    if not calls:
        return None
    return sum(_loss(call.confidence, call.outcome) for call in calls) / len(calls)


def calibration_gap(found: Sequence[Band]) -> float | None:
    """The average distance between stated and right across the bands, weighted by calls."""
    total = sum(band.calls for band in found)
    if not total:
        return None
    return sum(band.calls * abs(band.difference) for band in found) / total


def best_spread_scale(calls: Sequence[GradedCall]) -> float | None:
    """The multiple of every spread at which the calls would have fitted the results best.

    Above 1 the calls were too confident and wider spreads would have served better; below
    1 they were too cautious. It is found by trying multiples between `SCALE_LOW` and
    `SCALE_HIGH`, and it measures everything the confidence leaves out at once: spreads of
    the wrong size, scores that are not normal and players whose scores move together.
    None when no call has a spread to scale.
    """
    scalable = [call for call in calls if call.spread > 0.0]
    if not scalable:
        return None

    def loss(log_scale: float) -> float:
        scale = math.exp(log_scale)
        return sum(
            _loss(chance_to_outscore(call.gap, call.spread * scale, 0.0, 0.0), call.outcome)
            for call in scalable
        )

    # A golden-section search, on the logarithm so that halving and doubling are alike.
    low, high = math.log(SCALE_LOW), math.log(SCALE_HIGH)
    first = high - _GOLDEN * (high - low)
    second = low + _GOLDEN * (high - low)
    first_loss, second_loss = loss(first), loss(second)
    for _ in range(_SEARCH_STEPS):
        if first_loss <= second_loss:
            high, second, second_loss = second, first, first_loss
            first = high - _GOLDEN * (high - low)
            first_loss = loss(first)
        else:
            low, first, first_loss = first, second, second_loss
            second = low + _GOLDEN * (high - low)
            second_loss = loss(second)
    return math.exp((low + high) / 2.0)


@dataclass(frozen=True)
class Link:
    """How far the scores of two players in the same game rose and fell together."""

    pairs: int
    # The correlation between the two misses, from -1 to 1. See `measure_link`.
    value: float
    # The 95% margin of error on it, by week. None with too few weeks.
    margin: float | None

    def fits(self, setting: float, tolerance: float = 0.0) -> bool | None:
        """Whether a link of `setting` is within the margin, or the tolerance, of this one.

        None when there are too few weeks to give a margin.
        """
        if self.margin is None:
            return None
        return abs(self.value - setting) <= max(self.margin, tolerance)


def measure_link(pairs: Sequence[GradedPair]) -> Link | None:
    """The link between the misses of two players in the same game, across `pairs`.

    Each miss is a multiple of the player's spread. The link is the share of the squared
    misses that the two players have in common: the sum of the two misses multiplied
    together, over half the sum of their squares. That is the correlation the confidence
    would need between the two scores for the spread of their difference to come out
    right, whether or not the spreads themselves are the right size. 0 is no link, 1 is
    two scores that rise and fall as one, and below 0 one player's gain is the other's
    loss. None when no pair has a miss to measure.
    """
    size = sum(pair.first * pair.first + pair.second * pair.second for pair in pairs) / 2.0
    if size == 0.0:
        return None
    value = sum(pair.first * pair.second for pair in pairs) / size
    margin = _weekly_margin(
        (
            (
                pair.when,
                pair.first * pair.second
                - value * (pair.first * pair.first + pair.second * pair.second) / 2.0,
            )
            for pair in pairs
        ),
        size,
    )
    return Link(len(pairs), value, margin)


@dataclass(frozen=True)
class Accuracy:
    """How close the projections for one position came to the results."""

    position: str
    players: int
    # The average projection and the average result, in fantasy points.
    projected: float
    scored: float
    # The root mean square of the misses, which is what the spread estimates.
    typical_miss: float
    # The average size of a miss.
    average_miss: float
    # The share of results within one spread of the projection, and within two. Normal
    # scores with the right spread would give about 68% and 95%.
    within_one: float
    within_two: float

    @property
    def bias(self) -> float:
        """How much more the players scored than projected, on average."""
        return self.scored - self.projected


ALL_POSITIONS = "All"


def _accuracy(position: str, players: Sequence[GradedPlayer]) -> Accuracy:
    count = len(players)
    misses = [player.miss for player in players]
    return Accuracy(
        position=position,
        players=count,
        projected=sum(player.projected for player in players) / count,
        scored=sum(player.actual for player in players) / count,
        typical_miss=math.sqrt(sum(miss * miss for miss in misses) / count),
        average_miss=sum(abs(miss) for miss in misses) / count,
        within_one=sum(abs(p.miss) <= p.spread for p in players) / count,
        within_two=sum(abs(p.miss) <= 2.0 * p.spread for p in players) / count,
    )


def accuracy(players: Iterable[GradedPlayer], min_points: float = 0.0) -> list[Accuracy]:
    """The projections' accuracy for each position, then for all of them together.

    Only players projected for `min_points` or more count, because the many players
    projected for almost nothing are easy to project and are never a start/sit call.
    Empty when no player qualifies.
    """
    by_position: dict[str, list[GradedPlayer]] = defaultdict(list)
    for player in players:
        if player.projected >= min_points:
            by_position[player.position].append(player)
    if not by_position:
        return []
    # In the order the projections list the positions, then any other by name.
    order = sorted(
        by_position,
        key=lambda name: (POSITIONS.index(name) if name in POSITIONS else len(POSITIONS), name),
    )
    rows = [_accuracy(position, by_position[position]) for position in order]
    everyone = [player for group in by_position.values() for player in group]
    return [*rows, _accuracy(ALL_POSITIONS, everyone)]
