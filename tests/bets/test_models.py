from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from sports_tools.bets.models import parse_moment
from sports_tools.promos.models import PENNSYLVANIA
from tests.bets.builders import KICKOFF, PLACED, bet, settled


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-13T13:00",
        "2026-12-13 13:00:00",
        "2026-12-13T13:00:00-05:00",
        "2026-12-13T18:00:00Z",
        "12/13/2026 13:00",
        "12/13/2026 1:00 PM",
        " 2026-12-13T13:00 ",
    ],
)
def test_a_time_is_read_in_eastern_time_unless_it_names_a_zone(text: str) -> None:
    assert parse_moment(text) == KICKOFF


@pytest.mark.parametrize("value", ["2026-12-13", "12/13/2026", date(2026, 12, 13)])
def test_a_date_alone_is_the_start_of_that_day(value: object) -> None:
    assert parse_moment(value) == datetime(2026, 12, 13, tzinfo=PENNSYLVANIA)


def test_a_time_with_a_zone_keeps_it() -> None:
    pacific = datetime(2026, 12, 13, 10, 0, tzinfo=timezone(timedelta(hours=-8)))

    assert parse_moment(pacific) is pacific


def test_what_is_not_a_time_is_left_for_the_model_to_reject() -> None:
    assert parse_moment("next Sunday") == "next Sunday"
    with pytest.raises(ValidationError, match="placed"):
        bet(placed="next Sunday")


def test_an_open_bet_has_no_result_yet() -> None:
    open_bet = bet()

    assert open_bet.is_open
    assert open_bet.returned is None
    assert open_bet.profit is None
    assert open_bet.cash_staked == 20
    assert open_bet.counted_on == KICKOFF


def test_a_bet_without_a_kickoff_counts_from_when_it_was_placed() -> None:
    assert bet(kickoff=None).counted_on == PLACED


def test_a_winning_bet_returns_the_stake_and_the_profit() -> None:
    won = settled("won", odds=150, stake=40)

    assert won.price == 2.5
    assert won.returned == 100
    assert won.profit == 60
    assert won.counted_on == won.settled


def test_a_losing_bet_loses_the_stake() -> None:
    lost = settled("lost")

    assert lost.returned == 0
    assert lost.profit == -20


@pytest.mark.parametrize("result", ["push", "void"])
def test_a_push_or_a_void_returns_the_stake(result: str) -> None:
    returned = settled(result)

    assert returned.returned == 20
    assert returned.profit == 0


def test_a_bonus_bet_wins_the_profit_and_can_lose_nothing() -> None:
    won = settled("won", odds=150, stake=40, bonus_bet=True)
    lost = settled("lost", bonus_bet=True)
    pushed = settled("push", bonus_bet=True)

    assert won.cash_staked == 0
    assert (won.returned, won.profit) == (60, 60)
    assert (lost.returned, lost.profit) == (0, 0)
    assert (pushed.returned, pushed.profit) == (0, 0)


def test_a_payout_overrides_what_the_odds_would_pay() -> None:
    cashed_out = settled("cash_out", payout=14.5)
    boosted = settled("won", payout=45)

    assert cashed_out.profit == -5.5
    assert boosted.profit == 25


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"payout": 10}, "an open bet has no payout"),
        ({"settled": "2026-12-13"}, "an open bet has no payout"),
        ({"result": "cash_out"}, "a cashed-out bet needs its payout"),
        ({"result": "lost", "payout": 5}, "a lost bet pays nothing"),
        ({"closing_odds": -105}, "closing_odds and closing_seen go together"),
        ({"odds": 50}, "American odds"),
        ({"closing_odds": 0, "closing_seen": "2026-12-13"}, "American odds"),
        ({"stake": 0}, "greater than 0"),
        ({"book": "betmgm"}, "fanduel"),
        ({"closing_fair": 1.2}, "less than 1"),
        ({"unknown": 1}, "Extra inputs"),
        ({"player": "Quinn Backer"}, "a moneyline, a spread or a total is on a team"),
        ({"market": "h2h", "point": None, "player": "Quinn Backer"}, "is on a team"),
        ({"market": "player_pass_yds", "player": ""}, "at least 1 character"),
    ],
)
def test_a_bet_that_does_not_add_up_is_rejected(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        bet(**changes)


def test_a_lost_bet_may_say_it_paid_nothing() -> None:
    assert settled("lost", payout=0).profit == -20


def test_a_book_and_a_result_are_read_as_a_spreadsheet_writes_them() -> None:
    written = bet(book=" FanDuel ", result="Cash out", payout=12, settled=KICKOFF)

    assert (written.book, written.result) == ("fanduel", "cash_out")
    assert bet(book="DRAFTKINGS", result="Cash-Out", payout=12).result == "cash_out"
    with pytest.raises(ValidationError):
        bet(book="another book")


def test_a_prop_names_its_player() -> None:
    prop = bet(market="player_pass_yds", selection="Over", point=250.5, player=" Quinn Backer ")

    assert prop.player == "Quinn Backer"
    assert bet().player is None
