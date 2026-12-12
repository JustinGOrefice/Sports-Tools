"""The chance to win a league's championship, through its playoff bracket.

Sleeper's winners bracket lists each playoff match: its round, its two teams or the
matches whose winners fill it, and its winner once it is decided. It also holds the games
for third and fifth place, whose teams come from losers. The title game is the last match
a team reaches by winning every match before it.

A round lasts one week or two, by the league's settings, and a match goes to the team that
scores more over the round. A team's score in a week is treated as the chance to win a
matchup treats it (`matchup.py`): the sum of its starters' scores, each normal around his
projection, with two players in one game linked. The weeks are independent of each other,
so a round over two weeks adds them, and so are the rounds. With that, the chance to win
the title is exact without a simulation: the chance that a team reaches a match, times the
chance that it beats each team that may meet it there, weighted by the chance that team
does.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from sports_tools.lineup.confidence import chance_to_outscore
from sports_tools.lineup.matchup import Basis, Entry, Side, gap
from sports_tools.sleeper.models import TWO_WEEK_FINAL, TWO_WEEK_ROUNDS, BracketMatch

# The chance that the first team outscores the second over a round's weeks: the weeks,
# then the two teams' roster ids.
Duel = Callable[[tuple[int, ...], int, int], float]

# How close to 0 or 1 a round's chance may come while points are still to be scored. A team
# far behind has a chance too small for a float, but it is not out until the games are over.
UNDECIDED = 1e-12


def round_weeks(start: int, round_type: int | None, rounds: int) -> dict[int, tuple[int, ...]]:
    """The weeks each round is played in, from the league's first week of playoffs."""
    weeks: dict[int, tuple[int, ...]] = {}
    week = start
    for number in range(1, rounds + 1):
        final = number == rounds
        length = (
            2 if round_type == TWO_WEEK_ROUNDS or (round_type == TWO_WEEK_FINAL and final) else 1
        )
        weeks[number] = tuple(range(week, week + length))
        week += length
    return weeks


def title_path(bracket: Sequence[BracketMatch]) -> list[BracketMatch]:
    """The matches a team reaches by winning, in the order they are played.

    The last of them is the title game. The games for third and fifth place, and any other
    match a team reaches by losing, are left out.
    """
    path: dict[int, BracketMatch] = {}
    for match in sorted(bracket, key=lambda found: (found.round_number, found.number)):
        sources = [source for source in (match.team1_from, match.team2_from) if source]
        if all(source.loser is None and source.winner in path for source in sources):
            path[match.number] = match
    return list(path.values())


@dataclass(frozen=True)
class MatchOdds:
    """A match on the way to the title, with the chance each team plays in it and wins it."""

    match: BracketMatch
    weeks: tuple[int, ...]
    # The chance each team plays on each side of the match, and the chance each wins it.
    sides: tuple[Mapping[int, float], Mapping[int, float]]
    winning: Mapping[int, float]

    @property
    def decided(self) -> bool:
        return self.match.winner is not None

    @property
    def playing(self) -> dict[int, float]:
        first, second = self.sides
        return {**first, **second}

    def chance(self, team: int) -> float | None:
        """The chance a team wins the match if it plays in it. None when it cannot be there."""
        playing = self.playing.get(team, 0.0)
        return self.winning.get(team, 0.0) / playing if playing > 0 else None

    def opponents(self, team: int) -> dict[int, float]:
        """Who may meet a team in the match, each with the chance of being there."""
        first, second = self.sides
        if team in first:
            return dict(second)
        return dict(first) if team in second else {}


@dataclass(frozen=True)
class TitleOdds:
    """The matches on the way to the title, in the order they are played."""

    matches: tuple[MatchOdds, ...]

    @property
    def final(self) -> MatchOdds:
        return self.matches[-1]

    def title(self, team: int) -> float:
        return self.final.winning.get(team, 0.0)

    def reach_final(self, team: int) -> float:
        return self.final.playing.get(team, 0.0)

    def alive(self, team: int) -> bool:
        """Whether a team can still win the title."""
        return not self.final.decided and self.reach_final(team) > 0

    def next_match(self, team: int) -> MatchOdds | None:
        """The first match still to be decided that a team may play in."""
        return next(
            (odds for odds in self.matches if not odds.decided and odds.playing.get(team, 0) > 0),
            None,
        )

    def contenders(self) -> list[int]:
        """The teams that can still win the title, the likeliest first."""
        teams = [team for team in self.final.playing if self.alive(team)]
        return sorted(teams, key=lambda team: (-self.title(team), -self.reach_final(team), team))


def _side(team: int | None, source: int | None, found: Mapping[int, MatchOdds]) -> dict[int, float]:
    """Who plays on one side of a match, each with the chance of being there."""
    if team is not None:
        return {team: 1.0}
    if source is not None and source in found:
        return dict(found[source].winning)
    return {}


def _winning(
    weeks: tuple[int, ...], first: Mapping[int, float], second: Mapping[int, float], duel: Duel
) -> dict[int, float]:
    """The chance each team wins a match that is still to be decided."""
    if not first or not second:
        # A side with nobody to fill it is a bye: the team on the other side goes through.
        return {**first, **second}
    winning = dict.fromkeys([*first, *second], 0.0)
    for one, there in first.items():
        for other, also in second.items():
            chance = duel(weeks, one, other)
            winning[one] += there * also * chance
            winning[other] += there * also * (1.0 - chance)
    return winning


def title_odds(
    path: Sequence[BracketMatch], weeks: Mapping[int, tuple[int, ...]], duel: Duel
) -> TitleOdds:
    """The chance each team plays in and wins each match on the way to the title.

    `path` is the bracket's matches as `title_path` gives them, which must hold at least the
    title game, and `weeks` gives each round's weeks.
    """
    found: dict[int, MatchOdds] = {}
    for match in path:
        played = weeks.get(match.round_number, ())
        first = _side(match.team1, match.team1_from.winner if match.team1_from else None, found)
        second = _side(match.team2, match.team2_from.winner if match.team2_from else None, found)
        if match.winner is not None:
            winning = {match.winner: 1.0}
        else:
            winning = _winning(played, first, second, duel)
        found[match.number] = MatchOdds(match, played, (first, second), winning)
    return TitleOdds(tuple(found.values()))


def scored(team_name: str, points: float) -> Side:
    """A team's week once its games are over: Sleeper's points, with nothing left to chance."""
    return Side(team_name, (Entry("", None, Basis.SCORED, points, so_far=points),))


def round_chance(weeks: Sequence[tuple[Side, Side]]) -> float:
    """The chance the first team outscores the second over a round, from each week's teams.

    It is 0 or 1 only once every game is over, so a certain chance means a decided round.
    """
    expected = variance = 0.0
    for first, second in weeks:
        week_gap, week_variance = gap(first, second)
        expected += week_gap
        variance += week_variance
    chance = chance_to_outscore(expected, math.sqrt(variance), 0.0, 0.0)
    if variance > 0:
        return min(max(chance, UNDECIDED), 1.0 - UNDECIDED)
    return chance
