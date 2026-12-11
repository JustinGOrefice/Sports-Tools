"""The owner's current lineup and bench in each league."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sports_tools.sleeper.client import SleeperClient, SleeperError
from sports_tools.sleeper.models import EMPTY_SLOT, League, Matchup, Player, Roster, User

# The label for a starter Sleeper lists beyond the league's starting slots.
UNKNOWN_SLOT = "?"


@dataclass(frozen=True)
class LineupPlayer:
    player_id: str
    name: str
    position: str | None = None
    team: str | None = None
    injury_status: str | None = None


@dataclass(frozen=True)
class LineupSlot:
    slot: str
    player: LineupPlayer | None
    """None when the slot is empty."""


@dataclass(frozen=True)
class TeamLineup:
    team_name: str
    wins: int
    losses: int
    ties: int
    starters: tuple[LineupSlot, ...]
    bench: tuple[LineupPlayer, ...]
    reserve: tuple[LineupPlayer, ...]
    taxi: tuple[LineupPlayer, ...]


@dataclass(frozen=True)
class LeagueLineup:
    league: League
    lineup: TeamLineup | None
    """None when the user has no team in the league."""


def build_lineup(
    league: League, roster: Roster, players: Mapping[str, Player], team_name: str
) -> TeamLineup:
    """Pair a roster's starters with the league's starting slots, and list the rest."""
    slots = league.roster_slots.starting
    starters = []
    for index, player_id in enumerate(roster.starters):
        slot = slots[index] if index < len(slots) else UNKNOWN_SLOT
        player = None if player_id == EMPTY_SLOT else _lineup_player(player_id, players)
        starters.append(LineupSlot(slot, player))
    # Sleeper sends a starter for every slot, but a new roster can have none yet.
    starters.extend(LineupSlot(slot, None) for slot in slots[len(roster.starters) :])
    return TeamLineup(
        team_name=team_name,
        wins=roster.settings.wins,
        losses=roster.settings.losses,
        ties=roster.settings.ties,
        starters=tuple(starters),
        bench=_lineup_players(roster.bench, players),
        reserve=_lineup_players(roster.reserve, players),
        taxi=_lineup_players(roster.taxi, players),
    )


def find_roster(rosters: Iterable[Roster], user_id: str) -> Roster | None:
    """The roster a user owns or co-owns."""
    return next((roster for roster in rosters if roster.is_managed_by(user_id)), None)


def find_opponent(matchups: Sequence[Matchup], mine: Matchup) -> Matchup | None:
    """The other roster in the same game. None when the week has no opponent."""
    if mine.matchup_id is None:
        return None
    return next(
        (
            other
            for other in matchups
            if other.matchup_id == mine.matchup_id and other.roster_id != mine.roster_id
        ),
        None,
    )


def select_leagues(leagues: list[League], wanted: str | None) -> list[League]:
    """The leagues matching an id, or part of a name. Every league when `wanted` is None."""
    if wanted is None:
        return leagues
    by_id = [league for league in leagues if league.league_id == wanted]
    if by_id:
        return by_id
    matches = [league for league in leagues if wanted.casefold() in league.name.casefold()]
    if not matches:
        raise SleeperError(f"No league matches {wanted!r}")
    return matches


def fetch_leagues(
    client: SleeperClient, username: str, season: str | None = None
) -> tuple[User, str, list[League]]:
    """A user, the season looked at, and their leagues in it.

    The season defaults to the one whose leagues are active now.
    """
    user = client.user(username)
    season = season or client.state().current_league_season
    return user, season, client.leagues(user.user_id, season)


def fetch_lineups(
    client: SleeperClient, user: User, leagues: Iterable[League]
) -> list[LeagueLineup]:
    """The user's current lineup in each of the given leagues."""
    lineups = []
    for league in leagues:
        roster = find_roster(client.rosters(league.league_id), user.user_id)
        if roster is None:
            lineups.append(LeagueLineup(league, None))
            continue
        team_name = _team_name(client, league, user)
        lineups.append(
            LeagueLineup(league, build_lineup(league, roster, client.players(), team_name))
        )
    return lineups


def _team_name(client: SleeperClient, league: League, user: User) -> str:
    for member in client.league_users(league.league_id):
        if member.user_id == user.user_id:
            return member.team_name or member.display_name or user.name
    return user.name


def _lineup_player(player_id: str, players: Mapping[str, Player]) -> LineupPlayer:
    player = players.get(player_id)
    if player is None:
        return LineupPlayer(player_id, f"Unknown player {player_id}")
    return LineupPlayer(
        player_id=player_id,
        name=player.name,
        position=player.position,
        team=player.team,
        injury_status=player.injury_status,
    )


def _lineup_players(
    player_ids: Iterable[str], players: Mapping[str, Player]
) -> tuple[LineupPlayer, ...]:
    return tuple(_lineup_player(player_id, players) for player_id in player_ids)
