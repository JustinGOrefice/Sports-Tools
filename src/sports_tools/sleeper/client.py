"""A client for Sleeper's documented, read-only API (https://docs.sleeper.com/).

Sleeper allows non-commercial use of this API without a login, asks callers to stay under
1,000 calls a minute and to fetch the player list at most once a day. The client calls
only documented endpoints. ROADMAP.md, "Phase 0 findings", has the terms it works within.
"""

import logging
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from types import TracebackType
from typing import Literal, Self
from urllib.parse import quote, urlencode

import httpx
from pydantic import TypeAdapter, ValidationError

from sports_tools import __version__
from sports_tools.sleeper.cache import Cache, MemoryCache
from sports_tools.sleeper.models import (
    BracketMatch,
    Draft,
    DraftPick,
    League,
    LeagueUser,
    Matchup,
    NflState,
    Player,
    Roster,
    Transaction,
    TrendingPlayer,
    User,
)
from sports_tools.sleeper.ratelimit import RateLimiter

logger = logging.getLogger(__name__)

BASE_URL = "https://api.sleeper.app/v1"
SPORT = "nfl"

# A tenth of the 1,000 calls a minute Sleeper asks callers to stay under.
MAX_CALLS_PER_MINUTE = 100

MINUTE = 60.0
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# How long a response is reused before it is fetched again, in seconds.
USER_MAX_AGE = DAY
STATE_MAX_AGE = HOUR
LEAGUES_MAX_AGE = HOUR
LEAGUE_MAX_AGE = 15 * MINUTE
LEAGUE_USERS_MAX_AGE = HOUR
ROSTERS_MAX_AGE = 5 * MINUTE
MATCHUPS_MAX_AGE = 5 * MINUTE
BRACKET_MAX_AGE = 5 * MINUTE
TRENDING_MAX_AGE = HOUR
DRAFTS_MAX_AGE = HOUR
DRAFT_PICKS_MAX_AGE = HOUR
TRANSACTIONS_MAX_AGE = 15 * MINUTE
# Sleeper: the player list "is intended only to be used once per day at most".
PLAYERS_MAX_AGE = DAY

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_AFTER = 60.0

_USER = TypeAdapter(User)
_LEAGUE = TypeAdapter(League)
_STATE = TypeAdapter(NflState)
_PLAYER = TypeAdapter(Player)
_LEAGUES = TypeAdapter(list[League])
_ROSTERS = TypeAdapter(list[Roster])
_LEAGUE_USERS = TypeAdapter(list[LeagueUser])
_MATCHUPS = TypeAdapter(list[Matchup])
_BRACKET = TypeAdapter(list[BracketMatch])
_TRENDING = TypeAdapter(list[TrendingPlayer])
_DRAFT = TypeAdapter(Draft)
_DRAFTS = TypeAdapter(list[Draft])
_DRAFT_PICKS = TypeAdapter(list[DraftPick])
_TRANSACTIONS = TypeAdapter(list[Transaction])


class SleeperError(Exception):
    """Sleeper could not be reached, or answered with something unusable."""


class SleeperNotFoundError(SleeperError):
    """Sleeper has no such user or league."""


class SleeperClient:
    """Reads users, leagues, rosters, matchups, transactions, drafts and players.

    It cannot change anything.
    """

    def __init__(  # noqa: PLR0913 - every argument is an optional, named collaborator
        self,
        *,
        http: httpx.Client | None = None,
        cache: Cache | None = None,
        limiter: RateLimiter | None = None,
        max_retries: int = 3,
        backoff: float = 0.5,
        refresh: bool = False,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Build a client.

        `refresh` skips the cache for everything except the player list, which is still
        fetched at most once a day.
        """
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self._http = http or httpx.Client(
            base_url=BASE_URL,
            timeout=30.0,
            headers={"User-Agent": f"sports-tools/{__version__}"},
        )
        self._cache: Cache = cache if cache is not None else MemoryCache()
        self._limiter = limiter or RateLimiter(MAX_CALLS_PER_MINUTE, MINUTE)
        self._max_retries = max_retries
        self._backoff = backoff
        self._refresh = refresh
        self._sleep = sleep
        self._clock = clock
        self._players: dict[str, Player] | None = None
        self._players_as_of: datetime | None = None

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def user(self, username_or_id: str) -> User:
        data = self._get(f"/user/{quote(username_or_id, safe='')}", max_age=USER_MAX_AGE)
        if data is None:
            raise SleeperNotFoundError(f"Sleeper has no user named {username_or_id!r}")
        return _parse(_USER, data, "user")

    def leagues(self, user_id: str, season: str) -> list[League]:
        """The user's NFL leagues in a season."""
        path = f"/user/{quote(user_id, safe='')}/leagues/{SPORT}/{quote(season, safe='')}"
        return _parse(_LEAGUES, self._get(path, max_age=LEAGUES_MAX_AGE) or [], "leagues")

    def league(self, league_id: str) -> League:
        data = self._get(self._league_path(league_id), max_age=LEAGUE_MAX_AGE)
        if data is None:
            raise SleeperNotFoundError(f"Sleeper has no league with the id {league_id!r}")
        return _parse(_LEAGUE, data, "league")

    def rosters(self, league_id: str) -> list[Roster]:
        path = f"{self._league_path(league_id)}/rosters"
        return _parse(_ROSTERS, self._get(path, max_age=ROSTERS_MAX_AGE) or [], "rosters")

    def league_users(self, league_id: str) -> list[LeagueUser]:
        path = f"{self._league_path(league_id)}/users"
        data = self._get(path, max_age=LEAGUE_USERS_MAX_AGE) or []
        return _parse(_LEAGUE_USERS, data, "league users")

    def matchups(self, league_id: str, week: int) -> list[Matchup]:
        path = f"{self._league_path(league_id)}/matchups/{week}"
        return _parse(_MATCHUPS, self._get(path, max_age=MATCHUPS_MAX_AGE) or [], "matchups")

    def winners_bracket(self, league_id: str) -> list[BracketMatch]:
        """The playoff bracket for the title, with the games for third and fifth place.

        Empty when Sleeper has none, as for a league without playoffs. Before the playoffs
        Sleeper fills it from the standings as they are.
        """
        path = f"{self._league_path(league_id)}/winners_bracket"
        return _parse(_BRACKET, self._get(path, max_age=BRACKET_MAX_AGE) or [], "playoff bracket")

    def transactions(self, league_id: str, week: int) -> list[Transaction]:
        """The league's trades, waiver claims and free-agent moves in one week."""
        path = f"{self._league_path(league_id)}/transactions/{week}"
        data = self._get(path, max_age=TRANSACTIONS_MAX_AGE) or []
        return _parse(_TRANSACTIONS, data, "transactions")

    def drafts(self, league_id: str) -> list[Draft]:
        """The league's drafts, the latest first. A dynasty league can have several."""
        path = f"{self._league_path(league_id)}/drafts"
        return _parse(_DRAFTS, self._get(path, max_age=DRAFTS_MAX_AGE) or [], "drafts")

    def draft(self, draft_id: str) -> Draft:
        """One draft, with the roster each column of its board began with."""
        data = self._get(f"/draft/{quote(draft_id, safe='')}", max_age=DRAFTS_MAX_AGE)
        if data is None:
            raise SleeperNotFoundError(f"Sleeper has no draft with the id {draft_id!r}")
        return _parse(_DRAFT, data, "draft")

    def draft_picks(self, draft_id: str) -> list[DraftPick]:
        """Every pick made in a draft so far."""
        path = f"/draft/{quote(draft_id, safe='')}/picks"
        data = self._get(path, max_age=DRAFT_PICKS_MAX_AGE) or []
        return _parse(_DRAFT_PICKS, data, "draft picks")

    def state(self) -> NflState:
        """The current NFL season and week."""
        data = self._get(f"/state/{SPORT}", max_age=STATE_MAX_AGE)
        return _parse(_STATE, data, "state")

    def players(self) -> dict[str, Player]:
        """Every NFL player, keyed by player id.

        The response is about 5 MB. It is cached for a day, whatever `refresh` says.
        """
        if self._players is None:
            stored_at, data = self._get_entry(
                f"/players/{SPORT}", max_age=PLAYERS_MAX_AGE, ignore_refresh=True
            )
            if not isinstance(data, dict):
                raise SleeperError("Sleeper's player list was not in the expected format")
            self._players = _parse_players(data)
            self._players_as_of = datetime.fromtimestamp(stored_at, UTC)
        return self._players

    @property
    def players_as_of(self) -> datetime | None:
        """When the player list `players` gave was fetched from Sleeper. None before then.

        The injury statuses in it are as of this time.
        """
        return self._players_as_of

    def trending(
        self, kind: Literal["add", "drop"], *, lookback_hours: int = 24, limit: int = 25
    ) -> list[TrendingPlayer]:
        """The players added or dropped most across Sleeper.

        Sleeper asks for attribution wherever this data is shown.
        """
        data = self._get(
            f"/players/{SPORT}/trending/{kind}",
            params={"lookback_hours": lookback_hours, "limit": limit},
            max_age=TRENDING_MAX_AGE,
        )
        return _parse(_TRENDING, data or [], "trending players")

    @staticmethod
    def _league_path(league_id: str) -> str:
        return f"/league/{quote(league_id, safe='')}"

    def _get(
        self,
        path: str,
        *,
        max_age: float,
        params: Mapping[str, int] | None = None,
        ignore_refresh: bool = False,
    ) -> object:
        return self._get_entry(path, max_age=max_age, params=params, ignore_refresh=ignore_refresh)[
            1
        ]

    def _get_entry(
        self,
        path: str,
        *,
        max_age: float,
        params: Mapping[str, int] | None = None,
        ignore_refresh: bool = False,
    ) -> tuple[float, object]:
        """The response and when it was fetched, from the cache if it holds a recent one."""
        key = f"{path}?{urlencode(sorted(params.items()))}" if params else path
        if ignore_refresh or not self._refresh:
            cached = self._cache.entry(key, max_age)
            if cached is not None:
                return cached
        fetched_at = self._clock()
        data = self._fetch(path, params)
        if data is not None:
            self._cache.set(key, data)
        return fetched_at, data

    def _fetch(self, path: str, params: Mapping[str, int] | None) -> object:
        failure = ""
        for attempt in range(self._max_retries + 1):
            self._limiter.acquire()
            delay: float | None = None
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as error:
                failure = type(error).__name__
            else:
                if response.status_code not in RETRY_STATUSES:
                    return _decode(response, path)
                failure = f"HTTP {response.status_code}"
                delay = _retry_after(response)
            if attempt < self._max_retries:
                wait = delay if delay is not None else self._backoff * 2**attempt
                logger.warning("Sleeper request to %s failed (%s); retrying", path, failure)
                self._sleep(wait)
        attempts = self._max_retries + 1
        raise SleeperError(f"Sleeper did not answer {path} after {attempts} attempts ({failure})")


def _decode(response: httpx.Response, path: str) -> object:
    if response.status_code == httpx.codes.NOT_FOUND:
        raise SleeperNotFoundError(f"Sleeper has nothing at {path}")
    if response.is_error:
        raise SleeperError(f"Sleeper answered HTTP {response.status_code} for {path}")
    try:
        data: object = response.json()
    except ValueError as error:
        raise SleeperError(f"Sleeper's answer for {path} was not JSON") from error
    return data


def _retry_after(response: httpx.Response) -> float | None:
    """The wait a Retry-After header asks for, when it gives one in seconds."""
    try:
        seconds = float(response.headers.get("Retry-After", ""))
    except ValueError:
        return None
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


def _parse[T](adapter: TypeAdapter[T], data: object, what: str) -> T:
    try:
        return adapter.validate_python(data)
    except ValidationError as error:
        # The message names the fields at fault and leaves the response's values out.
        fields = sorted({".".join(str(part) for part in issue["loc"]) for issue in error.errors()})
        raise SleeperError(
            f"Sleeper's {what} response was not in the expected format (fields: "
            f"{', '.join(fields[:5])})"
        ) from None


def _parse_players(data: Mapping[str, object]) -> dict[str, Player]:
    """Parse the player list one row at a time, so one odd row does not lose the rest."""
    players: dict[str, Player] = {}
    skipped = 0
    for player_id, row in data.items():
        try:
            players[player_id] = _PLAYER.validate_python(row)
        except ValidationError:
            skipped += 1
    if skipped:
        logger.warning("Skipped %d players that were not in the expected format", skipped)
    return players
