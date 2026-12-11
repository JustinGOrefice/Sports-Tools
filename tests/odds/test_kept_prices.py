"""Reading the prices already kept, which never calls The Odds API."""

import pytest

from sports_tools.odds import KeptPrices, OddsNotKeptError
from sports_tools.odds.the_odds_api import KEPT_MAX_AGE, ODDS_MAX_AGE
from sports_tools.sleeper.cache import MemoryCache
from tests.odds.fakes import EVENT_ID, SPORT, FakeOddsApi, standard_odds_api

MARKETS = ["h2h", "spreads"]
BOOKS = ["fanduel", "draftkings"]


@pytest.fixture
def odds_api() -> FakeOddsApi:
    return standard_odds_api()


@pytest.fixture
def cache(odds_api: FakeOddsApi) -> MemoryCache:
    return MemoryCache(clock=odds_api.clock)


def test_nothing_kept_is_an_error_and_not_a_fetch(
    odds_api: FakeOddsApi, cache: MemoryCache
) -> None:
    kept = KeptPrices(cache)

    with pytest.raises(OddsNotKeptError):
        kept.odds(SPORT, MARKETS, BOOKS)
    with pytest.raises(OddsNotKeptError):
        kept.events(SPORT)
    with pytest.raises(OddsNotKeptError):
        kept.event_odds(SPORT, EVENT_ID, ["player_pass_yds"], BOOKS)

    assert kept.usage() is None
    assert kept.fetched == []
    assert odds_api.requests == []


def test_prices_a_client_read_are_given_back_without_a_call(
    odds_api: FakeOddsApi, cache: MemoryCache
) -> None:
    with odds_api.client(cache=cache) as client:
        read = client.odds(SPORT, MARKETS, BOOKS)
        client.events(SPORT)
        game = client.event_odds(SPORT, EVENT_ID, ["player_pass_yds"], BOOKS)
    calls = len(odds_api.requests)
    odds_api.now += 3 * 60 * 60

    kept = KeptPrices(cache)

    # The books and markets may be named in any order: the answer kept is the same one.
    assert kept.odds(SPORT, list(reversed(MARKETS)), list(reversed(BOOKS))) == read
    assert [event.event_id for event in kept.events(SPORT)] == [event.event_id for event in read]
    assert kept.event_odds(SPORT, EVENT_ID, ["player_pass_yds"], BOOKS) == game
    assert len(odds_api.requests) == calls
    # Every answer says when it was read, three hours ago.
    assert {moment.timestamp() for moment in kept.fetched} == {odds_api.now - 3 * 60 * 60}
    usage = kept.usage()
    assert usage is not None
    assert usage.remaining == 500 - len(MARKETS) - 1


def test_other_markets_are_not_kept_just_because_some_are(
    odds_api: FakeOddsApi, cache: MemoryCache
) -> None:
    with odds_api.client(cache=cache) as client:
        client.odds(SPORT, MARKETS, BOOKS)

    with pytest.raises(OddsNotKeptError):
        KeptPrices(cache).odds(SPORT, ["h2h"], BOOKS)


def test_kept_prices_are_dropped_after_a_day(odds_api: FakeOddsApi, cache: MemoryCache) -> None:
    with odds_api.client(cache=cache) as client:
        client.odds(SPORT, MARKETS, BOOKS)

    odds_api.now += KEPT_MAX_AGE - 1
    assert KeptPrices(cache).odds(SPORT, MARKETS, BOOKS)

    odds_api.now += 1
    with pytest.raises(OddsNotKeptError):
        KeptPrices(cache).odds(SPORT, MARKETS, BOOKS)


def test_holds_says_whether_a_client_would_reuse_the_prices(
    odds_api: FakeOddsApi, cache: MemoryCache
) -> None:
    kept = KeptPrices(cache)
    assert not kept.holds(SPORT, MARKETS, BOOKS, ODDS_MAX_AGE)

    with odds_api.client(cache=cache) as client:
        client.odds(SPORT, MARKETS, BOOKS)
    assert kept.holds(SPORT, MARKETS, BOOKS, ODDS_MAX_AGE)

    odds_api.now += ODDS_MAX_AGE
    assert not kept.holds(SPORT, MARKETS, BOOKS, ODDS_MAX_AGE)
    assert kept.holds(SPORT, MARKETS, BOOKS, KEPT_MAX_AGE)


def test_holds_event_says_whether_one_game_s_prices_would_be_reused(
    odds_api: FakeOddsApi, cache: MemoryCache
) -> None:
    kept = KeptPrices(cache)
    props = ["player_pass_yds"]
    assert not kept.holds_event(SPORT, EVENT_ID, props, BOOKS, ODDS_MAX_AGE)

    with odds_api.client(cache=cache) as client:
        client.event_odds(SPORT, EVENT_ID, props, BOOKS)
    assert kept.holds_event(SPORT, EVENT_ID, props, BOOKS, ODDS_MAX_AGE)
    assert not kept.holds_event(SPORT, EVENT_ID, ["player_rush_yds"], BOOKS, ODDS_MAX_AGE)
    assert not kept.holds_event(SPORT, "another-game", props, BOOKS, ODDS_MAX_AGE)

    odds_api.now += ODDS_MAX_AGE
    assert not kept.holds_event(SPORT, EVENT_ID, props, BOOKS, ODDS_MAX_AGE)
    assert kept.holds_event(SPORT, EVENT_ID, props, BOOKS, KEPT_MAX_AGE)


def test_a_list_of_games_is_not_counted_among_the_prices_given_out(
    odds_api: FakeOddsApi, cache: MemoryCache
) -> None:
    with odds_api.client(cache=cache) as client:
        client.events(SPORT)
        odds_api.now += 300
        client.event_odds(SPORT, EVENT_ID, ["player_pass_yds"], BOOKS)

    kept = KeptPrices(cache)
    assert len(kept.events(SPORT)) == 2
    assert kept.fetched == []
    read_at = kept.event_odds(SPORT, EVENT_ID, ["player_pass_yds"], BOOKS).fetched_at
    # The list of games is five minutes older than the prices, and is not their age.
    assert kept.fetched == [read_at]
