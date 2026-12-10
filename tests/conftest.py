import pytest

from tests.fakes import FakeSleeper, standard_sleeper


@pytest.fixture
def sleeper() -> FakeSleeper:
    """A fake Sleeper with one user in two leagues, and a team in the first of them."""
    return standard_sleeper()
