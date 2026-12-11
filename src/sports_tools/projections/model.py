"""An in-house projection model built from usage, matchup and the betting lines.

The baseline averages each statistic over a player's recent games. This model splits a
statistic into the chances a player gets and what he does with each one, because the two
behave differently: a player's role changes quickly, and what he does with a chance
changes slowly and is mostly luck from week to week.

- **Usage.** A player's share of his team's pass attempts, carries and targets, weighted
  heavily towards his latest games, and his share of the offensive snaps, which shows a
  change of role before the statistics do. The share is multiplied by how many attempts,
  carries and targets his team is expected to have.
- **Efficiency.** Completions, yards and touchdowns for each chance, over every game this
  season and last, pulled towards the average for his position. Touchdowns are pulled
  hardest, because they are the rarest and the noisiest.
- **Matchup.** Yards are scaled by what the opposing defence has allowed for each pass
  attempt, carry and target, compared with the league.
- **Team totals.** Yards and touchdowns are scaled by the points the betting lines expect
  from his team this week, compared with the games his efficiency was measured in.

The result is blended with the baseline, which supplies everything not modelled here:
kickers, fumbles, sacks and special teams. Like the baseline it assumes the player plays.
It does not know who is injured, so it does not hand an absent teammate's chances to
anyone. Player prop lines are not used: they need a paid odds plan.

The settings in `ModelConfig` were fitted on the 2013 to 2019 seasons with half a point
for each reception, and on no later season, so that later seasons can grade the model
fairly: `sports-tools backtest --compare` scores it beside the baseline.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sports_tools.projections.base import StatProjection
from sports_tools.projections.baseline import Baseline
from sports_tools.projections.models import Dataset, Game, GameLog

# The first and last seasons the settings were fitted on. A backtest of these seasons
# flatters the model, because its settings were chosen to suit them.
FITTED_SEASONS = (2013, 2019)

# The positions the model projects. A kicker keeps the baseline's projection.
MODELLED_POSITIONS = frozenset({"QB", "RB", "WR", "TE"})


@dataclass(frozen=True)
class Family:
    """One way a player earns statistics: passing, rushing or receiving."""

    name: str
    # The statistic that counts his chances.
    opportunity: str
    # About how many chances a starter gets in a game, which turns a prior measured in
    # games into one measured in chances.
    typical: float
    # What comes of a chance: outcomes that are counted, yards and scores.
    counts: tuple[str, ...]
    yards: tuple[str, ...]
    scores: tuple[str, ...]

    @property
    def outcomes(self) -> tuple[str, ...]:
        return (*self.counts, *self.yards, *self.scores)


PASSING = Family(
    "passing",
    "pass_att",
    34.0,
    ("pass_cmp", "pass_int"),
    ("pass_yd", "pass_fd"),
    ("pass_td", "pass_2pt"),
)
RUSHING = Family("rushing", "rush_att", 14.0, (), ("rush_yd", "rush_fd"), ("rush_td", "rush_2pt"))
RECEIVING = Family(
    "receiving", "rec_tgt", 7.0, ("rec",), ("rec_yd", "rec_fd"), ("rec_td", "rec_2pt")
)
FAMILIES = (PASSING, RUSHING, RECEIVING)

# Every statistic the model projects itself. The rest come from the baseline.
MODELLED_STATS = frozenset(
    name for family in FAMILIES for name in (family.opportunity, *family.outcomes)
)


@dataclass(frozen=True)
class ModelConfig:
    """The model's settings, as fitted on the seasons in `FITTED_SEASONS`."""

    # How much less each game counts than the one after it, for a player's usage.
    usage_decay: float = 0.6
    # A further discount on games from the season before, for usage and efficiency.
    last_season: float = 0.5
    # The weight of the position's average share of the team's chances, in games.
    share_prior: float = 0.1
    # The weight of the position's average snap share, in games.
    snap_prior: float = 0.25
    # How much of the usage comes from the snap share, when the snap counts list the
    # player. The rest comes from his share of the chances themselves.
    snap_weight: float = 0.5
    # The weight of the position's average efficiency, in games of a starter's chances:
    # for counted outcomes such as catches, for yards and for scores.
    count_prior: float = 4.0
    yards_prior: float = 3.0
    score_prior: float = 40.0
    # How much less each of a team's games counts than the one after it, and the weight
    # of the league's average, in games, for a team's volume.
    team_decay: float = 0.95
    team_prior: float = 4.0
    # The weight of the league's average, in games, for what a defence allows.
    defence_prior: float = 8.0
    # How strongly yards and scores follow the points expected from the team: the
    # change in each for a 1% change in those points.
    yards_total: float = 0.25
    score_total: float = 1.0
    # The most the matchup or the expected points may move a statistic, either way.
    limit: float = 0.2
    # The weight of the baseline in the blend.
    baseline_weight: float = 0.2


# A team's game: the season, the week and the team.
TeamGame = tuple[int, int, str]
Totals = dict[TeamGame, dict[str, float]]


def _shrunk(amount: float, weight: float, prior: float, prior_weight: float) -> float:
    """A weighted rate pulled towards `prior`, which counts as `prior_weight` of weight."""
    total = weight + prior_weight
    return (amount + prior_weight * prior) / total if total else 0.0


def _ratio(amount: float, weight: float) -> float:
    return amount / weight if weight else 0.0


def _in_window(when: tuple[int, int], season: int, week: int) -> bool:
    """Whether a game was before the week, in that season or the one before."""
    return when < (season, week) and when[0] >= season - 1


def team_totals(dataset: Dataset) -> tuple[Totals, Totals]:
    """What each team did in each game, and what it allowed, for the modelled statistics.

    The first is keyed by the team and the second by its opponent, the defence.
    """
    gained: Totals = defaultdict(lambda: defaultdict(float))
    allowed: Totals = defaultdict(lambda: defaultdict(float))
    for logs in dataset.logs.values():
        for log in logs:
            for name in MODELLED_STATS.intersection(log.stats):
                amount = log.stats[name]
                gained[(log.season, log.week, log.team)][name] += amount
                allowed[(log.season, log.week, log.opponent)][name] += amount
    return gained, allowed


def _by_team(totals: Totals) -> dict[str, list[TeamGame]]:
    """Each team's games, oldest first."""
    games: dict[str, list[TeamGame]] = defaultdict(list)
    for game in sorted(totals):
        games[game[2]].append(game)
    return games


@dataclass(frozen=True)
class Averages:
    """What the league as a whole did before a week, which every estimate is pulled to."""

    # A team's average in a game, by statistic.
    team: Mapping[str, float]
    # A position's share of its team's chances, by position and family.
    share: Mapping[tuple[str, str], float]
    # What a position makes of each chance, by position and outcome.
    rate: Mapping[tuple[str, str], float]
    # A position's snap share, and its share of the team's chances for each snap share.
    snap_share: Mapping[str, float]
    per_snap: Mapping[tuple[str, str], float]


class _Tally:
    """Running sums over every player's games, from which `Averages` are worked out."""

    def __init__(self) -> None:
        self.chances: dict[tuple[str, str], float] = defaultdict(float)
        self.team_chances: dict[tuple[str, str], float] = defaultdict(float)
        self.outcomes: dict[tuple[str, str], float] = defaultdict(float)
        self.snap_shares: dict[str, float] = defaultdict(float)
        self.snap_games: dict[str, int] = defaultdict(int)
        self.snap_chances: dict[tuple[str, str], float] = defaultdict(float)
        self.snap_team_chances: dict[tuple[str, str], float] = defaultdict(float)

    def add(self, position: str, log: GameLog, team: Mapping[str, float]) -> None:
        snap_share = log.snap_share
        if snap_share is not None:
            self.snap_shares[position] += snap_share
            self.snap_games[position] += 1
        for family in FAMILIES:
            key = (position, family.name)
            chances = log.stats.get(family.opportunity, 0.0)
            team_chances = team.get(family.opportunity, 0.0)
            self.chances[key] += chances
            self.team_chances[key] += team_chances
            if snap_share is not None:
                self.snap_chances[key] += chances
                self.snap_team_chances[key] += team_chances * snap_share
            for name in family.outcomes:
                self.outcomes[(position, name)] += log.stats.get(name, 0.0)

    def averages(self, team: Mapping[str, float]) -> Averages:
        positions = {position for position, _ in self.chances}
        rate = {
            (position, outcome): _ratio(
                self.outcomes[(position, outcome)], self.chances[(position, family.name)]
            )
            for position in positions
            for family in FAMILIES
            for outcome in family.outcomes
        }
        return Averages(
            team=team,
            share={
                key: _ratio(self.chances[key], total) for key, total in self.team_chances.items()
            },
            rate=rate,
            snap_share={
                position: self.snap_shares[position] / games
                for position, games in self.snap_games.items()
            },
            per_snap={
                key: _ratio(self.snap_chances[key], total)
                for key, total in self.snap_team_chances.items()
            },
        )


@dataclass(frozen=True)
class TeamWeek:
    """What a team's players share in a week: its volume, its matchup and its line."""

    season: int
    # The attempts, carries and targets the team is expected to have, by family.
    volume: Mapping[str, float]
    # What the opposing defence allows in yards for each chance, against the league's
    # average, by family. Above 1 is a soft matchup.
    defence: Mapping[str, float]
    # The points the betting lines expect from the team. None without a line.
    implied: float | None


class UsageModel:
    """Projects every player with past games from usage, matchup and the betting lines.

    It is a `ProjectionSource`.
    """

    def __init__(self, dataset: Dataset, config: ModelConfig | None = None) -> None:
        self.dataset = dataset
        self.config = config or ModelConfig()
        self._baseline = Baseline(dataset)
        self._totals, self._allowed = team_totals(dataset)
        self._team_games = _by_team(self._totals)
        self._defence_games = _by_team(self._allowed)
        self._cache: dict[tuple[int, int], dict[str, StatProjection]] = {}
        self._averages_cache: dict[tuple[int, int], Averages] = {}

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> dict[str, StatProjection]:
        """Projections by player id for the players with a game that week.

        `teams` gives each player's current team, which decides his next game. Without
        it a player is taken to be on the team he last played for.
        """
        if teams is None and (season, week) in self._cache:
            return self._cache[(season, week)]
        averages = self._averages(season, week)
        team_weeks: dict[str, TeamWeek] = {}
        projections = {}
        # The baseline projects exactly the players with past games and a game this week.
        for player_id, simple in self._baseline.project_week(season, week, teams).items():
            history = self._history(player_id, season, week)
            team = (teams or {}).get(player_id) or history[0].team
            game = self.dataset.schedule.game_for(season, week, team)
            if game is None or simple.position not in MODELLED_POSITIONS:
                projections[player_id] = simple
                continue
            if team not in team_weeks:
                team_weeks[team] = self._team_week(game, team, averages)
            projections[player_id] = self._project(simple, history, team_weeks[team], averages)
        if teams is None:
            self._cache[(season, week)] = projections
        return projections

    def _history(self, player_id: str, season: int, week: int) -> list[GameLog]:
        """A player's games before the week, latest first, back to the season before."""
        logs = self.dataset.logs.get(player_id, ())
        return [log for log in logs if _in_window(log.when, season, week)][::-1]

    def _weights(self, seasons: Iterable[int], season: int, decay: float) -> list[float]:
        """A weight for each game, latest first, given the season each was played in."""
        discount = self.config.last_season
        return [
            decay**age * (discount if played < season else 1.0)
            for age, played in enumerate(seasons)
        ]

    def _averages(self, season: int, week: int) -> Averages:
        if (season, week) not in self._averages_cache:
            sums: dict[str, float] = defaultdict(float)
            games = 0
            for (played, played_week, _), totals in self._totals.items():
                if _in_window((played, played_week), season, week):
                    games += 1
                    for name, amount in totals.items():
                        sums[name] += amount
            tally = _Tally()
            for player_id, logs in self.dataset.logs.items():
                position = self.dataset.positions[player_id]
                for log in logs:
                    if _in_window(log.when, season, week):
                        tally.add(position, log, self._totals[(log.season, log.week, log.team)])
            team = {name: amount / games for name, amount in sums.items()}
            self._averages_cache[(season, week)] = tally.averages(team)
        return self._averages_cache[(season, week)]

    def _recent(self, games: Sequence[TeamGame], season: int, week: int) -> list[TeamGame]:
        """A team's games before the week, latest first, back to the season before."""
        return [game for game in games if _in_window(game[:2], season, week)][::-1]

    def _limited(self, multiplier: float) -> float:
        limit = self.config.limit
        return min(max(multiplier, 1.0 - limit), 1.0 + limit)

    def _team_week(self, game: Game, team: str, averages: Averages) -> TeamWeek:
        config = self.config
        season, week = game.season, game.week
        played = self._recent(self._team_games.get(team, ()), season, week)
        weights = self._weights((item[0] for item in played), season, config.team_decay)
        faced = self._recent(self._defence_games.get(game.opponent_of(team), ()), season, week)
        faced_weights = self._weights((item[0] for item in faced), season, config.team_decay)
        volume, defence = {}, {}
        for family in FAMILIES:
            chances, yards = family.opportunity, family.yards[0]
            volume[family.name] = _shrunk(
                sum(
                    w * self._totals[item].get(chances, 0.0)
                    for w, item in zip(weights, played, strict=True)
                ),
                sum(weights),
                averages.team.get(chances, 0.0),
                config.team_prior,
            )
            league = _ratio(averages.team.get(yards, 0.0), averages.team.get(chances, 0.0))
            allowed = _shrunk(
                sum(
                    w * self._allowed[item].get(yards, 0.0)
                    for w, item in zip(faced_weights, faced, strict=True)
                ),
                sum(
                    w * self._allowed[item].get(chances, 0.0)
                    for w, item in zip(faced_weights, faced, strict=True)
                ),
                league,
                config.defence_prior * averages.team.get(chances, 0.0),
            )
            defence[family.name] = self._limited(allowed / league) if league else 1.0
        return TeamWeek(season, volume, defence, game.implied_for(team))

    def _line(self, history: Sequence[GameLog], weights: Sequence[float], week: TeamWeek) -> float:
        """This week's expected team points over the same figure for the player's games."""
        if not week.implied:
            return 1.0
        total = weight_sum = 0.0
        for weight, log in zip(weights, history, strict=True):
            past = self.dataset.schedule.game_for(log.season, log.week, log.team)
            implied = past.implied_for(log.team) if past else None
            if implied:
                total += weight * implied
                weight_sum += weight
        return week.implied / (total / weight_sum) if weight_sum else 1.0

    def _snap_share(
        self,
        position: str,
        history: Sequence[GameLog],
        weights: Sequence[float],
        averages: Averages,
    ) -> float | None:
        """The snap share to expect. None when the snap counts never list the player."""
        listed = [
            (weight, log.snap_share)
            for weight, log in zip(weights, history, strict=True)
            if log.snap_share is not None
        ]
        if not listed or position not in averages.snap_share:
            return None
        return _shrunk(
            sum(weight * share for weight, share in listed),
            sum(weight for weight, _ in listed),
            averages.snap_share[position],
            self.config.snap_prior,
        )

    def _project(
        self,
        simple: StatProjection,
        history: Sequence[GameLog],
        week: TeamWeek,
        averages: Averages,
    ) -> StatProjection:
        config = self.config
        seasons = [log.season for log in history]
        player = _Player(
            position=simple.position,
            history=history,
            team_totals=[self._totals[(log.season, log.week, log.team)] for log in history],
            usage=self._weights(seasons, week.season, config.usage_decay),
            steady=self._weights(seasons, week.season, 1.0),
        )
        line = self._line(history, player.steady, week)
        snap_share = self._snap_share(simple.position, history, player.usage, averages)
        stats = dict(simple.stats)
        for family in FAMILIES:
            share = self._share(player, family, snap_share, averages)
            modelled = self._family(player, family, share * week.volume[family.name], averages)
            for name in family.yards:
                modelled[name] *= (
                    self._limited(line**config.yards_total) * week.defence[family.name]
                )
            for name in family.scores:
                modelled[name] *= self._limited(line**config.score_total)
            for name, amount in modelled.items():
                stats[name] = (
                    config.baseline_weight * simple.stats.get(name, 0.0)
                    + (1.0 - config.baseline_weight) * amount
                )
        stats["pass_inc"] = stats["pass_att"] - stats["pass_cmp"]
        stats[f"bonus_rec_{simple.position.lower()}"] = stats["rec"]
        return StatProjection(
            player_id=simple.player_id,
            position=simple.position,
            stats={name: amount for name, amount in stats.items() if amount},
            games=len(history),
            opponent=simple.opponent,
            matchup=self._limited(line**config.score_total),
        )

    def _share(
        self, player: _Player, family: Family, snap_share: float | None, averages: Averages
    ) -> float:
        """The share of his team's chances to expect, for one family."""
        config = self.config
        key = (player.position, family.name)
        team_average = averages.team.get(family.opportunity, 0.0)
        direct = _shrunk(
            player.total(family.opportunity, player.usage),
            player.team_total(family.opportunity, player.usage),
            averages.share.get(key, 0.0),
            config.share_prior * team_average,
        )
        if snap_share is None or key not in averages.per_snap:
            return direct
        # His chances for each snap he plays change slowly, so every game counts.
        listed = [
            (weight, log, totals)
            for weight, log, totals in zip(
                player.steady, player.history, player.team_totals, strict=True
            )
            if log.snap_share is not None
        ]
        per_snap = _shrunk(
            sum(weight * log.stats.get(family.opportunity, 0.0) for weight, log, _ in listed),
            sum(
                weight * totals.get(family.opportunity, 0.0) * (log.snap_share or 0.0)
                for weight, log, totals in listed
            ),
            averages.per_snap[key],
            config.count_prior * family.typical,
        )
        return (1.0 - config.snap_weight) * direct + config.snap_weight * snap_share * per_snap

    def _family(
        self, player: _Player, family: Family, chances: float, averages: Averages
    ) -> dict[str, float]:
        """The chances and what comes of them, before the matchup and the line."""
        config = self.config
        had = player.total(family.opportunity, player.steady)
        stats = {family.opportunity: chances}
        for names, prior_games in (
            (family.counts, config.count_prior),
            (family.yards, config.yards_prior),
            (family.scores, config.score_prior),
        ):
            for name in names:
                rate = _shrunk(
                    player.total(name, player.steady),
                    had,
                    averages.rate.get((player.position, name), 0.0),
                    prior_games * family.typical,
                )
                stats[name] = chances * rate
        return stats


@dataclass(frozen=True)
class _Player:
    """One player's past games, with his team's totals in each and the weights on them."""

    position: str
    # Latest first, like the two lists of weights.
    history: Sequence[GameLog]
    team_totals: Sequence[Mapping[str, float]]
    # Weights towards the latest games, for usage, and near-even ones, for efficiency.
    usage: Sequence[float]
    steady: Sequence[float]

    def total(self, name: str, weights: Sequence[float]) -> float:
        return sum(
            weight * log.stats.get(name, 0.0)
            for weight, log in zip(weights, self.history, strict=True)
        )

    def team_total(self, name: str, weights: Sequence[float]) -> float:
        return sum(
            weight * totals.get(name, 0.0)
            for weight, totals in zip(weights, self.team_totals, strict=True)
        )
