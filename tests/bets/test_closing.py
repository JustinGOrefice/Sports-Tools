from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from sports_tools.bets.closing import (
    AHEAD,
    BEHIND,
    LEVEL,
    ClosingValue,
    capturable,
    capture,
    closing_value,
    due,
    lead_time,
    line_gain,
    next_due,
)
from sports_tools.odds.models import BookOdds, Event, Market
from tests.bets.builders import KICKOFF, NOW, bet, settled
from tests.odds.fakes import EVENT_ID
from tests.promos.builders import book, event, moneyline, spread, total

SEEN = NOW - timedelta(minutes=2)


def game(*books: BookOdds, **overrides: Any) -> Event:
    values: dict[str, Any] = {
        "event_id": EVENT_ID,
        "kickoff": KICKOFF,
        "home_team": "Kansas City Chiefs",
        "away_team": "Dallas Cowboys",
        "fetched_at": SEEN,
    }
    return event(*books, **(values | overrides))


def chiefs(market: Market) -> Market:
    """A builder's market with the fake game's teams in place of its placeholder names."""
    names = {"Home Team": "Kansas City Chiefs", "Away Team": "Dallas Cowboys"}
    outcomes = tuple(replace(outcome, name=names[outcome.name]) for outcome in market.outcomes)
    return replace(market, outcomes=outcomes)


def test_only_an_open_bet_on_a_looked_up_game_and_a_featured_market_can_be_captured() -> None:
    assert capturable(bet())
    assert not capturable(settled("won"))
    assert not capturable(bet(event_id=None))
    assert not capturable(bet(kickoff=None))
    assert not capturable(bet(market="player_pass_yds"))


@pytest.mark.parametrize("market", ["spreads", "totals"])
def test_a_spread_or_a_total_without_its_line_is_not_captured(market: str) -> None:
    assert not capturable(bet(market=market, point=None))
    assert capturable(bet(market="h2h", point=None))


def test_a_bet_is_due_when_its_game_kicks_off_inside_the_window() -> None:
    soon, later = bet(), bet(id=2, kickoff=KICKOFF + timedelta(hours=3))

    assert due([soon, later], NOW) == [soon]
    assert due([soon, later], NOW, timedelta(hours=4)) == [soon, later]
    assert due([soon], KICKOFF) == []
    assert due([soon], NOW - timedelta(hours=2)) == []


def test_the_next_bet_due_is_the_one_that_kicks_off_first() -> None:
    later = bet(id=2, kickoff=KICKOFF + timedelta(hours=3))

    assert next_due([later, bet(), bet(id=3, event_id=None)], NOW) == bet()
    assert next_due([bet()], KICKOFF) is None


def test_a_capture_records_the_book_s_line_the_fair_chance_and_when_it_was_seen() -> None:
    log = [bet(), bet(id=2, book="draftkings", selection="Dallas Cowboys", point=6.5)]
    events = [
        game(
            book("fanduel", chiefs(spread(-105, -115, -7.5))),
            book("draftkings", chiefs(spread(-110, -110, -6.5))),
        )
    ]

    result = capture(log, log, events, NOW)

    first, second = result.captured
    assert result.bets == [first, second]
    assert result.missed == []
    assert (first.closing_odds, first.closing_point, first.closing_seen) == (-105, -7.5, SEEN)
    # FanDuel is the only book on its line, and its two prices are not level.
    assert first.closing_fair == pytest.approx(0.489, abs=0.001)
    assert (second.closing_odds, second.closing_point) == (-110, 6.5)
    assert second.closing_fair == pytest.approx(0.5)


def test_a_later_capture_replaces_an_earlier_one() -> None:
    earlier = bet(closing_odds=-120, closing_point=-6.5, closing_seen=NOW - timedelta(minutes=40))
    events = [game(book("fanduel", chiefs(spread(-105, -115, -6.5))))]

    (latest,) = capture([earlier], [earlier], events, NOW).captured

    assert (latest.closing_odds, latest.closing_seen) == (-105, SEEN)


def test_a_moneyline_and_a_total_are_captured_by_their_side() -> None:
    log = [
        bet(market="h2h", selection="dallas cowboys", point=None, odds=180),
        bet(id=2, market="totals", selection="Over", point=44.5),
    ]
    events = [game(book("fanduel", chiefs(moneyline(-200, 170)), total(-110, -110, 45.5)))]

    first, second = capture(log, log, events, NOW).captured

    assert (first.closing_odds, first.closing_point) == (170, None)
    assert (second.closing_odds, second.closing_point) == (-110, 45.5)


def test_only_the_wanted_bets_are_captured_and_the_rest_of_the_log_is_kept() -> None:
    other = bet(id=2, event_id="another-game")
    events = [game(book("fanduel", chiefs(spread(-110, -110, -6.5))))]

    result = capture([bet(), other], [bet()], events, NOW)

    assert [changed.id for changed in result.captured] == [1]
    assert result.bets[1] is other


@pytest.mark.parametrize(
    ("events", "reason"),
    [
        ([], "the odds provider no longer lists this game"),
        ([game(kickoff=NOW - timedelta(minutes=1))], "the game has kicked off"),
        (
            [game(fetched_at=KICKOFF + timedelta(minutes=1))],
            "the game has kicked off",
        ),
        ([game()], "your book shows no price for this market now"),
        (
            [game(book("draftkings", chiefs(spread(-110, -110, -6.5))))],
            "your book shows no price for this market now",
        ),
        (
            [game(book("fanduel", chiefs(moneyline(-200, 170))))],
            "your book shows no price for this market now",
        ),
        (
            [game(book("fanduel", spread(-110, -110, -6.5)))],
            "your book's market has no side called Kansas City Chiefs",
        ),
    ],
)
def test_a_bet_without_a_closing_price_says_why(events: list[Event], reason: str) -> None:
    result = capture([bet()], [bet()], events, NOW)

    assert result.captured == []
    assert result.bets == [bet()]
    assert [(miss.bet, miss.reason) for miss in result.missed] == [(bet(), reason)]


@pytest.mark.parametrize(
    ("changes", "gain"),
    [
        # The favourite laid 6.5 and closed at 7.5: a point better.
        ({"point": -6.5, "closing_point": -7.5}, 1.0),
        ({"point": -6.5, "closing_point": -6.0}, -0.5),
        # The underdog took 6.5 and the close gave 7.5: a point worse.
        ({"point": 6.5, "closing_point": 7.5}, -1.0),
        ({"point": 6.5, "closing_point": 6.5}, 0.0),
        ({"market": "totals", "selection": "Over", "point": 44.5, "closing_point": 46.0}, 1.5),
        ({"market": "totals", "selection": "Under", "point": 44.5, "closing_point": 46.0}, -1.5),
        ({"market": "totals", "selection": "under", "point": 47.0, "closing_point": 46.0}, 1.0),
        ({"market": "h2h", "point": None, "closing_point": None}, 0.0),
        ({"market": "player_pass_yds", "point": 250.5, "closing_point": 240.5}, 0.0),
    ],
)
def test_a_line_is_better_when_it_is_easier_to_win(changes: dict[str, object], gain: float) -> None:
    assert line_gain(bet(closing_odds=-110, closing_seen=SEEN, **changes)) == gain


def test_a_bet_without_a_closing_price_has_no_closing_value() -> None:
    assert closing_value(bet()) is None
    assert lead_time(bet()) is None


def test_a_closing_price_is_not_compared_with_a_bet_that_has_no_line() -> None:
    # A file the owner imports can hold a closing price for a spread with no line.
    imported = bet(point=None, closing_odds=-110, closing_point=-6.5, closing_seen=NOW)

    assert closing_value(imported) is None
    assert closing_value(imported.model_copy(update={"market": "h2h"})) is not None


def test_on_the_same_line_the_price_is_compared_with_the_close() -> None:
    took_plus_100 = bet(
        odds=100, closing_odds=-110, closing_point=-6.5, closing_fair=0.51, closing_seen=SEEN
    )

    value = closing_value(took_plus_100)

    assert value is not None
    assert value.line_gain == 0
    # +100 pays 2.0 and -110 pays 1.909, so the bet pays 4.8% more than the close.
    assert value.price_gain == pytest.approx(0.0476, abs=0.0001)
    assert value.fair_edge == pytest.approx(0.02)
    assert value.verdict == AHEAD
    assert lead_time(took_plus_100) == timedelta(minutes=32)


def test_a_worse_price_than_the_close_is_behind_and_the_same_price_is_level() -> None:
    behind = closing_value(bet(odds=-120, closing_odds=-110, closing_seen=SEEN))
    level = closing_value(bet(closing_odds=-110, closing_seen=SEEN))

    assert behind is not None
    assert level is not None
    assert (behind.verdict, level.verdict) == (BEHIND, LEVEL)
    assert behind.fair_edge is None
    assert level.price_gain == 0


def test_a_moved_line_decides_the_verdict_and_no_price_is_compared() -> None:
    better_line = bet(odds=-120, closing_odds=-105, closing_point=-7.5, closing_seen=SEEN)
    worse_line = bet(odds=100, closing_odds=-110, closing_point=-5.5, closing_seen=SEEN)

    ahead, behind = closing_value(better_line), closing_value(worse_line)

    assert ahead == ClosingValue(1.0, None, None)
    assert ahead.verdict == AHEAD
    assert behind is not None
    assert behind.verdict == BEHIND
