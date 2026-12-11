"""What the web service asks of the engine, with the slow parts kept between requests.

Each request reads Sleeper through a new client, so the player list and the rosters are
as fresh as the cache's own limits allow, and every client shares one rate limiter. The
projections are slow to build, so one projector for each season is kept in memory for as
long as the nflverse data behind it is reused.

Everything returned is real league data. It is sent to the browser and stored nowhere.
"""

import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sports_tools.config import Settings
from sports_tools.lineup.report import Report
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import DATASET_MAX_AGE, load_dataset
from sports_tools.projections.outlook import Projector
from sports_tools.projections.sources import build_source
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.cache import FileCache
from sports_tools.sleeper.client import MAX_CALLS_PER_MINUTE, MINUTE
from sports_tools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import User
from sports_tools.sleeper.ratelimit import RateLimiter
from sports_tools.waivers.report import WaiverReport
from sports_tools.weekly import Week, start_sit, waiver_targets

# Opens a Sleeper client for one request. The argument is whether to skip the cache.
ClientFactory = Callable[[bool], AbstractContextManager[SleeperClient]]

# Loads the nflverse data for the given seasons.
DatasetLoader = Callable[[list[int]], Dataset]


class EngineError(Exception):
    """A request the engine cannot answer, with the HTTP status that says why."""

    status = 500


class NotConfiguredError(EngineError):
    """The service has not been told whose leagues to read."""

    status = 503


class NotFoundError(EngineError):
    """No such league, or no games in the week asked for."""

    status = 404


@dataclass(frozen=True)
class WeekReport:
    """The start/sit calls for a week, and whose leagues they are."""

    user: User
    report: Report


def current_time() -> datetime:
    """The time now, in the local time zone."""
    return datetime.now(UTC).astimezone()


class Engine:
    """Answers the web service's questions, one request at a time."""

    def __init__(
        self,
        settings: Settings,
        *,
        clients: ClientFactory | None = None,
        datasets: DatasetLoader | None = None,
        clock: Callable[[], datetime] = current_time,
    ) -> None:
        """`clients`, `datasets` and `clock` are for tests, which read no outside service."""
        self.settings = settings
        self._clients = clients or self._open_client
        self._datasets = datasets or self._load_dataset
        self._clock = clock
        self._limiter = RateLimiter(MAX_CALLS_PER_MINUTE, MINUTE)
        # The engine's caches are plain dictionaries, so requests take turns.
        self._lock = threading.Lock()
        self._projectors: dict[int, tuple[datetime, Projector]] = {}

    def overview(self, week: int | None = None, *, refresh: bool = False) -> WeekReport:
        """The start/sit calls for every league the user is in."""
        with self._week(week, refresh) as (context, lineups):
            return WeekReport(context.user, start_sit(context, lineups))

    def lineup(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> WeekReport:
        """The start/sit calls for one league."""
        with self._week(week, refresh, league_id) as (context, lineups):
            return WeekReport(context.user, start_sit(context, lineups))

    def waivers(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> WaiverReport:
        """The waiver targets for one league."""
        with self._week(week, refresh, league_id) as (context, lineups):
            return waiver_targets(context, lineups)

    @contextmanager
    def _week(
        self, week: int | None, refresh: bool, league_id: str | None = None
    ) -> Iterator[tuple[Week, list[LeagueLineup]]]:
        """What a request needs to look at one week, for every league or for one."""
        username = self.settings.sleeper_username
        if not username:
            raise NotConfiguredError(
                "No Sleeper username is set. Add SLEEPER_USERNAME to .env and start the "
                "server again."
            )
        with self._lock, self._clients(refresh) as client:
            user, season, leagues = fetch_leagues(client, username)
            if league_id is not None:
                leagues = [league for league in leagues if league.league_id == league_id]
                if not leagues:
                    raise NotFoundError(f"{user.name} has no league with that id in {season}.")
            year = int(season)
            projector = self._projector(year)
            week = week or client.state().week
            if not projector.dataset.schedule.has_games(year, week):
                raise NotFoundError(
                    f"The schedule has no regular-season games in week {week} of {season}."
                )
            lineups = fetch_lineups(client, user, leagues)
            now = self._clock()
            yield Week(client, user, projector, client.players(), year, week, now), lineups

    def _projector(self, season: int) -> Projector:
        """The projector for a season, built again once its data is due to be read again."""
        now = self._clock()
        kept = self._projectors.get(season)
        if kept is not None and now - kept[0] < timedelta(seconds=DATASET_MAX_AGE):
            return kept[1]
        dataset = self._datasets([season - 1, season])
        source = build_source(self.settings.projection_source, dataset)
        projector = Projector(dataset, source=source)
        self._projectors[season] = (now, projector)
        return projector

    @contextmanager
    def _open_client(self, refresh: bool) -> Iterator[SleeperClient]:
        with SleeperClient(
            cache=FileCache(self.settings.cache_dir), limiter=self._limiter, refresh=refresh
        ) as client:
            yield client

    def _load_dataset(self, seasons: list[int]) -> Dataset:
        cache_dir = self.settings.cache_dir
        return load_dataset(seasons, cache_dir / "nflverse", FileCache(cache_dir))
