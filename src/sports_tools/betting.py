"""What the command line and the web service share for promotions and smart bets.

Both build their report here, from the same promotions file, bankroll rules, bet log and
prices, so a figure in the browser is the figure the terminal prints.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.bets.bankroll import Standing, find_rules, standing
from sports_tools.bets.log import read_log
from sports_tools.config import Settings
from sports_tools.odds.consensus import CONSENSUS_BOOKS
from sports_tools.odds.models import FEATURED_MARKETS, Event, OddsSource
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos.models import AnyPromotion
from sports_tools.promos.optimizer import recommend
from sports_tools.promos.report import PromoReport
from sports_tools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    DEFAULT_MIN_EDGE,
    StakeLimits,
    find_bets,
    size_stakes,
)
from sports_tools.smart_bets.report import SmartBetReport
from sports_tools.smart_bets.rules import StakePlan, plan_from_rules


def split_promotions(
    promotions: Sequence[AnyPromotion], now: datetime
) -> tuple[list[AnyPromotion], list[AnyPromotion]]:
    """The promotions that can still be used, and the ones whose expiry has passed."""
    active = [promotion for promotion in promotions if promotion.active(now)]
    expired = [promotion for promotion in promotions if not promotion.active(now)]
    return active, expired


def promo_markets(active: Sequence[AnyPromotion]) -> dict[str, list[str]]:
    """The markets to read for each sport the active promotions are for.

    Each market costs a credit, so only the ones a promotion can use are asked for.
    """
    return {
        sport: sorted(
            {
                market
                for promotion in active
                if sport in promotion.sports
                for market in promotion.markets
            }
        )
        for sport in sorted({sport for promotion in active for sport in promotion.sports})
    }


def read_promo_prices(active: Sequence[AnyPromotion], source: OddsSource) -> dict[str, list[Event]]:
    """The prices the active promotions need, by sport."""
    return {
        sport: source.odds(sport, markets, CONSENSUS_BOOKS)
        for sport, markets in promo_markets(active).items()
    }


def rules_standing(settings: Settings, now: datetime) -> Standing | None:
    """Where the owner's bankroll rules stand, with the bet log counted in.

    None when there is no rules file. A rules file or a bet log that cannot be read
    raises, as it does for the smart bets.
    """
    rules = find_rules(settings.bankroll_file)
    if rules is None:
        return None
    return standing(rules, read_log(settings.bets_file, missing_ok=True), now)


def promo_report(
    active: Sequence[AnyPromotion],
    expired: Sequence[AnyPromotion],
    source: OddsSource,
    now: datetime,
    rules: Standing | None = None,
) -> PromoReport:
    """Read the prices the active promotions need, and find the best use of each.

    With `rules`, a stake or a hedge of the owner's own money that is over them is marked.
    """
    events: Mapping[str, Sequence[Event]] = read_promo_prices(active, source) if active else {}
    usage = source.usage() if active else None
    return PromoReport(now, recommend(active, events, now), expired, usage, rules)


@dataclass(frozen=True)
class SmartBetChoices:
    """What to look through for smart bets, and how to size them."""

    sport: str = NFL
    # Each market read costs a credit.
    markets: Sequence[str] = tuple(sorted(FEATURED_MARKETS))
    kelly: float = DEFAULT_KELLY_FRACTION
    # The smallest edge to list, as a share of the stake.
    min_edge: float = DEFAULT_MIN_EDGE


def smart_bet_report(
    choices: SmartBetChoices, plan: StakePlan, source: OddsSource, now: datetime
) -> SmartBetReport:
    """Read the prices, and list the bets that beat the fair price."""
    events = source.odds(choices.sport, sorted(set(choices.markets)), CONSENSUS_BOOKS)
    bets = find_bets(events, now, min_edge=choices.min_edge)
    if plan.limits is not None:
        bets = size_stakes(bets, plan.limits, choices.kelly)
    games = sum(1 for event in events if event.books and not event.started(now))
    return SmartBetReport(
        now,
        bets,
        games,
        choices.min_edge,
        choices.kelly,
        plan.limits,
        source.usage(),
        plan.withheld,
        plan.from_rules,
    )


def stake_plan(
    settings: Settings,
    now: datetime,
    bankroll: float | None = None,
    max_stake: float | None = None,
) -> StakePlan:
    """How the stakes are set.

    The bankroll rules set the stakes when the owner has a rules file, with the bet log
    counted in. A `bankroll` and a `max_stake` can then lower a figure and never raise it.
    Without rules they are the budget, and without either the stakes are shares.
    """
    where = rules_standing(settings, now)
    if where is not None:
        return plan_from_rules(where, bankroll, max_stake)
    if bankroll is None:
        return StakePlan()
    return StakePlan(StakeLimits.for_budget(bankroll, max_stake))
