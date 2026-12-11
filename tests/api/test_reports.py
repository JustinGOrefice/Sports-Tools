"""How report lines become the outline a page shows, and what a page says of its prices."""

from datetime import UTC, datetime, timedelta

from sports_tools.api.reports import (
    NO_KEY,
    NOT_READ,
    NOTHING_TO_READ,
    REUSED,
    PriceState,
    outline,
    prices_out,
)

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


def test_lines_sit_under_the_line_they_are_indented_beneath() -> None:
    items = outline(
        [
            "First",
            "  under the first",
            "    deeper",
            "  a second under the first",
            "",
            "Second",
            "      far under the second",
            "  back under the second",
        ]
    )

    assert [item.model_dump() for item in items] == [
        {
            "text": "First",
            "items": [
                {"text": "under the first", "items": [{"text": "deeper", "items": []}]},
                {"text": "a second under the first", "items": []},
            ],
        },
        {
            "text": "Second",
            "items": [
                {"text": "far under the second", "items": []},
                {"text": "back under the second", "items": []},
            ],
        },
    ]


def test_a_report_that_starts_indented_still_has_every_line() -> None:
    assert [item.text for item in outline(["  indented", "plain"])] == ["indented", "plain"]


def test_prices_not_read_yet_say_what_a_read_costs() -> None:
    prices = prices_out(PriceState(read_at=None, cost=2, key_set=True, usage=None), NOW)

    assert (prices.read, prices.can_read, prices.credits) == (False, True, 2)
    assert prices.lines == [NOT_READ, "A new read costs 2 credits of The Odds API."]


def test_prices_say_how_long_ago_they_were_read_and_what_is_left() -> None:
    read_at = NOW - timedelta(minutes=42)

    prices = prices_out(PriceState(read_at=read_at, cost=1, key_set=True, usage=None), NOW)

    assert prices.read is True
    assert prices.lines[0] == (
        "Prices read 42 min ago, at Thu Dec 10, 8:18 PM UTC. "
        "Each price below says how long ago it was seen at its book."
    )
    assert prices.lines[-1] == "A new read costs 1 credit of The Odds API."


def test_prices_read_a_moment_ago_are_reused_at_no_cost() -> None:
    state = PriceState(read_at=NOW - timedelta(minutes=2), cost=0, key_set=True, usage=None)

    prices = prices_out(state, NOW)

    assert (prices.can_read, prices.credits) == (True, 0)
    assert prices.lines[-1] == REUSED


def test_without_a_key_prices_cannot_be_read() -> None:
    prices = prices_out(PriceState(read_at=None, cost=1, key_set=False, usage=None), NOW)

    assert prices.can_read is False
    assert NO_KEY in prices.lines


def test_with_nothing_to_price_there_is_no_read_to_make() -> None:
    prices = prices_out(
        PriceState(read_at=None, cost=0, key_set=True, usage=None, needed=False), NOW
    )

    assert prices.can_read is False
    assert prices.lines == [NOTHING_TO_READ]
