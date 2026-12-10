"""Each player's outlook for a week under one league's scoring rules."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from sports_tools.projections.baseline import Baseline, BaselineConfig
from sports_tools.projections.models import Dataset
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


class Projector:
    """Projects players and scores the projections under a league's rules."""

    def __init__(self, dataset: Dataset, config: BaselineConfig | None = None) -> None:
        self.dataset = dataset
        self.baseline = Baseline(dataset, config)
        self._spreads: dict[tuple[object, ...], SpreadModel] = {}

    def spread_model(self, scoring: ScoringSettings, season: int, week: int) -> SpreadModel:
        """How far past projections missed under this scoring, measured before this week."""
        key = (season, week, *sorted(scoring.weights.items()))
        if key not in self._spreads:
            weeks = backtest_weeks(self.dataset.schedule, season, week)
            self._spreads[key] = SpreadModel(backtest(self.baseline, scoring, weeks))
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
        teams = {
            player_id: player.team
            for player_id, player in players.items()
            if player_id in self.dataset.logs
        }
        projections = self.baseline.project(season, week, teams)
        spreads = self.spread_model(league.scoring, season, week)
        outlooks = []
        for player_id in player_ids:
            player = players.get(player_id)
            if player is None:
                outlooks.append(PlayerOutlook(player_id, f"Unknown player {player_id}"))
                continue
            game = self.dataset.schedule.game_for(season, week, player.team)
            projection = projections.get(player_id)
            points = league.scoring.points(projection.stats) if projection else None
            outlooks.append(
                PlayerOutlook(
                    player_id=player_id,
                    name=player.name,
                    position=player.position,
                    team=player.team,
                    injury_status=player.injury_status,
                    points=points,
                    spread=(
                        spreads.spread(projection.position, points)
                        if projection and points is not None
                        else None
                    ),
                    opponent=game.opponent_of(player.team) if game and player.team else None,
                    home=game.home == player.team if game else None,
                    kickoff=game.kickoff if game else None,
                    games=projection.games if projection else 0,
                    bye=player.team is not None and game is None,
                )
            )
        return outlooks
