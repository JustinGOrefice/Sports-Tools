"""What a replay of past weeks produces: projections and calls, each with its result."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GradedPlayer:
    """One player's projection for a past week, and what he then scored."""

    season: int
    week: int
    player_id: str
    position: str
    team: str
    opponent: str
    # The expected points and the spread around them, as the tool would have shown them.
    projected: float
    spread: float
    # The points he scored.
    actual: float
    # How many past games the projection rested on.
    games: int = 0

    @property
    def miss(self) -> float:
        return self.actual - self.projected

    def same_game(self, other: GradedPlayer) -> bool:
        """Whether the two played in the same game that week, on either side."""
        return self.team in (other.team, other.opponent)


@dataclass(frozen=True)
class WeekReplay:
    """Every player projected for one past week who then played in it."""

    season: int
    week: int
    players: tuple[GradedPlayer, ...]


@dataclass(frozen=True)
class GradedCall:
    """One start/sit call the lineup engine would have made, and whether it was right."""

    season: int
    week: int
    slot: str
    # The starter's position.
    position: str
    # The stated probability that the starter outscores the alternative.
    confidence: float
    # The starter's projected points less the alternative's.
    gap: float
    # The two spreads combined, which is one standard deviation around `gap`.
    spread: float
    # 1 when the starter scored more, 0 when the alternative did, and 0.5 for a tie.
    outcome: float
    # Whether the two players were in the same game.
    same_game: bool = False
    # How far each player's score was from his projection: the starter's, then the
    # alternative's.
    starter_miss: float = 0.0
    other_miss: float = 0.0

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)


@dataclass(frozen=True)
class GradedPair:
    """Two players in the same game who could have met in one start/sit call."""

    season: int
    week: int
    # How far each player's score was from his projection, as a multiple of his spread.
    first: float
    second: float
    # Whether the two were on the same team. They were opponents when not.
    teammates: bool

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)
