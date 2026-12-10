"""A stand-in for The Odds API that serves synthetic data in its format.

The games, prices and ids here are made up. Real responses are never committed.
"""

import json
from typing import Any

import httpx

from sports_tools.odds.the_odds_api import BASE_URL, TheOddsApiClient

API_KEY = "synthetic-key-not-a-real-one"
SPORT = "americanfootball_nfl"
EVENT_ID = "0123456789abcdef0123456789abcdef"
OTHER_EVENT_ID = "fedcba9876543210fedcba9876543210"

EVENTS_PATH = f"/sports/{SPORT}/events"
ODDS_PATH = f"/sports/{SPORT}/odds"
EVENT_ODDS_PATH = f"/sports/{SPORT}/events/{EVENT_ID}/odds"

KICKOFF = "2026-12-13T18:00:00Z"
LAST_UPDATE = "2026-12-10T15:00:00Z"


def event_json(event_id: str = EVENT_ID, **overrides: Any) -> dict[str, Any]:
    event = {
        "id": event_id,
        "sport_key": SPORT,
        "sport_title": "NFL",
        "commence_time": KICKOFF,
        "home_team": "Kansas City Chiefs",
        "away_team": "Dallas Cowboys",
    }
    return event | overrides


def market_json(key: str, outcomes: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
    return {"key": key, "last_update": LAST_UPDATE, "outcomes": outcomes} | overrides


def moneyline_json(home: float = 1.5, away: float = 2.7) -> dict[str, Any]:
    return market_json(
        "h2h",
        [
            {"name": "Kansas City Chiefs", "price": home},
            {"name": "Dallas Cowboys", "price": away},
        ],
    )


def spreads_json() -> dict[str, Any]:
    return market_json(
        "spreads",
        [
            {"name": "Kansas City Chiefs", "price": 1.91, "point": -6.5},
            {"name": "Dallas Cowboys", "price": 1.91, "point": 6.5},
        ],
    )


def passing_yards_json() -> dict[str, Any]:
    return market_json(
        "player_pass_yds",
        [
            {"name": "Over", "description": "Quinn Backer", "price": 1.87, "point": 251.5},
            {"name": "Under", "description": "Quinn Backer", "price": 1.95, "point": 251.5},
        ],
    )


def book_json(key: str, title: str, markets: list[dict[str, Any]]) -> dict[str, Any]:
    # The Odds API still sends a last_update for each book on this call. It is deprecated.
    return {"key": key, "title": title, "last_update": LAST_UPDATE, "markets": markets}


def odds_json() -> list[dict[str, Any]]:
    """Two games. The first has two books; the second has none yet."""
    return [
        event_json(
            bookmakers=[
                book_json("draftkings", "DraftKings", [moneyline_json(), spreads_json()]),
                book_json("fanduel", "FanDuel", [moneyline_json(1.48, 2.8)]),
            ]
        ),
        event_json(
            OTHER_EVENT_ID,
            home_team="Detroit Lions",
            away_team="Green Bay Packers",
            bookmakers=[],
        ),
    ]


def event_odds_json() -> dict[str, Any]:
    return event_json(
        bookmakers=[{"key": "fanduel", "title": "FanDuel", "markets": [passing_yards_json()]}]
    )


def error_json(code: str) -> dict[str, Any]:
    return {
        "message": "A message from the API, which the client never repeats.",
        "error_code": code,
        "details_url": "https://the-odds-api.com/liveapi/guides/v4/api-error-codes.html",
    }


class FakeOddsApi:
    """Answers requests from `routes`, and records every request it receives."""

    def __init__(self) -> None:
        self.routes: dict[str, Any] = {}
        # The path and query of every request, and the API key each one carried.
        self.requests: list[str] = []
        self.keys: list[str | None] = []
        self.sleeps: list[float] = []
        # Responses or errors to give before the routes are consulted.
        self.failures: list[httpx.Response | Exception] = []
        # The quota headers of the next answers.
        self.remaining = 500
        self.used = 0
        self.now = 1_000_000.0

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v4")
        self.requests.append(request.url.raw_path.decode().removeprefix("/v4"))
        self.keys.append(request.headers.get("x-api-key"))
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        if path not in self.routes:
            return httpx.Response(404, json=error_json("EVENT_NOT_FOUND"))
        cost = 0 if path.endswith("/events") else self._cost(request)
        self.remaining -= cost
        self.used += cost
        return httpx.Response(
            200,
            content=json.dumps(self.routes[path]),
            headers={
                "Content-Type": "application/json",
                "x-requests-remaining": str(self.remaining),
                "x-requests-used": str(self.used),
                "x-requests-last": str(cost),
            },
        )

    @staticmethod
    def _cost(request: httpx.Request) -> int:
        """One credit for each market, as long as ten books or fewer are named."""
        return len(request.url.params["markets"].split(","))

    def clock(self) -> float:
        return self.now

    def client(self, **kwargs: Any) -> TheOddsApiClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler), base_url=BASE_URL)
        kwargs.setdefault("clock", self.clock)
        return TheOddsApiClient(API_KEY, http=http, sleep=self.sleeps.append, **kwargs)


def standard_odds_api() -> FakeOddsApi:
    """A fake Odds API with two NFL games, and prices for the first of them."""
    fake = FakeOddsApi()
    fake.routes = {
        EVENTS_PATH: [
            event_json(),
            event_json(OTHER_EVENT_ID, home_team="Detroit Lions", away_team="Green Bay Packers"),
        ],
        ODDS_PATH: odds_json(),
        EVENT_ODDS_PATH: event_odds_json(),
    }
    return fake
