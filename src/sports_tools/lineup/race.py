"""The chance each team makes its league's playoffs, from the regular season's games left.

The standings rank teams by record, then by points scored, as Sleeper seeds its bracket.
The games still to play decide the records, and every point scored in them counts towards
the points that break a tie. A team's score in a week is treated as the chance to win a
matchup treats it (`matchup.py`): normal around the sum of its starters' projections, with
a spread from theirs. Two teams that play each other have their scores linked by the
players they share an NFL game with.

The points that break a tie leave no exact sum to work out, so the season is played out
many times over, from a fixed seed so that the same standings and lineups give the same
chances. A simulation cannot tell a sure thing from a near one, so a team is only ever
shown as certain to make the playoffs or to miss them when its wins alone settle it.
"""

import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sports_tools.lineup.playoffs import Duel, title_odds
from sports_tools.sleeper.models import BracketMatch

# How many times the rest of the season is played out. A chance near one half is then
# within about one percentage point, nineteen times in twenty.
RUNS = 20_000
SEED = 20261211

# How close to 0 or 1 a chance from the simulation may come. It keeps a team that no run
# put in, or none left out, from being shown as settled when its wins do not settle it.
UNSETTLED = 1e-12


@dataclass(frozen=True)
class Record:
    """A team's place in the standings: its games so far and the points it has scored."""

    wins: int
    losses: int
    ties: int
    points: float

    @property
    def won(self) -> float:
        """The wins, with a tie as half of one. It ranks a team as a win percentage does."""
        return self.wins + self.ties / 2

    @property
    def text(self) -> str:
        """As Sleeper writes a record: "8-5", or "8-4-1" with a tie."""
        text = f"{self.wins}-{self.losses}"
        return f"{text}-{self.ties}" if self.ties else text


@dataclass(frozen=True)
class Score:
    """A team's score in one week: normal around `points`, with `spread` its standard deviation."""

    points: float
    spread: float


@dataclass(frozen=True)
class Game:
    """Two teams that play each other, by roster id."""

    first: int
    second: int
    # How far the two scores move together, from players in the same NFL game.
    covariance: float = 0.0


@dataclass(frozen=True)
class RaceWeek:
    """One week still to play in the regular season."""

    week: int
    # Every team's score that week, by roster id.
    scores: Mapping[int, Score]
    games: Sequence[Game]
    # Whether each team also plays the league's median score: a win for the top half.
    median: bool = False


@dataclass(frozen=True)
class RaceOdds:
    """Each team's chance to make the playoffs, and to have a first-round bye."""

    made: Mapping[int, float]
    # Empty when the bracket has no byes.
    bye: Mapping[int, float]
    # Each order the playoff teams may finish in, best seed first, with the share of the
    # runs that end in it.
    seedings: Mapping[tuple[int, ...], float] = field(default_factory=dict)


@dataclass(frozen=True)
class SeededTitle:
    """The chance to reach the final and to win the title, over the seedings to come."""

    final: Mapping[int, float]
    title: Mapping[int, float]

    def contenders(self) -> list[int]:
        """The teams that can still win the title, the likeliest first."""
        teams = [team for team, chance in self.title.items() if chance > 0]
        return sorted(teams, key=lambda team: (-self.title[team], -self.final[team], team))


def seeds(records: Mapping[int, Record]) -> list[int]:
    """The teams in seed order: the best record first, then the most points scored.

    Two teams level on both are put in roster order, which only matters with no games left.
    """
    return sorted(records, key=lambda team: (-records[team].won, -records[team].points, team))


def games_left(team: int, weeks: Sequence[RaceWeek]) -> int:
    """How many results a team still has to come, its games against the median included."""
    played = sum(1 for week in weeks for game in week.games if team in (game.first, game.second))
    return played + sum(1 for week in weeks if week.median)


def settled(
    records: Mapping[int, Record], weeks: Sequence[RaceWeek], places: int
) -> dict[int, bool]:
    """The teams whose wins alone settle whether they finish in the top `places`.

    A team is sure of a place when fewer than `places` others can reach its wins, and sure
    to miss one when at least `places` others already have more than it can reach.
    """
    least = {team: record.won for team, record in records.items()}
    most = {team: least[team] + games_left(team, weeks) for team in records}
    found: dict[int, bool] = {}
    for team in records:
        catch = sum(1 for other in records if other != team and most[other] >= least[team])
        ahead = sum(1 for other in records if other != team and least[other] > most[team])
        if catch < places:
            found[team] = True
        elif ahead >= places:
            found[team] = False
    return found


def _scores(week: RaceWeek, rng: random.Random) -> dict[int, float]:
    """One draw of every team's score in a week, with each game's two scores linked."""
    draws = {team: rng.gauss() for team in week.scores}
    for game in week.games:
        first, second = week.scores[game.first], week.scores[game.second]
        if first.spread > 0 and second.spread > 0 and game.covariance:
            link = min(max(game.covariance / (first.spread * second.spread), -1.0), 1.0)
            own = draws[game.second]
            draws[game.second] = link * draws[game.first] + math.sqrt(1 - link * link) * own
    return {team: score.points + score.spread * draws[team] for team, score in week.scores.items()}


def _play(
    week: RaceWeek, rng: random.Random, won: dict[int, float], points: dict[int, float]
) -> None:
    """Play one week: add each team's wins and points to the running totals."""
    scored = _scores(week, rng)
    for game in week.games:
        first, second = scored[game.first], scored[game.second]
        won[game.first] += 1.0 if first > second else 0.5 if first == second else 0.0
        won[game.second] += 1.0 if second > first else 0.5 if first == second else 0.0
    if week.median:
        ranked = sorted(scored, key=lambda team: -scored[team])
        for team in ranked[: len(ranked) // 2]:
            won[team] += 1.0
    for team, score in scored.items():
        points[team] += score


def _chances(
    counts: Counter[int], runs: int, sure: Mapping[int, bool], teams: Sequence[int]
) -> dict[int, float]:
    """Each team's share of the runs, settled only where the wins settle it."""
    chances = {}
    for team in teams:
        if team in sure:
            chances[team] = 1.0 if sure[team] else 0.0
        else:
            chances[team] = min(max(counts[team] / runs, UNSETTLED), 1.0 - UNSETTLED)
    return chances


def race_odds(
    records: Mapping[int, Record],
    weeks: Sequence[RaceWeek],
    spots: int,
    byes: int = 0,
    *,
    runs: int = RUNS,
) -> RaceOdds:
    """Each team's chance to finish in the top `spots`, and in the top `byes`."""
    # The draws only need to be repeatable, not unpredictable.
    rng = random.Random(SEED)  # noqa: S311 - a simulation, not a secret
    made: Counter[int] = Counter()
    bye: Counter[int] = Counter()
    seedings: Counter[tuple[int, ...]] = Counter()
    for _ in range(runs):
        won = {team: record.won for team, record in records.items()}
        points = {team: record.points for team, record in records.items()}
        for week in weeks:
            _play(week, rng, won, points)
        order = sorted(records, key=lambda team: (-won[team], -points[team], team))
        made.update(order[:spots])
        bye.update(order[:byes])
        seedings[tuple(order[:spots])] += 1
    teams = list(records)
    return RaceOdds(
        _chances(made, runs, settled(records, weeks, spots), teams),
        _chances(bye, runs, settled(records, weeks, byes), teams) if byes else {},
        {seeding: count / runs for seeding, count in seedings.items()},
    )


def seeded_in_order(bracket: Sequence[BracketMatch], order: Sequence[int]) -> bool:
    """Whether the bracket pairs its teams as a bracket seeded in this order does.

    In the first round the seeds of each pair add up to the same number, as 3 and 6 do with
    4 and 5. A team with a bye meets the winner of the pair whose better seed adds up with
    its own to the same number too: the first seed meets the winner of 4 and 5.
    """
    seed = {team: index for index, team in enumerate(order)}
    first = {match.number: match.teams for match in bracket if match.round_number == 1}
    pairs = [teams for teams in first.values() if len(teams) == 2]  # noqa: PLR2004 - a pair
    meets = set()
    for match in bracket:
        source = match.team2_from or match.team1_from
        # A second-round match with one team set: a bye, waiting for a first-round winner.
        if match.round_number != 2 or len(match.teams) != 1 or source is None:  # noqa: PLR2004 - round 2
            continue
        fed = first.get(source.winner) if source.winner is not None else None
        if fed:
            meets.add(seed[match.teams[0]] + min(seed[team] for team in fed))
    sums = {seed[one] + seed[other] for one, other in pairs}
    return len(sums) <= 1 and len(meets) <= 1


def reseed(
    path: Sequence[BracketMatch], slots: Mapping[int, int], seeding: Sequence[int]
) -> list[BracketMatch]:
    """The matches on the way to the title, with each place filled from another seeding.

    `slots` gives each team the bracket holds now its seed, counted from 0, so its place
    goes to the team with that seed in `seeding`.
    """

    def place(team: int | None) -> int | None:
        return None if team is None else seeding[slots[team]]

    return [
        match.model_copy(update={"team1": place(match.team1), "team2": place(match.team2)})
        for match in path
    ]


def seeded_title(
    path: Sequence[BracketMatch],
    slots: Mapping[int, int],
    odds: RaceOdds,
    weeks: Mapping[int, tuple[int, ...]],
    duel: Duel,
) -> SeededTitle:
    """The chance to reach the final and to win the title, over every seeding to come.

    Through each seeding the chance is exact, as `title_odds` works it out, and each counts
    by the share of the runs that end in it. A team whose wins leave it out of the playoffs
    has no chance; any other is kept off 0 and 1, as its chance to make them is.
    """
    final = dict.fromkeys(odds.made, 0.0)
    title = dict.fromkeys(odds.made, 0.0)
    for seeding, share in odds.seedings.items():
        found = title_odds(reseed(path, slots, seeding), weeks, duel)
        for team in seeding:
            final[team] += share * found.reach_final(team)
            title[team] += share * found.title(team)
    return SeededTitle(
        {team: _unsettled(final[team], made) for team, made in odds.made.items()},
        {team: _unsettled(title[team], made) for team, made in odds.made.items()},
    )


def _unsettled(chance: float, made: float) -> float:
    """A chance on the way to the title, settled only for a team its wins leave out."""
    if made == 0.0:
        return 0.0
    return min(max(chance, UNSETTLED), 1.0 - UNSETTLED)
