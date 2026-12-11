"""The promotions report, as text for the terminal.

It holds the owner's own promotions and a provider's prices, so it is printed and never
committed.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, tzinfo

from sports_tools.bets.bankroll import Standing
from sports_tools.odds.consensus import TRUSTED_BOOKS, TYPICAL_ESTIMATE_MISS, FairChance
from sports_tools.odds.maths import american_from_decimal
from sports_tools.odds.models import DRAFTKINGS, FANDUEL, MONEYLINE, SPREADS, Usage
from sports_tools.promos.models import (
    END_OF_DAY,
    PENNSYLVANIA,
    AnyPromotion,
    BetAndGet,
    BonusBet,
    BoostedPrice,
    DepositMatch,
    NoSweat,
    ParlayBoost,
    ParlayInsurance,
    ProfitBoost,
    Promotion,
)
from sports_tools.promos.optimizer import Leg, Option, Recommendation
from sports_tools.promos.valuation import parlay_price, parlay_probability

BOOK_NAMES = {FANDUEL: "FanDuel", DRAFTKINGS: "DraftKings"}

NOTES = (
    "Expected value is the average profit in dollars if the same bet were made many times.",
    "A fair chance is the average across the books read, with each book's margin removed. "
    "It is an estimate, and prices move: check the price in the app before you bet.",
    "Sportsbooks can limit accounts that only play promotions, so each one is shown with "
    "and without a hedge. The choice is yours.",
    "Each promotion's own terms apply, and the tool checks only the limits entered with it.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
)

HOUR = 60
DAY = 24 * HOUR
NOON = 12


@dataclass(frozen=True)
class PromoReport:
    # When the report was made, in the time zone its times are shown in.
    generated: datetime
    recommendations: Sequence[Recommendation]
    # Promotions in the file whose expiry has passed.
    expired: Sequence[AnyPromotion] = ()
    # The provider's credits, as it last reported them.
    usage: Usage | None = None
    # Where the owner's bankroll rules stand. None when there is no rules file, and then
    # no stake is held against any rule.
    standing: Standing | None = None


def money(amount: float) -> str:
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


def american(price: float) -> str:
    return f"{american_from_decimal(price):+d}"


def when(moment: datetime, zone: tzinfo | None, now: datetime | None = None) -> str:
    """A time as the books show it, with its zone: Sun Dec 13, 1:00 PM EST.

    Given `now`, a time in another year than now's carries its year, as in
    Sun Jan 6 2030, 11:59 PM EST. Without it a date far off reads as one near at hand.
    """
    local = moment.astimezone(zone)
    half = "AM" if local.hour < NOON else "PM"
    other_year = now is not None and now.astimezone(zone).year != local.year
    day = f"{local.day} {local.year}" if other_year else f"{local.day}"
    text = f"{local:%a %b} {day}, {local.hour % NOON or NOON}:{local:%M} {half}"
    return f"{text} {local:%Z}".strip()


def age(elapsed: timedelta) -> str:
    """How old a price is, to the minute."""
    minutes = int(elapsed.total_seconds() // 60)
    if minutes < 1:
        return "under a minute"
    if minutes < HOUR:
        return f"{minutes} min"
    if minutes < DAY:
        return f"{minutes // HOUR} h {minutes % HOUR} min"
    return f"{minutes // DAY} d {minutes % DAY // HOUR} h"


def pick(leg: Leg) -> str:
    """A bet as it would be read out: the side, the line, the price and the book."""
    outcome = leg.outcome
    side = f"{outcome.description}: {outcome.name}" if outcome.description else outcome.name
    if leg.market == MONEYLINE:
        side += " moneyline"
    elif outcome.point is not None:
        side += f" {outcome.point:+g}" if leg.market == SPREADS else f" {outcome.point:g}"
    return f"{side} {american(leg.price)} at {BOOK_NAMES.get(leg.book, leg.book)}"


def game(leg: Leg, zone: tzinfo | None) -> str:
    event = leg.event
    teams = f"{event.away_team or 'Away team'} at {event.home_team or 'home team'}"
    return f"{teams}, {when(event.kickoff, zone)}"


def bonus_bets(promotion: NoSweat | BetAndGet | ParlayInsurance) -> str:
    return f"bonus bets (counted at {promotion.bonus_bet_value:g}% of face value)"


def describe(promotion: AnyPromotion) -> str:
    """What the promotion is, in one line."""
    return f"{BOOK_NAMES[promotion.book]} {_offer(promotion)}"


def _named_bet(promotion: BoostedPrice) -> str:
    """The bet a boosted price is on, as it was entered."""
    side = f"{promotion.player}: {promotion.pick}" if promotion.player else promotion.pick
    line = "" if promotion.point is None else f" {promotion.point:g}"
    return f"{side}{line} ({', '.join(promotion.market_keys)})"


def _offer(promotion: AnyPromotion) -> str:
    if isinstance(promotion, ParlayBoost | ParlayInsurance):
        return _parlay_offer(promotion)
    match promotion:
        case BonusBet():
            offer = f"bonus bet of {money(promotion.amount)}"
        case ProfitBoost():
            offer = (
                f"{promotion.boost:g}% profit boost, stake up to "
                f"{money(promotion.max_stake)}{_cap(promotion.max_extra)}"
            )
        case NoSweat():
            back = "cash" if promotion.refund_as == "cash" else bonus_bets(promotion)
            offer = (
                f"no-sweat bet up to {money(promotion.max_stake)}, "
                f"{promotion.refund:g}% back in {back} if it loses"
            )
        case DepositMatch():
            offer = (
                f"deposit match: {money(promotion.amount)} bonus once "
                f"{money(promotion.required_wagering)} has been wagered"
            )
        case BoostedPrice():
            offer = (
                f"boosted price: {_named_bet(promotion)} at {promotion.odds:+g}, stake up to "
                f"{money(promotion.max_stake)}"
            )
        case _:  # a bet-and-get, the only kind left
            only = ", only if the bet wins" if promotion.requires_win else ""
            offer = (
                f"bet {money(promotion.stake)}, get {money(promotion.bonus)} in "
                f"{bonus_bets(promotion)}{only}"
            )
    return offer


def _parlay_offer(promotion: ParlayBoost | ParlayInsurance) -> str:
    stake = f"stake up to {money(promotion.max_stake)}"
    if isinstance(promotion, ParlayBoost):
        return (
            f"{promotion.boost:g}% boost on a parlay of {promotion.legs} legs, "
            f"{stake}{_cap(promotion.max_extra)}"
        )
    return (
        f"insurance on a parlay of {promotion.legs} legs, {stake}, {promotion.refund:g}% "
        f"back in {bonus_bets(promotion)} if exactly one leg loses"
    )


def _cap(max_extra: float | None) -> str:
    return "" if max_extra is None else f", extra winnings up to {money(max_extra)}"


def limits(promotion: AnyPromotion) -> list[str]:
    """The limits entered with the promotion, which the optimizer keeps to."""
    parts = []
    if promotion.min_odds is not None:
        parts.append(f"odds of {promotion.min_odds:+g} or longer")
    if promotion.max_odds is not None:
        parts.append(f"odds of {promotion.max_odds:+g} or shorter")
    if isinstance(promotion, ParlayBoost | ParlayInsurance) and promotion.min_leg_odds is not None:
        parts.append(f"each leg {promotion.min_leg_odds:+g} or longer")
    if promotion.markets != Promotion.model_fields["markets"].default:
        parts.append(f"markets: {', '.join(promotion.markets)}")
    if promotion.games:
        parts.append(f"games with: {', '.join(promotion.games)}")
    if window := _kickoff_window(promotion):
        parts.append(window)
    if len(promotion.sports) > 1:
        parts.append(f"sports: {', '.join(promotion.sports)}")
    return parts


def _edge(moment: datetime, whole_day: time) -> str:
    """One end of a kickoff window: the day alone when it was given as a day."""
    local = moment.astimezone(PENNSYLVANIA)
    if local.time().replace(microsecond=0) == whole_day:
        return f"{local:%a %b} {local.day}"
    return when(local, PENNSYLVANIA)


def _kickoff_window(promotion: AnyPromotion) -> str | None:
    """The days the promotion's games must kick off in, as a limit to list. Eastern time."""
    first, last = promotion.kickoff_from, promotion.kickoff_to
    if first is None and last is None:
        return None
    start = _edge(first, time.min) if first else None
    end = _edge(last, END_OF_DAY) if last else None
    if start and start == end:
        # Both ends are the same day, each given as a day.
        return f"games that kick off on {start}"
    if start and end:
        return f"games that kick off from {start} to {end}"
    return f"games that kick off from {start}" if start else f"games that kick off by {end}"


def _heading(promotion: AnyPromotion, now: datetime) -> list[str]:
    expires = (
        f"Expires {when(promotion.expires, now.tzinfo, now)}" if promotion.expires else "No expiry"
    )
    lines = [f"{promotion.name}: {describe(promotion)}", f"  {expires}"]
    if entered := limits(promotion):
        lines.append(f"  Limits: {'; '.join(entered)}")
    if promotion.terms:
        lines.append(f"  Terms: {promotion.terms}")
    return lines


def _leg_lines(leg: Leg, now: datetime) -> list[str]:
    chance = leg.chance
    books = "1 book" if chance.books == 1 else f"{chance.books} books"
    lines = [
        f"    {pick(leg)}",
        f"      {game(leg, now.tzinfo)}",
        (
            f"      Fair chance {chance.probability:.1%} from {books}. "
            f"Price seen {age(now - leg.updated)} ago."
        ),
    ]
    if chance.books < TRUSTED_BOOKS:
        lines.append(
            f"      Only {books} price{'s' if chance.books == 1 else ''} this line, so its fair "
            "chance is a rough estimate, and so is the value worked out from it."
        )
    if chance.estimated:
        lines.append(f"      {_estimated(chance)}")
    return lines


def _estimated(chance: FairChance) -> str:
    """What to say of a fair chance that rests, in part or in whole, on lines with one side."""
    if chance.estimated == chance.books:
        who = "None of them prices both sides of it" if chance.books > 1 else "It prices one side"
    elif chance.estimated == 1:
        who = "1 of them prices one side of it"
    else:
        who = f"{chance.estimated} of them price one side of it"
    return (
        f"{who}, so the margin on the nearest line that book prices in full was taken out "
        f"of its one price. Where that could be checked it was about {TYPICAL_ESTIMATE_MISS:g} "
        "points out on average, and a little high."
    )


def _over_the_rules(
    what: str, amount: float, standing: Standing | None, after: str = ""
) -> list[str]:
    """A line for a stake of the owner's own money that is more than the rules allow.

    The stake is shown as it is and never cut down: a smaller hedge would not lock the
    profit in, and a promotion's own terms set its stake. `after` says what the standing
    already counts, such as a first bet.
    """
    if standing is None:
        return []
    cap = standing.cap(amount)
    if cap.limited_by is None:
        return []
    return [
        f"    {what} is over your bankroll rules: {after}{cap.limited_by} allows "
        f"{money(cap.amount)}."
    ]


def _hedge_warning(
    promotion: AnyPromotion, option: Option, hedge_stake: float, standing: Standing | None
) -> list[str]:
    """A line for a hedge that is over the rules once the bet it hedges is placed.

    The first bet comes first. When its stake is the owner's own money it is at risk
    before the hedge is placed, so the two together are held to the budget and the loss
    limit. A bonus bet's stake is not the owner's money and takes nothing from either.
    """
    if standing is None or isinstance(promotion, DepositMatch):
        return []
    if isinstance(promotion, BonusBet):
        return _over_the_rules("This hedge", hedge_stake, standing)
    placed = replace(standing, at_risk=standing.at_risk + option.stake)
    return _over_the_rules("This hedge", hedge_stake, placed, "with the first bet placed, ")


def _stake_warning(promotion: AnyPromotion, option: Option, standing: Standing | None) -> list[str]:
    # A bonus bet is not the owner's money, and a deposit match's wagering is spread over
    # many bets, so neither is one stake to hold against the rules.
    if isinstance(promotion, BonusBet | DepositMatch):
        return []
    return _over_the_rules("This stake", option.stake, standing)


def _stake(promotion: AnyPromotion, option: Option) -> str:
    if isinstance(promotion, BonusBet):
        return f"Stake: the whole {money(option.stake)} bonus bet"
    if isinstance(promotion, DepositMatch):
        return f"Stake: the {money(option.stake)} of wagering, on bets priced like this one"
    return f"Stake: {money(option.stake)}"


def _value(promotion: AnyPromotion, option: Option) -> str:
    text = f"Expected value: {money(option.expected_value)}"
    if isinstance(promotion, BonusBet):
        text += f", which is {option.expected_value / promotion.amount:.0%} of its face value"
    return text


def _unhedged(
    promotion: AnyPromotion, option: Option, now: datetime, standing: Standing | None
) -> list[str]:
    parlay = len(option.legs) > 1
    lines = ["  Best parlay, one leg from each game:" if parlay else "  Best play:"]
    if isinstance(promotion, BoostedPrice):
        # There is one bet and the promotion names it, so nothing was chosen.
        lines = ["  The bet, at its boosted price:"]
    for leg in option.legs:
        lines += _leg_lines(leg, now)
    if parlay:
        price = parlay_price([leg.price for leg in option.legs])
        chance = parlay_probability([leg.probability for leg in option.legs])
        lines.append(
            f"    Together {american(price)} before the promotion, fair chance {chance:.1%}"
        )
    lines.append(f"    {_stake(promotion, option)}")
    lines += _stake_warning(promotion, option, standing)
    lines.append(f"    {_value(promotion, option)}")
    if option.expected_value <= 0.0:
        lines.append(
            "    Not worth using at these prices: even the best bet loses money on average."
        )
    return lines


def _hedged(recommendation: Recommendation, now: datetime, standing: Standing | None) -> list[str]:
    promotion = recommendation.promotion
    if isinstance(promotion, ParlayBoost | ParlayInsurance):
        return ["  No hedge is worked out for a parlay."]
    option = recommendation.hedged
    if option is None or option.hedge is None or option.hedge_leg is None:
        other = BOOK_NAMES[promotion.other_book]
        return [f"  No hedge: {other} does not price the other side of a bet that fits."]
    unhedged = recommendation.unhedged
    same = unhedged is not None and unhedged.legs == option.legs
    lines = ["  With a hedge, on the same bet:" if same else "  With a hedge, on a different bet:"]
    if not same:
        lines += _leg_lines(option.legs[0], now)
        lines.append(f"    {_stake(promotion, option)}")
        lines += _stake_warning(promotion, option, standing)
    hedge = option.hedge
    lines.append(
        f"    Hedge: {money(hedge.stake)} on {pick(option.hedge_leg)}. "
        f"Price seen {age(now - option.hedge_leg.updated)} ago."
    )
    lines += _hedge_warning(promotion, option, hedge.stake, standing)
    lines.append(
        f"    Locks in {money(hedge.guaranteed)}: {money(hedge.profit_if_bet_wins)} if the "
        f"first bet wins, {money(hedge.profit_if_hedge_wins)} if the hedge wins."
    )
    return lines


def _section(recommendation: Recommendation, now: datetime, standing: Standing | None) -> str:
    lines = _heading(recommendation.promotion, now)
    said = recommendation.remarks
    if recommendation.unhedged is None:
        # A promotion that says why it has no play says it in place of the usual line.
        lines += [f"  {remark}" for remark in said] or [
            "  No current market fits this promotion's limits."
        ]
    else:
        lines += _unhedged(recommendation.promotion, recommendation.unhedged, now, standing)
        lines += [f"    {remark}" for remark in said]
        lines += _hedged(recommendation, now, standing)
    return "\n".join(lines)


def usage_note(usage: Usage, zone: tzinfo | None) -> str:
    left = "an unknown number of" if usage.remaining is None else f"{usage.remaining:,}"
    return (
        f"Prices come from The Odds API, which reported {left} credits left this month "
        f"at {when(usage.as_of, zone)}."
    )


def title(report: PromoReport) -> str:
    now = report.generated
    return f"Promotions at {when(now, now.tzinfo)}"


def sections(report: PromoReport) -> list[str]:
    """Each promotion's best use, as the lines the terminal shows for it."""
    return [
        _section(recommendation, report.generated, report.standing)
        for recommendation in report.recommendations
    ]


def remarks(report: PromoReport) -> list[str]:
    """What the report says beside the promotions: that none is active, and which expired."""
    found = []
    if not report.recommendations:
        found.append("No promotion in the file is active.")
    if report.expired:
        found.append(expired_line(report.expired))
    return found


def expired_line(expired: Sequence[AnyPromotion]) -> str:
    return f"Expired and left out: {', '.join(promotion.name for promotion in expired)}"


def footnotes(report: PromoReport) -> list[str]:
    """The notes under the recommendations. None when there is nothing to recommend."""
    if not report.recommendations:
        return []
    notes = list(NOTES)
    if report.usage is not None:
        notes.append(usage_note(report.usage, report.generated.tzinfo))
    return notes


def render_text(report: PromoReport) -> str:
    """The report for the terminal."""
    parts = [title(report), *sections(report), *remarks(report)]
    if notes := footnotes(report):
        parts.append("\n".join(notes))
    return "\n\n".join(parts)


def listing(promotions: Sequence[AnyPromotion], now: datetime) -> list[str]:
    """Each promotion as the tool read it, without any prices."""
    found = []
    for promotion in promotions:
        lines = _heading(promotion, now)
        if not promotion.active(now):
            lines.append("  Expired: it is left out of the recommendations.")
        found.append("\n".join(lines))
    return found


def render_list(promotions: Sequence[AnyPromotion], now: datetime) -> str:
    """The promotions in the file as the tool read them, without any prices."""
    if not promotions:
        return "The promotions file has no promotions."
    return "\n\n".join(listing(promotions, now))
