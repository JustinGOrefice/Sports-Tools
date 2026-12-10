from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sports_tools import __version__, cli
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import NflverseError
from sports_tools.sleeper.cache import FileCache
from sports_tools.sleeper.lineup import LineupPlayer
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json, standard_dataset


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


PROJECTION_FOOTER = (
    "\n"
    "Points are the expected score under each league's own rules, if the player plays.\n"
    "+/- is how far projections of that size have typically missed (one standard deviation).\n"
    "These figures have not been checked for calibration yet.\n"
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.\n"
)


def projection_lines(out: str) -> list[str]:
    """The player rows of the first league: everything between the header and the blank line."""
    lines = out.splitlines()
    return lines[2 : lines.index("")]


def test_projections_show_every_player_under_the_league_s_scoring(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["projections"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Now         Player                                      Opp   Points   +/-  Games\n"
        "  QB          Quinn Backer (QB, KC)                       DAL     18.2   0.6     14\n"
        "  WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.6     14\n"
        "  SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.6     14\n"
        "  BN          Flex Option (WR, GB) [Questionable]         @DET    10.9   0.6     14\n"
        "  BN          Tad Ender (TE, DET)                         GB      10.0   0.6     14\n"
        "  RB          Rush Carrier (RB, DAL)                      @KC      4.7   0.6     14\n"
        "  BN          Unknown player 999                          no projection\n"
        "  IR          Hurt Runner (RB, SEA) [IR]                  bye\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        f"{PROJECTION_FOOTER}"
    )


def test_projections_for_another_week_and_one_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["projections", "--week", "14", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("Synthetic League (2026), week 14: Synthetic Squad\n")
    assert "Commissioner Only" not in out
    # Week 14 is projected from the thirteen weeks before it, and SEA plays that week.
    rows = projection_lines(out)
    assert rows[0].split()[-1] == "13"
    assert not any(row.endswith("bye") for row in rows)


def test_projections_list_players_who_score_nothing_before_those_without_a_projection(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(scoring_settings={"pass_yd": 0.04})
    ]
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["999", "102", "103", "0", "105"]
    roster["taxi"] = ["106"]

    code = main(
        ["projections"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    rows = projection_lines(capsys.readouterr().out)
    names = [row[2 + cli.SLOT_WIDTH :][: cli.NAME_WIDTH].split(" (")[0].strip() for row in rows]
    assert list(zip((row.split()[0] for row in rows), names, strict=True)) == [
        ("BN", "Quinn Backer"),
        ("SUPER_FLEX", "Sam Signal"),
        ("RB", "Rush Carrier"),
        ("WR", "Wade Receiver"),
        ("BN", "Flex Option"),
        ("TAXI", "Tad Ender"),
        ("QB", "Unknown player 999"),
        ("IR", "Hurt Runner"),
    ]
    assert rows[2].split()[-3] == "0.0"


def test_projections_for_a_team_without_players(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)

    code = main(
        ["projections", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  This team has no players.\n"
        f"{PROJECTION_FOOTER}"
    )


def test_projections_need_a_week_with_games(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["projections", "--week", "16"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "error: the schedule has no regular-season games in week 16 of 2026. "
        "Pass --week to choose another.\n"
    )


def test_projections_load_this_season_and_the_last_from_nflverse(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    loaded: list[tuple[list[int], Path, object]] = []

    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        loaded.append((seasons, cache_dir, cache))
        return standard_dataset()

    monkeypatch.setattr(cli, "load_dataset", load)

    assert main(["projections"], settings=settings, client=sleeper.client()) == 0

    assert "Quinn Backer (QB, KC)" in capsys.readouterr().out
    ((seasons, cache_dir, cache),) = loaded
    assert seasons == [2025, 2026]
    # The downloads go to the user's cache directory, never into the repository.
    assert cache_dir == settings.cache_dir / "nflverse"
    assert isinstance(cache, FileCache)


def test_projections_follow_the_season_asked_for(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2025"] = [league_json(season="2025")]
    loaded: list[list[int]] = []

    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        loaded.append(seasons)
        return standard_dataset()

    monkeypatch.setattr(cli, "load_dataset", load)

    code = main(["projections", "--season", "2025"], settings=settings, client=sleeper.client())

    # The synthetic data has no 2025 games, so there is nothing to project.
    assert code == 1
    assert loaded == [[2024, 2025]]
    assert "week 15 of 2025" in capsys.readouterr().err


def test_projections_report_a_failed_download(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        raise NflverseError("Could not load the nflverse data: offline")

    monkeypatch.setattr(cli, "load_dataset", load)

    assert main(["projections"], settings=settings, client=sleeper.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: Could not load the nflverse data: offline\n"


START_SIT_FOOTER = (
    "\n"
    "Confidence is the probability that the starter outscores the best alternative: the "
    "player who would come into the lineup in his place.\n"
    "A call within 5 percentage points of 50% is a coin flip.\n"
    "These figures are estimates. They have not been checked against results yet.\n"
    "Projections assume the player plays, and do not know about snap counts or the "
    "opposing defence.\n"
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.\n"
)

# Every synthetic game in week 15 kicks off at 18:00 UTC on 20 December 2026.
FRIDAY = datetime(2026, 12, 18, 12, tzinfo=UTC)
SUNDAY_NIGHT = datetime(2026, 12, 20, 23, tzinfo=UTC)


@pytest.fixture
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


@pytest.mark.usefixtures("friday")
def test_start_sit_recommends_a_lineup_for_every_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["start-sit"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Projected points: 55.3 now, 66.2 with these changes (+10.9).\n"
        "  Changes from your current lineup\n"
        "    Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+10.9)\n"
        "  Recommended lineup\n"
        "    Slot        Start                                       Opp   Points   +/-"
        "  Confidence\n"
        "    QB          Quinn Backer (QB, KC)                       DAL     18.2   0.6  >99%\n"
        "                  - Projected for 18.2 points, 8.2 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "    RB          Rush Carrier (RB, DAL)                      @KC      4.7   0.6\n"
        "                  - Nobody available on the bench can take his place.\n"
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.6  >99%\n"
        "                  - Projected for 17.4 points, 7.4 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "    FLEX        Flex Option (WR, GB) [Questionable]         @DET    10.9   0.6"
        "  85%  NEW\n"
        "                  - Fills a slot that is empty now.\n"
        "                  - Projected for 10.9 points, 0.9 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "                  - Listed Questionable: check that he is active before kickoff. "
        "If he is not, start Tad Ender.\n"
        "    SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.6  >99%\n"
        "                  - Projected for 15.0 points, 5.0 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "  Bench\n"
        "    BN          Tad Ender (TE, DET)                         GB      10.0   0.6"
        "  15% to outscore Flex Option\n"
        "                  - Projected for 10.0 points, 0.9 fewer than Flex Option at FLEX.\n"
        "    BN          Unknown player 999\n"
        "                  - He has no projection.\n"
        "\n"
        "Commissioner Only (2026), week 15\n"
        "  You have no team in this league.\n"
        f"{START_SIT_FOOTER}"
    )


@pytest.mark.usefixtures("friday")
def test_start_sit_leaves_reserve_and_taxi_players_out(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["taxi"] = ["106"]

    code = main(
        ["start-sit", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    # Starting a player from the reserve or taxi list takes a roster move first.
    assert "Hurt Runner" not in out
    assert "Tad Ender" not in out
    assert "Commissioner Only" not in out


def test_start_sit_changes_nothing_once_the_games_have_started(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[1] == "  Projected points: 55.3. No changes to make."
    assert lines[4].endswith("  locked")
    assert lines[10:12] == [
        "    FLEX        (nobody available)",
        "                  - Nobody available can fill this slot.",
    ]
    assert "                  - He is locked, because his game has started." in lines


@pytest.mark.usefixtures("friday")
def test_start_sit_for_another_week(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["start-sit", "--week", "14", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("Synthetic League (2026), week 14: Synthetic Squad\n")
    # Week 14 was played the Sunday before, so every slot is locked.
    assert "No changes to make." in out


@pytest.mark.usefixtures("friday")
def test_start_sit_for_a_team_without_players(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  This team has no players.\n"
        f"{START_SIT_FOOTER}"
    )


def test_start_sit_needs_a_week_with_games(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["start-sit", "--week", "16"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "no regular-season games in week 16 of 2026" in captured.err


@pytest.mark.usefixtures("friday")
def test_start_sit_writes_the_html_report(
    sleeper: FakeSleeper, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "reports" / "week15.html"

    code = main(
        ["start-sit", "--html", str(target)],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out.endswith(f"{START_SIT_FOOTER}\nWrote the report to {target}\n")
    page = target.read_text(encoding="utf-8")
    assert "<title>Start/sit report: week 15 of 2026</title>" in page
    assert "Generated 2026-12-18 12:00 UTC." in page
    assert "<h2>Synthetic League</h2>" in page
    assert "<h2>Commissioner Only</h2>" in page
    assert "Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+10.9)" in page


def test_start_sit_does_not_write_a_report_unless_asked(
    sleeper: FakeSleeper,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    code = main(
        ["start-sit"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert "Wrote the report" not in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_the_current_time_carries_a_time_zone() -> None:
    now = cli.current_time()

    assert now.tzinfo is not None
    assert abs((datetime.now(UTC) - now).total_seconds()) < 60
