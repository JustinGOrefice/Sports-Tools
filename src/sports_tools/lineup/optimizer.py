"""Fills starting slots to maximize expected points.

Choosing a lineup is an assignment problem: each slot takes at most one player, each player
fills at most one slot, and a flex slot competes with the position slots for the same
players. It is solved exactly with the Hungarian algorithm, so a flex or superflex slot
never ends up with a player who was worth more somewhere else.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# What filling a slot is worth beyond the player's points, so that a player expected to
# score nothing is still preferred to an empty slot. Far smaller than any real difference
# between two projections.
FILL_BONUS = 1e-4

# What starting a player who already starts is worth, in whichever slot, so that a starter
# is never swapped for a bench player worth the same.
STAY_BONUS = 1e-6

# What leaving a starter in the slot he is in is worth on top of that, so that lineups with
# the same starters are settled in favour of the one that moves the fewest of them between
# slots. Small enough that every slot's bonus together is worth less than one `STAY_BONUS`.
KEEP_BONUS = 1e-8

# The cost of a pairing that is not allowed. Large enough that an empty slot always wins.
_FORBIDDEN = 1e9


@dataclass(frozen=True)
class Option:
    """A player who may start, the points he is worth and the slots he may fill."""

    player_id: str
    points: float
    # Indexes into the lineup's slots.
    slots: frozenset[int]


def best_lineup(
    slot_count: int, options: Sequence[Option], keep: Mapping[int, str] | None = None
) -> dict[int, str]:
    """The player for each slot, by slot index, that gives the most points in total.

    A slot nobody can fill is left out of the result. `keep` gives the player who is in
    each slot now. When two lineups are worth the same, the one that keeps more of those
    players starting is chosen, and then the one that leaves more of them in their slots.
    """
    if slot_count == 0 or not options:
        return {}
    keep = keep or {}
    starting = frozenset(keep.values())
    costs = [
        # One spare column for each slot stands for leaving it empty.
        [_cost(option, slot, keep, starting) for option in options] + [0.0] * slot_count
        for slot in range(slot_count)
    ]
    columns = _assign(costs)
    return {
        slot: options[column].player_id
        for slot, column in enumerate(columns)
        if column < len(options)
    }


def _cost(option: Option, slot: int, keep: Mapping[int, str], starting: frozenset[str]) -> float:
    if slot not in option.slots:
        return _FORBIDDEN
    bonus = FILL_BONUS
    if option.player_id in starting:
        bonus += STAY_BONUS
    if keep.get(slot) == option.player_id:
        bonus += KEEP_BONUS
    return -(option.points + bonus)


def _assign(costs: Sequence[Sequence[float]]) -> list[int]:
    """The column for each row that gives the lowest total cost.

    The Hungarian algorithm, in the form that adds one row at a time and repairs the
    assignment along the cheapest augmenting path. It needs at least as many columns as
    rows. Rows and columns are numbered from 1 inside, with 0 standing for "none".
    """
    rows, columns = len(costs), len(costs[0])
    row_potential = [0.0] * (rows + 1)
    column_potential = [0.0] * (columns + 1)
    # The row assigned to each column, and the column before it on the augmenting path.
    row_of = [0] * (columns + 1)
    for row in range(1, rows + 1):
        row_of[0] = row
        previous = _cheapest_path(costs, row_of, row_potential, column_potential)
        column = previous.pop()
        while column:
            before = previous[column]
            row_of[column] = row_of[before]
            column = before
    assigned = [0] * rows
    for column in range(1, columns + 1):
        if row_of[column]:
            assigned[row_of[column] - 1] = column - 1
    return assigned


def _cheapest_path(
    costs: Sequence[Sequence[float]],
    row_of: Sequence[int],
    row_potential: list[float],
    column_potential: list[float],
) -> list[int]:
    """Search from the new row, in column 0, to a free column, updating the potentials.

    Returns the column before each column on the path, with the free column appended.
    """
    columns = len(column_potential) - 1
    slack = [math.inf] * (columns + 1)
    previous = [0] * (columns + 1)
    visited = [False] * (columns + 1)
    column = 0
    while True:
        visited[column] = True
        row = row_of[column]
        step, nearest = math.inf, 0
        for other in range(1, columns + 1):
            if visited[other]:
                continue
            reduced = costs[row - 1][other - 1] - row_potential[row] - column_potential[other]
            if reduced < slack[other]:
                slack[other], previous[other] = reduced, column
            if slack[other] < step:
                step, nearest = slack[other], other
        for other in range(columns + 1):
            if visited[other]:
                row_potential[row_of[other]] += step
                column_potential[other] -= step
            else:
                slack[other] -= step
        column = nearest
        if row_of[column] == 0:
            return [*previous, column]
