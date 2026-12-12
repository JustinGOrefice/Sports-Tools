"""The stake limits of a smart bets list, taken from the bet log's bankroll rules.

The owner sets a budget, a maximum stake and a loss limit once. Where those rules stand
now depends on the bet log: results move the bankroll, and money on open bets is held
back. This turns that standing into the plain figures the stakes are held to, so the
list never suggests a stake beyond the rules.
"""

from dataclasses import dataclass

from sports_tools.bets.bankroll import BUDGET, Standing
from sports_tools.bets.models import Bet
from sports_tools.smart_bets.finder import StakeLimits

NO_BUDGET = "nothing is left of your budget"
LOSS_LIMIT_REACHED = "your loss limit is reached"
OPEN_BETS_AT_LIMIT = "your open bets could take you to your loss limit"


@dataclass(frozen=True)
class StakePlan:
    """How the stakes of one list are set."""

    # The limits the stakes are held to. None when no stake in dollars is given.
    limits: StakeLimits | None = None
    # Why the bankroll rules allow no stake now. None when they allow one, and when
    # there are no rules.
    withheld: str | None = None
    # Whether the limits come from the bankroll rules and the bet log.
    from_rules: bool = False
    # The open bets of the owner's own money that name no game at the odds provider,
    # because they were logged in the owner's words. No game's maximum stake counts them.
    unmatched: tuple[Bet, ...] = ()


def plan_from_rules(
    standing: Standing, budget: float | None = None, max_stake: float | None = None
) -> StakePlan:
    """The stake limits the bankroll rules allow now.

    `budget` and `max_stake` are the owner's figures for one run. They can lower what the
    rules allow and never raise it.
    """
    bankroll = standing.available if budget is None else min(standing.available, budget)
    most = min(standing.rules.max_stake, bankroll)
    if max_stake is not None:
        most = min(most, max_stake)
    # The loss limit holds the stakes of the whole list, and so each one of them.
    if min(most, standing.loss_room) <= 0.0:
        return StakePlan(withheld=why_no_stake(standing), from_rules=True)
    # A bonus bet puts none of the owner's money on its game, so it takes no room there.
    on_games: dict[str, float] = {}
    unmatched = []
    for bet in standing.open_bets:
        if bet.cash_staked <= 0.0:
            continue
        if bet.event_id is None:
            unmatched.append(bet)
        else:
            on_games[bet.event_id] = on_games.get(bet.event_id, 0.0) + bet.cash_staked
    limits = StakeLimits(bankroll, most, standing.loss_room, on_games)
    return StakePlan(limits, from_rules=True, unmatched=tuple(unmatched))


def why_no_stake(standing: Standing) -> str:
    """Which rule leaves nothing for a new bet, in words for the report."""
    if standing.cap(standing.rules.max_stake).limited_by == BUDGET:
        return NO_BUDGET
    if standing.period_loss >= standing.rules.loss_limit:
        return LOSS_LIMIT_REACHED
    return OPEN_BETS_AT_LIMIT
