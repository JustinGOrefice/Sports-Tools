"""The year-end summary: what a year's settled bets won and lost, for tax records.

It adds up the log and nothing more. It does not calculate tax owed, and its totals are
only as complete as the log: a bet that was never entered is not in them. ROADMAP.md,
"Phase 6", has what the IRS and Pennsylvania ask a record to hold.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.bets.models import Bet
from sports_tools.bets.report import count, signed
from sports_tools.odds.models import OWNER_BOOKS
from sports_tools.promos.models import PENNSYLVANIA
from sports_tools.promos.report import BOOK_NAMES, money

NOTES = (
    "These are totals from your bet log. They are not a tax calculation, and nothing here "
    "is tax advice.",
    "The totals are only as complete as the log. Check them against the account history "
    "at each book, and keep the books' own statements with this record.",
    "A bet counts in the year it settled. Winnings are what winning bets paid beyond "
    "their stakes, and losses are the stakes of losing bets.",
)


@dataclass(frozen=True)
class Totals:
    """A year's settled bets, added up: winnings and losses apart, as tax records want."""

    bets: int = 0
    winners: int = 0
    winnings: float = 0.0
    losers: int = 0
    losses: float = 0.0
    # Bets that neither won nor lost money: pushes, voids and losing bonus bets.
    level: int = 0
    # The owner's own money staked, and what the books paid back, stakes included.
    staked: float = 0.0
    returned: float = 0.0

    @property
    def net(self) -> float:
        return self.winnings - self.losses


@dataclass(frozen=True)
class YearSummary:
    year: int
    total: Totals
    by_book: dict[str, Totals]
    bonus_bets: int
    # Bets placed in the year or earlier that had not settled when the summary was made.
    still_open: int
    # Settled bets with no settled date, which are placed in a year by their kickoff or
    # the day they were made.
    undated: int


def year_of(bet: Bet) -> int:
    """The year a settled bet counts in, by Eastern time."""
    return bet.counted_on.astimezone(PENNSYLVANIA).year


def totals(bets: Iterable[Bet]) -> Totals:
    count_all = winners = losers = level = 0
    winnings = losses = staked = returned = 0.0
    for bet in bets:
        profit, back = bet.profit, bet.returned
        if profit is None or back is None:
            continue
        count_all += 1
        staked += bet.cash_staked
        returned += back
        if profit > 0:
            winners += 1
            winnings += profit
        elif profit < 0:
            losers += 1
            losses -= profit
        else:
            level += 1
    return Totals(count_all, winners, winnings, losers, losses, level, staked, returned)


def summarize(bets: Sequence[Bet], year: int) -> YearSummary:
    """The year's settled bets added up, overall and for each book."""
    settled = [bet for bet in bets if not bet.is_open and year_of(bet) == year]
    by_book = {
        book: totals(bet for bet in settled if bet.book == book)
        for book in OWNER_BOOKS
        if any(bet.book == book for bet in settled)
    }
    return YearSummary(
        year,
        totals(settled),
        by_book,
        sum(bet.bonus_bet for bet in settled),
        sum(bet.is_open and bet.placed.astimezone(PENNSYLVANIA).year <= year for bet in bets),
        sum(bet.settled is None for bet in settled),
    )


def _lines(result: Totals, indent: str) -> list[str]:
    return [
        f"{indent}Winning bets: {result.winners}, winnings of {money(result.winnings)}",
        f"{indent}Losing bets: {result.losers}, losses of {money(result.losses)}",
        f"{indent}Bets that broke even: {result.level}",
        f"{indent}Net: {signed(result.net)}",
        (
            f"{indent}Your own money staked: {money(result.staked)}. "
            f"Paid back by the book, stakes included: {money(result.returned)}."
        ),
    ]


def summary_title(summary: YearSummary, now: datetime) -> list[str]:
    """What the record covers, and that it is not final while the year is running."""
    lines = [f"Betting record for {summary.year}: bets settled from Jan 1 to Dec 31, Eastern time"]
    if now.astimezone(PENNSYLVANIA).year <= summary.year:
        lines.append("The year is not over, so these totals are not final.")
    return lines


def summary_sections(summary: YearSummary) -> list[str]:
    """The totals for every bet and for each book, as the lines the terminal shows."""
    year, total = summary.year, summary.total
    if not total.bets:
        return [f"The log has no bet that settled in {year}."]
    sections = ["\n".join([f"All bets: {total.bets} settled", *_lines(total, "  ")])]
    for book, result in summary.by_book.items():
        heading = f"{BOOK_NAMES[book]}: {result.bets} settled"
        sections.append("\n".join([heading, *_lines(result, "  ")]))
    return sections


def summary_remarks(summary: YearSummary) -> list[str]:
    """What to know about the totals: bonus bets, missing dates and bets still open."""
    year = summary.year
    remarks = []
    if summary.bonus_bets:
        remarks.append(
            f"{count(summary.bonus_bets, 'bonus bet')} among them. A bonus bet's stake is "
            "not your money: a win counts as winnings and a loss counts as nothing."
        )
    if summary.undated:
        verb = "has" if summary.undated == 1 else "have"
        remarks.append(
            f"{count(summary.undated, 'settled bet')} {verb} no settled date, so the year "
            "comes from the kickoff, or from the day the bet was placed."
        )
    if summary.still_open:
        verb = "is" if summary.still_open == 1 else "are"
        remarks.append(
            f"{count(summary.still_open, 'bet')} placed in {year} or earlier {verb} still "
            "open and not counted. `sports-tools bets settle` records how each one ended."
        )
    return remarks


def render_summary(summary: YearSummary, now: datetime) -> str:
    """The summary for the terminal."""
    sections = ["\n".join(summary_title(summary, now)), *summary_sections(summary)]
    if remarks := summary_remarks(summary):
        sections.append("\n".join(remarks))
    sections.append("\n".join(NOTES))
    return "\n\n".join(sections)
