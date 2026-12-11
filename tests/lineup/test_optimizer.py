from itertools import permutations

import pytest

from sports_tools.lineup.optimizer import Option, best_lineup


def option(player_id: str, points: float, *slots: int) -> Option:
    return Option(player_id, points, frozenset(slots))


def total(lineup: dict[int, str], options: list[Option]) -> float:
    points = {item.player_id: item.points for item in options}
    return sum(points[player_id] for player_id in lineup.values())


def brute_force(slot_count: int, options: list[Option]) -> float:
    """The best total over every way of filling the slots, leaving any of them empty."""
    seats: list[Option | None] = [*options, *[None] * slot_count]
    best = 0.0
    for chosen in permutations(seats, slot_count):
        if all(item is None or slot in item.slots for slot, item in enumerate(chosen)):
            best = max(best, sum(item.points for item in chosen if item is not None))
    return best


def test_nothing_to_fill_or_nobody_to_fill_it() -> None:
    assert best_lineup(0, [option("a", 10.0)]) == {}
    assert best_lineup(2, []) == {}


def test_each_slot_takes_its_best_player() -> None:
    options = [option("low", 8.0, 0), option("high", 12.0, 0), option("other", 5.0, 1)]

    assert best_lineup(2, options) == {0: "high", 1: "other"}


def test_a_flex_slot_does_not_take_a_player_worth_more_elsewhere() -> None:
    # Slot 0 takes running backs only, and slot 1 is a flex. Filling the flex with the best
    # player first would leave the running back slot to the weaker back.
    options = [
        option("back one", 20.0, 0, 1),
        option("back two", 9.0, 0, 1),
        option("receiver", 18.0, 1),
    ]

    assert best_lineup(2, options) == {0: "back one", 1: "receiver"}


def test_a_slot_nobody_can_fill_is_left_out() -> None:
    assert best_lineup(3, [option("a", 10.0, 0), option("b", 4.0, 0)]) == {0: "a"}


def test_a_player_worth_nothing_still_beats_an_empty_slot() -> None:
    assert best_lineup(1, [option("unknown", 0.0, 0)]) == {0: "unknown"}


def test_a_player_expected_to_lose_points_is_not_started() -> None:
    assert best_lineup(1, [option("liability", -1.5, 0)]) == {}


def test_equal_lineups_are_settled_by_who_is_already_there() -> None:
    options = [option("a", 10.0, 0, 1), option("b", 10.0, 0, 1), option("c", 10.0, 0, 1)]

    assert best_lineup(2, options, {0: "c", 1: "a"}) == {0: "c", 1: "a"}
    assert best_lineup(2, options, {0: "b", 1: "c"}) == {0: "b", 1: "c"}


def test_a_player_who_already_starts_is_preferred_to_one_worth_the_same() -> None:
    # "new" must take slot 0, so "starter" has to leave it. He is worth what "bench" is.
    options = [
        option("bench", 10.0, 1),
        option("new", 15.0, 0),
        option("starter", 10.0, 0, 1),
        option("low", 5.0, 1),
    ]

    assert best_lineup(2, options, {0: "starter", 1: "low"}) == {0: "new", 1: "starter"}
    assert best_lineup(2, list(reversed(options)), {0: "starter", 1: "low"}) == {
        0: "new",
        1: "starter",
    }


def test_keeping_a_player_in_place_never_costs_points() -> None:
    options = [option("worse", 9.9, 0), option("better", 10.0, 0)]

    assert best_lineup(1, options, {0: "worse"}) == {0: "better"}


@pytest.mark.parametrize("seed", range(40))
def test_the_lineup_is_the_best_of_every_possible_one(seed: int) -> None:
    # Made-up rosters of different shapes: the points and the slots each player may fill
    # follow from the seed, so the test is the same on every run.
    slot_count = 2 + seed % 3
    options = [
        Option(
            f"p{index}",
            float((seed * 7 + index * 13) % 23) + index / 100,
            frozenset(slot for slot in range(slot_count) if (seed + index * 5 + slot * 3) % 3 != 0),
        )
        for index in range(3 + seed % 4)
    ]

    lineup = best_lineup(slot_count, options)

    assert len(set(lineup.values())) == len(lineup)
    by_id = {item.player_id: item for item in options}
    assert all(slot in by_id[player_id].slots for slot, player_id in lineup.items())
    assert total(lineup, options) == pytest.approx(brute_force(slot_count, options))
