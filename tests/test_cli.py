from pathlib import Path
from typing import Any

import pytest

from sports_tools import __version__, cli
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.sleeper.lineup import LineupPlayer
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"sports-tools {__version__}"


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    assert "command" in capsys.readouterr().err


def test_leagues(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["leagues"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out == (
        "Test Manager's NFL leagues in 2026:\n"
        "\n"
        f"Synthetic League ({LEAGUE_ID}): 2 teams, in_season\n"
        "  Starting slots: QB, RB, WR, FLEX, SUPER_FLEX; bench 3\n"
        "  Points per reception: 1\n"
        "\n"
        "Commissioner Only (800000000000000002): 1 teams, in_season\n"
        "  Starting slots: QB, RB, WR, FLEX, SUPER_FLEX; bench 3\n"
        "  Points per reception: 1\n"
    )


def test_leagues_with_little_known_about_one(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(
            total_rosters=None, status=None, roster_positions=None, scoring_settings={"rec": 0.5}
        )
    ]

    assert main(["leagues"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out.splitlines()[2:] == [
        f"Synthetic League ({LEAGUE_ID}): teams unknown, status unknown",
        "  Starting slots: none; bench 0",
        "  Points per reception: 0.5",
    ]


def test_lineup_shows_every_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["lineup"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out == (
        "Week 15 of the 2026 season\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad, 8-5-1\n"
        "  QB          Quinn Backer (QB, KC)\n"
        "  RB          Rush Carrier (RB, DAL)\n"
        "  WR          Wade Receiver (WR, MIA)\n"
        "  FLEX        (empty)\n"
        "  SUPER_FLEX  Sam Signal (QB, BUF)\n"
        "  Bench\n"
        "              Tad Ender (TE, DET)\n"
        "              Flex Option (WR, GB) [Questionable]\n"
        "              Unknown player 999\n"
        "  Reserve\n"
        "              Hurt Runner (RB, SEA) [IR]\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
    )


def test_lineup_for_one_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["lineup", "--league", "synthetic"], settings=settings, client=sleeper.client())

    out = capsys.readouterr().out
    assert code == 0
    assert "Synthetic League (2026): Synthetic Squad" in out
    assert "Commissioner Only" not in out


def test_lineup_without_ties_or_bench(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["settings"]["ties"] = 0
    roster["players"] = [player for player in roster["starters"] if player != "0"]
    roster["reserve"] = None

    assert main(["lineup", "--league", LEAGUE_ID], settings=settings, client=sleeper.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == "Synthetic League (2026): Synthetic Squad, 8-5"
    assert lines[-1] == "  Bench"


def test_a_league_that_matches_nothing_is_an_error(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["lineup", "--league", "keeper"], settings=settings, client=sleeper.client())

    assert code == 1
    assert capsys.readouterr().err == "error: No league matches 'keeper'\n"


def test_the_username_option_overrides_the_setting(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes["/user/nobody"] = None

    code = main(["leagues", "--username", "nobody"], settings=settings, client=sleeper.client())

    assert code == 1
    assert capsys.readouterr().err == "error: Sleeper has no user named 'nobody'\n"


def test_a_username_is_required(
    sleeper: FakeSleeper, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path)

    assert main(["leagues"], settings=settings, client=sleeper.client()) == 2

    assert "SLEEPER_USERNAME" in capsys.readouterr().err
    assert sleeper.requests == []


def test_a_season_without_leagues(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2019"] = []

    assert main(["lineup", "--season", "2019"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out == "Test Manager has no NFL leagues in 2019.\n"


def test_main_builds_and_closes_its_own_client(
    sleeper: FakeSleeper,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    built: list[dict[str, Any]] = []
    client = sleeper.client()

    def build(**kwargs: Any) -> Any:
        built.append(kwargs)
        return client

    monkeypatch.setattr(cli, "SleeperClient", build)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLEEPER_USERNAME", "test_manager")
    monkeypatch.setenv("SPORTS_TOOLS_CACHE_DIR", str(tmp_path / "cache"))

    assert main(["leagues", "--refresh"]) == 0

    assert "Synthetic League" in capsys.readouterr().out
    assert built[0]["refresh"] is True
    with pytest.raises(RuntimeError, match="closed"):
        client.league(LEAGUE_ID)


@pytest.mark.parametrize(
    ("player", "expected"),
    [
        (None, "(empty)"),
        (LineupPlayer("1", "Quinn Backer", "QB", "KC"), "Quinn Backer (QB, KC)"),
        (LineupPlayer("1", "Free Agent", "WR", None), "Free Agent (WR)"),
        (LineupPlayer("1", "Unknown player 1"), "Unknown player 1"),
        (LineupPlayer("1", "Hurt Runner", "RB", "SEA", "Out"), "Hurt Runner (RB, SEA) [Out]"),
    ],
)
def test_format_player(player: LineupPlayer | None, expected: str) -> None:
    assert cli.format_player(player) == expected
