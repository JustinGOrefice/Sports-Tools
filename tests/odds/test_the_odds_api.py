import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sports_tools.odds.models import (
    DRAFTKINGS,
    FANDUEL,
    OWNER_BOOKS,
    OddsError,
    OddsKeyError,
    OddsNotFoundError,
    OddsQuotaError,
    OddsSource,
)
from sports_tools.odds.the_odds_api import (
    MAX_RETRY_AFTER,
    RATE_LIMIT_WAIT,
    TheOddsApiClient,
    credit_cost,
)
from sports_tools.sleeper.cache import FileCache, MemoryCache
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    OTHER_EVENT_ID,
    SPORT,
    FakeOddsApi,
    error_json,
    event_json,
    market_json,
    standard_odds_api,
)

FETCHED = datetime.fromtimestamp(1_000_000, UTC)
UPDATED = datetime(2026, 12, 10, 15, tzinfo=UTC)

ODDS_REQUEST = (
    f"{ODDS_PATH}?markets=h2h%2Cspreads&bookmakers=draftkings%2Cfanduel"
    "&oddsFormat=decimal&dateFormat=iso"
)


@pytest.fixture
def api() -> FakeOddsApi:
    return standard_odds_api()


def test_the_client_is_an_odds_source(api: FakeOddsApi) -> None:
    source: OddsSource = api.client()

    assert source.usage() is None


def test_events_lists_the_games_without_prices(api: FakeOddsApi) -> None:
    first, second = api.client().events(SPORT)

    assert first.event_id == EVENT_ID
    assert first.sport == SPORT
    assert (first.home_team, first.away_team) == ("Kansas City Chiefs", "Dallas Cowboys")
    assert first.kickoff == datetime(2026, 12, 13, 18, tzinfo=UTC)
    assert first.fetched_at == FETCHED
    assert first.books == ()
    assert second.event_id == OTHER_EVENT_ID
    assert api.requests == [f"{EVENTS_PATH}?dateFormat=iso"]


def test_events_default_to_the_nfl(api: FakeOddsApi) -> None:
    assert len(api.client().events()) == 2


def test_listing_events_is_free(api: FakeOddsApi) -> None:
    client = api.client()

    client.events()
    usage = client.usage()

    assert usage is not None
    assert (usage.remaining, usage.used, usage.last_cost) == (500, 0, 0)


def test_odds_names_the_markets_and_the_books_it_wants(api: FakeOddsApi) -> None:
    api.client().odds(SPORT, ["spreads", "h2h", "h2h"], [FANDUEL, DRAFTKINGS])

    # Each key once, in a fixed order, so the same question is the same request.
    assert api.requests == [ODDS_REQUEST]


def test_odds_parses_each_books_markets(api: FakeOddsApi) -> None:
    game, unpriced = api.client().odds(SPORT, ["h2h", "spreads"], OWNER_BOOKS)

    assert [book.book for book in game.books] == [DRAFTKINGS, FANDUEL]
    draftkings = game.book(DRAFTKINGS)
    assert draftkings is not None
    assert draftkings.title == "DraftKings"
    assert [market.key for market in draftkings.markets] == ["h2h", "spreads"]

    spreads = draftkings.market("spreads")
    assert spreads is not None
    home, away = spreads.outcomes
    assert (home.name, home.price, home.point) == ("Kansas City Chiefs", 1.91, -6.5)
    assert (away.name, away.price, away.point) == ("Dallas Cowboys", 1.91, 6.5)
    assert home.description is None

    fanduel = game.book(FANDUEL)
    assert fanduel is not None
    assert fanduel.market("spreads") is None
    assert game.book("betmgm") is None
    assert unpriced.books == ()


def test_every_price_carries_its_age(api: FakeOddsApi) -> None:
    game = api.client().odds(SPORT, ["h2h"], OWNER_BOOKS)[0]
    book = game.book(FANDUEL)
    assert book is not None
    market = book.market("h2h")
    assert market is not None

    assert market.updated == UPDATED
    assert market.age(UPDATED + timedelta(minutes=42)) == timedelta(minutes=42)
    # A clock that runs behind the provider's does not make a price younger than new.
    assert market.age(UPDATED - timedelta(seconds=5)) == timedelta(0)


def test_a_market_without_an_update_time_is_as_old_as_its_fetch(api: FakeOddsApi) -> None:
    api.routes[EVENT_ODDS_PATH]["bookmakers"][0]["markets"][0].pop("last_update")

    event = api.client().event_odds(SPORT, EVENT_ID, ["player_pass_yds"], [FANDUEL])

    assert event.books[0].markets[0].updated == FETCHED


def test_times_in_another_zone_are_read_as_utc(api: FakeOddsApi) -> None:
    api.routes[EVENTS_PATH] = [event_json(commence_time="2026-12-13T13:00:00-05:00")]

    (event,) = api.client().events()

    assert event.kickoff == datetime(2026, 12, 13, 18, tzinfo=UTC)
    assert event.kickoff.utcoffset() == timedelta(0)


def test_an_event_knows_whether_it_has_started(api: FakeOddsApi) -> None:
    event = api.client().events()[0]

    assert not event.started(event.kickoff - timedelta(seconds=1))
    assert event.started(event.kickoff)


def test_event_odds_reads_player_props_for_one_game(api: FakeOddsApi) -> None:
    event = api.client().event_odds(SPORT, EVENT_ID, ["player_pass_yds"], [FANDUEL])

    assert event.event_id == EVENT_ID
    market = event.books[0].market("player_pass_yds")
    assert market is not None
    over, under = market.outcomes
    assert (over.name, over.description, over.price, over.point) == (
        "Over",
        "Quinn Backer",
        1.87,
        251.5,
    )
    assert under.name == "Under"
    assert api.requests == [
        f"{EVENT_ODDS_PATH}?markets=player_pass_yds&bookmakers=fanduel"
        "&oddsFormat=decimal&dateFormat=iso"
    ]


def test_odds_for_every_game_takes_only_the_featured_markets(api: FakeOddsApi) -> None:
    with pytest.raises(ValueError, match=r"player_pass_yds cannot be read .* event_odds"):
        api.client().odds(SPORT, ["h2h", "player_pass_yds"], OWNER_BOOKS)

    assert api.requests == []


@pytest.mark.parametrize(
    ("markets", "books", "message"),
    [
        ([], [FANDUEL], "at least one market"),
        (["h2h"], [], "at least one book"),
        (["h2h"], ["Fan Duel"], "not a book key"),
        (["h2h"], ["fanduel,draftkings"], "not a book key"),
        (["H2H"], [FANDUEL], "not a market key"),
    ],
)
def test_markets_and_books_are_checked_before_a_call_is_spent(
    api: FakeOddsApi, markets: list[str], books: list[str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        api.client().event_odds(SPORT, EVENT_ID, markets, books)

    assert api.requests == []


def test_the_sport_and_the_event_are_escaped_in_the_path(api: FakeOddsApi) -> None:
    with pytest.raises(OddsNotFoundError):
        api.client().event_odds("odd/sport", "an id?x", ["h2h"], [FANDUEL])

    assert api.requests[0].startswith("/sports/odd%2Fsport/events/an%20id%3Fx/odds?")


def test_the_key_travels_in_a_header_and_never_in_the_address(api: FakeOddsApi) -> None:
    client = api.client()

    client.events()
    client.odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert api.keys == [API_KEY, API_KEY]
    assert all(API_KEY not in request and "apiKey" not in request for request in api.requests)


def test_a_missing_key_is_reported_before_any_call() -> None:
    with pytest.raises(OddsKeyError, match="ODDS_API_KEY"):
        TheOddsApiClient(None)
    with pytest.raises(OddsKeyError, match="ODDS_API_KEY"):
        TheOddsApiClient("")


def test_credit_cost() -> None:
    assert credit_cost(["h2h"], OWNER_BOOKS) == 1
    assert credit_cost(["h2h", "spreads", "totals"], OWNER_BOOKS) == 3
    assert credit_cost(["h2h", "h2h"], [FANDUEL, FANDUEL]) == 1
    # Every ten books named count as one region.
    assert credit_cost(["h2h", "spreads"], [f"book{n}" for n in range(10)]) == 2
    assert credit_cost(["h2h", "spreads"], [f"book{n}" for n in range(11)]) == 4


def test_usage_follows_what_each_answer_reports(api: FakeOddsApi) -> None:
    client = api.client()
    assert client.usage() is None

    client.odds(SPORT, ["h2h", "spreads"], OWNER_BOOKS)
    usage = client.usage()

    assert usage is not None
    assert (usage.remaining, usage.used, usage.last_cost) == (498, 2, 2)
    assert usage.as_of == FETCHED


def test_usage_is_kept_between_runs(api: FakeOddsApi, tmp_path: Path) -> None:
    api.client(cache=FileCache(tmp_path)).odds(SPORT, ["h2h"], OWNER_BOOKS)

    usage = api.client(cache=FileCache(tmp_path)).usage()

    assert usage is not None
    assert (usage.remaining, usage.used, usage.last_cost) == (499, 1, 1)
    assert len(api.requests) == 1


def test_a_usage_report_from_another_month_is_forgotten(api: FakeOddsApi) -> None:
    now = [0.0]
    cache = MemoryCache(clock=lambda: now[0])
    api.client(cache=cache).odds(SPORT, ["h2h"], OWNER_BOOKS)

    now[0] = 32 * 24 * 60 * 60

    assert api.client(cache=cache).usage() is None


@pytest.mark.parametrize("stored", ["not a report", {"remaining": 5}, {"as_of": "yesterday"}])
def test_a_damaged_usage_report_is_ignored(api: FakeOddsApi, stored: object) -> None:
    cache = MemoryCache()
    cache.set("the-odds-api/usage", stored)

    assert api.client(cache=cache).usage() is None


def test_usage_headers_that_are_not_numbers_are_left_out(api: FakeOddsApi) -> None:
    api.failures = [
        httpx.Response(
            200,
            json=[],
            headers={"x-requests-remaining": "499.0", "x-requests-used": "many"},
        )
    ]
    client = api.client()

    client.events()
    usage = client.usage()

    assert usage is not None
    assert (usage.remaining, usage.used, usage.last_cost) == (499, None, None)


def test_an_answer_without_usage_headers_keeps_the_last_report(api: FakeOddsApi) -> None:
    client = api.client()
    client.odds(SPORT, ["h2h"], OWNER_BOOKS)
    api.failures = [httpx.Response(200, json=[])]

    client.events()
    usage = client.usage()

    assert usage is not None
    assert usage.remaining == 499


def test_prices_are_reused_until_they_are_too_old(api: FakeOddsApi) -> None:
    cache = MemoryCache(clock=api.clock)
    client = api.client(cache=cache)

    first = client.odds(SPORT, ["h2h"], OWNER_BOOKS)
    api.now += 9 * 60
    again = client.odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert len(api.requests) == 1
    assert api.used == 1
    # A reused answer keeps the time it was first fetched, so its age stays honest.
    assert again[0].fetched_at == first[0].fetched_at == FETCHED

    api.now += 60
    fresh = client.odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert len(api.requests) == 2
    assert fresh[0].fetched_at == FETCHED + timedelta(minutes=10)


def test_a_caller_can_ask_for_fresher_or_older_prices(api: FakeOddsApi) -> None:
    client = api.client(cache=MemoryCache(clock=api.clock))
    client.odds(SPORT, ["h2h"], OWNER_BOOKS)
    api.now += 5 * 60

    client.odds(SPORT, ["h2h"], OWNER_BOOKS, max_age=60 * 60)
    assert len(api.requests) == 1

    client.odds(SPORT, ["h2h"], OWNER_BOOKS, max_age=60)
    assert len(api.requests) == 2


def test_a_different_question_is_not_answered_from_the_cache(api: FakeOddsApi) -> None:
    client = api.client()

    client.odds(SPORT, ["h2h"], OWNER_BOOKS)
    client.odds(SPORT, ["h2h"], [FANDUEL])
    client.odds(SPORT, ["h2h", "spreads"], OWNER_BOOKS)
    client.odds(SPORT, ["spreads", "h2h"], [DRAFTKINGS, FANDUEL])

    assert len(api.requests) == 3


def test_refresh_fetches_again_and_stores_the_new_answer(api: FakeOddsApi) -> None:
    cache = MemoryCache(clock=api.clock)
    api.client(cache=cache).odds(SPORT, ["h2h"], OWNER_BOOKS)

    api.client(cache=cache, refresh=True).odds(SPORT, ["h2h"], OWNER_BOOKS)
    api.client(cache=cache).odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert len(api.requests) == 2


def test_the_cache_is_shared_between_runs_and_holds_no_key(
    api: FakeOddsApi, tmp_path: Path
) -> None:
    api.client(cache=FileCache(tmp_path, clock=api.clock)).odds(SPORT, ["h2h"], OWNER_BOOKS)

    events = api.client(cache=FileCache(tmp_path, clock=api.clock)).odds(
        SPORT, ["h2h"], OWNER_BOOKS
    )

    assert len(api.requests) == 1
    assert events[0].fetched_at == FETCHED
    assert all(API_KEY not in path.read_text(encoding="utf-8") for path in tmp_path.iterdir())


def test_a_damaged_cache_entry_is_fetched_again(api: FakeOddsApi) -> None:
    cache = MemoryCache()
    client = api.client(cache=cache)
    client.events()
    cache.set(f"the-odds-api{EVENTS_PATH}?dateFormat=iso", ["not", "an", "entry"])

    assert len(client.events()) == 2
    assert len(api.requests) == 2


def test_retries_a_server_error_with_a_growing_wait(api: FakeOddsApi) -> None:
    api.failures = [httpx.Response(503), httpx.Response(500)]

    assert len(api.client().events()) == 2
    assert api.sleeps == [0.5, 1.0]


def test_retries_a_connection_failure(api: FakeOddsApi) -> None:
    api.failures = [httpx.ConnectError("no route")]

    assert len(api.client().events()) == 2
    assert api.sleeps == [0.5]


def test_waits_a_couple_of_seconds_when_rate_limited(api: FakeOddsApi) -> None:
    api.failures = [
        httpx.Response(429, json=error_json("EXCEEDED_FREQ_LIMIT")),
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(429, headers={"Retry-After": "9999"}),
    ]

    assert len(api.client().events()) == 2
    assert api.sleeps == [RATE_LIMIT_WAIT, 7, MAX_RETRY_AFTER]


def test_gives_up_after_the_last_retry(api: FakeOddsApi) -> None:
    api.failures = [httpx.Response(503)] * 3

    with pytest.raises(OddsError, match=r"after 3 attempts \(HTTP 503\)"):
        api.client(max_retries=2).events()

    assert api.sleeps == [0.5, 1.0]


def test_a_failed_answer_is_not_cached(api: FakeOddsApi) -> None:
    client = api.client(max_retries=0)
    api.failures = [httpx.Response(503)]

    with pytest.raises(OddsError):
        client.events()

    assert len(client.events()) == 2


@pytest.mark.parametrize("code", ["MISSING_KEY", "INVALID_KEY", "DEACTIVATED_KEY"])
def test_a_key_the_api_does_not_accept(api: FakeOddsApi, code: str) -> None:
    api.failures = [httpx.Response(401, json=error_json(code))]

    with pytest.raises(OddsKeyError, match=rf"{code}.*ODDS_API_KEY") as caught:
        api.client().events()

    assert API_KEY not in str(caught.value)
    assert api.sleeps == []


def test_an_unauthorized_answer_without_a_code_is_about_the_key(api: FakeOddsApi) -> None:
    api.failures = [httpx.Response(401, text="Unauthorized")]

    with pytest.raises(OddsKeyError, match="HTTP 401"):
        api.client().events()


@pytest.mark.parametrize("status", [401, 429])
def test_a_spent_quota_is_not_retried(api: FakeOddsApi, status: int) -> None:
    api.failures = [httpx.Response(status, json=error_json("OUT_OF_USAGE_CREDITS"))]

    with pytest.raises(OddsQuotaError, match="used up"):
        api.client().odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert len(api.requests) == 1
    assert api.sleeps == []


def test_an_unknown_event_is_not_found(api: FakeOddsApi) -> None:
    with pytest.raises(OddsNotFoundError, match="nothing at"):
        api.client().event_odds(SPORT, OTHER_EVENT_ID, ["h2h"], [FANDUEL])


def test_an_unknown_sport_is_not_found(api: FakeOddsApi) -> None:
    api.failures = [httpx.Response(404, text="Not Found")]

    with pytest.raises(OddsNotFoundError):
        api.client().events("americanfootball_xfl")


def test_a_rejected_request_names_the_code_and_not_the_message(api: FakeOddsApi) -> None:
    api.failures = [httpx.Response(422, json=error_json("INVALID_MARKET"))]

    with pytest.raises(OddsError, match=r"HTTP 422 .*\(INVALID_MARKET\)") as caught:
        api.client().event_odds(SPORT, EVENT_ID, ["not_a_market"], [FANDUEL])

    assert "message from the API" not in str(caught.value)
    assert api.sleeps == []


@pytest.mark.parametrize(
    "body", ["<html>maintenance</html>", '["a list"]', '{"error_code": "lower case words"}']
)
def test_an_error_without_a_usable_code_reports_the_status(api: FakeOddsApi, body: str) -> None:
    api.failures = [httpx.Response(400, text=body)]

    with pytest.raises(OddsError, match=r"HTTP 400 for /sports/americanfootball_nfl/events$"):
        api.client().events()


def test_an_answer_that_is_not_json(api: FakeOddsApi) -> None:
    api.failures = [httpx.Response(200, text="<html>maintenance</html>")]

    with pytest.raises(OddsError, match="not JSON"):
        api.client().events()


def test_an_unexpected_format_names_the_fields_and_not_the_values(api: FakeOddsApi) -> None:
    api.routes[ODDS_PATH] = [{"id": "private-event-id", "sport_key": SPORT}]

    with pytest.raises(OddsError) as caught:
        api.client().odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert "0.commence_time" in str(caught.value)
    assert "private-event-id" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_a_time_without_a_zone_is_rejected(api: FakeOddsApi) -> None:
    api.routes[EVENTS_PATH] = [event_json(commence_time="2026-12-13T18:00:00")]

    with pytest.raises(OddsError, match="commence_time"):
        api.client().events()


@pytest.mark.parametrize("price", [1.0, 0.0, -110])
def test_a_market_with_a_price_that_cannot_be_used_is_skipped(
    api: FakeOddsApi, caplog: pytest.LogCaptureFixture, price: float
) -> None:
    bad = market_json(
        "totals",
        [
            {"name": "Over", "price": price, "point": 44.5},
            {"name": "Under", "price": 1.9, "point": 44.5},
        ],
    )
    empty = market_json("spreads", [])
    api.routes[EVENT_ODDS_PATH]["bookmakers"][0]["markets"] += [bad, empty]

    with caplog.at_level(logging.WARNING):
        event = api.client().event_odds(
            SPORT, EVENT_ID, ["player_pass_yds", "totals", "spreads"], [FANDUEL]
        )

    assert [market.key for market in event.books[0].markets] == ["player_pass_yds"]
    assert "Skipped 2 markets" in caplog.text


def test_a_book_without_a_title_goes_by_its_key(api: FakeOddsApi) -> None:
    api.routes[EVENT_ODDS_PATH]["bookmakers"][0].pop("title")

    event = api.client().event_odds(SPORT, EVENT_ID, ["player_pass_yds"], [FANDUEL])

    assert event.books[0].title == FANDUEL


def test_every_attempt_goes_through_the_rate_limiter(api: FakeOddsApi) -> None:
    class CountingLimiter:
        calls = 0

        def acquire(self) -> None:
            self.calls += 1

    limiter = CountingLimiter()
    api.failures = [httpx.Response(503)]
    client = api.client(limiter=limiter)

    client.events()
    client.odds(SPORT, ["h2h"], OWNER_BOOKS)
    client.odds(SPORT, ["h2h"], OWNER_BOOKS)

    assert limiter.calls == 3


def test_rejects_a_negative_retry_count() -> None:
    with pytest.raises(ValueError, match="max_retries"):
        TheOddsApiClient(API_KEY, max_retries=-1)


def test_closes_its_connection_when_the_block_ends(api: FakeOddsApi) -> None:
    with api.client() as client:
        client.events()

    with pytest.raises(RuntimeError, match="closed"):
        client.odds(SPORT, ["h2h"], OWNER_BOOKS)


def test_the_default_client_points_at_the_odds_api_and_names_itself() -> None:
    with TheOddsApiClient(API_KEY) as client:
        http = client._http

    assert str(http.base_url) == "https://api.the-odds-api.com/v4/"
    assert http.headers["User-Agent"].startswith("sports-tools/")
    # The key is added to each request, not kept in the connection's default headers.
    assert "x-api-key" not in http.headers
