from datetime import UTC, datetime

import pytest

from sports_tools.odds.consensus import (
    CONSENSUS_BOOKS,
    FairChance,
    Selection,
    fair_chances,
    line,
    opposite,
    selection,
)
from sports_tools.odds.maths import fair_probabilities
from sports_tools.odds.models import OWNER_BOOKS, BookOdds, Event, Market, Outcome
from sports_tools.odds.the_odds_api import BOOKS_PER_REGION, credit_cost

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)

HOME = Outcome("Home Team", 1.5)
AWAY = Outcome("Away Team", 2.7)
MONEYLINE = Market("h2h", NOW, (HOME, AWAY))


def market(key: str, *outcomes: Outcome) -> Market:
    return Market(key, NOW, outcomes)


def event(*books: BookOdds) -> Event:
    return Event("game-1", "americanfootball_nfl", NOW, "Home Team", "Away Team", NOW, books)


def test_the_consensus_books_cost_the_same_as_one_region() -> None:
    assert set(OWNER_BOOKS) <= set(CONSENSUS_BOOKS)
    assert len(set(CONSENSUS_BOOKS)) == len(CONSENSUS_BOOKS) == BOOKS_PER_REGION
    assert credit_cost(["h2h"], CONSENSUS_BOOKS) == 1


def test_a_moneyline_is_one_line() -> None:
    assert line(MONEYLINE, HOME) == (HOME, AWAY)
    assert line(MONEYLINE, AWAY) == (HOME, AWAY)
    assert opposite(MONEYLINE, HOME) == AWAY
    assert opposite(MONEYLINE, AWAY) == HOME


def test_a_spread_pairs_opposite_handicaps() -> None:
    favourite = Outcome("Home Team", 1.91, -6.5)
    underdog = Outcome("Away Team", 1.91, 6.5)
    # An alternate line has the same teams the other way round.
    other_favourite = Outcome("Away Team", 3.4, -6.5)
    other_underdog = Outcome("Home Team", 1.3, 6.5)
    spreads = market("spreads", favourite, underdog, other_favourite, other_underdog)

    assert line(spreads, favourite) == (favourite, underdog)
    assert opposite(spreads, underdog) == favourite
    assert opposite(spreads, other_favourite) == other_underdog


def test_a_total_pairs_the_same_threshold() -> None:
    over = Outcome("Over", 1.9, 44.5)
    under = Outcome("Under", 1.92, 44.5)
    higher = Outcome("Over", 2.4, 47.5)
    totals = market("totals", over, under, higher)

    assert line(totals, over) == (over, under)
    assert opposite(totals, under) == over
    # The book shows only one side at the higher threshold.
    assert line(totals, higher) is None
    assert opposite(totals, higher) is None


def test_player_props_are_paired_within_a_player() -> None:
    one_over = Outcome("Over", 1.87, 251.5, "Quinn Backer")
    one_under = Outcome("Under", 1.95, 251.5, "Quinn Backer")
    two_over = Outcome("Over", 1.8, 251.5, "Tad Ender")
    props = market("player_pass_yds", one_over, one_under, two_over)

    assert line(props, one_under) == (one_over, one_under)
    assert line(props, two_over) is None


def test_a_line_with_a_repeated_side_is_not_used() -> None:
    twice = market("h2h", HOME, AWAY, Outcome("Home Team", 1.6))

    assert line(twice, AWAY) is None


def test_a_three_way_line_has_no_single_opposite() -> None:
    draw = Outcome("Draw", 3.5)
    three_way = market("h2h", HOME, AWAY, draw)

    assert line(three_way, draw) == (HOME, AWAY, draw)
    assert opposite(three_way, draw) is None


def test_selection_names_an_outcome_the_same_way_at_every_book() -> None:
    over = Outcome("Over", 1.87, 251.5, "Quinn Backer")
    props = market("player_pass_yds", over)

    assert selection(event(), props, over) == Selection(
        "game-1", "player_pass_yds", "Over", 251.5, "Quinn Backer"
    )


def test_one_book_gives_its_own_fair_chances() -> None:
    game = event(BookOdds("fanduel", "FanDuel", (MONEYLINE,)))

    chances = fair_chances([game])

    home, away = fair_probabilities([1.5, 2.7], "power")
    assert chances == {
        Selection("game-1", "h2h", "Home Team"): FairChance(home, 1),
        Selection("game-1", "h2h", "Away Team"): FairChance(away, 1),
    }


def test_the_method_can_be_chosen() -> None:
    game = event(BookOdds("fanduel", "FanDuel", (MONEYLINE,)))

    chances = fair_chances([game], "multiplicative")

    home, _ = fair_probabilities([1.5, 2.7], "multiplicative")
    assert chances[Selection("game-1", "h2h", "Home Team")].probability == home


def test_the_consensus_is_the_average_across_books() -> None:
    other = market("h2h", Outcome("Home Team", 1.6), Outcome("Away Team", 2.5))
    game = event(
        BookOdds("fanduel", "FanDuel", (MONEYLINE,)), BookOdds("pinnacle", "Pinnacle", (other,))
    )

    chance = fair_chances([game])[Selection("game-1", "h2h", "Away Team")]

    first = fair_probabilities([1.5, 2.7], "power")[1]
    second = fair_probabilities([1.6, 2.5], "power")[1]
    assert chance.books == 2
    assert chance.probability == pytest.approx((first + second) / 2)


def test_books_on_different_lines_are_not_averaged_together() -> None:
    def spreads(point: float) -> Market:
        return market(
            "spreads", Outcome("Home Team", 1.91, point), Outcome("Away Team", 1.91, -point)
        )

    game = event(
        BookOdds("fanduel", "FanDuel", (spreads(-6.5),)),
        BookOdds("draftkings", "DraftKings", (spreads(-7.0),)),
    )

    chances = fair_chances([game])

    assert chances[Selection("game-1", "spreads", "Home Team", -6.5)] == FairChance(0.5, 1)
    assert chances[Selection("game-1", "spreads", "Home Team", -7.0)] == FairChance(0.5, 1)


def test_a_line_a_book_shows_in_part_has_no_fair_chance() -> None:
    half = market("totals", Outcome("Over", 1.9, 44.5))

    assert fair_chances([event(BookOdds("fanduel", "FanDuel", (half,)))]) == {}
