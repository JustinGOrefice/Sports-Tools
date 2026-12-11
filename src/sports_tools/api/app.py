"""The FastAPI application: the weekly reports as JSON under /api, and the web app's files.

The service has no login. It is meant to run on the owner's own machine and listens on
localhost unless told otherwise. It only reads: nothing here changes a league, a file or
a setting.
"""

from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from sports_tools import __version__
from sports_tools.api import schemas
from sports_tools.api.engine import Engine, EngineError
from sports_tools.projections.nflverse import ATTRIBUTION, NflverseError
from sports_tools.sleeper import SleeperError

# The names a browser on this machine reaches the service by. A request for any other
# host is refused, so a web page elsewhere cannot point a name of its own at the service
# and read the leagues through the owner's browser.
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")

# The latest week of an NFL regular season.
LAST_WEEK = 18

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
        return _error(error.status, str(error))

    @app.exception_handler(SleeperError)
    def sleeper_error(_: Request, error: SleeperError) -> JSONResponse:
        return _error(502, str(error))

    @app.exception_handler(NflverseError)
    def nflverse_error(_: Request, error: NflverseError) -> JSONResponse:
        return _error(502, str(error))


def _add_routes(app: FastAPI, engine: Engine) -> None:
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

    @app.get("/api/overview")
    def overview(week: Week = None, refresh: Refresh = False) -> schemas.OverviewOut:
        """Every league the user is in, with a line on its lineup for the week."""
        found = engine.overview(week, refresh=refresh)
        return schemas.overview_out(found.user.name, found.report)

    @app.get("/api/leagues/{league_id}/lineup")
    def lineup(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.LineupPage:
        """The recommended lineup for one league, with a confidence for each call."""
        return schemas.lineup_page(engine.lineup(league_id, week, refresh=refresh).report)

    @app.get("/api/leagues/{league_id}/waivers")
    def waivers(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.WaiversPage:
        """The waiver targets for one league, each with a drop and a bid."""
        return schemas.waivers_page(engine.waivers(league_id, week, refresh=refresh))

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
) -> FastAPI:
    """Build the service around an engine. `web_dir` is the built web app, if there is one."""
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
    _add_routes(app, engine)
    _add_web_app(app, web_dir)
    return app
