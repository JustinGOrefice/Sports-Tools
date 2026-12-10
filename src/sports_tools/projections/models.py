"""The data the projections are built from, and the projections themselves.

Statistics are keyed by Sleeper's stat names (`pass_yd`, `rec`, `rush_td`), the same names a
league's scoring settings use, so a stat line can be scored under any league's rules.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

# The positions the projections cover. Team defences and individual defenders are not yet.
POSITIONS = ("QB", "RB", "WR", "TE", "K")


@dataclass(frozen=True)
class GameLog:
    """What one player did in one game."""

    season: int
    week: int
    team: str
    opponent: str
    stats: Mapping[str, float]

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)


@dataclass(frozen=True)
class Game:
    season: int
    week: int
    home: str
    away: str
    kickoff: datetime | None = None
    # The points the betting lines expect each team to score.
    home_implied: float | None = None
    away_implied: float | None = None
    played: bool = False

    def opponent_of(self, team: str) -> str:
        return self.away if team == self.home else self.home

    def implied_for(self, team: str) -> float | None:
        return self.home_implied if team == self.home else self.away_implied


class Schedule:
    """Every game, looked up by season, week and team."""

    def __init__(self, games: Iterable[Game]) -> None:
        self.games = tuple(games)
        self._by_team = {
            (game.season, game.week, team): game
            for game in self.games
            for team in (game.home, game.away)
        }

    def game_for(self, season: int, week: int, team: str | None) -> Game | None:
        """The team's game that week. None on a bye, or for a player without a team."""
        return self._by_team.get((season, week, team)) if team else None

    def has_games(self, season: int, week: int) -> bool:
        return any(game.season == season and game.week == week for game in self.games)


@dataclass(frozen=True)
class Dataset:
    """Past game logs by Sleeper player id, oldest first, and the schedule."""

    logs: Mapping[str, Sequence[GameLog]]
    positions: Mapping[str, str]
    schedule: Schedule
    # Players with statistics that could not be matched to a Sleeper id.
    unmatched: int = 0


@dataclass(frozen=True)
class Projection:
    """A player's expected stat line for one game."""

    player_id: str
    position: str
    stats: Mapping[str, float]
    # How many past games the projection rests on.
    games: int
    opponent: str | None = None
    # The multiplier applied for the points the betting lines expect from the team.
    matchup: float = 1.0
    notes: tuple[str, ...] = field(default=())
