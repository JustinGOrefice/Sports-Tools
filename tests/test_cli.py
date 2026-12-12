from dataclasses import replace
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
from tests.fakes import (
    LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    league_json,
    set_week,
    standard_dataset,
)
from tests.waivers.builders import waiver_dataset, waiver_sleeper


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
    "Both are estimates. `sports-tools backtest` checks them against past seasons, counting "
    "only players who went on to play, with each game's betting line as it stood near kickoff.\n"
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
        "  QB          Quinn Backer (QB, KC)                       DAL     18.2   0.7     14\n"
        "  WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.7     14\n"
        "  SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.7     14\n"
        "  BN          Flex Option (WR, GB) [Questionable]         @DET    10.9   0.7     14\n"
        "  BN          Tad Ender (TE, DET)                         GB      10.0   0.7     14\n"
        "  RB          Rush Carrier (RB, DAL)                      @KC      4.7   0.7     14\n"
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
    # Sleeper says it is week 13, so week 14 is a later week.
    set_week(sleeper, 13)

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

    # The 2025 season is over, so there is nothing to project.
    assert code == 1
    assert loaded == [[2024, 2025]]
    assert capsys.readouterr().err.startswith("error: the 2025 season is over. ")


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
    "These figures are estimates. `sports-tools backtest` checks them against past seasons, "
    "on made-up leagues and not your own rosters, counting only players who went on to play, "
    "with each game's betting line as it stood near kickoff.\n"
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
        "    QB          Quinn Backer (QB, KC)                       DAL     18.2   0.7  >99%\n"
        "                  - Projected for 18.2 points, 8.2 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "    RB          Rush Carrier (RB, DAL)                      @KC      4.7   0.7\n"
        "                  - Nobody available on the bench can take his place.\n"
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.7  >99%\n"
        "                  - Projected for 17.4 points, 7.4 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "    FLEX        Flex Option (WR, GB) [Questionable]         @DET    10.9   0.7"
        "  83%  NEW\n"
        "                  - Fills a slot that is empty now.\n"
        "                  - Projected for 10.9 points, 0.9 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "                  - Listed Questionable: check that he is active before kickoff. "
        "If he is not, start Tad Ender.\n"
        "    SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.7  >99%\n"
        "                  - Projected for 15.0 points, 5.0 more than Tad Ender, who would "
        "come into the lineup in his place.\n"
        "  Bench\n"
        "    BN          Tad Ender (TE, DET)                         GB      10.0   0.7"
        "  17% to outscore Flex Option\n"
        "                  - Projected for 10.0 points, 0.9 fewer than Flex Option at FLEX.\n"
        "    BN          Unknown player 999\n"
        "                  - He has no projection.\n"
        "\n"
        "Commissioner Only (2026), week 15\n"
        "  You have no team in this league.\n"
        f"{START_SIT_FOOTER}"
    )


MODEL_NOTE = (
    "Projections are from the usage model. They assume the player plays, and do not know "
    "who is injured, so an absent teammate's chances are not handed to anyone.\n"
)


@pytest.mark.usefixtures("friday")
def test_the_weekly_commands_use_the_source_asked_for(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(*argv: str, using: Settings = settings) -> str:
        code = main(list(argv), settings=using, client=sleeper.client(), dataset=standard_dataset())
        assert code == 0
        return capsys.readouterr().out

    baseline = run("start-sit")
    model = run("start-sit", "--source", "model")

    # The usage model projects other points, and the notes say whose projections they are.
    assert model.splitlines()[1] != baseline.splitlines()[1]
    assert MODEL_NOTE in model
    assert "do not know about snap counts" not in model
    assert MODEL_NOTE not in baseline
    # The setting chooses the source, and the option outranks it.
    chosen = replace(settings, projection_source="model")
    assert run("start-sit", using=chosen) == model
    assert run("start-sit", "--source", "baseline", using=chosen) == baseline
    assert run("projections", using=chosen) != run("projections")


@pytest.mark.usefixtures("friday")
def test_the_weekly_page_carries_the_note_for_the_source(
    sleeper: FakeSleeper, settings: Settings, tmp_path: Path
) -> None:
    target = tmp_path / "week15.html"
    argv = ["waivers", "--source", "model", "--html", str(target)]

    assert main(argv, settings=settings, client=sleeper.client(), dataset=standard_dataset()) == 0

    page = target.read_text(encoding="utf-8")
    assert "<p>Projections are from the usage model." in page
    assert "do not know about snap counts" not in page


@pytest.mark.parametrize("command", ["leagues", "start-sit", "backtest", "serve"])
def test_a_projection_source_that_does_not_exist_is_an_error(
    command: str, sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = replace(settings, projection_source="magic")

    code = main([command], settings=settings, client=sleeper.client(), dataset=standard_dataset())

    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: 'magic' is not a projection source. "
        "Set SPORTS_TOOLS_PROJECTIONS to baseline or model.\n"
    )
    assert sleeper.requests == []


def test_a_source_that_is_not_one_of_the_choices_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["start-sit", "--source", "magic"])

    assert raised.value.code == 2
    assert "invalid choice: 'magic'" in capsys.readouterr().err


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
def test_start_sit_once_every_game_of_the_week_has_kicked_off(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper still says week 14 after its games, until it moves on to the next.
    set_week(sleeper, 14)

    code = main(
        ["start-sit", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("Synthetic League (2026), week 14: Synthetic Squad\n")
    # Week 14 was played the Sunday before, so every slot is locked.
    assert "No changes to make." in out


@pytest.mark.parametrize(
    "command", ["projections", "start-sit", "waivers", "alerts", "matchups", "exposure"]
)
def test_a_week_that_is_over_is_refused(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """Each lineup is read as it is set now, so a week before this one is not looked at."""
    code = main(
        [command, "--week", "14"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "error: week 14 of 2026 is over. Each lineup is read as it is set now, so only week "
        "15 and later can be looked at. `sports-tools review --week 14` grades the lineup you "
        "set in week 14.\n"
    )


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
    assert "<title>Start/sit and waiver report: week 15 of 2026</title>" in page
    assert "Generated 2026-12-18 12:00 UTC." in page
    assert "<h2>Synthetic League</h2>" in page
    assert "<h2>Commissioner Only</h2>" in page
    assert "Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+10.9)" in page
    # The waiver targets go under the team's lineup. Nobody in this league is free.
    assert "<h3>Waiver targets for week 15</h3>" in page
    assert "<p>No move this week: nobody available clearly beats your bench.</p>" in page
    assert page.count("<h3>Waiver targets") == 1
    assert "<p>Trending adds: Sleeper.</p>" in page
    # The page says what the backtest checks for both halves: the calls and the targets.
    assert "on made-up leagues and not your own rosters" in page
    assert "but not the waiver percentages or the bids.</p>" in page
    # It names the backtest as code, in its header and in both notes, without backticks.
    assert page.count("<code>sports-tools backtest</code>") == 3
    assert "`" not in page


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


WAIVER_FOOTER = (
    "\n"
    "A target's points are the expected points the move adds to your best lineup over the "
    "weeks shown. Each target is judged alone, against your roster as it is now.\n"
    "The percentage is the probability that the move adds points. A move within 5 percentage "
    "points of 50% is left out, so no move is a normal result.\n"
    "These figures are estimates. `sports-tools backtest` checks the projections behind them "
    "against past seasons, but not the waiver percentages or the bids.\n"
    "A dropped player's worth as cover for an injury is not counted, so look at the drop "
    "before you make it.\n"
    "A bid is a rule of thumb from the size of the gain. It knows nothing about how your "
    "league bids.\n"
    "The projections are slow to notice a change in a player's role, which is often why a "
    "player is being added. Check the news on the most-added players.\n"
    "Trending adds: Sleeper.\n"
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.\n"
)

MOST_ADDED = (
    "  Most added on Sleeper and free in this league\n"
    "    Sore Catcher (WR, BUF) [Out]: 900 adds in the last 24 hours. He is listed Out.\n"
    "    New Signing (RB, KC): 700 adds in the last 24 hours. He has no projection.\n"
)


@pytest.mark.usefixtures("friday")
def test_waivers_rank_pickups_with_a_drop_for_each(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()

    code = main(["waivers"], settings=settings, client=fake.client(), dataset=waiver_dataset())

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Waiver targets for weeks 15 to 17\n"
        "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +15.0 points, >99% to "
        "add points\n"
        "         - Suggested bid: $25 of the $63 you have left.\n"
        "         - Week 15: starts at FLEX for a projected 18.5 points, and Flex Option "
        "leaves your lineup (+7.5).\n"
        "         - Week 17: starts at FLEX for a projected 18.5 points, and Flex Option "
        "leaves your lineup (+7.5).\n"
        "         - Dropping Tad Ender costs your lineup nothing in these weeks.\n"
        "    2. Add Spare Back (RB, GB), drop Tad Ender (TE, DET): +7.1 points, >99% to add "
        "points\n"
        "         - Suggested bid: $12 of the $63 you have left.\n"
        "         - Week 15: starts at RB for a projected 8.5 points, and Rush Carrier leaves "
        "your lineup (+3.5).\n"
        "         - Week 17: starts at RB for a projected 8.5 points, and Rush Carrier leaves "
        "your lineup (+3.5).\n"
        "         - Dropping Tad Ender costs your lineup nothing in these weeks.\n"
        "         - Trending on Sleeper: added 2,600 times in the last 24 hours.\n"
        "    3. Add Deep Reserve (TE, MIA), drop Last Man (WR, DAL): +0.4 points, 59% to add "
        "points\n"
        "         - Suggested bid: $1 of the $63 you have left.\n"
        "         - Week 16: starts at FLEX for a projected 3.9 points, in place of Last Man "
        "(+0.4).\n"
        "         - Dropping Last Man costs your lineup nothing in these weeks.\n"
        "         - Trending on Sleeper: added 300 times in the last 24 hours.\n"
        f"{MOST_ADDED}"
        "\n"
        "Commissioner Only (2026), week 15\n"
        "  You have no team in this league.\n"
        f"{WAIVER_FOOTER}"
    )
    # The trending adds are asked for once, over the last day.
    trending = [request for request in fake.requests if "trending" in request]
    assert trending == ["/players/nfl/trending/add?lookback_hours=24&limit=50"]


@pytest.mark.usefixtures("friday")
def test_waivers_say_when_there_is_no_move(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Nobody the league can start is free in the standard league.
    code = main(
        ["waivers", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  No move this week: nobody available clearly beats your bench.\n"
        f"{WAIVER_FOOTER}"
    )


@pytest.mark.usefixtures("friday")
def test_waivers_need_no_drop_when_the_roster_has_room(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["players"].remove("109")

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[2] == "    1. Add Wire Wonder (WR, DET): +15.0 points, >99% to add points"
    assert "         - You have an open roster spot, so nobody has to be dropped." in lines


@pytest.mark.usefixtures("friday")
def test_waivers_leave_out_players_on_another_team(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    rival = fake.routes[f"/league/{LEAGUE_ID}/rosters"][1]
    rival["players"] = [*(rival["players"] or []), "201", "204"]

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "Wire Wonder" not in out
    assert "Sore Catcher" not in out
    assert "    1. Add Spare Back (RB, GB), drop Tad Ender (TE, DET)" in out


@pytest.mark.usefixtures("friday")
def test_waivers_suggest_no_bid_in_a_league_without_a_budget(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    leagues = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0]["settings"] = {**leagues[0]["settings"], "waiver_type": 0}

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "Add Wire Wonder" in out
    assert "Suggested bid" not in out


@pytest.mark.usefixtures("friday")
def test_waivers_for_another_week(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        ["waivers", "--week", "16", "--league", "synthetic"],
        settings=settings,
        client=waiver_sleeper().client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    # Wire Wonder's team has a bye in week 16, so he only adds points in week 17.
    first_target = (
        "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +7.5 points, >99% to "
        "add points"
    )
    assert lines[:3] == [
        "Synthetic League (2026), week 16: Synthetic Squad",
        "  Waiver targets for weeks 16 to 17",
        first_target,
    ]
    assert not any("past game" in line for line in lines)


def test_waivers_need_a_week_with_games(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()

    code = main(
        ["waivers", "--week", "18"],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "no regular-season games in week 18 of 2026" in captured.err
    assert not any("trending" in request for request in fake.requests)


@pytest.mark.usefixtures("friday")
def test_waivers_write_the_page_with_the_start_sit_calls(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "reports" / "week15.html"

    code = main(
        ["waivers", "--html", str(target)],
        settings=settings,
        client=waiver_sleeper().client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert out.endswith(f"{WAIVER_FOOTER}\nWrote the report to {target}\n")
    assert "Recommended lineup" not in out
    page = target.read_text(encoding="utf-8")
    assert "<title>Start/sit and waiver report: week 15 of 2026</title>" in page
    # Each team's lineup comes first, then its waiver targets.
    assert page.index("<h3>Recommended lineup</h3>") < page.index(
        "<h3>Waiver targets for weeks 15 to 17</h3>"
    )
    assert '<span class="slot">Add 1</span><span class="name">Wire Wonder ' in page
    assert "<li>Drop Tad Ender (TE, DET).</li>" in page
    assert "<li>Suggested bid: $25 of the $63 you have left.</li>" in page
    assert "<h3>Most added on Sleeper and free in this league</h3>" in page
    # The league without a team has no waiver section.
    assert page.count("<h3>Waiver targets") == 1
    assert "<p>Trending adds: Sleeper.</p>" in page


@pytest.mark.usefixtures("friday")
def test_a_team_without_players_gets_no_waiver_targets(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper empties the roster of a team that is out of a league that drops one a week.
    fake = waiver_sleeper()
    roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)
    target = tmp_path / "week15.html"

    code = main(
        ["waivers", "--league", LEAGUE_ID, "--html", str(target)],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[:3] == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        (
            "  This team has no players, so no pickup is suggested. In a league that drops a "
            "team each week, a team without players is out of it."
        ),
        "",
    ]
    assert not any(line.lstrip().startswith(("1. Add", "Most added")) for line in lines)
    page = target.read_text(encoding="utf-8")
    assert page.index("<p>This team has no players.</p>") < page.index("<h3>Waiver targets")
    assert "so no pickup is suggested" in page
    assert "Add 1" not in page


@pytest.mark.usefixtures("friday")
def test_start_sit_only_asks_for_trending_players_when_it_writes_the_page(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["start-sit"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert "Waiver targets" not in capsys.readouterr().out
    assert not any("trending" in request for request in sleeper.requests)


def test_the_current_time_carries_a_time_zone() -> None:
    now = cli.current_time()

    assert now.tzinfo is not None
    assert abs((datetime.now(UTC) - now).total_seconds()) < 60
