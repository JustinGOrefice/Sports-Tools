"""A baseline projection built from past results.

Each player's expected stat line is the average of his recent games, weighted towards the
latest, pulled a little towards the average for his position, and scaled by how many points
the betting lines expect from his team this week compared with those recent games. It
assumes the player plays: injuries are handled where lineups are chosen.

It does not yet use snap counts or the opposing defence, so it is slow to notice a change
in a player's role.

The settings were compared on the 2025 and 2026 seasons to date. They matter little: every
choice tried landed within 2% of the others, and the adjustment for expected team points
only helped when it was kept small.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sports_tools.projections.base import StatProjection
from sports_tools.projections.models import Dataset, Game, GameLog

# Statistics that do not grow with the points a team is expected to score.
UNSCALED_STATS = frozenset(
    {"pass_int", "pass_inc", "pass_sack", "fum", "fum_lost", "fgmiss", "xpmiss"}
)


@dataclass(frozen=True)
class BaselineConfig:
    # How much less each game counts than the one after it.
    decay: float = 0.9
    # A further discount on games from the season before.
    last_season: float = 0.5
    # The weight of the position's average, in games.
    prior_games: float = 1.0
    # The most recent games to use.
    max_games: int = 16
    # The limits on the adjustment for the team's expected points.
    matchup_low: float = 0.9
    matchup_high: float = 1.1


class Baseline:
    """Projects every player with past games, for any week the schedule covers.

    It is a `ProjectionSource`.
    """

    def __init__(self, dataset: Dataset, config: BaselineConfig | None = None) -> None:
        self.dataset = dataset
        self.config = config or BaselineConfig()
        self._cache: dict[tuple[int, int], dict[str, StatProjection]] = {}

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> dict[str, StatProjection]:
        """Projections by player id for the players with a game that week.

        `teams` gives each player's current team, which decides his next game. Without
        it a player is taken to be on the team he last played for.
        """
        if teams is None and (season, week) in self._cache:
            return self._cache[(season, week)]
        priors = self._position_averages(season, week)
        projections = {}
        for player_id in self.dataset.logs:
            team = teams.get(player_id) if teams is not None else None
            if teams is not None and player_id in teams and team is None:
                continue  # a free agent has no game
            projection = self._project_player(player_id, season, week, team, priors)
            if projection is not None:
                projections[player_id] = projection
        if teams is None:
            self._cache[(season, week)] = projections
        return projections

    def _history(self, player_id: str, season: int, week: int) -> list[GameLog]:
        """A player's games before the week, latest first, back to the season before."""
        logs = self.dataset.logs.get(player_id, ())
        earlier = [log for log in logs if log.when < (season, week) and log.season >= season - 1]
        return earlier[::-1][: self.config.max_games]

    def _position_averages(self, season: int, week: int) -> dict[str, dict[str, float]]:
        totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        games: dict[str, int] = defaultdict(int)
        for player_id, logs in self.dataset.logs.items():
            position = self.dataset.positions[player_id]
            for log in logs:
                if log.when < (season, week) and log.season >= season - 1:
                    games[position] += 1
                    for name, amount in log.stats.items():
                        totals[position][name] += amount
        return {
            position: {name: total / games[position] for name, total in stats.items()}
            for position, stats in totals.items()
        }

    def _project_player(
        self,
        player_id: str,
        season: int,
        week: int,
        team: str | None,
        priors: Mapping[str, Mapping[str, float]],
    ) -> StatProjection | None:
        history = self._history(player_id, season, week)
        if not history:
            return None
        team = team or history[0].team
        game = self.dataset.schedule.game_for(season, week, team)
        if game is None:
            return None  # a bye week
        config = self.config
        weights = [
            config.decay**age * (config.last_season if log.season < season else 1.0)
            for age, log in enumerate(history)
        ]
        position = self.dataset.positions[player_id]
        prior = priors.get(position, {})
        matchup = self._matchup(game, team, history, weights)
        total_weight = sum(weights) + config.prior_games
        stats = {}
        for name in {*prior, *(name for log in history for name in log.stats)}:
            recent = sum(
                weight * log.stats.get(name, 0.0)
                for weight, log in zip(weights, history, strict=True)
            )
            expected = (recent + config.prior_games * prior.get(name, 0.0)) / total_weight
            stats[name] = expected if name in UNSCALED_STATS else expected * matchup
        return StatProjection(
            player_id=player_id,
            position=position,
            stats=stats,
            games=len(history),
            opponent=game.opponent_of(team),
            matchup=matchup,
        )

    def _matchup(
        self, game: Game, team: str, history: Sequence[GameLog], weights: Sequence[float]
    ) -> float:
        """This week's expected team points over the same figure for the recent games."""
        expected = game.implied_for(team)
        if not expected:
            return 1.0
        total = weight_sum = 0.0
        for weight, log in zip(weights, history, strict=True):
            past = self.dataset.schedule.game_for(log.season, log.week, log.team)
            implied = past.implied_for(log.team) if past else None
            if implied:
                total += weight * implied
                weight_sum += weight
        if not weight_sum:
            return 1.0
        ratio = expected / (total / weight_sum)
        return min(max(ratio, self.config.matchup_low), self.config.matchup_high)
