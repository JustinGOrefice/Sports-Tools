"""Reading a league's transactions week by week, from a stand-in for Sleeper."""

from datetime import UTC, datetime

from sports_tools.review.transactions import (
    involving,
    later,
    league_transactions,
    let_go,
)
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

    found = involving(league_transactions(sleeper.client(), league(), [14]), 1)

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


def test_let_go_finds_the_week_the_roster_next_dropped_the_player() -> None:
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    november = millis(datetime(2026, 11, 1, tzinfo=UTC))
    got = Transaction.model_validate(
        transaction_json("1", 4, status_updated=october, adds={"108": 1}, drops={"108": 2})
    )
    listed = {
        # Before the trade: counts for nothing.
        2: [Transaction.model_validate(transaction_json("0", 2, drops={"108": 1}))],
        6: [
            # The rival dropping him, and a failed drop of the owner's, do not end it.
            Transaction.model_validate(transaction_json("2", 6, roster_ids=[2], drops={"108": 2})),
            Transaction.model_validate(
                transaction_json("3", 6, status="failed", roster_ids=[1], drops={"108": 1})
            ),
        ],
        8: [
            Transaction.model_validate(
                transaction_json(
                    "4",
                    8,
                    type="free_agent",
                    status_updated=november,
                    roster_ids=[1],
                    drops={"108": 1},
                    adds={"109": 1},
                )
            )
        ],
        9: [
            Transaction.model_validate(transaction_json("5", 9, drops={"108": 1}, adds={"108": 2}))
        ],
    }

    assert let_go(listed, "108", 1, got) == 8
    assert let_go(listed, "109", 1, got) is None
    assert let_go({}, "108", 1, got) is None


def test_later_goes_by_the_date_and_then_the_week() -> None:
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    dated = Transaction.model_validate(transaction_json("1", 4, status_updated=october))
    next_day = Transaction.model_validate(
        transaction_json("2", 4, status_updated=october + 86_400_000)
    )
    undated = Transaction.model_validate(transaction_json("3", 9))

    assert later(next_day, dated)
    assert not later(dated, next_day)
    assert not later(dated, dated)
    # Without a date a transaction counts as before every dated one, whatever its week.
    assert later(dated, undated)
    assert not later(undated, dated)


def test_involving_keeps_the_transactions_of_one_roster() -> None:
    mine = Transaction.model_validate(transaction_json("1", 1, roster_ids=[1, 2]))
    theirs = Transaction.model_validate(transaction_json("2", 1, roster_ids=[2, 3]))
    sleeper = FakeSleeper()

    assert involving({1: [mine, theirs]}, 1) == [mine]
    assert involving({1: [mine, theirs]}, 3) == [theirs]
    assert involving({}, 1) == []
    assert sleeper.requests == []
