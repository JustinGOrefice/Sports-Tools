"""The lineup set in a past week, graded against the best there was and against the tool's.

Each week is asked two different questions. The first is hindsight: of the players on the
team, which lineup scored the most? Nobody could have set that lineup every week, so the
gap to it measures what was there and not what was knowable. The second is the decision:
what would `sports-tools start-sit` have picked from the same lineup and bench, with the
week projected from only the results before it? Where the tool and the owner started
different players, the points those players went on to score settle the call.

Sleeper's matchups give each past week's starters, the whole roster and the points every
player scored under the league's rules. They do not say who was on the reserve or taxi
list that week, so every player who was not starting counts as bench.

The replay knows who went on to play and not who was listed as injured beforehand. A
player whose team played and who has no statistics for the week is sat, as the lineup
engine sits a player listed as out. The tool could only have done that when his status
said so before kickoff, so those swaps are counted apart from the calls between two
players who both played. A player on a bye is sat too, and counted on a line of his own:
the schedule says so before the week, and the tool never starts a player on a bye.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sports_tools.backtest.models import GradedPlayer
from sports_tools.lineup.advice import Advice, advise
from sports_tools.lineup.confidence import SAME_GAME_LINK, chance_to_outscore, is_coin_flip
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import build_lineup
from sports_tools.sleeper.models import EMPTY_SLOT, League, Matchup, Player, Roster

# The status the replay gives a player with no statistics for the week. The lineup engine
# leaves out a player Sleeper lists this way, which is what it should do with him here.
DID_NOT_PLAY = "Out"

# No outlook built here carries a kickoff time, so nobody is locked whatever the time is.
_NOW = datetime(2000, 1, 1, tzinfo=UTC)


def _total(points: Iterable[float]) -> float:
    """A sum of scores. Sleeper scores to two decimal places, so it is rounded back to them."""
    return round(sum(points), 2)


@dataclass(frozen=True)
class Scored:
    """A player on the team in a past week, and what he scored under the league's rules."""

    player_id: str
    name: str
    position: str | None
    points: float


@dataclass(frozen=True)
class Swap:
    """One starter another lineup would have changed."""

    # The slot the player coming in takes, or the slot the player going out leaves empty.
    slot: str
    # The player the other lineup starts. None when it only takes a starter out.
    start: Scored | None
    # The owner's starter it leaves out. None when the owner left the slot empty.
    sit: Scored | None
    # The tool's stated probability that `start` outscores `sit`. None for the best
    # lineup's swaps, and when either player had no projection.
    confidence: float | None = None
    # Whether `sit` had no statistics that week though his team played: he did not play,
    # or recorded nothing.
    absent: bool = False
    # Whether `sit` was on a bye that week, which the schedule says beforehand.
    bye: bool = False

    @property
    def gain(self) -> float:
        """The points the swap would have added to the owner's lineup."""
        return _total(
            [self.start.points if self.start else 0.0, -(self.sit.points if self.sit else 0.0)]
        )

    @property
    def fills_empty_slot(self) -> bool:
        return self.sit is None

    @property
    def is_call(self) -> bool:
        """Whether it sets one player against another who also played."""
        return not self.absent and not self.bye and not self.fills_empty_slot

    @property
    def coin_flip(self) -> bool:
        return self.confidence is not None and is_coin_flip(self.confidence)


@dataclass(frozen=True)
class WeekReview:
    """One past week: the owner's lineup, the best there was and the tool's."""

    week: int
    # What the owner's starters scored.
    points: float
    # What the best lineup from the same players scored, picked with the results in hand,
    # and how it differs from the owner's.
    best_points: float
    best_swaps: tuple[Swap, ...]
    # What the lineup the tool would have picked beforehand scored, and how it differs.
    tool_points: float
    tool_swaps: tuple[Swap, ...]
    # The game's score as Sleeper has it. None in a week without an opponent.
    score: float | None = None
    opponent_score: float | None = None

    @property
    def left_on_bench(self) -> float:
        return _total([self.best_points, -self.points])

    @property
    def tool_gain(self) -> float:
        """How many more points the tool's lineup scored than the owner's."""
        return _total([self.tool_points, -self.points])


@dataclass(frozen=True)
class Record:
    wins: int = 0
    losses: int = 0
    ties: int = 0

    def __str__(self) -> str:
        record = f"{self.wins}-{self.losses}"
        return f"{record}-{self.ties}" if self.ties else record


@dataclass(frozen=True)
class Calls:
    """The starters the owner and the tool disagreed about, when both players played."""

    count: int
    # What the tool's picks scored beyond the owner's, summed.
    points: float
    tool_ahead: int
    owner_ahead: int
    # The tool's average stated probability that its pick outscores the owner's. None
    # when no call had one.
    stated: float | None
    coin_flips: int

    @property
    def level(self) -> int:
        """The calls in which the two players scored the same."""
        return self.count - self.tool_ahead - self.owner_ahead


@dataclass(frozen=True)
class Summary:
    """A team's reviewed weeks, added up."""

    weeks: int
    points: float
    best_points: float
    tool_points: float
    calls: Calls
    # The owner's starters on a bye whom the tool replaced, and what their replacements
    # scored.
    byes: int
    bye_points: float
    # The same for the starters whose team played and who have no statistics.
    absent: int
    absent_points: float
    # The slots the owner left empty that the tool filled, and what those players scored.
    empty: int
    empty_points: float
    # The record in the weeks with an opponent: as played, then with the tool's lineups
    # and with the best lineups against the same opponents' scores. Each of the other two
    # is the game's own score plus what the lineup would have added, so a commissioner's
    # correction counts in all three alike. None without any opponent.
    record: Record | None
    tool_record: Record | None
    best_record: Record | None

    @property
    def left_on_bench(self) -> float:
        return _total([self.best_points, -self.points])

    @property
    def tool_gain(self) -> float:
        return _total([self.tool_points, -self.points])

    @property
    def share(self) -> float | None:
        """The share of the best lineups' points that the owner's lineups scored."""
        return self.points / self.best_points if self.best_points > 0 else None

    @property
    def tool_share(self) -> float | None:
        return self.tool_points / self.best_points if self.best_points > 0 else None


def official_points(matchup: Matchup) -> float:
    """A team's score for the week, with the commissioner's correction when there is one."""
    if matchup.custom_points is not None:
        return matchup.custom_points
    return matchup.points or 0.0


def _scores(matchup: Matchup, players: Mapping[str, Player]) -> dict[str, Scored]:
    """Everyone on the team that week, starters first, with the points each scored."""
    scores = {}
    for player_id in (*matchup.starters, *matchup.players):
        if player_id == EMPTY_SLOT or player_id in scores:
            continue
        player = players.get(player_id)
        scores[player_id] = Scored(
            player_id=player_id,
            name=player.name if player else f"Unknown player {player_id}",
            position=player.position if player else None,
            points=matchup.players_points.get(player_id, 0.0),
        )
    return scores


def _hindsight(player: Scored) -> PlayerOutlook:
    """The player as the best lineup sees him: worth exactly what he scored."""
    return PlayerOutlook(
        player.player_id, player.name, player.position, points=player.points, spread=0.0
    )


def _foresight(
    player: Scored, projected: GradedPlayer | None, *, absent: bool, bye: bool
) -> PlayerOutlook:
    """The player as the tool would have seen him before the week."""
    if projected is None:
        # Without a projection the engine leaves a starter where he is, unless he is on a
        # bye or absent.
        return PlayerOutlook(
            player.player_id,
            player.name,
            player.position,
            injury_status=DID_NOT_PLAY if absent else None,
            bye=bye,
        )
    return PlayerOutlook(
        player.player_id,
        player.name,
        player.position or projected.position,
        team=projected.team,
        opponent=projected.opponent,
        points=projected.projected,
        spread=projected.spread,
        games=projected.games,
    )


def _stated(start: PlayerOutlook, sit: PlayerOutlook) -> float | None:
    """The probability the tool would have given that `start` outscores `sit`."""
    first, second = start.projection, sit.projection
    if first is None or second is None:
        return None
    link = SAME_GAME_LINK if start.same_game(sit) else 0.0
    return chance_to_outscore(first.mean, first.sd, second.mean, second.sd, link)


def _lineup_points(advice: Advice, scores: Mapping[str, Scored]) -> float:
    return _total(scores[call.player.player_id].points for call in advice.calls if call.player)


@dataclass(frozen=True)
class Idle:
    """The players on the team with no statistics for the week, by why."""

    # Their team had no game.
    byes: Collection[str] = ()
    # Their team played.
    absent: Collection[str] = ()


def _swaps(
    advice: Advice, scores: Mapping[str, Scored], idle: Idle, *, stated: bool
) -> tuple[Swap, ...]:
    """How a lineup differs from the owner's: who comes in, and for whom."""
    swaps = []
    for change in advice.changes:
        start, sit = change.start, change.sit
        bye = sit is not None and sit.player_id in idle.byes
        absent = sit is not None and sit.player_id in idle.absent
        if start is None and (bye or absent):
            continue  # nobody could take his place, and he scored nothing either way
        played = not bye and not absent
        confidence = _stated(start, sit) if stated and start and sit and played else None
        swaps.append(
            Swap(
                slot=change.slot,
                start=scores[start.player_id] if start else None,
                sit=scores[sit.player_id] if sit else None,
                confidence=confidence,
                absent=absent,
                bye=bye,
            )
        )
    return tuple(swaps)


def review_week(  # noqa: PLR0913 - the optional arguments are named
    league: League,
    week: int,
    matchup: Matchup,
    players: Mapping[str, Player],
    projected: Mapping[str, GradedPlayer],
    *,
    idle: Idle | None = None,
    opponent: Matchup | None = None,
) -> WeekReview:
    """Grade the lineup one team set in one finished week.

    `matchup` is the team's side of the week as Sleeper has it. `projected` holds what the
    tool would have projected beforehand for each player who went on to play, and `idle`
    the players the statistics follow who have none for the week.
    """
    idle = idle or Idle()
    scores = _scores(matchup, players)
    roster = Roster(
        roster_id=matchup.roster_id, starters=list(matchup.starters), players=list(scores)
    )
    lineup = build_lineup(league, roster, players, team_name="")
    best = advise(lineup, {key: _hindsight(player) for key, player in scores.items()}, _NOW)
    tool = advise(
        lineup,
        {
            key: _foresight(
                player, projected.get(key), absent=key in idle.absent, bye=key in idle.byes
            )
            for key, player in scores.items()
        },
        _NOW,
    )
    return WeekReview(
        week=week,
        points=_total(
            scores[player_id].points for player_id in matchup.starters if player_id in scores
        ),
        best_points=_lineup_points(best, scores),
        best_swaps=_swaps(best, scores, idle, stated=False),
        tool_points=_lineup_points(tool, scores),
        tool_swaps=_swaps(tool, scores, idle, stated=True),
        score=official_points(matchup) if opponent else None,
        opponent_score=official_points(opponent) if opponent else None,
    )


def _record(results: Iterable[tuple[float, float]]) -> Record:
    """The record from each week's score and the opponent's."""
    wins = losses = ties = 0
    for points, against in results:
        wins += points > against
        losses += points < against
        ties += points == against
    return Record(wins, losses, ties)


def _calls(swaps: Sequence[Swap]) -> Calls:
    calls = [swap for swap in swaps if swap.is_call]
    stated = [swap.confidence for swap in calls if swap.confidence is not None]
    return Calls(
        count=len(calls),
        points=_total(swap.gain for swap in calls),
        tool_ahead=sum(swap.gain > 0 for swap in calls),
        owner_ahead=sum(swap.gain < 0 for swap in calls),
        stated=sum(stated) / len(stated) if stated else None,
        coin_flips=sum(swap.coin_flip for swap in calls),
    )


def summarize(weeks: Sequence[WeekReview]) -> Summary:
    """Add a team's reviewed weeks up."""
    swaps = [swap for week in weeks for swap in week.tool_swaps]
    byes = [swap for swap in swaps if swap.bye]
    absent = [swap for swap in swaps if swap.absent]
    empty = [swap for swap in swaps if swap.fills_empty_slot]
    games = [week for week in weeks if week.score is not None and week.opponent_score is not None]

    def record(points: Iterable[float]) -> Record | None:
        if not games:
            return None
        return _record(
            (mine, week.opponent_score or 0.0) for mine, week in zip(points, games, strict=True)
        )

    return Summary(
        weeks=len(weeks),
        points=_total(week.points for week in weeks),
        best_points=_total(week.best_points for week in weeks),
        tool_points=_total(week.tool_points for week in weeks),
        calls=_calls(swaps),
        byes=len(byes),
        bye_points=_total(swap.gain for swap in byes),
        absent=len(absent),
        absent_points=_total(swap.gain for swap in absent),
        empty=len(empty),
        empty_points=_total(swap.gain for swap in empty),
        record=record(week.score or 0.0 for week in games),
        tool_record=record(_total([week.score or 0.0, week.tool_gain]) for week in games),
        best_record=record(_total([week.score or 0.0, week.left_on_bench]) for week in games),
    )
