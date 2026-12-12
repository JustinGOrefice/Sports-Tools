from datetime import timedelta

import pytest

from sports_tools.bets.bankroll import HELPLINE, BankrollRules, standing
from sports_tools.bets.closing import Capture, Missed
from sports_tools.bets.report import (
    ClosingTally,
    Tally,
    closing_line,
    closing_tally,
    line,
    pick,
    render_bankroll,
    render_capture,
    render_list,
    render_report,
    tally,
)
from sports_tools.odds.models import Usage
from tests.bets.builders import KICKOFF, NOW, PLACED, bet, settled

SEEN = KICKOFF - timedelta(minutes=20)
EVENING = NOW.replace(hour=20, minute=0)


def closed(**changes: object) -> dict[str, object]:
    return {"closing_odds": -110, "closing_point": -6.5, "closing_seen": SEEN} | changes


def season() -> list:
    """A handful of made-up bets, covering every result."""
    return [
        settled("won", **closed(odds=100, closing_fair=0.51)),
        settled("lost", id=2, book="draftkings", stake=25, **closed(odds=-120)),
        settled("push", id=3, **closed(closing_point=-7.5)),
        settled("won", id=4, book="draftkings", odds=150, stake=40, bonus_bet=True),
        settled("cash_out", id=5, payout=14.5, stake=10),
        bet(id=6, stake=15, notes="A made-up note"),
    ]


def test_settled_bets_are_added_up_and_open_ones_left_out() -> None:
    assert tally(season()) == Tally(
        bets=5,
        won=2,
        lost=1,
        returned_stake=1,
        cashed_out=1,
        bonus_bets=1,
        staked=75,
        returned=40 + 0 + 20 + 60 + 14.5,
    )
    assert tally(season()).profit == 59.5
    assert tally(season()).roi == pytest.approx(0.7933, abs=0.0001)


def test_with_no_money_staked_there_is_no_return_to_give() -> None:
    assert tally([]).roi is None
    assert tally([settled("won", bonus_bet=True)]).roi is None


def test_bets_with_a_closing_price_are_compared_with_it() -> None:
    result = closing_tally(season())

    assert result.bets == 3
    assert (result.ahead, result.level, result.behind) == (2, 0, 1)
    assert (result.same_line, result.line_moved, result.with_fair) == (2, 1, 1)
    assert result.fair_edge == pytest.approx(0.02)
    assert result.lead == timedelta(minutes=60)
    assert result.timed == 3
    assert closing_tally([bet()]) == ClosingTally()


@pytest.mark.parametrize(
    ("market", "selection", "point", "odds", "text"),
    [
        ("h2h", "Dallas Cowboys", None, 180, "Dallas Cowboys moneyline +180"),
        ("spreads", "Dallas Cowboys", 6.5, -110, "Dallas Cowboys +6.5 -110"),
        ("totals", "Over", 44.5, -108, "Over 44.5 -108"),
        ("parlay", "Three legs", None, 595, "Three legs (parlay) +595"),
        ("player_pass_yds", "Over", 250.5, -115, "Over 250.5 (player_pass_yds) -115"),
    ],
)
def test_a_side_reads_as_the_books_show_it(
    market: str, selection: str, point: float | None, odds: float, text: str
) -> None:
    assert line(market, selection, point, odds) == text


def test_a_pick_names_the_book_and_the_stake() -> None:
    assert pick(bet()) == "Kansas City Chiefs -6.5 -110 at FanDuel, $20.00"
    prop = bet(market="player_pass_yds", selection="Over", point=250.5, player="Quinn Backer")
    assert pick(prop) == "Quinn Backer Over 250.5 (player_pass_yds) -110 at FanDuel, $20.00"
    assert pick(bet(book="draftkings", bonus_bet=True)).endswith("at DraftKings, $20.00 bonus bet")


def test_the_closing_line_says_how_the_bet_compares() -> None:
    assert closing_line(bet()) is None
    assert closing_line(bet(**closed(odds=100, closing_fair=0.51))) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.8% more, "
        "an edge of +2.0% at the closing fair chance."
    )
    assert closing_line(bet(**closed(odds=-120))) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.0% less."
    )
    assert closing_line(bet(**closed())) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. You took the same price."
    )
    assert closing_line(bet(**closed(closing_point=-7.5, kickoff=None))) == (
        "Closing line: -7.5 at -110. Your line is 1 point better than the close."
    )
    assert closing_line(bet(**closed(closing_point=-5))) == (
        "Closing line: -5 at -110, seen 20 min before kickoff. "
        "Your line is 1.5 points worse than the close."
    )
    moneyline = bet(market="h2h", point=None, odds=180, closing_odds=170, closing_seen=SEEN)
    assert closing_line(moneyline) == (
        "Closing price: +170, seen 20 min before kickoff. Your price pays 3.7% more."
    )
    total = bet(market="totals", selection="Over", point=44.5, **closed(closing_point=44.5))
    assert closing_line(total).startswith("Closing line: 44.5 at -110, seen")


def test_the_list_shows_every_bet_newest_first() -> None:
    bets = [
        settled("won", **closed(odds=100)),
        bet(id=2, placed=KICKOFF.replace(hour=9), kickoff=None, notes="A made-up note"),
    ]

    assert render_list(bets, NOW).splitlines() == [
        "#2 open: Kansas City Chiefs -6.5 -110 at FanDuel, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs. Placed Sun Dec 13, 9:00 AM EST.",
        "    Note: A made-up note",
        "#1 won +$20.00: Kansas City Chiefs -6.5 +100 at FanDuel, $20.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
        "    Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.8% more.",
    ]
    assert render_list([], NOW) == "No bets to show."


def test_a_bet_from_another_year_shows_the_year() -> None:
    last_year = settled(
        "won",
        placed=PLACED.replace(year=2025),
        kickoff=KICKOFF.replace(year=2025),
        settled=KICKOFF.replace(year=2025, hour=16),
    )

    assert render_list([last_year], NOW).splitlines()[1] == (
        "    Dallas Cowboys at Kansas City Chiefs, Sat Dec 13 2025, 1:00 PM EST. "
        "Placed Wed Dec 10 2025, 4:00 PM EST."
    )


def test_the_report_gives_the_return_and_the_closing_line_value() -> None:
    lines = render_report(season(), EVENING).splitlines()

    assert lines[:19] == [
        "Bet log at Sun Dec 13, 8:00 PM EST: 6 bets, 5 settled and 1 open",
        "",
        "Results",
        "  Record: 2 won, 1 lost, 1 pushed or void, 1 cashed out",
        "  Staked: $75.00 of your own money. Returned: $134.50.",
        "  Overall: profit +$59.50, a return of +79.3%",
        "  FanDuel: 3 bets, $50.00 staked, profit +$24.50, a return of +49.0%",
        "  DraftKings: 2 bets, $25.00 staked, profit +$35.00, a return of +140.0%",
        (
            "  1 bonus bet among them: a bonus bet's stake is not your money, so it is not "
            "counted as staked."
        ),
        "",
        "Closing-line value",
        "  3 bets with a closing price, seen 20 min before kickoff on average.",
        "  Ahead of the close: 2. Level: 0. Behind: 1.",
        (
            "  Where the line did not move (2 bets), your price paid +0.4% against the "
            "closing price on average."
        ),
        "  At the closing fair chance, those bets had an average edge of +2.0% (1 bet).",
        "  The line itself moved on 1 bet.",
        "",
        "Open bets: 1, with $15.00 of your own money on them.",
        "",
    ]
    assert lines[-1] == HELPLINE


def test_the_report_says_so_when_there_is_nothing_to_report_yet() -> None:
    text = render_report([bet(bonus_bet=True)], NOW)

    assert "Bet log at Sun Dec 13, 12:30 PM EST: 1 bet, 0 settled and 1 open" in text
    assert "  No bet has settled yet." in text
    assert "  No bet has a closing price yet. Run `sports-tools bets close`" in text
    assert "Open bets: 1, with $0.00 of your own money on them." in text


def test_the_report_does_not_send_you_to_read_a_closing_price_no_open_bet_can_have() -> None:
    # A prop gets no closing price, and neither does a bet logged in the owner's own words.
    prop = bet(market="player_points", selection="Made-up Player 30+ points", point=None)
    own_words = bet(id=2, event_id=None)
    waiting = bet(id=3)

    for unreadable in ([prop], [own_words], [prop, own_words], []):
        text = render_report(unreadable, NOW)
        assert (
            "  No bet has a closing price, and no open bet can be given one: that takes a "
            "moneyline, a spread or a total logged with --game."
        ) in text
        assert "Run `sports-tools bets close`" not in text
    assert "  No bet has a closing price yet. Run `sports-tools bets close`" in render_report(
        [prop, waiting], NOW
    )


def test_a_return_is_left_out_when_only_bonus_bets_have_settled() -> None:
    text = render_report([settled("won", bonus_bet=True, odds=150)], EVENING)

    assert "  Overall: profit +$30.00\n" in text
    assert "Open bets" not in text


def test_a_capture_lists_what_it_read_and_what_it_could_not() -> None:
    captured = bet(**closed(odds=100))
    missed = Missed(bet(id=2, book="draftkings"), "the game has kicked off")
    usage = Usage(remaining=499, used=1, last_cost=1, as_of=NOW)

    text = render_capture(Capture([captured], [captured], [missed]), NOW, usage)

    assert text.splitlines() == [
        "Closing prices at Sun Dec 13, 12:30 PM EST",
        "#1 Kansas City Chiefs -6.5 +100 at FanDuel, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        "    Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.8% more.",
        "#2 Kansas City Chiefs -6.5 -110 at DraftKings, $20.00",
        "    No closing price: the game has kicked off.",
        "",
        (
            "Prices come from The Odds API, which reported 499 credits left this month at "
            "Sun Dec 13, 12:30 PM EST."
        ),
    ]
    assert render_capture(Capture([], [], [missed]), NOW, None).count("\n") == 2
    unknown = Usage(remaining=None, used=None, last_cost=None, as_of=NOW)
    assert "reported an unknown number of credits" in render_capture(
        Capture([], [], []), NOW, unknown
    )


def test_the_bankroll_shows_the_rules_and_where_they_stand() -> None:
    rules = BankrollRules(budget=500, max_stake=25, loss_limit=100, loss_period="week")
    bets = [settled("lost", stake=25), bet(id=2, stake=15)]

    assert render_bankroll(standing(rules, bets, EVENING), EVENING).splitlines() == [
        "Bankroll rules",
        "  Budget: $500.00",
        "  Maximum stake: $25.00",
        "  Loss limit: $100.00 a week",
        "  Counting every bet in the log",
        "",
        "Where it stands at Sun Dec 13, 8:00 PM EST",
        "  Settled bets: -$25.00",
        "  On open bets: $15.00 of your own money",
        "  Bankroll now: $460.00",
        (
            "  Lost this week, since Tue Dec 8, 12:00 AM EST: $25.00, which leaves $60.00 "
            "before the loss limit, with the open bets counted as lost"
        ),
        "  The most the rules allow on a new bet now: $25.00, the maximum stake.",
        "",
        (
            "`smart-bets` never suggests a stake beyond these rules, and `promos` marks a "
            "stake or a hedge that is over them. " + HELPLINE
        ),
    ]


def test_the_bankroll_names_the_rule_that_binds() -> None:
    rules = BankrollRules(budget=60, max_stake=25, loss_limit=60, since="2026-12-01")
    lost = [settled("lost", id=number, stake=20) for number in (1, 2)]

    nearly = render_bankroll(standing(rules, lost, EVENING), EVENING)
    reached = render_bankroll(standing(rules, [*lost, bet(id=3)], EVENING), EVENING)

    assert "  Counting bets placed since Tue Dec 1, 12:00 AM EST" in nearly
    assert "new bet now: $20.00, which is all that is left of the budget." in nearly
    assert "new bet now: $0.00, which is all that is left of the budget." in reached

    weekly = BankrollRules(budget=500, max_stake=25, loss_limit=50)
    close_to = render_bankroll(standing(weekly, [*lost, bet(id=3, stake=5)], EVENING), EVENING)
    over = render_bankroll(standing(weekly, [*lost, bet(id=3)], EVENING), EVENING)

    assert "new bet now: $5.00, which is what is left before the loss limit." in close_to
    spent = render_bankroll(standing(weekly, [*lost, settled("lost", id=3)], EVENING), EVENING)

    assert "$0.00. The open bets could take you to the loss limit, so no stake" in over
    assert "$0.00. The loss limit is reached, so no stake is suggested." in spent
    assert "which leaves $0.00 before the loss limit\n" in spent
