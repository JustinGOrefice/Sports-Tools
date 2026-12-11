"""The backtest command, run on made-up seasons and a stand-in for Sleeper."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from sports_tools import cli
from sports_tools.backtest import command
from sports_tools.backtest.command import (
    default_seasons,
    describe_ppr,
    seasons_to_load,
    standard_scoring,
)
from sports_tools.backtest.page import FROM_COMMAND_LINE, latest_run
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import NflverseError
from sports_tools.sleeper.cache import FileCache
from tests.backtest.builders import season_dataset
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json

NOW = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def december(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture
def seasons() -> Dataset:
    return season_dataset((2024, 2025, 2026))


@pytest.fixture
def backtest(sleeper: FakeSleeper, settings: Settings, seasons: Dataset) -> Callable[..., int]:
    def run(*options: str) -> int:
        argv = ["backtest", *options]
        return main(argv, settings=settings, client=sleeper.client(), dataset=seasons)

    return run


def test_backtest_replays_the_latest_season_and_the_one_before(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["backtest", "--teams", "2"], settings=settings, client=sleeper.client(), dataset=seasons
    )

    assert code == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    leagues = (
        "Made-up leagues: 5 a week, each of 2 teams starting QB, RB, RB, WR, WR, TE, FLEX, K "
        "with a bench of 6 (seed 1)."
    )
    spreads = (
        "Spreads: the typical past miss times 1.06, the setting the weekly commands use "
        "(SPREAD_SCALE)."
    )
    assert lines[:6] == [
        "Backtest of the projections and the start/sit confidence",
        "Seasons 2025 and 2026: 12 finished weeks replayed, 336 projections graded.",
        "Scoring: standard, with 0.5 points for each reception.",
        "Projections: the baseline, an average of each player's recent games.",
        leagues,
        spreads,
    ]
    assert lines[7].startswith("Start/sit calls: ")
    assert lines[7].endswith(" graded")
    assert "  Best-fitting spread: " in captured.out
    assert "fits these 12 weeks about as well" in captured.out
    assert "The spreads used already hold the setting of 1.06 (SPREAD_SCALE)" in captured.out
    assert "  Calls stated at 80% or more: across " in captured.out
    assert "More seasons, with --seasons, are what narrow a margin." in captured.out
    assert "  All calls " in captured.out
    assert "  Brier score: " in captured.out
    assert "  Two players in the same game: " in captured.out
    assert "  Link between two players in the same game: " in captured.out
    assert "The calls use a link of 0.00 (SAME_GAME_LINK)" in captured.out
    assert "Projections against results, for players projected for 5 points or more" in captured.out
    assert lines[-1] == (
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )
    # Standard scoring needs nothing from Sleeper.
    assert sleeper.requests == []


def test_backtest_replays_the_source_asked_for(
    backtest: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert backtest("--teams", "2") == 0
    baseline = capsys.readouterr().out

    assert backtest("--teams", "2", "--source", "model") == 0

    model = capsys.readouterr().out
    assert (
        "\nProjections: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals.\n"
    ) in model
    assert "336 projections graded." in model
    # Another source projects other points, so the figures under the heading differ.
    assert model.splitlines()[7:] != baseline.splitlines()[7:]


def test_backtest_replays_the_source_the_setting_names(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = replace(settings, projection_source="model")

    def run(*options: str) -> str:
        argv = ["backtest", "--teams", "2", *options]
        assert main(argv, settings=settings, client=sleeper.client(), dataset=seasons) == 0
        return capsys.readouterr().out

    assert "\nProjections: the usage model, built from" in run()
    # The option outranks the setting.
    assert "\nProjections: the baseline, an average of" in run("--source", "baseline")


def test_backtest_compares_the_baseline_and_the_model(
    backtest: Callable[..., int], sleeper: FakeSleeper, capsys: pytest.CaptureFixture[str]
) -> None:
    assert backtest("--teams", "2", "--compare", "--seasons", "2026", "--min-points", "0") == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    model = (
        "Second source: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals."
    )
    assert lines[:5] == [
        "Backtest of two projection sources, side by side",
        "Season 2026: 6 finished weeks replayed, 168 projections made by both sources.",
        "Scoring: standard, with 0.5 points for each reception.",
        "First source: the baseline, an average of each player's recent games.",
        model,
    ]
    assert lines[6:8] == [
        "Typical miss",
        "  Pos   Players  baseline     model  Difference      The model was",
    ]
    assert [line.split()[:2] for line in lines[8:14]] == [
        ["QB", "24"],
        ["RB", "48"],
        ["WR", "48"],
        ["TE", "24"],
        ["K", "24"],
        ["All", "168"],
    ]
    # A kicker's projection is the baseline's under either source.
    assert lines[12].endswith("+0.00 ± 0.00    the same")
    assert "Lineups: 60 picked by each source from the same made-up rosters" in lines
    assert (
        "  Made-up leagues: 5 a week, each of 2 teams starting QB, RB, RB, WR, WR, TE, FLEX, K "
        "with a bench of 6 (seed 1)."
    ) in lines
    assert sum(line.startswith("Result: the model ") for line in lines) == 1
    assert "so this is a fair test." in captured.out
    assert lines[-1] == (
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )
    assert sleeper.requests == []


def test_backtest_compares_under_a_league_s_own_rules(
    backtest: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert backtest("--compare", "--league", "synthetic", "--leagues", "1") == 0

    out = capsys.readouterr().out
    assert "Scoring: the rules of Synthetic League." in out
    assert (
        "  Made-up leagues: 1 a week, each of 2 teams starting QB, RB, WR, FLEX, SUPER_FLEX "
        "with a bench of 3 (seed 1)."
    ) in out


def test_backtest_gives_the_same_results_for_the_same_seed(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(*options: str) -> str:
        argv = ["backtest", "--teams", "2", *options]
        assert main(argv, settings=settings, client=sleeper.client(), dataset=seasons) == 0
        return capsys.readouterr().out

    first = run()

    assert run() == first
    assert run("--seed", "1") == first
    assert run("--seed", "2") != first


def test_backtest_takes_its_seasons_weeks_and_scoring_from_the_options(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [
        "backtest",
        "--seasons",
        "2026",
        "--first-week",
        "3",
        "--ppr",
        "1",
        "--teams",
        "2",
        "--leagues",
        "2",
        "--seed",
        "4",
        "--min-points",
        "0",
    ]

    assert main(argv, settings=settings, client=sleeper.client(), dataset=seasons) == 0

    out = capsys.readouterr().out
    assert "Season 2026, from week 3: 4 finished weeks replayed, 112 projections graded." in out
    assert "Scoring: standard, with 1 point for each reception." in out
    assert "Made-up leagues: 2 a week, each of 2 teams" in out
    assert "(seed 4)." in out
    assert "\nProjections against results\n" in out


def test_backtest_writes_the_html_page(
    sleeper: FakeSleeper,
    settings: Settings,
    seasons: Dataset,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    page = tmp_path / "reports" / "backtest.html"
    argv = ["backtest", "--teams", "2", "--html", str(page)]

    assert main(argv, settings=settings, client=sleeper.client(), dataset=seasons) == 0

    assert capsys.readouterr().out.endswith(f"\nWrote the results to {page}\n")
    html = page.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    assert "Generated 2026-12-10 23:30 UTC." in html
    assert "<svg " in html


def test_backtest_does_not_write_a_page_unless_asked(
    backtest: Callable[..., int],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    assert backtest("--teams", "2") == 0

    assert "Wrote" not in capsys.readouterr().out
    assert list(tmp_path.glob("*.html")) == []


def test_backtest_under_a_league_s_own_rules(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["backtest", "--league", "synthetic"]

    assert main(argv, settings=settings, client=sleeper.client(), dataset=seasons) == 0

    out = capsys.readouterr().out
    assert "Scoring: the rules of Synthetic League." in out
    # The league's slots, bench and size. It has two teams.
    assert (
        "Made-up leagues: 5 a week, each of 2 teams starting QB, RB, WR, FLEX, SUPER_FLEX "
        "with a bench of 3 (seed 1)."
    ) in out
    assert "Start/sit calls: " in out
    # Only the league list is read: no roster, matchup or player.
    assert sleeper.requests == [
        "/user/test_manager",
        "/state/nfl",
        f"/user/{USER_ID}/leagues/nfl/2026",
    ]


def test_backtest_under_a_league_s_rules_with_another_number_of_teams(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(total_rosters=None, roster_positions=["QB", "RB", "DEF", "BN"])
    ]
    client = sleeper.client()

    assert (
        main(["backtest", "--league", LEAGUE_ID], settings=settings, client=client, dataset=seasons)
        == 0
    )
    # A league of unknown size is taken to have twelve teams, and a slot for a team
    # defence, which has no projection, is left out.
    assert "each of 12 teams starting QB, RB with a bench of 1" in capsys.readouterr().out

    argv = ["backtest", "--league", LEAGUE_ID, "--teams", "3", "--username", "test_manager"]
    assert main(argv, settings=settings, client=client, dataset=seasons) == 0
    assert "each of 3 teams starting QB, RB with a bench of 1" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("options", "error"),
    [
        (
            ["--league", "synthetic", "--ppr", "1"],
            "--ppr and --league are two ways to set the scoring. Pass one.",
        ),
        (
            ["--league", "e"],
            "--league 'e' matches more than one league: Synthetic League, Commissioner Only.",
        ),
        (
            ["--compare", "--source", "model"],
            "--compare replays the baseline and the model, so --source has no say. Pass one.",
        ),
        (
            ["--compare", "--html", "page.html"],
            "--compare prints to the terminal only. Leave --html out.",
        ),
    ],
)
def test_backtest_rejects_options_that_do_not_settle_the_rules(
    options: list[str],
    error: str,
    backtest: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert backtest(*options) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"error: {error}\n"


def test_backtest_under_a_league_needs_a_username(
    sleeper: FakeSleeper, tmp_path: Path, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache")

    code = main(
        ["backtest", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=seasons,
    )

    assert code == 2
    assert capsys.readouterr().err == (
        "error: --league needs a Sleeper username. "
        "Pass --username or set SLEEPER_USERNAME in .env.\n"
    )
    assert sleeper.requests == []


def test_backtest_needs_a_slot_the_projections_cover(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(roster_positions=["DEF", "DL", "BN"])
    ]

    code = main(
        ["backtest", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=seasons,
    )

    assert code == 2
    assert capsys.readouterr().err == (
        "error: That league has no starting slot for a position the projections cover.\n"
    )


def test_backtest_reports_a_league_that_matches_nothing(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["backtest", "--league", "nowhere"],
        settings=settings,
        client=sleeper.client(),
        dataset=seasons,
    )

    assert code == 1
    assert capsys.readouterr().err == "error: No league matches 'nowhere'\n"


def test_backtest_needs_a_finished_week(
    sleeper: FakeSleeper, settings: Settings, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["backtest", "--seasons", "2019", "2020"]

    assert main(argv, settings=settings, client=sleeper.client(), dataset=seasons) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: nflverse has no finished week to replay in 2019 or 2020. "
        "Pass --seasons to choose others.\n"
    )


def test_a_comparison_needs_a_finished_week(
    backtest: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert backtest("--compare", "--seasons", "2019") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: nflverse has no finished week to replay in 2019. Pass --seasons to choose others.\n"
    )


def test_backtest_loads_each_season_and_the_one_before_from_nflverse(
    sleeper: FakeSleeper,
    settings: Settings,
    seasons: Dataset,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    loaded: list[tuple[list[int], Path, object]] = []

    def load(wanted: list[int], cache_dir: Path, cache: object) -> Dataset:
        loaded.append((wanted, cache_dir, cache))
        return seasons

    monkeypatch.setattr(command, "load_dataset", load)

    assert main(["backtest", "--teams", "2"], settings=settings, client=sleeper.client()) == 0
    assert (
        main(["backtest", "--seasons", "2026", "2022"], settings=settings, client=sleeper.client())
        == 0
    )

    assert "Seasons 2025 and 2026" in capsys.readouterr().out
    (first, cache_dir, cache), (second, _, _) = loaded
    assert first == [2024, 2025, 2026]
    assert second == [2021, 2022, 2025, 2026]
    # The downloads go to the user's cache directory, never into the repository.
    assert cache_dir == settings.cache_dir / "nflverse"
    assert isinstance(cache, FileCache)


def test_backtest_reports_a_failed_download(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def load(wanted: list[int], cache_dir: Path, cache: object) -> Dataset:
        raise NflverseError("Could not load the nflverse data: offline")

    monkeypatch.setattr(command, "load_dataset", load)

    assert main(["backtest"], settings=settings, client=sleeper.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: Could not load the nflverse data: offline\n"


def test_main_builds_a_client_for_the_backtest_without_a_refresh(
    sleeper: FakeSleeper,
    seasons: Dataset,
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
    monkeypatch.setenv("SPORTS_TOOLS_CACHE_DIR", str(tmp_path / "cache"))

    assert main(["backtest", "--teams", "2"], dataset=seasons) == 0

    assert "Start/sit calls: " in capsys.readouterr().out
    assert built[0]["refresh"] is False
    with pytest.raises(RuntimeError, match="closed"):
        client.league(LEAGUE_ID)


@pytest.mark.parametrize(
    "options",
    [
        ["--seasons", "last"],
        ["--seasons", "26"],
        ["--first-week", "0"],
        ["--teams", "1"],
        ["--leagues", "0"],
        ["--seed", "x"],
        ["--ppr", "-1"],
        ["--ppr", "nan"],
        ["--ppr", "inf"],
        ["--min-points", "many"],
    ],
)
def test_backtest_rejects_a_bad_option(
    options: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["backtest", *options])

    assert exc.value.code == 2
    assert options[1] in capsys.readouterr().err


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 10), (2025, 2026)),
        (date(2027, 2, 14), (2025, 2026)),
        (date(2027, 8, 31), (2025, 2026)),
        (date(2027, 9, 1), (2026, 2027)),
    ],
)
def test_default_seasons(today: date, expected: tuple[int, int]) -> None:
    assert default_seasons(today) == expected


def test_seasons_to_load() -> None:
    assert seasons_to_load([2026]) == [2025, 2026]
    assert seasons_to_load([2025, 2026]) == [2024, 2025, 2026]


def test_standard_scoring() -> None:
    scoring = standard_scoring(0.5)

    assert scoring.points_per_reception == 0.5
    assert scoring.points({"rec": 4.0, "rec_yd": 60.0, "rec_td": 1.0}) == pytest.approx(14.0)
    assert scoring.points({"pass_yd": 250.0, "pass_td": 2.0, "pass_int": 1.0}) == pytest.approx(
        17.0
    )
    # A long field goal counts once, though nflverse's two ranges are both in a stat line.
    assert scoring.points({"fgm_50p": 1.0, "fgm_50_59": 1.0, "xpm": 2.0}) == pytest.approx(7.0)


@pytest.mark.parametrize(
    ("ppr", "expected"),
    [
        (0.0, "standard, with no points for a reception"),
        (0.5, "standard, with 0.5 points for each reception"),
        (1.0, "standard, with 1 point for each reception"),
    ],
)
def test_describe_ppr(ppr: float, expected: str) -> None:
    assert describe_ppr(ppr) == expected


def test_backtest_keeps_its_run_for_the_web_app(
    sleeper: FakeSleeper, tmp_path: Path, seasons: Dataset, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", data_dir=tmp_path / "data"
    )

    code = main(
        ["backtest", "--teams", "2"], settings=settings, client=sleeper.client(), dataset=seasons
    )

    assert code == 0
    out = capsys.readouterr().out
    assert out.endswith("\nKept for the web app's Backtest page.\n")
    run = latest_run(settings)
    assert run is not None
    assert (run.source, run.generated) == (FROM_COMMAND_LINE, NOW)
    # The page holds what was printed.
    for line in [*run.setup, run.calls_title, *run.scores]:
        assert line in out


def test_backtest_with_no_data_directory_keeps_nothing(
    backtest: Callable[..., int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert backtest("--teams", "2") == 0

    assert "Kept for the web app" not in capsys.readouterr().out
    assert not (tmp_path / "data").exists()


def test_the_library_replays_the_source_its_choices_name(
    settings: Settings, seasons: Dataset
) -> None:
    rules = command.standard_rules(teams=2)

    named = command.backtest(rules, command.Choices(source="model"), settings, seasons, NOW)
    from_settings = command.backtest(
        rules, command.Choices(), replace(settings, projection_source="model"), seasons, NOW
    )
    default = command.backtest(rules, command.Choices(), settings, seasons, NOW)

    assert (named.setup.source, from_settings.setup.source) == ("model", "model")
    assert default.setup.source == "baseline"


def test_the_library_refuses_a_source_it_does_not_know(
    settings: Settings, seasons: Dataset
) -> None:
    choices = command.Choices(source="tea leaves")

    with pytest.raises(command.BacktestError, match="tea leaves"):
        command.backtest(command.standard_rules(), choices, settings, seasons, NOW)


def test_the_comparison_scores_the_baseline_first_whatever_the_settings_name(
    settings: Settings, seasons: Dataset
) -> None:
    chosen = replace(settings, projection_source="model")

    comparison = command.compare_sources(
        command.standard_rules(teams=2), command.Choices(seasons=[2026]), chosen, seasons, NOW
    )

    assert (comparison.first, comparison.second) == ("baseline", "model")
    assert comparison.weeks == 6
