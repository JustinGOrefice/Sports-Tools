"""Reading a league's transactions week by week, from a stand-in for Sleeper."""

from datetime import UTC, datetime

from sports_tools.review.transactions import involving, league_transactions, owner_transactions
from sports_tools.sleeper.models import League, Transaction
from tests.fakes import FakeSleeper, league_json
from tests.review.trade_builders import (
    SWAP_ID,
    TRADE_ID,
    millis,
    trade_sleeper,
    transaction_json,
    transactions_path,
)


def league() -> League:
    return League.model_validate(league_json())


def test_every_week_up_to_the_last_given_is_read_once() -> None:
    sleeper = trade_sleeper()

    listed = league_transactions(sleeper.client(), league(), [3, 5])

    assert sorted(listed) == [1, 2, 3, 4, 5]
    assert [request for request in sleeper.requests if "/transactions/" in request] == [
        transactions_path(week) for week in (1, 2, 3, 4, 5)
    ]
    assert [transaction.transaction_id for transaction in listed[1]] == [
        SWAP_ID,
        "600000000000000003",
    ]


def test_a_transaction_listed_under_two_weeks_is_kept_under_the_first() -> None:
    sleeper = trade_sleeper()

    listed = league_transactions(sleeper.client(), league(), [14])

    assert [transaction.transaction_id for transaction in listed[10]] == [
        "600000000000000004",
        TRADE_ID,
        "600000000000000005",
    ]
    assert listed[11] == []


def test_no_week_means_nothing_is_read() -> None:
    sleeper = trade_sleeper()

    assert league_transactions(sleeper.client(), league(), []) == {}
    assert sleeper.requests == []


def test_the_owners_transactions_are_ordered_by_when_they_went_through() -> None:
    sleeper = trade_sleeper()
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    sleeper.routes[transactions_path(2)] = [
        transaction_json("9", 2, status_updated=october, roster_ids=[1]),
        transaction_json("8", 2, roster_ids=[1]),
    ]

    found = owner_transactions(sleeper.client(), league(), 1, [14])

    # Transactions without a date come first, in the order of their weeks: the week 1
    # waiver claim, "8" and the failed week 10 trade. The dated ones follow in order.
    assert [transaction.transaction_id for transaction in found] == [
        "600000000000000003",
        "8",
        "600000000000000004",
        SWAP_ID,
        "9",
        TRADE_ID,
    ]


def test_involving_keeps_the_transactions_of_one_roster() -> None:
    mine = Transaction.model_validate(transaction_json("1", 1, roster_ids=[1, 2]))
    theirs = Transaction.model_validate(transaction_json("2", 1, roster_ids=[2, 3]))
    sleeper = FakeSleeper()

    assert involving({1: [mine, theirs]}, 1) == [mine]
    assert involving({1: [mine, theirs]}, 3) == [theirs]
    assert involving({}, 1) == []
    assert sleeper.requests == []
