"""The confidence in a start/sit call: the probability one player outscores another.

Each player's score is treated as a normal distribution around his projected points, with
the projection's spread as its standard deviation, and the two scores as independent. This
is version 1 of the definition in ROADMAP.md. The backtest of Phase 7 measures the figures'
calibration on past seasons, with made-up leagues and only the players who went on to play.
"""

import math

# A call this close to 50% either way is a coin flip.
COIN_FLIP_MARGIN = 0.05

EVEN = 0.5


def chance_to_outscore(
    points: float, spread: float, other_points: float, other_spread: float
) -> float:
    """The probability that the first player scores more than the second.

    `points` is each player's expected score and `spread` one standard deviation around it.
    """
    combined = math.hypot(spread, other_spread)
    difference = points - other_points
    if combined == 0:
        # Neither projection has ever missed, so the higher one is certain to win.
        return EVEN if difference == 0 else float(difference > 0)
    return 0.5 * (1.0 + math.erf(difference / (combined * math.sqrt(2.0))))


def is_coin_flip(chance: float) -> bool:
    """Whether a probability is too close to 50% to call."""
    return abs(chance - EVEN) <= COIN_FLIP_MARGIN + 1e-9  # so that 55% itself counts
