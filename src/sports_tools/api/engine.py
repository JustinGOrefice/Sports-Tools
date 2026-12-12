"""What the web service asks of the engine, with the slow parts kept between requests.

Each request reads Sleeper through a new client, so the player list and the rosters are
as fresh as the cache's own limits allow, and every client shares one rate limiter. The
projections are slow to build, so one projector for each season is kept in memory for as
long as the nflverse data behind it is reused.

The betting pages read the owner's own promotions file, bet log and bankroll rules, and
the prices already kept from The Odds API. Opening a page never reads prices, because a
read costs credits: only `read_promo_prices` and `read_smart_bet_prices` do, and the
service calls them for a press of a button alone.

Everything returned is real league or betting data. It is sent to the browser and stored
nowhere. The one thing the engine keeps is the result of a backtest it runs, which is
made of public results and made-up leagues.
"""

import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sports_tools.api import reports
from sports_tools.api.reports import PriceState
from sports_tools.api.schemas import Weeks
from sports_tools.backtest.command import (
    BacktestError,
    Choices,
    backtest,
    default_seasons,
    seasons_to_load,
    standard_rules,
)
from sports_tools.backtest.page import FROM_APP, BacktestRun, latest_run, run_page, save_run
from sports_tools.bets.bankroll import BankrollError, load_rules, standing
from sports_tools.bets.log import BetLogError, read_log
from sports_tools.bets.summary import summarize, year_of
from sports_tools.betting import (
    SmartBetChoices,
    boosted_reads,
    promo_markets,
    promo_report,
    read_promo_prices,
    rules_standing,
    smart_bet_report,
    split_promotions,
    stake_plan,
)
from sports_tools.config import Settings
from sports_tools.exposure.tally import Exposure
from sports_tools.lineup.alerts import AlertReport
from sports_tools.lineup.matchup_report import MatchupReport
from sports_tools.lineup.playoffs_report import PlayoffsReport
from sports_tools.lineup.report import Report
from sports_tools.odds import KeptPrices, OddsNotKeptError, OddsSource, TheOddsApiClient
from sports_tools.odds.consensus import CONSENSUS_BOOKS
from sports_tools.odds.the_odds_api import ODDS_MAX_AGE, credit_cost
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import DATASET_MAX_AGE, load_dataset
from sports_tools.projections.outlook import Projector
from sports_tools.projections.sources import build_source
from sports_tools.promos.models import (
    PENNSYLVANIA,
    AnyPromotion,
    BoostedPrice,
    PromoFileError,
    load_promotions,
)
from sports_tools.review import report as review_report
from sports_tools.review.draft_review import DraftsReview, Results, review_drafts, rookie_years
from sports_tools.review.season import Past, SeasonReview, past_weeks, review_season
from sports_tools.review.trade_review import TradesReview, review_trades
from sports_tools.review.waiver_review import WaiversReview, review_waivers
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.cache import Cache, FileCache
from sports_tools.sleeper.client import MAX_CALLS_PER_MINUTE, MINUTE
from sports_tools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import User
from sports_tools.sleeper.ratelimit import RateLimiter
from sports_tools.waivers.report import WaiverReport
from sports_tools.weekly import (
    Week,
    exposure,
    lineup_alerts,
    matchup_chances,
    start_sit,
    title_chances,
    waiver_targets,
    week_over,
)

# Opens a Sleeper client for one request. The argument is whether to skip the cache.
ClientFactory = Callable[[bool], AbstractContextManager[SleeperClient]]

# Loads the nflverse data for the given seasons.
DatasetLoader = Callable[[list[int]], Dataset]

# Opens the odds provider over the cache its answers are kept in. Reading from it can
# cost credits, so only a request the owner made by hand opens one.
OddsFactory = Callable[[Cache], AbstractContextManager[OddsSource]]

# The latest week of an NFL regular season.
LAST_WEEK = 18

# The first season the review offers: Sleeper's fantasy football began in 2017.
FIRST_SEASON = 2017


class EngineError(Exception):
    """A request the engine cannot answer, with the HTTP status that says why."""

    status = 500


class NotConfiguredError(EngineError):
    """The service has not been told whose leagues to read."""

    status = 503


class NotFoundError(EngineError):
    """No such league, no games in the week asked for, or a week that is over."""

    status = 404


class WeekOverError(NotFoundError):
    """A week, or a season, that is over: its review is where to look back at it."""

    def __init__(self, message: str, season: int, week: int | None) -> None:
        super().__init__(message)
        self.season = season
        # None when the whole season is over.
        self.week = week


class ForbiddenError(EngineError):
    """A request the service does not take: from outside the web app, or switched off."""

    status = 403


class CannotError(EngineError):
    """A request that cannot be done as things stand, such as a second backtest at once."""

    status = 409


@dataclass(frozen=True)
class LineupsReview:
    """The review of the lineups set in a season, with the seasons and weeks to choose from."""

    report: SeasonReview
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    # The season's finished weeks, any of which can be reviewed alone.
    finished: list[int]
    # The week reviewed alone, or None for every finished week.
    week: int | None
    # Why nothing is reviewed: no finished week, or the week asked for is not finished.
    message: str | None = None


@dataclass(frozen=True)
class RosterReview[R]:
    """The review of a season's draft, trades or waiver moves, with the seasons to choose."""

    # None when no week of the season is finished, which `message` says.
    report: R | None
    season: int
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    message: str | None = None


@dataclass(frozen=True)
class WeekReport:
    """The start/sit calls for a week, and whose leagues they are."""

    user: User
    report: Report
    weeks: Weeks
    # The alerts on each lineup as it is set, for the overview. None on a league's page.
    alerts: AlertReport | None = None


@dataclass(frozen=True)
class AlertsWeek:
    """What needs fixing in each lineup as it is set."""

    report: AlertReport
    weeks: Weeks


@dataclass(frozen=True)
class WaiverWeek:
    """The waiver targets for a week."""

    report: WaiverReport
    weeks: Weeks


@dataclass(frozen=True)
class MatchupWeek:
    """The chance to win a week's matchup."""

    report: MatchupReport
    weeks: Weeks


@dataclass(frozen=True)
class ExposureWeek:
    """What rides on each game in a week."""

    report: Exposure
    weeks: Weeks


def _boosted_cost(active: Sequence[AnyPromotion], kept: KeptPrices, now: datetime) -> int:
    """What reading the boosted prices' games would cost now, in credits.

    Each of their games is read apart, at a credit for each market, unless prices for it
    are kept from the last ten minutes. Each game is found in the list of its sport's
    games, which is free to read but is not read here: a page reads nothing unasked. A
    boosted price is on one game, so until that list is kept it is counted as one.
    """
    try:
        reads = boosted_reads(active, kept, now)
    except OddsNotKeptError:
        # A market the sport-wide read brings is not read again, as `boosted_reads` has it.
        covered = promo_markets(active)
        return sum(
            credit_cost(
                sorted(set(promotion.market_keys) - set(covered.get(promotion.sports[0], ()))),
                CONSENSUS_BOOKS,
            )
            for promotion in active
            if isinstance(promotion, BoostedPrice)
        )
    return sum(
        credit_cost(read.markets, CONSENSUS_BOOKS)
        for read in reads
        if not kept.holds_event(
            read.sport, read.event_id, read.markets, CONSENSUS_BOOKS, ODDS_MAX_AGE
        )
    )


def sentence(message: str) -> str:
    """An error as the command line words it, with the capital a page starts it with."""
    return message[:1].upper() + message[1:]


def current_time() -> datetime:
    """The time now, in the local time zone."""
    return datetime.now(UTC).astimezone()


class Engine:
    """Answers the web service's questions, one request at a time."""

    def __init__(  # noqa: PLR0913 - every argument but the settings is a named stand-in for tests
        self,
        settings: Settings,
        *,
        clients: ClientFactory | None = None,
        datasets: DatasetLoader | None = None,
        clock: Callable[[], datetime] = current_time,
        prices: Cache | None = None,
        odds: OddsFactory | None = None,
    ) -> None:
        """Every argument but `settings` is for tests, which read no outside service."""
        self.settings = settings
        self._clients = clients or self._open_client
        self._datasets = datasets or self._load_dataset
        self._clock = clock
        # Where the odds provider's answers are kept: the cache the command line shares.
        self._prices: Cache = prices if prices is not None else FileCache(settings.cache_dir)
        self._odds = odds or self._open_odds
        # One read of prices at a time, so two presses cannot both pay for the same ones.
        self._reading = threading.Lock()
        self._backtesting = threading.Lock()
        # The last backtest run here, when the store could not keep it.
        self._unsaved_run: BacktestRun | None = None
        self._limiter = RateLimiter(MAX_CALLS_PER_MINUTE, MINUTE)
        # The engine's caches are plain dictionaries, so requests take turns.
        self._lock = threading.Lock()
        self._projectors: dict[int, tuple[datetime, Projector]] = {}

    def overview(self, week: int | None = None, *, refresh: bool = False) -> WeekReport:
        """The start/sit calls for every league the user is in, and the alerts on each."""
        with self._week(week, refresh) as (context, lineups, weeks):
            alerts = lineup_alerts(context.client, context.user, context.game_week(), lineups)
            return WeekReport(context.user, start_sit(context, lineups), weeks, alerts)

    def alerts(self, week: int | None = None, *, refresh: bool = False) -> AlertsWeek:
        """What needs fixing in every league's lineup as it is set.

        The alerts need no projections, but the schedule is read with the data behind them,
        so the first page of a season waits for that as the others do.
        """
        with self._week(week, refresh) as (context, lineups, weeks):
            report = lineup_alerts(context.client, context.user, context.game_week(), lineups)
            return AlertsWeek(report, weeks)

    def lineup(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> WeekReport:
        """The start/sit calls for one league."""
        with self._week(week, refresh, league_id) as (context, lineups, weeks):
            return WeekReport(context.user, start_sit(context, lineups), weeks)

    def waivers(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> WaiverWeek:
        """The waiver targets for one league."""
        with self._week(week, refresh, league_id) as (context, lineups, weeks):
            return WaiverWeek(waiver_targets(context, lineups), weeks)

    def matchup(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> MatchupWeek:
        """The chance to win one league's matchup."""
        with self._week(week, refresh, league_id) as (context, lineups, weeks):
            return MatchupWeek(matchup_chances(context, lineups), weeks)

    def playoffs(self, league_id: str, *, refresh: bool = False) -> PlayoffsReport:
        """The chance to win one league's title, from the week it is now.

        As with `sports-tools playoffs`, there is no other week to look from.
        """
        with self._week(None, refresh, league_id) as (context, lineups, _weeks):
            return title_chances(context, lineups)

    def exposure(
        self, week: int | None = None, *, refresh: bool = False, bets: bool = True
    ) -> ExposureWeek:
        """What rides on each game across every league, and on the open bets when `bets`."""
        with self._week(week, refresh) as (context, lineups, weeks):
            log = read_log(self.settings.bets_file, missing_ok=True) if bets else None
            return ExposureWeek(exposure(context, lineups, log), weeks)

    def review(
        self, season: int | None = None, week: int | None = None, *, refresh: bool = False
    ) -> LineupsReview:
        """The review of the lineups the user set in a season, every finished week or one.

        It is what `sports-tools review` prints, for the season asked for or the current one.
        """
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            user, seasons, year = self._review_season(client, username, season)
            source = self.settings.projection_source
            past = past_weeks(self._projector(year).dataset, year, source, week)
            empty = SeasonReview(year, past.weeks, source, [])
            finished = list(past.finished)
            if not past.finished:
                message = sentence(review_report.nothing_finished(year))
                return LineupsReview(empty, seasons, finished, week, message)
            if week is not None and not past.weeks:
                message = sentence(review_report.not_finished(year, week))
                return LineupsReview(empty, seasons, finished, week, message)
            lineups = fetch_lineups(client, user, client.leagues(user.user_id, str(year)))
            return LineupsReview(
                review_season(client, user, lineups, past), seasons, finished, week
            )

    def review_draft(
        self, season: int | None = None, *, refresh: bool = False
    ) -> RosterReview[DraftsReview]:
        """The review of the picks the user's teams made in a season's drafts.

        It is what `sports-tools review draft` prints, for the season asked for or the
        latest one with leagues.
        """

        def grade(
            client: SleeperClient, user: User, lineups: list[LeagueLineup], past: Past
        ) -> DraftsReview:
            rookies = rookie_years(client, past.season)
            results = Results(past.dataset, past.season, past.finished, rookies)
            return review_drafts(client, user, lineups, results)

        return self._review_roster(season, refresh, grade)

    def review_trades(
        self, season: int | None = None, *, refresh: bool = False
    ) -> RosterReview[TradesReview]:
        """The review of the trades the user's teams made in a season, as `review trades`."""

        def grade(
            client: SleeperClient, user: User, lineups: list[LeagueLineup], past: Past
        ) -> TradesReview:
            results = Results(past.dataset, past.season, past.finished)
            return review_trades(client, user, lineups, results)

        return self._review_roster(season, refresh, grade)

    def review_waivers(
        self, season: int | None = None, *, refresh: bool = False
    ) -> RosterReview[WaiversReview]:
        """The review of the players the user's teams picked up and dropped, as `review waivers`."""

        def grade(
            client: SleeperClient, user: User, lineups: list[LeagueLineup], past: Past
        ) -> WaiversReview:
            results = Results(past.dataset, past.season, past.finished)
            return review_waivers(client, user, lineups, results)

        return self._review_roster(season, refresh, grade)

    def _review_roster[R](
        self,
        season: int | None,
        refresh: bool,
        grade: Callable[[SleeperClient, User, list[LeagueLineup], Past], R],
    ) -> RosterReview[R]:
        """A review of a season's draft, trades or waiver moves, graded by `grade`."""
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            user, seasons, year = self._review_season(client, username, season)
            source = self.settings.projection_source
            past = past_weeks(self._projector(year).dataset, year, source)
            if not past.finished:
                message = sentence(review_report.nothing_finished(year))
                return RosterReview(None, year, seasons, message)
            lineups = fetch_lineups(client, user, client.leagues(user.user_id, str(year)))
            return RosterReview(grade(client, user, lineups, past), year, seasons)

    def _review_season(
        self, client: SleeperClient, username: str, season: int | None
    ) -> tuple[User, list[int], int]:
        """The user, every season with leagues of theirs, latest first, and the one to review.

        Until the user joins a league of the new season, the latest one with leagues is the
        one reviewed when none is asked for.
        """
        user = client.user(username)
        current = int(client.state().current_league_season)
        seasons = [
            year
            for year in range(current, FIRST_SEASON - 1, -1)
            if client.leagues(user.user_id, str(year))
        ]
        year = season or (seasons[0] if seasons else current)
        if year not in seasons:
            raise NotFoundError(f"{user.name} has no NFL leagues in {year}.")
        return user, seasons, year

    def promos(self) -> reports.PromosPage:
        """The best use of each active promotion, from the prices already kept.

        It reads no prices. Without kept ones it shows the promotions as they were entered.
        """
        now = self._now()
        promotions = self._promotions()
        if isinstance(promotions, str):
            return reports.promos_missing(promotions, now)
        active, expired = split_promotions(promotions, now)
        kept = KeptPrices(self._prices)
        # A rules file or a bet log that cannot be read is an error, as on the smart bets.
        rules = rules_standing(self.settings, now)
        try:
            report = promo_report(active, expired, kept, now, rules)
        except OddsNotKeptError:
            report = None
        cost = sum(
            credit_cost(markets, CONSENSUS_BOOKS)
            for sport, markets in promo_markets(active).items()
            if not kept.holds(sport, markets, CONSENSUS_BOOKS, ODDS_MAX_AGE)
        )
        cost += _boosted_cost(active, kept, now)
        state = self._price_state(kept, cost, needed=bool(active), read=report is not None)
        if report is None:
            return reports.promos_unread(active, expired, now, state)
        return reports.promos_page(report, state)

    def read_promo_prices(self) -> reports.PromosPage:
        """Read the prices the active promotions need, then answer as `promos` does.

        This is the one way the promotions page spends credits. Prices under ten minutes
        old are reused at no cost, as on the command line.
        """
        promotions = self._promotions()
        if not isinstance(promotions, str):
            now = self._now()
            active, _ = split_promotions(promotions, now)
            if active:
                with self._reading, self._odds(self._prices) as source:
                    read_promo_prices(active, source, now)
        return self.promos()

    def _promotions(self) -> list[AnyPromotion] | str:
        """The promotions entered, or what to say when there is no file of them yet."""
        path = self.settings.promos_file
        try:
            return load_promotions(path)
        except PromoFileError as error:
            if path.exists():
                raise
            # No promotion has been entered, which is where everyone starts and not a failure.
            return sentence(str(error))

    def smart_bets(self) -> reports.SmartBetsPage:
        """The bets that beat the fair price, from the prices already kept. It reads none."""
        now = self._now()
        choices = SmartBetChoices()
        plan = stake_plan(self.settings, now)
        kept = KeptPrices(self._prices)
        try:
            report = smart_bet_report(choices, plan, kept, now)
        except OddsNotKeptError:
            report = None
        fresh = kept.holds(choices.sport, choices.markets, CONSENSUS_BOOKS, ODDS_MAX_AGE)
        cost = 0 if fresh else credit_cost(choices.markets, CONSENSUS_BOOKS)
        state = self._price_state(kept, cost, read=report is not None)
        if report is None:
            return reports.smart_bets_unread(now, state)
        return reports.smart_bets_page(report, state)

    def read_smart_bet_prices(self) -> reports.SmartBetsPage:
        """Read the prices the smart bets look through, then answer as `smart_bets` does.

        This is the one way the smart bets page spends credits.
        """
        choices = SmartBetChoices()
        with self._reading, self._odds(self._prices) as source:
            source.odds(choices.sport, choices.markets, CONSENSUS_BOOKS)
        return self.smart_bets()

    def bets(self) -> reports.BetsPage:
        """The bet log: its return, its closing-line value and every bet."""
        now = self._now()
        path = self.settings.bets_file
        try:
            return reports.bets_page(read_log(path), now)
        except BetLogError as error:
            if path.exists():
                raise
            # There is no log yet, which is where every log starts and not a failure.
            return reports.bets_page([], now, notice=sentence(str(error)))

    def bankroll(self) -> reports.BankrollPage:
        """The bankroll rules, and where the bankroll stands under them."""
        now = self._now()
        path = self.settings.bankroll_file
        try:
            rules = load_rules(path)
        except BankrollError as error:
            if path.exists():
                raise
            # No rules have been set, which is the owner's choice and not a failure.
            return reports.bankroll_page(None, now, sentence(str(error)))
        log = read_log(self.settings.bets_file, missing_ok=True)
        return reports.bankroll_page(standing(rules, log, now), now, None)

    def summary(self, year: int | None = None) -> reports.SummaryPage:
        """A year's settled bets added up. The year is this one unless another is asked for."""
        now = self._now()
        log = read_log(self.settings.bets_file, missing_ok=True)
        years = {year_of(bet) for bet in log if not bet.is_open} | {now.year}
        return reports.summary_page(summarize(log, year or now.year), sorted(years), now)

    def backtest(self) -> reports.BacktestPage:
        """The last backtest kept, and whether one is running now."""
        run = self._unsaved_run or latest_run(self.settings)
        return reports.backtest_page(run, self._backtesting.locked())

    def run_backtest(self) -> reports.BacktestPage:
        """Run the backtest with its defaults and keep the result. It takes a while."""
        if not self._backtesting.acquire(blocking=False):
            raise CannotError("A backtest is already running. This page shows it once it is done.")
        try:
            now = self._clock()
            dataset = self._datasets(seasons_to_load(default_seasons(now.date())))
            try:
                report = backtest(standard_rules(), Choices(), self.settings, dataset, now)
            except BacktestError as error:
                raise CannotError(sentence(str(error))) from None
            run = run_page(report, FROM_APP)
            self._unsaved_run = None if save_run(self.settings, run) else run
        finally:
            self._backtesting.release()
        return self.backtest()

    def _now(self) -> datetime:
        """The time now in Eastern time, which the betting reports show, as the books do."""
        return self._clock().astimezone(PENNSYLVANIA)

    def _price_state(
        self, kept: KeptPrices, cost: int, *, read: bool, needed: bool = True
    ) -> PriceState:
        return PriceState(
            read_at=min(kept.fetched) if read and kept.fetched else None,
            cost=cost,
            key_set=bool(self.settings.odds_api_key),
            usage=kept.usage(),
            needed=needed,
        )

    @contextmanager
    def _week(
        self, week: int | None, refresh: bool, league_id: str | None = None
    ) -> Iterator[tuple[Week, list[LeagueLineup], Weeks]]:
        """What a request needs to look at one week, for every league or for one."""
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            user, season, leagues = fetch_leagues(client, username)
            if league_id is not None:
                leagues = [league for league in leagues if league.league_id == league_id]
                if not leagues:
                    raise NotFoundError(f"{user.name} has no league with that id in {season}.")
            year = int(season)
            projector = self._projector(year)
            schedule = projector.dataset.schedule
            state = client.state()
            week = week or state.week
            over = week_over(state, year, week)
            if over is not None:
                # The review looks back at the week, or at the whole of a season that is over.
                reviewed = week if year == int(state.season) else None
                raise WeekOverError(sentence(over), year, reviewed)
            if not schedule.has_games(year, week):
                raise NotFoundError(
                    f"The schedule has no regular-season games in week {week} of {season}."
                )
            weeks = Weeks(
                [
                    number
                    for number in range(1, LAST_WEEK + 1)
                    if schedule.has_games(year, number) and week_over(state, year, number) is None
                ],
                state.week,
            )
            lineups = fetch_lineups(client, user, leagues)
            now = self._clock()
            yield Week(client, user, projector, client.players(), year, week, now), lineups, weeks

    def _username(self) -> str:
        """The Sleeper user whose leagues the service reads."""
        username = self.settings.sleeper_username
        if not username:
            raise NotConfiguredError(
                "No Sleeper username is set. Add SLEEPER_USERNAME to .env and start the "
                "server again."
            )
        return username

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

    @contextmanager
    def _open_odds(self, cache: Cache) -> Iterator[OddsSource]:
        with TheOddsApiClient(self.settings.odds_api_key, cache=cache) as source:
            yield source

    def _load_dataset(self, seasons: list[int]) -> Dataset:
        cache_dir = self.settings.cache_dir
        return load_dataset(seasons, cache_dir / "nflverse", FileCache(cache_dir))
