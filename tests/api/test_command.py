from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sports_tools.api.command import allowed_hosts, is_local
from sports_tools.cli import main
from sports_tools.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[tuple[FastAPI, dict[str, Any]]]:
    """What the serve command would have run, in place of a server that never returns."""
    runs: list[tuple[FastAPI, dict[str, Any]]] = []

    def run(app: FastAPI, **options: Any) -> None:
        runs.append((app, options))

    monkeypatch.setattr(uvicorn, "run", run)
    return runs


def test_serve_listens_on_this_machine_only(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    web_dir = tmp_path / "dist"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<!doctype html><title>Made-up app</title>")

    assert main(["serve", "--web-dir", str(web_dir)], settings=settings) == 0

    app, options = served[0]
    assert options == {"host": "127.0.0.1", "port": 8000}
    assert capsys.readouterr().out == ""
    assert "Made-up app" in TestClient(app, base_url="http://127.0.0.1:8000").get("/").text
    assert TestClient(app, base_url="http://leagues.example").get("/").status_code == 400


def test_serve_without_a_built_web_app_says_how_to_build_it(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["serve", "--web-dir", str(tmp_path / "dist"), "--port", "8123"], settings=settings)

    assert code == 0
    assert served[0][1] == {"host": "127.0.0.1", "port": 8123}
    out = capsys.readouterr().out
    assert "has not been built" in out
    assert "npm --prefix web ci && npm --prefix web run build" in out


def test_serve_on_another_address_warns_that_there_is_no_login(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["serve", "--host", "0.0.0.0"], settings=settings) == 0  # noqa: S104 - the case under test

    app, options = served[0]
    assert options["host"] == "0.0.0.0"  # noqa: S104 - the case under test
    assert "warning: the service has no login." in capsys.readouterr().out
    # It is reached by whatever name the network gives the machine.
    assert TestClient(app, base_url="http://192.0.2.10:8000").get("/api/health").is_success


@pytest.mark.parametrize(
    ("host", "local"),
    [
        ("127.0.0.1", True),
        ("localhost", True),
        ("::1", True),
        ("0.0.0.0", False),  # noqa: S104 - the case under test
        ("192.0.2.10", False),
        ("battlestation.example", False),
    ],
)
def test_which_addresses_stay_on_this_machine(host: str, local: bool) -> None:
    assert is_local(host) is local
    assert allowed_hosts(host) == (["localhost", "127.0.0.1", "[::1]"] if local else ["*"])
