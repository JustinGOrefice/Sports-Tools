"""The review command, run on made-up weeks and a stand-in for Sleeper."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.review.report import NOTES
from tests.fakes import FakeSleeper, standard_dataset
from tests.review.builders import review_dataset, review_sleeper

FOOTER = "\n".join(
    (*NOTES, "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.")
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture
def sleeper() -> FakeSleeper:
    return review_sleeper()


@pytest.fixture
def review(sleeper: FakeSleeper, settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", *options],
            settings=settings,
            client=sleeper.client(),
            dataset=dataset or review_dataset(),
        )

    return run


def test_review_grades_every_finished_week_of_every_league(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review() == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of the lineups you set in weeks 1 to 14 of 2026\n"
        "Projections: the baseline, an average of each player's recent games.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  3 weeks reviewed, from week 5 to week 14.\n"
        "  Your lineups scored 193.58 points. The best lineup there was each week comes to "
        "212.18, so 18.60 points stayed on your bench, 6.20 a week: you got 91% of what was "
        "there.\n"
        "  The tool's lineups would have scored 196.08, which is 2.50 more than yours, 0.83 a "
        "week, and 92% of what was there. That difference is made of:\n"
        "    -3.50 from 2 calls between two players who both played. The tool's pick "
        "outscored yours 1 time, and yours outscored its pick 1 time. It stated 69% on "
        "average for its picks.\n"
        "    +6.00 from replacing 1 starter of yours who did not play. The replay only knows "
        "that afterwards, where the tool sits a player once Sleeper lists him as out.\n"
        "  Record: 1-1 as played. With the tool's lineups against the same opponents' "
        "scores: 2-0. With the best lineups: 2-0.\n"
        "\n"
        "  Week     Yours      Best  On bench      Tool  Tool - yours  Result\n"
        "     5     59.00     71.60     12.60     67.50         +8.50  Lost 59.00 to 60.00\n"
        "    13     67.42     67.42      0.00     67.42         +0.00  Won 67.42 to 50.00\n"
        "    14     67.16     73.16      6.00     61.16         -6.00\n"
        "\n"
        "  Week 5\n"
        "    The tool would have started\n"
        "      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It "
        "stated 55%.\n"
        "    The best lineup started\n"
        "      Hurt Runner (RB, 9.10) at RB in place of Rush Carrier (RB, 5.00): +4.10\n"
        "      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50\n"
        "  Week 13: you set the best lineup there was, and the tool would have set the same "
        "one.\n"
        "  Week 14\n"
        "    The tool would have started\n"
        "      Hurt Runner (RB, 6.00) at RB in place of Rush Carrier (RB), who did not play: "
        "+6.00\n"
        "      Flex Option (WR, 3.00) at FLEX in place of Tad Ender (TE, 15.00): -12.00. It "
        "stated 84%.\n"
        "    The best lineup started\n"
        "      Hurt Runner (RB, 6.00) at RB in place of Rush Carrier (RB), who did not play: "
        "+6.00\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{FOOTER}\n"
    )


def test_review_of_one_week_and_one_league(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review("--week", "13", "--league", "synthetic") == 0

    out = capsys.readouterr().out
    assert out.startswith(
        "Review of the lineups you set in week 13 of 2026\n"
        "Projections: the baseline, an average of each player's recent games.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  1 week reviewed: week 13.\n"
        "  Your lineups scored 67.42 points, and no lineup you could have set would have "
        "scored more.\n"
        "  The tool's lineups would have scored 67.42, the same as yours: it would have "
        "started the same players.\n"
        "  Record: 1-0 as played. With the tool's lineups against the same opponents' "
        "scores: 1-0. With the best lineups: 1-0.\n"
    )
    assert "Commissioner Only" not in out


def test_review_uses_the_source_asked_for(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review("--source", "model") == 0

    out = capsys.readouterr().out
    assert (
        "\nProjections: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals.\n"
    ) in out


def test_review_uses_the_source_the_setting_names(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["review"],
        settings=replace(settings, projection_source="model"),
        client=sleeper.client(),
        dataset=review_dataset(),
    )

    assert code == 0
    assert "\nProjections: the usage model, " in capsys.readouterr().out


def test_review_needs_a_finished_week(
    review: Callable[..., int], sleeper: FakeSleeper, capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = review(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_review_of_a_week_that_is_not_finished(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review("--week", "15") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: week 15 of 2026 is not finished, or nflverse has not published its results "
        "yet. Pass --week to choose another.\n"
    )


def test_review_is_listed_with_the_other_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])

    assert "review" in capsys.readouterr().out
