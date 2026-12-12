"""The FastAPI application: the weekly reports as JSON under /api, and the web app's files.

The service has no login. It is meant to run on the owner's own machine and listens on
localhost unless told otherwise. Every GET only reads: nothing changes a league, a file or
a setting, and none reads prices, which cost credits. The few POSTs do what a button in
the web app asks for: read prices, or run the backtest. They are refused unless they come
from the web app itself, so no other website can set one off through the owner's browser.

The betting pages show the owner's promotions, bets and bankroll. They can be switched
off, which the serve command does when it listens beyond this machine.
"""

from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from sports_tools import __version__
from sports_tools.api import reports, schemas
from sports_tools.api.engine import (
    LAST_WEEK,
    Engine,
    EngineError,
    ForbiddenError,
    RosterReview,
    WeekOverError,
    sentence,
)
from sports_tools.bets.models import BetsError
from sports_tools.odds import OddsError, OddsKeyError, OddsQuotaError
from sports_tools.projections.nflverse import ATTRIBUTION, NflverseError
from sports_tools.promos.models import PromoFileError
from sports_tools.review import draft_report, layout, trade_report, waiver_report
from sports_tools.review import report as review_report
from sports_tools.sleeper import SleeperError

# The names a browser on this machine reaches the service by. A request for any other
# host is refused, so a web page elsewhere cannot point a name of its own at the service
# and read the leagues through the owner's browser.
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")

# The header the web app sends with every POST, and its value. A page on another site
# cannot add a header of its own to a request without the browser asking this service
# first, and the service never says yes, so a POST that carries it came from the web app.
ACTION_HEADER = "X-Sports-Tools"
ACTION_VALUE = "1"

NOT_FROM_APP = "This request did not come from the web app, so it was not carried out."

BETTING_OFF = (
    "The betting pages are switched off, because the service has no login and is "
    "listening beyond this computer. Open them on the computer itself, or start the "
    "service with --betting-on-network on a network you trust."
)

# Sent with every answer. The web app loads only its own files, so nothing else is allowed.
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'self'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

CREDITS = (
    "Leagues, rosters and trending adds: Sleeper.",
    ATTRIBUTION,
)

# What the app says under every page, in the README's words: whose project this is, what
# it is not, and where to get help. The legal rules in ROADMAP.md ask for it.
NOTICE = (
    "This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings, "
    "the NFL or nflverse, and nothing in it is betting advice.",
    "Sports betting is for people aged 21 and over. If gambling is a problem for you or "
    "someone you know, call 1-800-GAMBLER.",
)

NOT_BUILT = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Sports Tools</title></head>
<body>
<h1>Sports Tools</h1>
<p>The service is running, but the web app has not been built yet. In the repository, run:</p>
<pre>npm --prefix web ci
npm --prefix web run build</pre>
<p>Then reload this page. The reports are also at <a href="/api/overview">/api/overview</a>.</p>
</body>
</html>
"""

Week = Annotated[
    int | None,
    Query(ge=1, le=LAST_WEEK, description="The week to look at. The current one if left out."),
]
Refresh = Annotated[
    bool,
    Query(description="Read the leagues from Sleeper again, not the answers kept from before."),
]
Year = Annotated[
    int | None,
    Query(ge=1900, le=2200, description="The year to add up. This year if left out."),
]
Season = Annotated[
    int | None,
    Query(
        ge=1900, le=2200, description="The season to review. The latest with leagues if left out."
    ),
]
ReviewedWeek = Annotated[
    int | None,
    Query(
        ge=1, le=LAST_WEEK, description="The one week to review. Every finished one if left out."
    ),
]


def _from_app(x_sports_tools: Annotated[str | None, Header()] = None) -> None:
    """Refuse a request to do something unless the web app sent it."""
    if x_sports_tools != ACTION_VALUE:
        raise ForbiddenError(NOT_FROM_APP)


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


def _add_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def add_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/api/"):
            # The answers are real league data, so no browser or proxy should keep them.
            response.headers["Cache-Control"] = "no-store"
        return response


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(EngineError)
    def engine_error(_: Request, error: EngineError) -> JSONResponse:
        if isinstance(error, WeekOverError):
            # A week that is over is still there to look back at, in its review.
            review = {
                "season": error.season,
                "week": error.week,
                "text": review_report.review_link(error.season, error.week),
            }
            body = {"detail": str(error), "review": review}
            return JSONResponse(body, status_code=error.status)
        return _error(error.status, str(error))

    @app.exception_handler(SleeperError)
    def sleeper_error(_: Request, error: SleeperError) -> JSONResponse:
        return _error(502, str(error))

    @app.exception_handler(NflverseError)
    def nflverse_error(_: Request, error: NflverseError) -> JSONResponse:
        return _error(502, str(error))

    @app.exception_handler(PromoFileError)
    def promo_file_error(_: Request, error: PromoFileError) -> JSONResponse:
        # A file of the owner's that is missing or cannot be used, in the engine's words.
        return _error(409, sentence(str(error)))

    @app.exception_handler(BetsError)
    def bets_error(_: Request, error: BetsError) -> JSONResponse:
        return _error(409, sentence(str(error)))

    @app.exception_handler(OddsError)
    def odds_error(_: Request, error: OddsError) -> JSONResponse:
        if isinstance(error, OddsKeyError):
            return _error(503, sentence(str(error)))
        return _error(429 if isinstance(error, OddsQuotaError) else 502, sentence(str(error)))


def _add_betting_routes(app: FastAPI, engine: Engine, betting: bool) -> None:
    def allowed() -> None:
        if not betting:
            raise ForbiddenError(BETTING_OFF)

    shown = [Depends(allowed)]
    # Where the request came from is checked first, so one from elsewhere learns nothing.
    acted = [Depends(_from_app), Depends(allowed)]

    @app.get("/api/promos", dependencies=shown)
    def promos() -> reports.PromosPage:
        """The best use of each promotion, from prices already read. It reads none."""
        return engine.promos()

    @app.post("/api/promos/prices", dependencies=acted)
    def read_promo_prices() -> reports.PromosPage:
        """Read the prices the promotions need, which can cost credits of The Odds API."""
        return engine.read_promo_prices()

    @app.get("/api/smart-bets", dependencies=shown)
    def smart_bets() -> reports.SmartBetsPage:
        """The prices that beat the fair price, from prices already read. It reads none."""
        return engine.smart_bets()

    @app.post("/api/smart-bets/prices", dependencies=acted)
    def read_smart_bet_prices() -> reports.SmartBetsPage:
        """Read the prices to look through, which can cost credits of The Odds API."""
        return engine.read_smart_bet_prices()

    @app.get("/api/bets", dependencies=shown)
    def bets() -> reports.BetsPage:
        """The bet log: its return, its closing-line value and every bet."""
        return engine.bets()

    @app.get("/api/bets/bankroll", dependencies=shown)
    def bankroll() -> reports.BankrollPage:
        """The bankroll rules, and where the bankroll stands under them."""
        return engine.bankroll()

    @app.get("/api/bets/summary", dependencies=shown)
    def summary(year: Year = None) -> reports.SummaryPage:
        """A year's settled bets added up, for tax records."""
        return engine.summary(year)


def _add_backtest_routes(app: FastAPI, engine: Engine) -> None:
    @app.get("/api/backtest")
    def backtest() -> reports.BacktestPage:
        """The last backtest kept, and whether one is running now."""
        return engine.backtest()

    @app.post("/api/backtest/run", dependencies=[Depends(_from_app)])
    def run_backtest() -> reports.BacktestPage:
        """Run the backtest with its defaults, which takes a while, and keep the result."""
        return engine.run_backtest()


def _add_league_routes(app: FastAPI, engine: Engine) -> None:
    """The pages of one league: its lineup, matchup, waivers and playoffs."""

    @app.get("/api/leagues/{league_id}/lineup")
    def lineup(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.LineupPage:
        """The recommended lineup for one league, with a confidence for each call."""
        found = engine.lineup(league_id, week, refresh=refresh)
        return schemas.lineup_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/waivers")
    def waivers(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.WaiversPage:
        """The waiver targets for one league, each with a drop and a bid."""
        found = engine.waivers(league_id, week, refresh=refresh)
        return schemas.waivers_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/matchup")
    def matchup(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.MatchupPage:
        """The chance to win one league's matchup, as set and with the start/sit changes."""
        found = engine.matchup(league_id, week, refresh=refresh)
        return schemas.matchup_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/playoffs")
    def playoffs(league_id: str, refresh: Refresh = False) -> schemas.PlayoffsPage:
        """The chance to win one league's title, through its playoff bracket.

        It is always from the week it is now, so the page takes no week.
        """
        return schemas.playoffs_page(engine.playoffs(league_id, refresh=refresh))


def _add_review_routes(app: FastAPI, engine: Engine) -> None:
    """The reviews of a season: the lineups, the draft, the trades and the waiver moves."""

    @app.get("/api/review")
    def review(
        season: Season = None, week: ReviewedWeek = None, refresh: Refresh = False
    ) -> reports.ReviewPage:
        """The review of the lineups the user set in a season, every finished week or one."""
        found = engine.review(season, week, refresh=refresh)
        return reports.review_page(
            found.report,
            seasons=found.seasons,
            finished=found.finished,
            week=found.week,
            message=found.message,
        )

    @app.get("/api/review/draft")
    def review_draft(season: Season = None, refresh: Refresh = False) -> reports.RosterReviewPage:
        """The review of the picks the user's teams made in a season's drafts."""
        found = engine.review_draft(season, refresh=refresh)
        return _roster_page(found, layout.draft_layout, draft_report.NOTES)

    @app.get("/api/review/trades")
    def review_trades(season: Season = None, refresh: Refresh = False) -> reports.RosterReviewPage:
        """The review of the trades the user's teams made in a season."""
        found = engine.review_trades(season, refresh=refresh)
        return _roster_page(found, layout.trades_layout, trade_report.NOTES)

    @app.get("/api/review/waivers")
    def review_waivers(season: Season = None, refresh: Refresh = False) -> reports.RosterReviewPage:
        """The review of the players the user's teams picked up and dropped in a season."""
        found = engine.review_waivers(season, refresh=refresh)
        return _roster_page(found, layout.waivers_layout, waiver_report.NOTES)


def _roster_page[R](
    found: RosterReview[R], lay_out: Callable[[R], layout.Layout], notes: Sequence[str]
) -> reports.RosterReviewPage:
    """A season's draft, trades or waiver moves, laid out for the page."""
    return reports.roster_page(
        None if found.report is None else lay_out(found.report),
        season=found.season,
        seasons=found.seasons,
        message=found.message,
        notes=layout.notes(notes),
    )


def _add_routes(app: FastAPI, engine: Engine, betting: bool) -> None:
    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/settings")
    def settings() -> schemas.SettingsOut:
        return schemas.SettingsOut(
            version=__version__,
            sleeper_username=engine.settings.sleeper_username,
            odds_api_key_set=bool(engine.settings.odds_api_key),
            credits=list(CREDITS),
        )

    @app.get("/api/notice")
    def notice() -> schemas.NoticeOut:
        """The notice the app shows under every page."""
        return schemas.NoticeOut(lines=list(NOTICE))

    @app.get("/api/overview")
    def overview(week: Week = None, refresh: Refresh = False) -> schemas.OverviewOut:
        """Every league the user is in, with a line on its lineup for the week."""
        found = engine.overview(week, refresh=refresh)
        return schemas.overview_out(found.user.name, found.report, found.weeks, found.alerts)

    @app.get("/api/alerts")
    def alerts(week: Week = None, refresh: Refresh = False) -> schemas.AlertsPage:
        """What needs fixing in every league's lineup as it is set.

        That is an empty slot, a starter who will not score, or one who may sit.
        """
        found = engine.alerts(week, refresh=refresh)
        return schemas.alerts_page(found.report, found.weeks)

    @app.get("/api/exposure")
    def exposure(week: Week = None, refresh: Refresh = False) -> reports.ExposurePage:
        """What rides on each game across every league, and on the open bets.

        The bets are left out while the betting pages are off.
        """
        found = engine.exposure(week, refresh=refresh, bets=betting)
        return reports.exposure_page(found.report, found.weeks, bets_off=not betting)


def _add_unknown_route(app: FastAPI) -> None:
    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def unknown(rest: str) -> JSONResponse:
        """An address under /api that is not one of the above."""
        return _error(404, "Not found")


def _add_web_app(app: FastAPI, web_dir: Path | None) -> None:
    if web_dir is not None and (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
        return

    @app.get("/", include_in_schema=False)
    def not_built() -> HTMLResponse:
        return HTMLResponse(NOT_BUILT)


def create_app(
    engine: Engine,
    *,
    web_dir: Path | None = None,
    allowed_hosts: Sequence[str] = LOCAL_HOSTS,
    betting: bool = True,
) -> FastAPI:
    """Build the service around an engine. `web_dir` is the built web app, if there is one.

    `betting` is whether the promotions, smart bets and bet log pages answer. They hold
    the owner's money records, so a service that others can reach leaves them off.
    """
    # The interactive documentation page loads its script from a CDN, so it is left out.
    app = FastAPI(
        title="Sports Tools",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    _add_headers(app)
    _add_error_handlers(app)
    _add_routes(app, engine, betting)
    _add_league_routes(app, engine)
    _add_betting_routes(app, engine, betting)
    _add_backtest_routes(app, engine)
    _add_review_routes(app, engine)
    # Last, so that it only catches what none of the above is.
    _add_unknown_route(app)
    _add_web_app(app, web_dir)
    return app
