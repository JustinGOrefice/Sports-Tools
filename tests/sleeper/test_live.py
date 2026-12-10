"""Calls to the real Sleeper API. They are skipped unless asked for:

    uv run pytest -m integration --no-cov

They read only public data that names no user or league, and keep nothing.
"""

import pytest

from sports_tools.sleeper.client import SleeperClient

pytestmark = pytest.mark.integration


def test_sleeper_reports_the_state_of_the_season() -> None:
    with SleeperClient() as client:
        state = client.state()

    assert state.season.isdigit()
    assert state.season_type
    assert state.week >= 0
