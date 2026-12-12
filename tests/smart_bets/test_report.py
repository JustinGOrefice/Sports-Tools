"""The smart bets list as the terminal shows it, from made-up prices."""

from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

from sports_tools.odds.consensus import FairChance
from sports_tools.odds.models import Usage
from sports_tools.smart_bets.finder import Stake, StakeLimits, find_bets, size_stakes
from sports_tools.smart_bets.report import (
    HELPLINE,
    NO_LIMITS_NOTE,
    NOTES,
    RULES_NOTE,
    SmartBetReport,
    percent,
    render_text,
)
from tests.promos.builders import NOW, book, moneyline
from tests.smart_bets.builders import bet, game_with

EASTERN = ZoneInfo("America/New_York")
THURSDAY = NOW.astimezone(EASTERN)


def one_bet_report(**settings: object) -> SmartBetReport:
    game = game_with(
        book("fanduel", moneyline(+106, -126)), book("draftkings", moneyline(+110, -130))
    )
    return replace(SmartBetReport(THURSDAY, find_bets([game], THURSDAY), games=1), **settings)


def test_a_bet_is_shown_with_its_edge_and_its_share_of_a_bankroll() -> None:
    assert render_text(one_bet_report()).splitlines() == [
        "Smart bets at Thu Dec 10, 4:00 PM EST",
        "1 price at FanDuel and DraftKings beats the fair price by 1% or more, in 1 upcoming game.",
        "",
        "1. Home Team moneyline +110 at DraftKings",
        "     Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        (
            "     Fair chance 48.6% from 6 books, which is a fair price of +106. "
            "Price seen 12 min ago."
        ),
        "     Estimated edge: 2.1%, or $2.12 for each $100 staked.",
        "     Stake: 0.48% of your bankroll, which is 25% of the Kelly share of 1.93%.",
        "     FanDuel has the same bet at +106.",
        "",
        *NOTES,
        HELPLINE,
        NO_LIMITS_NOTE,
    ]


def test_the_notes_say_the_edges_are_estimates_and_name_the_helpline() -> None:
    assert NOTES[0].startswith("The edges are small estimates.")
    assert "1-800-GAMBLER" in HELPLINE
    assert "by hand, in your own account, while in Pennsylvania" in NOTES[-1]


def test_stakes_are_shown_in_dollars_inside_the_limits() -> None:
    limits = StakeLimits(budget=500.0, max_stake=10.0)
    report = one_bet_report(limits=limits)
    report = replace(report, bets=size_stakes(report.bets, limits))

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Stakes are 25% of the Kelly amount on a budget of $500.00, with at most $10.00 on "
        "one game. Together they come to $2.41."
    )
    assert "     Stake: $2.41, which is 25% of the Kelly amount." in lines
    assert NO_LIMITS_NOTE not in lines


def test_a_stake_says_which_limit_held_it() -> None:
    limits = StakeLimits(budget=1000.0, max_stake=20.0)
    bets = [
        replace(bet(+100, 0.60), stake=Stake(20.0, 50.0, "max_stake")),
        replace(bet(+100, 0.56), stake=Stake(5.0, 30.0, "game")),
        replace(bet(+100, 0.55), stake=Stake(0.0, 25.0, "game")),
        replace(bet(+100, 0.54), stake=Stake(3.5, 20.0, "budget")),
        replace(bet(+100, 0.53), stake=Stake(0.0, 15.0, "budget")),
    ]

    out = render_text(SmartBetReport(THURSDAY, bets, games=3, kelly_fraction=0.5, limits=limits))

    stakes = [line.strip() for line in out.splitlines() if line.strip().startswith("Stake:")]
    assert stakes == [
        "Stake: $20.00, held to your maximum stake. 50% of the Kelly amount would be $50.00.",
        (
            "Stake: $5.00, because bets on one game share one maximum stake. "
            "50% of the Kelly amount would be $30.00."
        ),
        (
            "Stake: nothing, because bets on one game share one maximum stake. "
            "50% of the Kelly amount would be $25.00."
        ),
        (
            "Stake: $3.50, which is what is left of your budget. "
            "50% of the Kelly amount would be $20.00."
        ),
        (
            "Stake: nothing, which is what is left of your budget. "
            "50% of the Kelly amount would be $15.00."
        ),
    ]
    assert "Together they come to $28.50." in out
    assert "5 prices at FanDuel and DraftKings beat the fair price" in out
    assert "in 3 upcoming games." in out


def test_limits_from_the_bankroll_rules_name_the_bankroll_and_the_loss_limit() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, loss_room=40.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Stakes are 25% of the Kelly amount on a bankroll of $440.00, with at most $25.00 "
        "on one game and $40.00 in all, which is what is left before your loss limit. "
        "Together they come to $2.12."
    )
    assert RULES_NOTE in lines
    assert NO_LIMITS_NOTE not in lines


def test_room_before_the_loss_limit_is_left_out_when_the_bankroll_is_smaller() -> None:
    limits = StakeLimits(budget=30.0, max_stake=25.0, loss_room=100.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    assert "on a bankroll of $30.00, with at most $25.00 on one game. Together" in render_text(
        report
    )


def test_a_stake_held_by_the_rules_says_which_one() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, loss_room=40.0)
    bets = [
        replace(bet(+100, 0.60), stake=Stake(10.0, 30.0, "loss_limit")),
        replace(bet(+100, 0.56, "game-2"), stake=Stake(0.0, 20.0, "loss_limit")),
        replace(bet(+100, 0.55, "game-3"), stake=Stake(0.0, 15.0, "budget")),
    ]

    out = render_text(SmartBetReport(THURSDAY, bets, games=3, limits=limits, from_rules=True))

    stakes = [line.strip() for line in out.splitlines() if line.strip().startswith("Stake:")]
    assert stakes == [
        (
            "Stake: $10.00, which is what is left before your loss limit. "
            "25% of the Kelly amount would be $30.00."
        ),
        (
            "Stake: nothing, which is what is left before your loss limit. "
            "25% of the Kelly amount would be $20.00."
        ),
        (
            "Stake: nothing, which is what is left of your bankroll. "
            "25% of the Kelly amount would be $15.00."
        ),
    ]


def test_a_stake_held_by_open_bets_on_its_game_says_how_much_is_on_it() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, on_games={"game-1": 18.5, "game-3": 30.0})
    bets = [
        replace(bet(+100, 0.60), stake=Stake(6.5, 30.0, "game")),
        replace(bet(+100, 0.56, "game-2"), stake=Stake(0.0, 20.0, "game")),
        replace(bet(+100, 0.55, "game-3"), stake=Stake(0.0, 15.0, "game")),
    ]

    out = render_text(SmartBetReport(THURSDAY, bets, games=3, limits=limits, from_rules=True))

    stakes = [line.strip() for line in out.splitlines() if line.strip().startswith("Stake:")]
    assert stakes == [
        (
            "Stake: $6.50, because bets on one game share one maximum stake, and you have "
            "$18.50 on this game in open bets. 25% of the Kelly amount would be $30.00."
        ),
        (
            "Stake: nothing, because bets on one game share one maximum stake. "
            "25% of the Kelly amount would be $20.00."
        ),
        (
            "Stake: nothing, because bets on one game share one maximum stake, and you have "
            "$30.00 on this game in open bets. 25% of the Kelly amount would be $15.00."
        ),
    ]
    assert "your open bets on a game count toward its maximum stake" in RULES_NOTE


def test_open_bets_logged_in_words_are_named_as_not_counted() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    one = render_text(replace(report, uncounted=[4])).splitlines()
    two = render_text(replace(report, uncounted=[4, 7])).splitlines()

    assert one[3] == (
        "1 open bet (number 4) was logged in your own words, with no game at the odds "
        "provider, so it is not counted toward any game's maximum stake. If it is on a game "
        "listed here, the stakes shown for that game do not allow for it. A bet logged with "
        "--game is matched to its game."
    )
    assert two[3] == (
        "2 open bets (numbers 4, 7) were logged in your own words, with no game at the odds "
        "provider, so they are not counted toward any game's maximum stake. If one is on a "
        "game listed here, the stakes shown for that game do not allow for it. A bet logged "
        "with --game is matched to its game."
    )
    # Without stakes, or without a bet listed, there is nothing for them to be counted in.
    assert "own words" not in render_text(replace(report, limits=None, uncounted=[4]))
    assert "own words" not in render_text(replace(report, bets=[], uncounted=[4]))


def test_when_the_rules_allow_no_stake_the_prices_are_listed_without_one() -> None:
    report = one_bet_report(withheld="your loss limit is reached", from_rules=True)

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Your bankroll rules allow no new stake now, because your loss limit is reached. "
        "The prices are listed without stakes."
    )
    assert "     Stake: nothing, under your bankroll rules." in lines
    assert not any("of your bankroll" in line for line in lines)
    assert RULES_NOTE in lines
    assert NO_LIMITS_NOTE not in lines


def test_an_empty_list_says_nothing_of_the_rules() -> None:
    report = SmartBetReport(THURSDAY, [], games=2, withheld="x", from_rules=True)

    out = render_text(report)

    assert "bankroll rules" not in out
    assert RULES_NOTE not in out


def test_a_large_edge_comes_with_a_warning() -> None:
    out = render_text(SmartBetReport(THURSDAY, [bet(+150, 0.44)], games=1))

    assert "     Estimated edge: 10.0%, or $10.00 for each $100 staked." in out
    assert (
        "     Check before betting: an edge this large usually means a price has moved or "
        "the line is different."
    ) in out


def test_an_ordinary_edge_comes_without_one() -> None:
    assert "Check before betting" not in render_text(one_bet_report())


def test_a_price_shows_its_age_and_how_many_books_stand_behind_it() -> None:
    wager = bet(+100, 0.52)
    old = replace(wager.leg, updated=THURSDAY - timedelta(hours=3), chance=FairChance(0.52, 1))

    out = render_text(SmartBetReport(THURSDAY, [replace(wager, leg=old)], games=1))

    assert (
        "     Fair chance 52.0% from 1 book, which is a fair price of -108. "
        "Price seen 3 h 0 min ago."
    ) in out


def test_an_empty_list_says_that_is_usual() -> None:
    report = SmartBetReport(THURSDAY, [], games=14, min_edge=0.025)

    assert render_text(report).splitlines() == [
        "Smart bets at Thu Dec 10, 4:00 PM EST",
        (
            "No price at FanDuel or DraftKings beats the fair price by 2.5% or more, in 14 "
            "upcoming games. That is the usual result: most posted prices lose money on average."
        ),
        "",
        HELPLINE,
    ]


def test_an_empty_list_shows_no_limits() -> None:
    report = SmartBetReport(THURSDAY, [], games=14, limits=StakeLimits(500.0, 10.0))

    assert "Stakes are" not in render_text(report)


def test_no_games_is_said_plainly() -> None:
    assert render_text(SmartBetReport(THURSDAY, [], games=0)).splitlines() == [
        "Smart bets at Thu Dec 10, 4:00 PM EST",
        "The odds provider shows no upcoming games with prices.",
        "",
        HELPLINE,
    ]


def test_the_credits_left_are_shown_last() -> None:
    usage = Usage(remaining=497, used=3, last_cost=3, as_of=THURSDAY)

    for report in (one_bet_report(usage=usage), SmartBetReport(THURSDAY, [], 2, usage=usage)):
        assert render_text(report).splitlines()[-1] == (
            "Prices come from The Odds API, which reported 497 credits left this month at "
            "Thu Dec 10, 4:00 PM EST."
        )


def test_a_percentage_has_no_more_decimals_than_it_needs() -> None:
    assert percent(0.01) == "1%"
    assert percent(0.025) == "2.5%"
    assert percent(0.25) == "25%"
    assert percent(0.004725) == "0.47%"
    assert percent(0.0) == "0%"
