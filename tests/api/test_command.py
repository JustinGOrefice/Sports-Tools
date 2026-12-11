from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sports_tools.api.command import BETTING_OFF_NOTE, allowed_hosts, is_local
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
    assert options == {
        "host": "127.0.0.1",
        "port": 8000,
        "ssl_certfile": None,
        "ssl_keyfile": None,
    }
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
    assert (served[0][1]["host"], served[0][1]["port"]) == ("127.0.0.1", 8123)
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


def test_serve_on_another_address_switches_the_betting_pages_off(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["serve", "--host", "192.0.2.10"], settings=settings) == 0

    assert BETTING_OFF_NOTE in capsys.readouterr().out
    client = TestClient(served[0][0], base_url="http://192.0.2.10:8000")
    assert client.get("/api/bets").status_code == 403
    assert client.get("/api/promos").status_code == 403
    assert client.get("/api/smart-bets").status_code == 403
    # The backtest holds nothing of the owner's, so it stays.
    assert client.get("/api/backtest").is_success


def test_serve_can_show_the_betting_pages_on_a_network_when_told_to(
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # No bet log of the owner's is in reach: the default file names resolve in here.
    monkeypatch.chdir(tmp_path)

    code = main(["serve", "--host", "192.0.2.10", "--betting-on-network"], settings=settings)

    assert code == 0
    out = capsys.readouterr().out
    assert (
        "warning: with --betting-on-network, anyone who can reach this machine on port 8000" in out
    )
    assert BETTING_OFF_NOTE not in out
    client = TestClient(served[0][0], base_url="http://192.0.2.10:8000")
    assert client.get("/api/bets").is_success


def test_serve_over_https_takes_a_certificate_and_its_key(
    settings: Settings, served: list[tuple[FastAPI, dict[str, Any]]], tmp_path: Path
) -> None:
    cert, key = tmp_path / "made-up.pem", tmp_path / "made-up-key.pem"

    assert main(["serve", "--tls-cert", str(cert), "--tls-key", str(key)], settings=settings) == 0

    options = served[0][1]
    assert (options["ssl_certfile"], options["ssl_keyfile"]) == (cert, key)


@pytest.mark.parametrize("flag", ["--tls-cert", "--tls-key"])
def test_serve_needs_the_certificate_and_the_key_together(
    flag: str,
    settings: Settings,
    served: list[tuple[FastAPI, dict[str, Any]]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["serve", flag, "made-up.pem"], settings=settings) == 2

    assert served == []
    assert capsys.readouterr().err == (
        "error: --tls-cert and --tls-key go together. Pass both or neither.\n"
    )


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
