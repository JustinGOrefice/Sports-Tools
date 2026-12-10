"""Calls to the real Odds API. They are skipped unless asked for, and without a key:

    uv run pytest -m integration --no-cov

They need ODDS_API_KEY in the environment or in `.env`. Listing events is free. Reading
one market at one book costs one credit of the month's quota. Nothing is kept.
"""

import pytest

from sports_tools.config import load_settings
from sports_tools.odds.models import FANDUEL, MONEYLINE
from sports_tools.odds.the_odds_api import NFL, TheOddsApiClient

pytestmark = pytest.mark.integration


@pytest.fixture
def client() -> TheOddsApiClient:
    api_key = load_settings().odds_api_key
    if not api_key:
        pytest.skip("ODDS_API_KEY is not set")
    return TheOddsApiClient(api_key)


def test_the_odds_api_lists_events_for_free(client: TheOddsApiClient) -> None:
    with client:
        events = client.events(NFL)
        usage = client.usage()

    assert all(event.sport == NFL and event.kickoff.tzinfo is not None for event in events)
    assert usage is None or usage.last_cost in (0, None)


def test_the_odds_api_prices_one_market_for_one_credit(client: TheOddsApiClient) -> None:
    with client:
        events = client.odds(NFL, [MONEYLINE], [FANDUEL])
        usage = client.usage()

    assert usage is not None
    assert usage.remaining is not None
    assert usage.last_cost == 1
    for event in events:
        for book in event.books:
            assert book.book == FANDUEL
            assert all(outcome.price > 1 for market in book.markets for outcome in market.outcomes)
