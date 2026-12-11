"""The confidence in a start/sit call: the probability one player outscores another.

Each player's score is treated as a normal distribution around his projected points, with
the projection's spread as its standard deviation. The scores of two players in different
games are independent, and those of two players in the same game are linked by
`SAME_GAME_LINK`, which is zero. This is version 1 of the definition in ROADMAP.md. The
backtest of Phase 7 measures the figures' calibration on past seasons, with made-up leagues
and only the players who went on to play.
"""

import math

# A call this close to 50% either way is a coin flip.
COIN_FLIP_MARGIN = 0.05

EVEN = 0.5

# How far the scores of two players in the same game rise and fall together, as teammates
# or as opponents: the correlation between the two misses, from -1 to 1. At 0 the scores
# are independent, above 0 a call between the two is surer than their spreads alone say,
# and below 0 it is less sure. Across the 2025 and 2026 seasons the misses of two players
# in one game, among pairs who could meet in one call, had nothing in common: a link of
# 0.00, give or take 0.01, measured with the backtest's code on 2026-12-10. Teammates came
# out at -0.03 and opponents at +0.03, which moves no call by as much as half a point.
# `sports-tools backtest` measures the link and reports the setting that fits best, so a
# later run can update this figure.
SAME_GAME_LINK = 0.0


def combined_spread(spread: float, other_spread: float, link: float = 0.0) -> float:
    """One standard deviation around the difference between two players' scores.

    `link` is the correlation between the two scores: 0 for two players in different
    games, and `SAME_GAME_LINK` for two in the same game.
    """
    if link == 0.0:
        return math.hypot(spread, other_spread)
    variance = spread * spread + other_spread * other_spread - 2.0 * link * spread * other_spread
    # Two equal spreads with a link of 1 leave nothing, and rounding can go just below it.
    return math.sqrt(max(variance, 0.0))


def chance_to_outscore(
    points: float, spread: float, other_points: float, other_spread: float, link: float = 0.0
) -> float:
    """The probability that the first player scores more than the second.

    `points` is each player's expected score, `spread` one standard deviation around it
    and `link` the correlation between the two scores.
    """
    combined = combined_spread(spread, other_spread, link)
    difference = points - other_points
    if combined == 0:
        # Neither projection has ever missed, so the higher one is certain to win.
        return EVEN if difference == 0 else float(difference > 0)
    return 0.5 * (1.0 + math.erf(difference / (combined * math.sqrt(2.0))))


def is_coin_flip(chance: float) -> bool:
    """Whether a probability is too close to 50% to call."""
    return abs(chance - EVEN) <= COIN_FLIP_MARGIN + 1e-9  # so that 55% itself counts
