"""Each player's outlook for a week under one league's scoring rules."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from sports_tools.projections.base import PointsProjection, ProjectionSource
from sports_tools.projections.baseline import Baseline, BaselineConfig
from sports_tools.projections.models import Dataset
from sports_tools.projections.scoring import score
from sports_tools.projections.spread import SpreadModel, backtest, backtest_weeks
from sports_tools.sleeper.models import League, Player, ScoringSettings


@dataclass(frozen=True)
class PlayerOutlook:
    player_id: str
    name: str
    position: str | None = None
    team: str | None = None
    injury_status: str | None = None
    # The expected fantasy points if the player plays. None when there is no projection.
    points: float | None = None
    # One standard deviation around `points`: the typical miss for projections like it.
    spread: float | None = None
    opponent: str | None = None
    home: bool | None = None
    kickoff: datetime | None = None
    # How many past games the projection rests on.
    games: int = 0
    bye: bool = False

    @property
    def projection(self) -> PointsProjection | None:
        """The expected points and spread together. None when there is no projection."""
        if self.points is None or self.spread is None:
            return None
        return PointsProjection(self.player_id, self.points, self.spread)

    def same_game(self, other: PlayerOutlook) -> bool:
        """Whether the two play in the same game this week, as teammates or as opponents."""
        if self.team is None or self.opponent is None:
            return False
        return self.team in (other.team, other.opponent)


class Projector:
    """Projects players and scores the projections under a league's rules.

    `dataset` supplies the schedule and the past results the spread is measured against.
    The projections come from `source`, which is the nflverse baseline unless another
    source is given; `config` only applies to the baseline.
    """

    def __init__(
        self,
        dataset: Dataset,
        config: BaselineConfig | None = None,
        source: ProjectionSource | None = None,
    ) -> None:
        self.dataset = dataset
        self.source: ProjectionSource = source or Baseline(dataset, config)
        self._spreads: dict[tuple[object, ...], SpreadModel] = {}

    def spread_model(self, scoring: ScoringSettings, season: int, week: int) -> SpreadModel:
        """How far past projections missed under this scoring, measured before this week."""
        key = (season, week, *sorted(scoring.weights.items()))
        if key not in self._spreads:
            weeks = backtest_weeks(self.dataset.schedule, season, week)
            self._spreads[key] = SpreadModel(backtest(self.source, self.dataset, scoring, weeks))
        return self._spreads[key]

    def outlooks(
        self,
        league: League,
        player_ids: Iterable[str],
        players: Mapping[str, Player],
        season: int,
        week: int,
    ) -> list[PlayerOutlook]:
        """The outlook for each of the given players, in the order given."""
        teams = {player_id: player.team for player_id, player in players.items()}
        projections = self.source.project_week(season, week, teams)
        spreads = self.spread_model(league.scoring, season, week)
        outlooks = []
        for player_id in player_ids:
            player = players.get(player_id)
            if player is None:
                outlooks.append(PlayerOutlook(player_id, f"Unknown player {player_id}"))
                continue
            game = self.dataset.schedule.game_for(season, week, player.team)
            stat_projection = projections.get(player_id)
            scored = score(stat_projection, league.scoring, spreads) if stat_projection else None
            outlooks.append(
                PlayerOutlook(
                    player_id=player_id,
                    name=player.name,
                    position=player.position,
                    team=player.team,
                    injury_status=player.injury_status,
                    points=scored.mean if scored else None,
                    spread=scored.sd if scored else None,
                    opponent=game.opponent_of(player.team) if game and player.team else None,
                    home=game.home == player.team if game else None,
                    kickoff=game.kickoff if game else None,
                    games=stat_projection.games if stat_projection else 0,
                    bye=player.team is not None and game is None,
                )
            )
        return outlooks
