from datetime import datetime

import pytest

from sports_tools.bets.summary import Totals, render_summary, summarize, totals, year_of
from sports_tools.promos.models import PENNSYLVANIA
from tests.bets.builders import bet, settled

NEW_YEAR = datetime(2027, 1, 2, 9, 0, tzinfo=PENNSYLVANIA)


def year() -> list:
    """Made-up bets around the turn of a year."""
    return [
        settled("won", odds=150, stake=40),  # +60
        settled("lost", id=2, book="draftkings", stake=25),
        settled("push", id=3),
        settled("lost", id=4, book="draftkings", bonus_bet=True),
        settled("won", id=5, book="draftkings", odds=100, stake=10, bonus_bet=True),  # +10
        settled("cash_out", id=6, payout=14.5, stake=20, settled=None),  # -5.50
        # Placed in 2026 and settled after midnight on New Year's Day: it belongs to 2027.
        settled("won", id=7, settled=datetime(2027, 1, 1, 0, 30, tzinfo=PENNSYLVANIA)),
        bet(id=8),
        bet(id=9, placed=NEW_YEAR),
    ]


def test_a_settled_bet_counts_in_the_year_it_settled_by_eastern_time() -> None:
    late = settled("won", settled="2027-01-01T03:30:00Z")

    assert year_of(late) == 2026
    assert year_of(year()[6]) == 2027


def test_winnings_and_losses_are_added_up_apart() -> None:
    assert totals(year()[:6]) == Totals(
        bets=6,
        winners=2,
        winnings=70,
        losers=2,
        losses=30.5,
        level=2,
        staked=105,
        returned=100 + 0 + 20 + 0 + 10 + 14.5,
    )
    assert totals(year()[:6]).net == 39.5
    assert totals([bet()]) == Totals()


def test_the_summary_covers_one_year_and_each_book() -> None:
    summary = summarize(year(), 2026)

    assert summary.total.bets == 6
    assert list(summary.by_book) == ["fanduel", "draftkings"]
    assert summary.by_book["draftkings"] == Totals(3, 1, 10, 1, 25, 1, 25, 10)
    assert (summary.bonus_bets, summary.still_open, summary.undated) == (2, 1, 1)
    later = summarize(year(), 2027)
    assert (later.total.bets, later.total.winners, later.total.staked) == (1, 1, 20)
    assert later.total.winnings == pytest.approx(18.18, abs=0.01)
    assert later.still_open == 2


def test_the_summary_reports_totals_and_says_it_is_not_a_tax_sum() -> None:
    text = render_summary(summarize(year(), 2026), NEW_YEAR)

    assert text.splitlines() == [
        "Betting record for 2026: bets settled from Jan 1 to Dec 31, Eastern time",
        "",
        "All bets: 6 settled",
        "  Winning bets: 2, winnings of $70.00",
        "  Losing bets: 2, losses of $30.50",
        "  Bets that broke even: 2",
        "  Net: +$39.50",
        "  Your own money staked: $105.00. Paid back by the book, stakes included: $144.50.",
        "",
        "FanDuel: 3 settled",
        "  Winning bets: 1, winnings of $60.00",
        "  Losing bets: 1, losses of $5.50",
        "  Bets that broke even: 1",
        "  Net: +$54.50",
        "  Your own money staked: $80.00. Paid back by the book, stakes included: $134.50.",
        "",
        "DraftKings: 3 settled",
        "  Winning bets: 1, winnings of $10.00",
        "  Losing bets: 1, losses of $25.00",
        "  Bets that broke even: 1",
        "  Net: -$15.00",
        "  Your own money staked: $25.00. Paid back by the book, stakes included: $10.00.",
        "",
        (
            "2 bonus bets among them. A bonus bet's stake is not your money: a win counts "
            "as winnings and a loss counts as nothing."
        ),
        (
            "1 settled bet has no settled date, so the year comes from the kickoff, or "
            "from the day the bet was placed."
        ),
        (
            "1 bet placed in 2026 or earlier is still open and not counted. "
            "`sports-tools bets settle` records how each one ended."
        ),
        "",
        (
            "These are totals from your bet log. They are not a tax calculation, and "
            "nothing here is tax advice."
        ),
        (
            "The totals are only as complete as the log. Check them against the account "
            "history at each book, and keep the books' own statements with this record."
        ),
        (
            "A bet counts in the year it settled. Winnings are what winning bets paid "
            "beyond their stakes, and losses are the stakes of losing bets."
        ),
    ]


def test_a_year_in_progress_and_a_year_without_bets_say_so() -> None:
    during = render_summary(summarize(year(), 2027), NEW_YEAR)
    empty = render_summary(summarize(year(), 2025), NEW_YEAR)

    assert "The year is not over, so these totals are not final." in during
    assert "2 bets placed in 2027 or earlier are still open and not counted." in during
    assert "The log has no bet that settled in 2025." in empty
    assert "not a tax calculation" in empty
