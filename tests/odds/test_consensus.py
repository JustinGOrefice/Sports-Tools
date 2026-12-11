import math
from datetime import UTC, datetime

import pytest

from sports_tools.odds.consensus import (
    CONSENSUS_BOOKS,
    BookChance,
    FairChance,
    Selection,
    book_chance,
    fair_chances,
    family,
    line,
    one_sided_chance,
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


def over(player: str, point: float, price: float) -> Outcome:
    return Outcome("Over", price, point, player)


def under(player: str, point: float, price: float) -> Outcome:
    return Outcome("Under", price, point, player)


def test_an_alternate_market_belongs_to_the_market_it_is_named_after() -> None:
    assert family("player_points_alternate") == "player_points"
    assert family("player_points") == "player_points"
    assert family("h2h") == "h2h"


def test_a_line_with_one_side_takes_the_margin_of_the_book_s_nearest_full_line() -> None:
    alone = over("Scorer", 24.5, 1.65)
    main = market("player_points", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95))
    far = market("player_points", over("Scorer", 31.5, 3.0), under("Scorer", 31.5, 1.3))
    alternates = market("player_points_alternate", alone, over("Scorer", 28.5, 2.4))
    book = BookOdds("fanduel", "FanDuel", (far, alternates, main))

    power = one_sided_chance(book, alternates, alone, "power")
    share = one_sided_chance(book, alternates, alone, "multiplicative")

    # The line at 25.5 is the nearest in full, and its over holds 1/1.8 where 0.5200 is fair.
    fair_power = fair_probabilities([1.8, 1.95], "power")[0]
    fair_share = fair_probabilities([1.8, 1.95], "multiplicative")[0]
    assert power == pytest.approx((1 / 1.65) ** (math.log(fair_power) / math.log(1 / 1.8)))
    assert share == pytest.approx((1 / 1.65) * fair_share / (1 / 1.8))
    # Either way the margin comes out of it, and it stays likelier than the line above it.
    assert power is not None
    assert share is not None
    assert fair_power < power < 1 / 1.65
    assert fair_share < share < 1 / 1.65


def test_a_line_with_one_side_has_no_estimate_without_a_full_line_for_the_same_bet() -> None:
    alone = over("Scorer", 24.5, 1.65)
    alternates = market("player_points_alternate", alone)
    another_player = market("player_points", over("Other", 25.5, 1.8), under("Other", 25.5, 1.95))
    another_market = market("player_rebounds", over("Scorer", 8.5, 1.8), under("Scorer", 8.5, 1.95))
    only_the_under = market("player_points", under("Scorer", 25.5, 1.95))

    for other in (another_player, another_market, only_the_under):
        book = BookOdds("fanduel", "FanDuel", (alternates, other))
        assert one_sided_chance(book, alternates, alone) is None
    # A bet with no line, such as a moneyline, has no nearest line to borrow from.
    moneyline = market("h2h", HOME)
    assert one_sided_chance(BookOdds("fanduel", "FanDuel", (moneyline,)), moneyline, HOME) is None


def test_a_book_s_chance_is_its_full_line_s_or_else_an_estimate() -> None:
    full = over("Scorer", 25.5, 1.8)
    alone = over("Scorer", 24.5, 1.65)
    main = market("player_points", full, under("Scorer", 25.5, 1.95))
    alternates = market("player_points_alternate", alone)
    book = BookOdds("fanduel", "FanDuel", (main, alternates))

    assert book_chance(book, main, full) == BookChance(
        fair_probabilities([1.8, 1.95], "power")[0], estimated=False
    )
    estimate = book_chance(book, alternates, alone)
    assert estimate is not None
    assert estimate.estimated
    assert estimate.probability == pytest.approx(one_sided_chance(book, alternates, alone))
    lonely = BookOdds("fanduel", "FanDuel", (alternates,))
    assert book_chance(lonely, alternates, alone) is None
