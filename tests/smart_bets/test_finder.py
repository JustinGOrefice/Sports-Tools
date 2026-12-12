"""Finding the prices that beat the fair price, and the stake for each."""

from datetime import timedelta

import pytest

from sports_tools.odds.maths import fair_probabilities
from sports_tools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    SmartBet,
    Stake,
    StakeLimits,
    find_bets,
    size_stakes,
)
from tests.promos.builders import KICKOFF, NOW, book, event, moneyline, price, spread, total
from tests.smart_bets.builders import OTHER_BOOKS, bet, game_with, market_books


def fanduel_home_chance(home: float, away: float) -> float:
    """The consensus chance of the home team: four even books and FanDuel's own line."""
    own, _ = fair_probabilities([price(home), price(away)], "power")
    return (4 * 0.5 + own) / 5


def test_a_price_above_the_fair_price_is_listed_with_its_edge() -> None:
    game = game_with(book("fanduel", moneyline(+108, -128)))

    (found,) = find_bets([game], NOW)

    chance = fanduel_home_chance(+108, -128)
    assert found.leg.book == "fanduel"
    assert found.leg.outcome.name == "Home Team"
    assert found.leg.price == pytest.approx(2.08)
    assert found.leg.chance.books == 5
    assert found.leg.probability == pytest.approx(chance)
    assert found.edge == pytest.approx(chance * 2.08 - 1.0)
    assert found.edge == pytest.approx(0.0229, abs=0.0001)
    assert found.fair_price == pytest.approx(1.0 / chance)
    assert found.kelly == pytest.approx(found.edge / 1.08)
    assert found.other is None
    assert found.stake is None
    assert not found.suspect


def test_prices_in_line_with_the_market_are_not_listed() -> None:
    game = game_with(
        book("fanduel", moneyline(-110, -110)), book("draftkings", moneyline(-112, -108))
    )

    assert find_bets([game], NOW) == []


def test_only_the_owners_books_are_listed() -> None:
    # A book read for its prices has the best price of all, and is still not a bet.
    game = event(*market_books(), book("circasports", moneyline(+130, -150)))

    assert find_bets([game], NOW) == []


def test_a_line_that_too_few_books_price_is_not_listed() -> None:
    game = event(
        book("betmgm", moneyline(-110, -110)),
        book("pinnacle", moneyline(-110, -110)),
        book("fanduel", moneyline(+108, -128)),
    )

    assert find_bets([game], NOW) == []
    assert len(find_bets([game], NOW, min_books=3)) == 1


def test_a_line_only_the_owners_book_shows_is_not_listed() -> None:
    # Everyone else has the spread at 3.5. FanDuel alone shows 2.5, at a generous price.
    others = [
        book(key, spread(-110, -110)) for key in ("betmgm", "betrivers", "pinnacle", "lowvig")
    ]
    game = event(*others, book("fanduel", spread(+120, -140, point=-2.5)))

    assert find_bets([game], NOW, min_books=1) == []
    assert find_bets([game], NOW) == []


def test_spreads_and_totals_are_found_on_their_own_lines() -> None:
    others = [book(key, spread(-110, -110), total(-110, -110)) for key in OTHER_BOOKS]
    game = event(
        *others,
        book("fanduel", spread(-110, -110), total(+105, -125)),
        book("draftkings", spread(-125, +105), total(-110, -110)),
    )

    found = find_bets([game], NOW)

    assert [(item.leg.book, item.leg.market, item.leg.outcome.name) for item in found] == [
        ("draftkings", "spreads", "Away Team"),
        ("fanduel", "totals", "Over"),
    ]
    assert found[0].leg.outcome.point == 3.5
    assert found[1].leg.outcome.point == 44.5


def test_a_game_that_has_kicked_off_is_left_out() -> None:
    game = game_with(book("fanduel", moneyline(+108, -128)))

    assert find_bets([game], KICKOFF) == []
    assert len(find_bets([game], KICKOFF - timedelta(seconds=1))) == 1


def test_a_bet_at_both_books_is_listed_once_at_the_better_price() -> None:
    game = game_with(
        book("fanduel", moneyline(+106, -126)), book("draftkings", moneyline(+110, -130))
    )

    (found,) = find_bets([game], NOW)

    assert found.leg.book == "draftkings"
    assert found.leg.price == pytest.approx(2.10)
    assert found.other is not None
    assert found.other.book == "fanduel"
    assert found.other.price == pytest.approx(2.06)


def test_the_same_price_at_both_books_lists_fanduel_first() -> None:
    game = game_with(
        book("draftkings", moneyline(+108, -128)), book("fanduel", moneyline(+108, -128))
    )

    (found,) = find_bets([game], NOW)

    assert found.leg.book == "fanduel"
    assert found.other is not None
    assert found.other.book == "draftkings"


def test_bets_come_largest_edge_first() -> None:
    small = game_with(book("fanduel", moneyline(+106, -126)), event_id="game-1")
    large = game_with(book("draftkings", moneyline(-135, +115)), event_id="game-2")

    found = find_bets([small, large], NOW)

    assert [item.leg.event.event_id for item in found] == ["game-2", "game-1"]
    assert found[0].edge > found[1].edge


def test_equal_edges_come_in_a_fixed_order() -> None:
    games = [
        game_with(book("fanduel", moneyline(+108, -128)), event_id=event_id)
        for event_id in ("game-b", "game-a")
    ]

    assert [item.leg.event.event_id for item in find_bets(games, NOW)] == ["game-a", "game-b"]


def test_the_smallest_edge_to_list_can_be_set() -> None:
    game = game_with(book("fanduel", moneyline(+108, -128)))

    assert find_bets([game], NOW, min_edge=0.03) == []
    assert len(find_bets([game], NOW, min_edge=0.02)) == 1
    # With no floor, the other side is still left out: its edge is below zero.
    assert len(find_bets([game], NOW, min_edge=0.0)) == 1


@pytest.mark.parametrize("min_edge", [-0.01, float("nan"), float("inf")])
def test_the_smallest_edge_is_zero_or_more(min_edge: float) -> None:
    with pytest.raises(ValueError, match="smallest edge"):
        find_bets([], NOW, min_edge=min_edge)


def test_a_large_edge_is_marked_as_suspect() -> None:
    game = game_with(book("fanduel", moneyline(+125, -145)))

    (found,) = find_bets([game], NOW)

    assert found.edge > 0.05
    assert found.suspect


def test_a_stake_is_a_fraction_of_the_kelly_amount() -> None:
    # Even money with a 52% chance: an edge of 4%, and full Kelly stakes 4% of the bankroll.
    wager = bet(+100, 0.52)

    (sized,) = size_stakes([wager], StakeLimits(budget=1000.0, max_stake=50.0))

    assert DEFAULT_KELLY_FRACTION == 0.25
    assert sized.stake == Stake(amount=10.0, wanted=pytest.approx(10.0))
    assert sized.leg == wager.leg

    (halved,) = size_stakes([wager], StakeLimits(1000.0, 50.0), fraction=0.5)

    assert halved.stake == Stake(amount=20.0, wanted=pytest.approx(20.0))


def test_a_stake_is_rounded_down_to_the_cent() -> None:
    (sized,) = size_stakes([bet(+150, 0.41)], StakeLimits(budget=333.0, max_stake=50.0))

    assert sized.stake is not None
    assert sized.stake.wanted == pytest.approx(1.3875)
    assert sized.stake.amount == 1.38
    assert sized.stake.held_by is None


def test_a_stake_of_whole_cents_is_not_rounded_down_a_cent() -> None:
    # 0.29 is stored a hair under 29 cents, and is still 29 cents.
    (sized,) = size_stakes([bet(+100, 0.52)], StakeLimits(budget=29.0, max_stake=50.0))

    assert sized.stake is not None
    assert sized.stake.amount == 0.29


def test_a_stake_never_passes_the_maximum_stake() -> None:
    (sized,) = size_stakes([bet(+100, 0.60)], StakeLimits(budget=1000.0, max_stake=20.0))

    assert sized.stake == Stake(amount=20.0, wanted=pytest.approx(50.0), held_by="max_stake")


def test_bets_on_one_game_share_one_maximum_stake() -> None:
    bets = [
        bet(+100, 0.56, "game-1", "Home Team"),
        bet(+100, 0.54, "game-1", "Over"),
        bet(+100, 0.53, "game-1", "Under"),
        bet(+100, 0.52, "game-2"),
    ]

    sized = size_stakes(bets, StakeLimits(budget=1000.0, max_stake=40.0))

    stakes = [item.stake for item in sized]
    assert stakes == [
        Stake(30.0, pytest.approx(30.0)),
        Stake(10.0, pytest.approx(20.0), "game"),
        Stake(0.0, pytest.approx(15.0), "game"),
        Stake(10.0, pytest.approx(10.0)),
    ]


def test_open_bets_on_a_game_count_toward_its_maximum_stake() -> None:
    bets = [
        bet(+100, 0.56, "game-1"),
        bet(+100, 0.52, "game-2"),
        bet(+100, 0.56, "game-3"),
    ]
    # $25 is already on the first game, and more than the maximum on the third.
    limits = StakeLimits(1000.0, 40.0, on_games={"game-1": 25.0, "game-3": 50.0})

    sized = size_stakes(bets, limits)

    assert [item.stake for item in sized] == [
        Stake(15.0, pytest.approx(30.0), "game"),
        Stake(10.0, pytest.approx(10.0)),
        Stake(0.0, pytest.approx(30.0), "game"),
    ]


def test_the_stakes_together_never_pass_the_budget() -> None:
    bets = [bet(+100, 0.90, f"game-{number}") for number in range(4)]

    sized = size_stakes(bets, StakeLimits(budget=100.0, max_stake=40.0), fraction=1.0)

    assert [item.stake for item in sized] == [
        Stake(40.0, pytest.approx(80.0), "max_stake"),
        Stake(40.0, pytest.approx(80.0), "max_stake"),
        Stake(20.0, pytest.approx(80.0), "budget"),
        Stake(0.0, pytest.approx(80.0), "budget"),
    ]
    assert sum(item.stake.amount for item in sized if item.stake) == 100.0


def test_the_stakes_together_never_pass_the_room_before_a_loss_limit() -> None:
    bets = [bet(+100, 0.90, f"game-{number}") for number in range(3)]
    limits = StakeLimits(budget=500.0, max_stake=40.0, loss_room=50.0)

    sized = size_stakes(bets, limits, fraction=0.1)

    assert [item.stake for item in sized] == [
        Stake(40.0, pytest.approx(40.0)),
        Stake(10.0, pytest.approx(40.0), "loss_limit"),
        Stake(0.0, pytest.approx(40.0), "loss_limit"),
    ]


def test_without_a_loss_limit_only_the_budget_holds_the_total() -> None:
    bets = [bet(+100, 0.90, f"game-{number}") for number in range(3)]

    sized = size_stakes(bets, StakeLimits(budget=500.0, max_stake=40.0), fraction=0.1)

    assert [item.stake for item in sized] == [Stake(40.0, pytest.approx(40.0))] * 3


def test_a_maximum_stake_above_the_budget_is_held_to_the_budget() -> None:
    (sized,) = size_stakes([bet(+100, 0.99)], StakeLimits(budget=50.0, max_stake=80.0), 1.0)

    assert sized.stake == Stake(49.0, pytest.approx(49.0))

    (sure,) = size_stakes([bet(+100, 1.0)], StakeLimits(budget=50.0, max_stake=80.0), 1.0)

    assert sure.stake == Stake(50.0, pytest.approx(50.0))


def test_a_bet_without_an_edge_is_staked_nothing() -> None:
    (sized,) = size_stakes([bet(-110, 0.50)], StakeLimits(budget=1000.0, max_stake=20.0))

    assert sized.stake == Stake(0.0, 0.0)


@pytest.mark.parametrize("fraction", [0.0, -0.25, 1.5])
def test_the_kelly_fraction_is_above_zero_and_at_most_one(fraction: float) -> None:
    with pytest.raises(ValueError, match="Kelly fraction"):
        size_stakes([bet(+100, 0.52)], StakeLimits(1000.0, 20.0), fraction)


def test_no_bets_need_no_stakes() -> None:
    assert size_stakes([], StakeLimits(1000.0, 20.0)) == []


@pytest.mark.parametrize(
    ("budget", "max_stake", "message"),
    [
        (0.0, 10.0, "a budget is an amount above zero"),
        (-5.0, 10.0, "a budget is an amount above zero"),
        (float("inf"), 10.0, "a budget is an amount above zero"),
        (100.0, 0.0, "a maximum stake is an amount above zero"),
        (100.0, float("nan"), "a maximum stake is an amount above zero"),
    ],
)
def test_limits_are_amounts_above_zero(budget: float, max_stake: float, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        StakeLimits(budget, max_stake)


@pytest.mark.parametrize("loss_room", [0.0, -1.0, float("inf")])
def test_room_before_a_loss_limit_is_an_amount_above_zero(loss_room: float) -> None:
    with pytest.raises(ValueError, match="a room before a loss limit is an amount above zero"):
        StakeLimits(100.0, 10.0, loss_room)


@pytest.mark.parametrize("amount", [-1.0, float("nan"), float("inf")])
def test_money_on_a_game_is_an_amount_of_zero_or_more(amount: float) -> None:
    with pytest.raises(ValueError, match="the money on game game-1 is zero or more"):
        StakeLimits(100.0, 10.0, on_games={"game-1": amount})


def test_limits_for_a_budget_default_to_a_small_share_of_it() -> None:
    assert StakeLimits.for_budget(500.0) == StakeLimits(budget=500.0, max_stake=10.0)
    assert StakeLimits.for_budget(500.0, 25.0) == StakeLimits(budget=500.0, max_stake=25.0)


def test_a_bet_built_by_hand_reports_its_figures() -> None:
    wager: SmartBet = bet(+150, 0.44)

    assert wager.edge == pytest.approx(0.10)
    assert wager.fair_price == pytest.approx(1 / 0.44)
    assert wager.kelly == pytest.approx(0.10 / 1.5)
    assert wager.suspect
