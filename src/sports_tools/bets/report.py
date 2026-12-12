"""The bet log as text for the terminal: the list, the results and the closing-line value.

It shows the owner's real bets, so it is printed and never committed.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from sports_tools.bets.bankroll import BUDGET, HELPLINE, LOSS_LIMIT, MAX_STAKE, Standing
from sports_tools.bets.closing import (
    AHEAD,
    BEHIND,
    LEVEL,
    Capture,
    capturable,
    closing_value,
    lead_time,
)
from sports_tools.bets.models import Bet
from sports_tools.odds.models import MONEYLINE, OWNER_BOOKS, SPREADS, TOTALS, Usage
from sports_tools.promos.report import BOOK_NAMES, age, money, when

RESULT_NAMES = {
    "open": "open",
    "won": "won",
    "lost": "lost",
    "push": "push",
    "void": "void",
    "cash_out": "cashed out",
}

PERIOD_NAMES = {"week": "week", "month": "month", "year": "year"}

NOTES = (
    "Return is the profit as a share of your own money staked on settled bets. A handful "
    "of bets says little: it takes hundreds for a win-loss record to mean anything.",
    "Closing-line value compares the price you took with the last price read at the same "
    "book before kickoff. A bet whose line moved is counted by the line alone.",
    "The fair chance at the close is the average across the books read, with each book's "
    "margin removed. It is an estimate, and a boosted price beats the close by the boost.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
)


@dataclass(frozen=True)
class Tally:
    """The settled bets of a group, added up. Money is the owner's own: cash, not bonus bets."""

    bets: int = 0
    won: int = 0
    lost: int = 0
    returned_stake: int = 0  # pushes and voids
    cashed_out: int = 0
    bonus_bets: int = 0
    staked: float = 0.0
    returned: float = 0.0

    @property
    def profit(self) -> float:
        return self.returned - self.staked

    @property
    def roi(self) -> float | None:
        """The profit for each dollar staked. None when no cash was staked."""
        return self.profit / self.staked if self.staked else None


@dataclass(frozen=True)
class ClosingTally:
    """How the bets with a closing price did against it."""

    bets: int = 0
    ahead: int = 0
    level: int = 0
    behind: int = 0
    # The bets whose line did not move, which are the ones a price can be compared on.
    same_line: int = 0
    price_gain: float = 0.0
    # The bets among those with a fair chance at the close, and their summed edge.
    with_fair: int = 0
    fair_edge: float = 0.0
    line_moved: int = 0
    lead: timedelta = timedelta(0)
    timed: int = 0


def tally(bets: Iterable[Bet]) -> Tally:
    """Add up the settled bets. Open bets are left out."""
    counts = {"won": 0, "lost": 0, "push": 0, "void": 0, "cash_out": 0}
    total = bonus = 0
    staked = returned = 0.0
    for bet in bets:
        back = bet.returned
        if back is None:
            continue
        total += 1
        counts[bet.result] += 1
        bonus += bet.bonus_bet
        staked += bet.cash_staked
        returned += back
    return Tally(
        total,
        counts["won"],
        counts["lost"],
        counts["push"] + counts["void"],
        counts["cash_out"],
        bonus,
        staked,
        returned,
    )


def closing_tally(bets: Iterable[Bet]) -> ClosingTally:
    """Compare every bet that has a closing price with it."""
    verdicts = {AHEAD: 0, LEVEL: 0, BEHIND: 0}
    same_line = with_fair = moved = timed = 0
    price_gain = fair_edge = 0.0
    lead = timedelta(0)
    for bet in bets:
        value = closing_value(bet)
        if value is None:
            continue
        verdicts[value.verdict] += 1
        if value.price_gain is None:
            moved += 1
        else:
            same_line += 1
            price_gain += value.price_gain
        if value.fair_edge is not None:
            with_fair += 1
            fair_edge += value.fair_edge
        before = lead_time(bet)
        if before is not None:
            timed += 1
            lead += before
    return ClosingTally(
        sum(verdicts.values()),
        verdicts[AHEAD],
        verdicts[LEVEL],
        verdicts[BEHIND],
        same_line,
        price_gain,
        with_fair,
        fair_edge,
        moved,
        lead,
        timed,
    )


def signed(amount: float) -> str:
    """A win or a loss in dollars, with its sign: +$18.18 or -$20.00."""
    return f"+{money(amount)}" if amount > 0 else money(amount)


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def points(number: float) -> str:
    return f"{abs(number):g} point" + ("" if abs(number) == 1 else "s")


def line(
    market: str, selection: str, point: float | None, odds: float, player: str | None = None
) -> str:
    """A side, its line and its odds, as they would be read out, after a prop's player."""
    if player is not None:
        selection = f"{player} {selection}"
    if market == MONEYLINE:
        side = f"{selection} moneyline"
    elif point is None:
        side = f"{selection} ({market})"
    else:
        number = f"{point:+g}" if market == SPREADS else f"{point:g}"
        known = market in (SPREADS, TOTALS)
        side = f"{selection} {number}" if known else f"{selection} {number} ({market})"
    return f"{side} {odds:+g}"


def pick(bet: Bet) -> str:
    """A bet in one line: the side, the line, the odds, the book and the stake."""
    stake = f"{money(bet.stake)} bonus bet" if bet.bonus_bet else money(bet.stake)
    side = line(bet.market, bet.selection, bet.point, bet.odds, bet.player)
    return f"{side} at {BOOK_NAMES.get(bet.book, bet.book)}, {stake}"


def outcome(bet: Bet) -> str:
    """How a bet stands: open, or its result with what it won or lost."""
    profit = bet.profit
    name = RESULT_NAMES[bet.result]
    return name if profit is None else f"{name} {signed(profit)}"


def closing_line(bet: Bet) -> str | None:
    """A bet's closing price and how the bet compares with it. None when there is none."""
    value = closing_value(bet)
    if value is None or bet.closing_odds is None:
        return None
    text = f"Closing price: {bet.closing_odds:+g}"
    if bet.closing_point is not None:
        number = f"{bet.closing_point:+g}" if bet.market == SPREADS else f"{bet.closing_point:g}"
        text = f"Closing line: {number} at {bet.closing_odds:+g}"
    before = lead_time(bet)
    if before is not None:
        text += f", seen {age(before)} before kickoff"
    if value.price_gain is None:
        way = "better" if value.line_gain > 0 else "worse"
        return f"{text}. Your line is {points(value.line_gain)} {way} than the close."
    if value.verdict == LEVEL:
        text += ". You took the same price"
    else:
        way = "more" if value.price_gain > 0 else "less"
        text += f". Your price pays {abs(value.price_gain):.1%} {way}"
    if value.fair_edge is not None:
        text += f", an edge of {value.fair_edge:+.1%} at the closing fair chance"
    return text + "."


def bet_lines(bet: Bet, now: datetime) -> list[str]:
    """A bet as the list shows it: how it stands, then its game, its close and its note.

    A log runs over more than one year, so a time in another year than now's shows it.
    """
    zone = now.tzinfo
    game = bet.event if bet.kickoff is None else f"{bet.event}, {when(bet.kickoff, zone, now)}"
    lines = [
        f"#{bet.id} {outcome(bet)}: {pick(bet)}",
        f"    {game}. Placed {when(bet.placed, zone, now)}.",
    ]
    if close := closing_line(bet):
        lines.append(f"    {close}")
    if bet.notes:
        lines.append(f"    Note: {bet.notes}")
    return lines


def newest_first(bets: Sequence[Bet]) -> list[Bet]:
    return sorted(bets, key=lambda bet: (bet.placed, bet.id), reverse=True)


def render_list(bets: Sequence[Bet], now: datetime) -> str:
    """Every bet given, newest first."""
    if not bets:
        return "No bets to show."
    return "\n".join(text for bet in newest_first(bets) for text in bet_lines(bet, now))


def _return(result: Tally) -> str:
    roi = result.roi
    if roi is None:
        return f"profit {signed(result.profit)}"
    return f"profit {signed(result.profit)}, a return of {roi:+.1%}"


def _results(bets: Sequence[Bet]) -> list[str]:
    total = tally(bets)
    if not total.bets:
        return ["Results", "  No bet has settled yet."]
    record = [f"{total.won} won", f"{total.lost} lost"]
    if total.returned_stake:
        record.append(f"{total.returned_stake} pushed or void")
    if total.cashed_out:
        record.append(f"{total.cashed_out} cashed out")
    lines = [
        "Results",
        f"  Record: {', '.join(record)}",
        f"  Staked: {money(total.staked)} of your own money. Returned: {money(total.returned)}.",
        f"  Overall: {_return(total)}",
    ]
    for book in OWNER_BOOKS:
        part = tally(bet for bet in bets if bet.book == book)
        if part.bets:
            lines.append(
                f"  {BOOK_NAMES[book]}: {count(part.bets, 'bet')}, "
                f"{money(part.staked)} staked, {_return(part)}"
            )
    if total.bonus_bets:
        lines.append(
            f"  {count(total.bonus_bets, 'bonus bet')} among them: a bonus bet's stake is "
            "not your money, so it is not counted as staked."
        )
    return lines


# What the report says when no bet has a closing price: how to read one, when an open
# bet can be given one, and otherwise which bets can.
NO_CLOSE_YET = (
    "  No bet has a closing price yet. Run `sports-tools bets close` within an hour of "
    "kickoff to read them."
)
NO_CLOSE_TO_READ = (
    "  No bet has a closing price, and no open bet can be given one: that takes a "
    "moneyline, a spread or a total logged with --game."
)


def _closing(bets: Sequence[Bet]) -> list[str]:
    total = closing_tally(bets)
    if not total.bets:
        waiting = any(capturable(bet) for bet in bets)
        return ["Closing-line value", NO_CLOSE_YET if waiting else NO_CLOSE_TO_READ]
    seen = ""
    if total.timed:
        seen = f", seen {age(total.lead / total.timed)} before kickoff on average"
    lines = [
        "Closing-line value",
        f"  {count(total.bets, 'bet')} with a closing price{seen}.",
        f"  Ahead of the close: {total.ahead}. Level: {total.level}. Behind: {total.behind}.",
    ]
    if total.same_line:
        lines.append(
            f"  Where the line did not move ({count(total.same_line, 'bet')}), your price "
            f"paid {total.price_gain / total.same_line:+.1%} against the closing price on "
            "average."
        )
    if total.with_fair:
        lines.append(
            f"  At the closing fair chance, those bets had an average edge of "
            f"{total.fair_edge / total.with_fair:+.1%} ({count(total.with_fair, 'bet')})."
        )
    if total.line_moved:
        lines.append(f"  The line itself moved on {count(total.line_moved, 'bet')}.")
    return lines


def report_title(bets: Sequence[Bet], now: datetime) -> str:
    waiting = sum(bet.is_open for bet in bets)
    return (
        f"Bet log at {when(now, now.tzinfo)}: {count(len(bets), 'bet')}, "
        f"{len(bets) - waiting} settled and {waiting} open"
    )


def report_sections(bets: Sequence[Bet]) -> list[str]:
    """The results and the closing-line value, each as the lines the terminal shows."""
    return ["\n".join(_results(bets)), "\n".join(_closing(bets))]


def open_line(bets: Sequence[Bet]) -> str | None:
    """How many bets are open and what is on them. None when every bet has settled."""
    waiting = [bet for bet in bets if bet.is_open]
    if not waiting:
        return None
    at_risk = sum(bet.cash_staked for bet in waiting)
    return f"Open bets: {len(waiting)}, with {money(at_risk)} of your own money on them."


# Under the report. The helpline is the one the bankroll rules show.
REPORT_NOTES = (*NOTES, HELPLINE)


def render_report(bets: Sequence[Bet], now: datetime) -> str:
    """How the logged bets have done: return on the money staked, and closing-line value."""
    sections = [report_title(bets, now), *report_sections(bets)]
    if (waiting := open_line(bets)) is not None:
        sections.append(waiting)
    sections.append("\n".join(REPORT_NOTES))
    return "\n\n".join(sections)


def usage_line(usage: Usage, zone: tzinfo | None) -> str:
    left = "an unknown number of" if usage.remaining is None else f"{usage.remaining:,}"
    return (
        f"Prices come from The Odds API, which reported {left} credits left this month "
        f"at {when(usage.as_of, zone)}."
    )


def render_capture(result: Capture, now: datetime, usage: Usage | None) -> str:
    """What a closing-price capture read, and what it could not."""
    lines = [f"Closing prices at {when(now, now.tzinfo)}"]
    for bet in result.captured:
        lines += [f"#{bet.id} {pick(bet)}", f"    {bet.event}", f"    {closing_line(bet)}"]
    for miss in result.missed:
        lines += [f"#{miss.bet.id} {pick(miss.bet)}", f"    No closing price: {miss.reason}."]
    if usage is not None:
        lines += ["", usage_line(usage, now.tzinfo)]
    return "\n".join(lines)


def _limit(standing: Standing) -> str:
    cap = standing.cap(standing.rules.max_stake)
    text = f"  The most the rules allow on a new bet now: {money(cap.amount)}"
    if cap.limited_by == BUDGET:
        return f"{text}, which is all that is left of the budget."
    if cap.limited_by == LOSS_LIMIT:
        if cap.amount <= 0:
            reached = (
                "The loss limit is reached"
                if standing.period_loss >= standing.rules.loss_limit
                else "The open bets could take you to the loss limit"
            )
            return f"{text}. {reached}, so no stake is suggested."
        return f"{text}, which is what is left before the loss limit."
    return f"{text}, {MAX_STAKE}."


# Under the bankroll rules, wherever they are shown.
BANKROLL_NOTE = (
    "`smart-bets` never suggests a stake beyond these rules, and `promos` marks a stake or "
    "a hedge that is over them. " + HELPLINE
)


def bankroll_sections(standing: Standing, now: datetime) -> list[str]:
    """The rules, then where the bankroll stands under them, as the terminal shows each."""
    rules = standing.rules
    zone = now.tzinfo
    period = PERIOD_NAMES[rules.loss_period]
    counting = (
        "every bet in the log"
        if rules.since is None
        else f"bets placed since {when(rules.since, zone, now)}"
    )
    # A stake on an open bet may yet be lost, so it is held against the loss limit.
    open_bets = ", with the open bets counted as lost" if standing.at_risk > 0 else ""
    return [
        "\n".join(
            [
                "Bankroll rules",
                f"  Budget: {money(rules.budget)}",
                f"  Maximum stake: {money(rules.max_stake)}",
                f"  Loss limit: {money(rules.loss_limit)} a {period}",
                f"  Counting {counting}",
            ]
        ),
        "\n".join(
            [
                f"Where it stands at {when(now, zone)}",
                f"  Settled bets: {signed(standing.settled_profit)}",
                f"  On open bets: {money(standing.at_risk)} of your own money",
                f"  Bankroll now: {money(standing.available)}",
                (
                    f"  Lost this {period}, since {when(standing.period_start, zone, now)}: "
                    f"{money(standing.period_loss)}, which leaves {money(standing.loss_room)} "
                    f"before the loss limit{open_bets}"
                ),
                _limit(standing),
            ]
        ),
    ]


def render_bankroll(standing: Standing, now: datetime) -> str:
    """The bankroll rules, and where the bankroll stands under them."""
    return "\n\n".join([*bankroll_sections(standing, now), BANKROLL_NOTE])
