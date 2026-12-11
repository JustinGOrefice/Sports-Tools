"""The data the projections are built from: past games and the schedule.

Statistics are keyed by Sleeper's stat names (`pass_yd`, `rec`, `rush_td`), the same names a
league's scoring settings use, so a stat line can be scored under any league's rules.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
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
    # The share of his team's offensive snaps he was on the field for, from 0 to 1. None
    # when the snap counts do not list him for the game.
    snap_share: float | None = None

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
