from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sports_tools.api.engine import Engine
from tests.api.builders import Recorder, make_client, make_engine, make_settings
from tests.waivers.builders import waiver_sleeper


@pytest.fixture
def recorder() -> Recorder:
    """The made-up league with free agents, and a count of what the engine asks for."""
    return Recorder(waiver_sleeper())


@pytest.fixture
def engine(recorder: Recorder, tmp_path: Path) -> Engine:
    return make_engine(recorder, make_settings(tmp_path))


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)
