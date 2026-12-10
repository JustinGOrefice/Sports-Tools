"""Turning a projected stat line into points under one league's scoring rules."""

from typing import Protocol

from sports_tools.projections.base import PointsProjection, StatProjection
from sports_tools.sleeper.models import ScoringSettings


class Spreads(Protocol):
    """The spread around a projection of a given size, in fantasy points."""

    def spread(self, position: str, projected: float) -> float:
        """One standard deviation around a projection of `projected` points."""


def score(
    projection: StatProjection, scoring: ScoringSettings, spreads: Spreads
) -> PointsProjection:
    """The projection's expected points under `scoring`, with the spread around them.

    `spreads` must have been measured under the same scoring, because a league that pays
    more per catch also sees bigger misses.
    """
    mean = scoring.points(projection.stats)
    return PointsProjection(
        player_id=projection.player_id,
        mean=mean,
        sd=spreads.spread(projection.position, mean),
    )
