"""Two projection sources scored on the same past weeks, side by side.

The roadmap keeps a new projection model only if it beats the source it would replace in
the backtest. This is that test. Both sources project every replayed week from only what
was known before it, and they are scored on the same players, so the difference between
them is not blurred by who each one happened to be graded on.

Two things are compared. The first is how close the projections came, for every player
either source rated worth starting. The second is what the projections are for: each week
is dealt into made-up teams, each source picks its starters from the same roster, and the
points the two lineups went on to score are set against each other.

Each margin treats a week as one unit, like the rest of the backtest, because one unusual
week moves every player in it. A difference inside its margin is what chance alone does.
"""

import math
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sports_tools.backtest.leagues import deal, playable_slots
from sports_tools.backtest.models import GradedPlayer, WeekReplay
from sports_tools.backtest.report import NOTES, Setup, join
from sports_tools.backtest.scores import ALL_POSITIONS, _weekly_margin
from sports_tools.lineup.optimizer import Option, best_lineup
from sports_tools.projections.model import FITTED_SEASONS
from sports_tools.projections.models import POSITIONS
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.projections.sources import DESCRIPTIONS, MODEL
from sports_tools.sleeper.models import RosterSlots

TITLE = "Backtest of two projection sources, side by side"


@dataclass(frozen=True)
class PairedPlayer:
    """One player in one past week: what each source projected, and what he scored."""

    season: int
    week: int
    player_id: str
    position: str
    first: float
    second: float
    actual: float

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)


def pair(first: Iterable[WeekReplay], second: Iterable[WeekReplay]) -> list[PairedPlayer]:
    """Every player both sources projected for the same week, oldest week first."""
    other = {
        (player.season, player.week, player.player_id): player
        for week in second
        for player in week.players
    }
    pairs = []
    for week in first:
        for player in week.players:
            match = other.get((player.season, player.week, player.player_id))
            if match is not None:
                pairs.append(
                    PairedPlayer(
                        player.season,
                        player.week,
                        player.player_id,
                        player.position,
                        player.projected,
                        match.projected,
                        player.actual,
                    )
                )
    return pairs


@dataclass(frozen=True)
class Difference:
    """How much higher the second source's figure is than the first's."""

    value: float
    # The 95% margin of error on it, by week. None with too few weeks.
    margin: float | None

    @property
    def shown(self) -> bool:
        """Whether the difference is more than chance alone would do."""
        return self.margin is not None and abs(self.value) > self.margin


def _difference(
    items: Sequence[tuple[tuple[int, int], float, float]], scale: float = 1.0
) -> Difference:
    """The second figure's average less the first's, each item with the week it is from.

    `scale` turns the difference and its margin into other units.
    """
    count = len(items)
    value = sum(second - first for _, first, second in items) / count
    margin = _weekly_margin(
        ((when, second - first - value) for when, first, second in items), count
    )
    return Difference(value * scale, None if margin is None else margin * scale)


@dataclass(frozen=True)
class SourceScore:
    """How close one source's projections came to the results."""

    # The root mean square of the misses, and the average size of a miss.
    typical_miss: float
    average_miss: float
    # How much more the players scored than projected, on average.
    bias: float


def _score(misses: Sequence[float]) -> SourceScore:
    count = len(misses)
    return SourceScore(
        typical_miss=math.sqrt(sum(miss * miss for miss in misses) / count),
        average_miss=sum(abs(miss) for miss in misses) / count,
        bias=sum(misses) / count,
    )


@dataclass(frozen=True)
class PositionComparison:
    """The two sources on the same players of one position."""

    position: str
    players: int
    first: SourceScore
    second: SourceScore
    # The second source's typical and average miss less the first's. Below 0 it was closer.
    typical: Difference
    average: Difference


def _compare(position: str, players: Sequence[PairedPlayer]) -> PositionComparison:
    first = _score([player.actual - player.first for player in players])
    second = _score([player.actual - player.second for player in players])
    squares = [
        (player.when, (player.actual - player.first) ** 2, (player.actual - player.second) ** 2)
        for player in players
    ]
    sizes = [
        (player.when, abs(player.actual - player.first), abs(player.actual - player.second))
        for player in players
    ]
    # The difference between two root mean squares is the difference between the mean
    # squares over the sum of the roots, so the margin is put in points the same way.
    roots = first.typical_miss + second.typical_miss
    return PositionComparison(
        position=position,
        players=len(players),
        first=first,
        second=second,
        typical=_difference(squares, 1.0 / roots if roots else 0.0),
        average=_difference(sizes),
    )


def compare_accuracy(
    pairs: Iterable[PairedPlayer], min_points: float = 0.0
) -> list[PositionComparison]:
    """The two sources for each position, then for all of them together.

    Only players that either source projected for `min_points` or more count: a player
    one source rates worth starting is a call the other has to get right too. Empty when
    no player qualifies.
    """
    by_position: dict[str, list[PairedPlayer]] = defaultdict(list)
    for player in pairs:
        if max(player.first, player.second) >= min_points:
            by_position[player.position].append(player)
    if not by_position:
        return []
    order = sorted(
        by_position,
        key=lambda name: (POSITIONS.index(name) if name in POSITIONS else len(POSITIONS), name),
    )
    everyone = [player for group in by_position.values() for player in group]
    return [
        *(_compare(position, by_position[position]) for position in order),
        _compare(ALL_POSITIONS, everyone),
    ]


@dataclass(frozen=True)
class LineupComparison:
    """The lineups each source picked from the same made-up rosters."""

    lineups: int
    # The points a lineup went on to score, on average, as each source picked it.
    first: float
    second: float
    # The second source's points less the first's. Above 0 its lineups scored more.
    difference: Difference
    # The same average for the best lineup there was, picked with the results in hand.
    best: float
    # The share of rosters where the two sources picked different starters.
    differed: float


def _starters(
    roster: Sequence[PairedPlayer], slots: Sequence[str], points: Callable[[PairedPlayer], float]
) -> frozenset[str]:
    """The players who start when the lineup is picked to maximize `points`."""
    options = [
        Option(
            player.player_id,
            points(player),
            frozenset(
                index
                for index, slot in enumerate(slots)
                if player.position in RosterSlots.eligible_positions(slot)
            ),
        )
        for player in roster
    ]
    return frozenset(best_lineup(len(slots), options).values())


def _rosters(
    players: Sequence[PairedPlayer], slots: RosterSlots, teams: int, rng: random.Random
) -> list[list[PairedPlayer]]:
    """One made-up league: the players the two sources together rate best, dealt at random.

    A player is ranked by the average of the two projections, so that neither source
    chooses who is on the rosters.
    """
    by_id = {player.player_id: player for player in players}
    stand_ins = [
        GradedPlayer(
            season=player.season,
            week=player.week,
            player_id=player.player_id,
            position=player.position,
            team="",
            opponent="",
            projected=(player.first + player.second) / 2.0,
            spread=0.0,
            actual=player.actual,
        )
        for player in players
    ]
    return [
        [by_id[player.player_id] for player in roster]
        for roster in deal(stand_ins, slots, teams, rng)
    ]


def compare_lineups(
    pairs: Iterable[PairedPlayer], setup: Setup, *, teams: int, leagues: int, seed: int
) -> LineupComparison | None:
    """What each source's lineups scored across `leagues` made-up leagues in each week.

    None when no lineup could be picked.
    """
    by_week: dict[tuple[int, int], list[PairedPlayer]] = defaultdict(list)
    for player in pairs:
        by_week[player.when].append(player)
    starting = playable_slots(setup.slots)
    scored: list[tuple[tuple[int, int], float, float]] = []
    best = 0.0
    differed = 0
    for when, players in sorted(by_week.items()):
        for league in range(leagues):
            # Not for security: the seed only makes the made-up leagues repeatable.
            rng = random.Random(f"{seed}:{when[0]}:{when[1]}:{league}")  # noqa: S311
            for roster in _rosters(players, setup.slots, teams, rng):
                actual = {player.player_id: player.actual for player in roster}
                picks = [
                    _starters(roster, starting, lambda player: player.first),
                    _starters(roster, starting, lambda player: player.second),
                    _starters(roster, starting, lambda player: player.actual),
                ]
                first, second, ideal = (
                    sum(actual[player_id] for player_id in pick) for pick in picks
                )
                scored.append((when, first, second))
                best += ideal
                differed += picks[0] != picks[1]
    if not scored:
        return None
    count = len(scored)
    return LineupComparison(
        lineups=count,
        first=sum(first for _, first, _ in scored) / count,
        second=sum(second for _, _, second in scored) / count,
        difference=_difference(scored),
        best=best / count,
        differed=differed / count,
    )


class Outcome(StrEnum):
    AHEAD = "ahead"
    BEHIND = "behind"
    NOT_SHOWN = "not shown"


def outcome(overall: PositionComparison | None, lineups: LineupComparison | None) -> Outcome:
    """Whether the second source beat the first, by the roadmap's test.

    It is ahead when its projections were closer by more than the margin and its lineups
    did not score fewer points by more than theirs, and behind the other way round.
    Anything else is not shown either way.
    """
    if overall is None:
        return Outcome.NOT_SHOWN
    closer = overall.typical.shown and overall.typical.value < 0
    further = overall.typical.shown and overall.typical.value > 0
    fewer = lineups is not None and lineups.difference.shown and lineups.difference.value < 0
    more = lineups is not None and lineups.difference.shown and lineups.difference.value > 0
    if closer and not fewer:
        return Outcome.AHEAD
    if further and not more:
        return Outcome.BEHIND
    return Outcome.NOT_SHOWN


@dataclass(frozen=True)
class Comparison:
    generated: datetime
    setup: Setup
    # The names of the two sources, as `projections/sources.py` has them.
    first: str
    second: str
    weeks: int
    # How many projections both sources made, of the same player in the same week.
    players: int
    accuracy: Sequence[PositionComparison]
    lineups: LineupComparison | None

    @property
    def overall(self) -> PositionComparison | None:
        """Every position together. None when no player qualified."""
        return self.accuracy[-1] if self.accuracy else None

    @property
    def outcome(self) -> Outcome:
        return outcome(self.overall, self.lineups)


def build_comparison(
    first: Sequence[WeekReplay],
    second: Sequence[WeekReplay],
    setup: Setup,
    generated: datetime,
    names: tuple[str, str],
) -> Comparison:
    """Score two replays of the same weeks, made with two sources, against each other."""
    pairs = pair(first, second)
    return Comparison(
        generated=generated,
        setup=setup,
        first=names[0],
        second=names[1],
        weeks=len({player.when for player in pairs}),
        players=len(pairs),
        accuracy=compare_accuracy(pairs, setup.min_points),
        lineups=compare_lineups(
            pairs, setup, teams=setup.teams, leagues=setup.leagues, seed=setup.seed
        ),
    )


def _signed(difference: Difference, places: int = 2) -> str:
    """A difference with its sign, and its margin when there is one."""
    text = f"{round(difference.value, places) + 0.0:+.{places}f}"
    return text if difference.margin is None else f"{text} ± {difference.margin:.{places}f}"


def _closer(difference: Difference) -> str:
    """What a difference between two misses says about the second source."""
    if difference.margin is None:
        return "too few weeks to say"
    if not difference.value and not difference.margin:
        return "the same"
    if not difference.shown:
        return "no difference shown"
    return "closer" if difference.value < 0 else "further off"


def fitted_note(comparison: Comparison) -> str | None:
    """What to make of the replayed seasons when the model's settings were fitted on some.

    None when the model is not one of the two sources.
    """
    if MODEL not in (comparison.first, comparison.second):
        return None
    start, end = FITTED_SEASONS
    fitted = [str(season) for season in comparison.setup.seasons if start <= season <= end]
    opening = f"The model's settings were fitted on the {start} to {end} seasons"
    if not fitted:
        return f"{opening}, and on none of the seasons replayed here, so this is a fair test."
    return (
        f"{opening}, which include {join(fitted)} here. Those weeks flatter the model, "
        "because its settings were chosen to suit them: replay later seasons to grade it fairly."
    )


def verdict(comparison: Comparison) -> str:
    """The result of the roadmap's test, in a sentence."""
    first, second = comparison.first, comparison.second
    if comparison.overall is None:
        return "Result: no projection could be compared."
    if comparison.outcome is Outcome.AHEAD:
        return (
            f"Result: the {second} beat the {first}. Its projections were closer by more "
            "than the margin, and its lineups scored no fewer points."
        )
    if comparison.outcome is Outcome.BEHIND:
        return (
            f"Result: the {second} did not beat the {first}. Its projections were further "
            "off by more than the margin, and its lineups scored no more points."
        )
    return (
        f"Result: the {second} is not shown to beat the {first}. The differences are "
        "inside their margins, or the projections and the lineups point opposite ways."
    )


def _name(source: str) -> str:
    """A source's name as a column heading."""
    return f"{source[:9]:>10}"


def _typical_lines(comparison: Comparison) -> list[str]:
    first, second = comparison.first, comparison.second
    floor = comparison.setup.min_points
    who = f", for players either source projected for {floor:g} points or more" if floor else ""
    lines = [
        f"Typical miss{who}",
        f"  {'Pos':<5}{'Players':>8}{_name(first)}{_name(second)}  {'Difference':<16}"
        f"The {second} was",
    ]
    lines += [
        f"  {row.position:<5}{row.players:>8,}"
        f"{row.first.typical_miss:>10.2f}{row.second.typical_miss:>10.2f}  "
        f"{_signed(row.typical):<16}{_closer(row.typical)}"
        for row in comparison.accuracy
    ]
    return lines


def _average_lines(comparison: Comparison) -> list[str]:
    first, second = comparison.first, comparison.second
    lines = [
        "Average miss and bias, for the same players",
        f"  {'':<5}{'Average miss':<38}Bias",
        f"  {'Pos':<5}{_name(first)}{_name(second)}  {'Difference':<16}"
        f"{_name(first)}{_name(second)}",
    ]
    lines += [
        f"  {row.position:<5}"
        f"{row.first.average_miss:>10.2f}{row.second.average_miss:>10.2f}  "
        f"{_signed(row.average):<16}{row.first.bias:>+10.2f}{row.second.bias:>+10.2f}"
        for row in comparison.accuracy
    ]
    return lines


def _lineup_lines(comparison: Comparison, lineups: LineupComparison) -> list[str]:
    setup = comparison.setup
    slots = ", ".join(setup.slots.starting)
    difference = lineups.difference
    if difference.margin is None:
        reading = "over too few weeks to say whether that is chance"
    elif not difference.shown:
        reading = "which is inside the margin, so no difference is shown"
    else:
        reading = "which is more than the margin"
    return [
        f"Lineups: {lineups.lineups:,} picked by each source from the same made-up rosters",
        f"  Made-up leagues: {setup.leagues:,} a week, each of {setup.teams:,} teams starting "
        f"{slots} with a bench of {setup.slots.bench} (seed {setup.seed}).",
        f"  Points a lineup scored: the {comparison.first} {lineups.first:.2f}, "
        f"the {comparison.second} {lineups.second:.2f}. The difference is "
        f"{_signed(difference)}, {reading}.",
        f"  The best lineup there was, picked with the results in hand, scored {lineups.best:.2f}.",
        f"  The two sources picked different starters on {lineups.differed:.0%} of the rosters.",
    ]


def render_text(comparison: Comparison) -> str:
    """The comparison for the terminal."""
    setup = comparison.setup
    first, second = comparison.first, comparison.second
    seasons = join([str(season) for season in setup.seasons])
    start = f", from week {setup.first_week}" if setup.first_week > 1 else ""
    lines = [
        TITLE,
        f"Season{'' if len(setup.seasons) == 1 else 's'} {seasons}{start}: "
        f"{comparison.weeks:,} finished week{'' if comparison.weeks == 1 else 's'} replayed, "
        f"{comparison.players:,} projections made by both sources.",
        f"Scoring: {setup.scoring}.",
        f"First source: {DESCRIPTIONS.get(first, first)}.",
        f"Second source: {DESCRIPTIONS.get(second, second)}.",
        "",
    ]
    if comparison.accuracy:
        lines += [*_typical_lines(comparison), "", *_average_lines(comparison), ""]
    if comparison.lineups is not None:
        lines += [*_lineup_lines(comparison, comparison.lineups), ""]
    lines.append(verdict(comparison))
    differences = (
        "Both sources are scored on the same players in the same weeks. A difference is the "
        f"{second}'s figure less the {first}'s, so a miss below 0 is a closer projection "
        "and lineup points above 0 are a better lineup."
    )
    measures = (
        "Typical miss is the root mean square of the misses, average miss is the average "
        "size of one, and bias is how much more the players scored than projected."
    )
    rosters = (
        "The made-up rosters hold the players the two sources together rate best, dealt at "
        "random. Your own rosters are not used."
    )
    notes = [differences, measures, *NOTES[:3], rosters, NOTES[4]]
    fitted = fitted_note(comparison)
    if fitted is not None:
        notes.append(fitted)
    lines += ["", *notes, ATTRIBUTION]
    return "\n".join(lines)
