"""What rides on each game still to finish this week, across every league and open bet.

A starter rides on his game in each league that starts him: for the owner in his own
lineups, and against him in his opponents'. He counts for the points he still has to score
under that league's scoring, as the chance to win counts them, so the figures are those of
the matchups as they stand. A starter who will not score as he stands, because he is on a
bye, ruled out or without an NFL team, rides on nothing and is left out, as is a game that
is over.

An open bet rides on the game it is on: an NFL game that kicks off on the bet's day and in
which every team the bet's game names plays. A bet on another sport, on more than one game,
such as a parlay over games on different days, or logged without a kickoff cannot be tied
to one game, and is kept apart.

A prop logged with its player rides on him as well, when he starts in one of the week's
lineups: his name must match the starter's, and his game must be the bet's. An NFL prop
whose game is in the owner's own words, naming no team, is tied to the game through him,
when it kicks off that day.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sports_tools.bets.models import Bet
from sports_tools.lineup.matchup import GAME_LENGTH, Basis, Side
from sports_tools.lineup.matchup_report import MatchupReport
from sports_tools.odds.teams import NFL_TEAMS, named_in
from sports_tools.odds.the_odds_api import NFL
from sports_tools.projections.models import Game, Schedule
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.promos.models import PENNSYLVANIA

# The starters who may still score: those projected, those whose game is on, and those with
# no projection, such as a team defence, who play all the same.
RIDING = (Basis.PROJECTED, Basis.LIVE, Basis.UNPROJECTED)

# The endings a name may carry in one place and not another: "Kenneth Walker III".
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})

# The starters of the games still to finish by the key of their name, each with his game.
Named = Mapping[str, Mapping[str, tuple[PlayerOutlook, Game]]]


@dataclass(frozen=True)
class Stake:
    """A starter in one league's matchup, and what he still has to score there."""

    league: str
    player: PlayerOutlook
    basis: Basis
    # The expected points still to come: all of his projection, or the share of it left in a
    # game that is on. 0 without a projection.
    to_come: float
    # What Sleeper has for him so far, once his game has kicked off.
    so_far: float = 0.0


@dataclass(frozen=True)
class GameStakes:
    """What rides on one game: the starters for and against the owner, and his bets on it."""

    game: Game
    # Whether the game has kicked off.
    on: bool
    mine: tuple[Stake, ...] = ()
    theirs: tuple[Stake, ...] = ()
    bets: tuple[Bet, ...] = ()

    @property
    def mine_to_come(self) -> float:
        return sum(stake.to_come for stake in self.mine)

    @property
    def theirs_to_come(self) -> float:
        return sum(stake.to_come for stake in self.theirs)

    @property
    def staked(self) -> float:
        """The owner's own money on the game. A bonus bet puts none at risk."""
        return sum(bet.cash_staked for bet in self.bets)

    @property
    def to_win(self) -> float:
        return sum(to_win(bet) for bet in self.bets)


@dataclass(frozen=True)
class PlayerStakes:
    """One player who rides in more than one place: the week's lineups and the props on him."""

    player: PlayerOutlook
    mine: tuple[Stake, ...]
    theirs: tuple[Stake, ...]
    # The open props on him.
    bets: tuple[Bet, ...] = ()

    @property
    def places(self) -> int:
        return len(self.mine) + len(self.theirs) + len(self.bets)

    @property
    def staked(self) -> float:
        """The owner's own money on props on him."""
        return sum(bet.cash_staked for bet in self.bets)

    @property
    def to_win(self) -> float:
        return sum(to_win(bet) for bet in self.bets)


@dataclass(frozen=True)
class LeftOut:
    """A league whose matchup is not counted, and why."""

    league: str
    reason: str


@dataclass(frozen=True)
class Exposure:
    season: int
    week: int
    generated: datetime
    # The games still to finish that something rides on, the earliest first.
    games: tuple[GameStakes, ...]
    # The players in two places or more, lineups and props, the most widely held first.
    players: tuple[PlayerStakes, ...]
    left_out: tuple[LeftOut, ...]
    # Every open bet. None when the bets were not read.
    open_bets: tuple[Bet, ...] | None
    # The last note: what the source of the projections does not know.
    source_note: str = ""

    @property
    def other_bets(self) -> tuple[Bet, ...]:
        """The open bets on no game still to finish this week."""
        placed = {bet.id for game in self.games for bet in game.bets}
        return tuple(bet for bet in self.open_bets or () if bet.id not in placed)


def to_win(bet: Bet) -> float:
    """What a bet would win, without the stake back. A bonus bet wins the same."""
    return bet.stake * (bet.price - 1.0)


def is_over(game: Game, now: datetime) -> bool:
    """Whether a game has ended, by its result or by the time taken to be a game's length."""
    return game.played or (game.kickoff is not None and game.kickoff + GAME_LENGTH <= now)


def _day(moment: datetime) -> date:
    """The day of a kickoff as the owner sees it, in Eastern time."""
    return moment.astimezone(PENNSYLVANIA).date()


def teams_named(text: str) -> set[str]:
    """The NFL teams a bet's game names, by nickname."""
    return {team for team in NFL_TEAMS if named_in(text, team)}


def game_of(bet: Bet, games: Sequence[Game]) -> Game | None:
    """The game a bet is on, among `games`. None when it is on none of them, or on several.

    Every team the bet's game names must play in the one game, so a parlay with a leg in
    another game is on more than one, whatever day that game is.
    """
    kickoff = bet.kickoff
    named = teams_named(bet.event)
    if bet.sport != NFL or kickoff is None or not named:
        return None
    found = [
        game
        for game in games
        if game.kickoff is not None
        and _day(game.kickoff) == _day(kickoff)
        and named <= {game.home, game.away}
    ]
    return found[0] if len(found) == 1 else None


def name_key(name: str) -> str:
    """A name as two ways of writing it share it: "D.J. Moore Jr." is "dj moore"."""
    words = re.sub(r"[^\w\s]", "", name.casefold().replace("-", " ")).split()
    return " ".join(word for word in words if word not in _SUFFIXES)


def _on_day(bet: Bet, game: Game) -> bool:
    return (
        bet.kickoff is not None
        and game.kickoff is not None
        and _day(bet.kickoff) == _day(game.kickoff)
    )


def player_of(bet: Bet, named: Named, game: Game | None) -> tuple[PlayerOutlook, Game] | None:
    """The starter a prop is on, with his game. None when it names nobody, or more than one.

    He must play in the bet's game when it has one. An NFL bet whose game names no team is
    in the owner's own words, so his game is the one he plays on the bet's day. Any other
    bet without a game, on another sport or on several games, is on none of his.
    """
    if bet.player is None or bet.sport != NFL:
        return None
    own_words = game is None and not teams_named(bet.event)
    found = [
        (player, his)
        for player, his in named.get(name_key(bet.player), {}).values()
        if his == game or (own_words and _on_day(bet, his))
    ]
    return found[0] if len(found) == 1 else None


def stakes(league: str, side: Side) -> Iterator[Stake]:
    """The starters on one side of a matchup who may still score."""
    for entry in side.entries:
        if entry.player is not None and entry.basis in RIDING:
            to_come = entry.points - entry.so_far
            yield Stake(league, entry.player, entry.basis, to_come, entry.so_far)


def _named(games: Mapping[Game, Sequence[Stake]]) -> Named:
    named: dict[str, dict[str, tuple[PlayerOutlook, Game]]] = {}
    for game, held in games.items():
        for stake in held:
            player = stake.player
            named.setdefault(name_key(player.name), {})[player.player_id] = (player, game)
    return named


def _players(
    games: Sequence[GameStakes], props: Mapping[str, Sequence[Bet]]
) -> tuple[PlayerStakes, ...]:
    mine: dict[str, list[Stake]] = {}
    theirs: dict[str, list[Stake]] = {}
    found: dict[str, PlayerOutlook] = {}
    for game in games:
        for side, held in ((mine, game.mine), (theirs, game.theirs)):
            for stake in held:
                found.setdefault(stake.player.player_id, stake.player)
                side.setdefault(stake.player.player_id, []).append(stake)
    shared = [
        PlayerStakes(
            player,
            tuple(mine.get(key, ())),
            tuple(theirs.get(key, ())),
            tuple(props.get(key, ())),
        )
        for key, player in found.items()
    ]
    return tuple(
        sorted(
            (player for player in shared if player.places > 1),
            key=lambda player: (
                -player.places,
                -sum(stake.to_come for stake in player.mine),
                player.player.name,
            ),
        )
    )


def tally(report: MatchupReport, schedule: Schedule, bets: Sequence[Bet] | None) -> Exposure:
    """What rides on each game still to finish in the report's week.

    `bets` is the bet log, or None when it is not to be read.
    """
    now = report.generated
    week = [
        game for game in schedule.games if (game.season, game.week) == (report.season, report.week)
    ]
    to_finish = [game for game in week if not is_over(game, now)]
    mine: dict[Game, list[Stake]] = {game: [] for game in to_finish}
    theirs: dict[Game, list[Stake]] = {game: [] for game in to_finish}
    left_out = []
    for team in report.teams:
        league = team.entry.league.name
        if team.outlook is None:
            left_out.append(LeftOut(league, team.skipped or ""))
            continue
        for held, side in ((mine, team.outlook.mine), (theirs, team.outlook.opponent)):
            for stake in stakes(league, side):
                game = schedule.game_for(report.season, report.week, stake.player.team)
                if game in held:
                    held[game].append(stake)
    open_bets = None if bets is None else tuple(bet for bet in bets if bet.is_open)
    named = _named({game: [*mine[game], *theirs[game]] for game in to_finish})
    on_game: dict[Game, list[Bet]] = {game: [] for game in to_finish}
    props: dict[str, list[Bet]] = {}
    for bet in open_bets or ():
        game = game_of(bet, week)
        on_player = player_of(bet, named, game)
        if on_player is not None:
            player, game = on_player
            props.setdefault(player.player_id, []).append(bet)
        if game in on_game:
            on_game[game].append(bet)
    games = [
        GameStakes(
            game,
            game.kickoff is not None and game.kickoff <= now,
            tuple(sorted(mine[game], key=lambda stake: -stake.to_come)),
            tuple(sorted(theirs[game], key=lambda stake: -stake.to_come)),
            tuple(on_game[game]),
        )
        for game in to_finish
        if mine[game] or theirs[game] or on_game[game]
    ]
    # A game with no kickoff time yet goes last.
    games.sort(key=lambda item: (item.game.kickoff is None, item.game.kickoff or now))
    return Exposure(
        report.season,
        report.week,
        now,
        tuple(games),
        _players(games, props),
        tuple(left_out),
        open_bets,
        report.source_note,
    )
