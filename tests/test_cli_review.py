"""The review command, run on made-up weeks and a stand-in for Sleeper."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.review import draft_report, trade_report, waiver_report
from sports_tools.review.report import NOTES
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json, standard_dataset
from tests.review.builders import (
    DRAFT_ID,
    draft_json,
    draft_sleeper,
    review_dataset,
    review_sleeper,
    traded_picks_json,
)
from tests.review.trade_builders import trade_sleeper, transactions_path
from tests.review.waiver_builders import waiver_moves_dataset, waiver_moves_sleeper
from tests.waivers.builders import waiver_dataset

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


def test_review_names_each_kind_in_its_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["review", "--help"])

    out = capsys.readouterr().out
    for kind in ("LINEUPS", "DRAFT", "TRADES", "WAIVERS"):
        assert f"{{{kind}}}" not in out
        assert f"{kind.lower()}," in out


DRAFT_FOOTER = "\n".join(
    (
        *draft_report.NOTES,
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
    )
)


@pytest.fixture
def draft(settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", "draft", *options],
            settings=settings,
            client=draft_sleeper().client(),
            dataset=dataset or waiver_dataset(),
        )

    return run


def test_review_draft_grades_the_picks_made_in_every_league(
    draft: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert draft() == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of your teams' picks in the 2026 drafts\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  A snake draft of 5 rounds and 2 teams.\n"
        "  Your team made 5 picks. The 3 with a going rate have scored 420.00 points where the "
        "going rate comes to 718.09, so they are 298.09 behind it. That is 2nd of the 2 "
        "teams.\n"
        "  0 beat the going rate and 3 fell short of it. The best against it was Wade "
        "Receiver in round 1 (-4.67), and the worst Last Man in round 5 (-221.67).\n"
        "  With the results in hand, 2 of your 5 graded picks were the best left at their "
        "position, and a player of the same position still on the board outscored the other "
        "3.\n"
        "\n"
        "  Pick   Player                               Points  Games  Going rate  Against it"
        "  Best still on the board at his position\n"
        "  1.01   Wade Receiver (WR)                   245.00     14      249.67       -4.67"
        "  Sore Catcher 336.00, picked 1.02, and 1 other scored more too\n"
        "  2.02   Flex Option (WR)                     147.00     14      218.75      -71.75"
        "  Wire Wonder 266.00, picked 3.02\n"
        "  3.01   Rush Carrier (RB)                     70.00     14                        "
        "  Spare Back 126.00, picked 4.01\n"
        "  4.02   Sam Signal (QB)                      207.20     14                        "
        "  nobody scored more\n"
        "  5.01   Last Man (WR)                         28.00     14      249.67     -221.67"
        "  nobody scored more\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{DRAFT_FOOTER}\n"
    )


def test_review_draft_says_when_a_league_keeps_its_players(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    dynasty = league_json(settings={"type": 2}, previous_league_id="800000000000000009")
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [dynasty]

    code = main(
        ["review", "draft"], settings=settings, client=sleeper.client(), dataset=waiver_dataset()
    )

    assert code == 0
    out = capsys.readouterr().out
    assert f"\n  {draft_report.CARRIED_OVER_NOTE}\n" in out
    assert f"\n\n  {draft_report.KEEPER_NOTE}\n\n" in out


def test_review_draft_shows_each_draft_of_a_league(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = [
        draft_json(draft_id="700000000000000002", type="auction"),
        draft_json(),
    ]
    sleeper.routes["/draft/700000000000000002/picks"] = []

    code = main(
        ["review", "draft", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "Review of your teams' picks in the 2026 drafts\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  An auction draft of 5 rounds and 2 teams.\n"
        "  This was an auction draft. Prices are not reviewed yet.\n"
        "\n"
        "  A snake draft of 5 rounds and 2 teams.\n"
        "  Your team made 5 picks. "
    )
    assert "Commissioner Only" not in out


def test_review_draft_shows_the_picks_traded_for_and_traded_away(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    sleeper.routes[f"/draft/{DRAFT_ID}/picks"] = traded_picks_json()

    code = main(
        ["review", "draft", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    header = (
        "  Pick   Player                               Points  Games  Going rate  Against it"
        "  Best still on the board at his position\n"
    )
    assert capsys.readouterr().out == (
        "Review of your teams' picks in the 2026 drafts\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  A snake draft of 5 rounds and 2 teams.\n"
        "  Your team made 5 picks. The 3 with a going rate have scored 658.00 points where "
        "the going rate comes to 657.42, so they are 0.58 ahead of it. That is 1st of the 2 "
        "teams.\n"
        "  Your team made 1 of those picks with a pick it traded for, and traded 1 pick of its "
        "own away.\n"
        "  1 beat the going rate and 2 fell short of it. The best against it was Wire Wonder "
        "in round 3 (+77.00), and the worst Flex Option in round 2 (-71.75).\n"
        "  With the results in hand, 2 of your 5 graded picks were the best left at their "
        "position, and a player of the same position still on the board outscored the other "
        "3.\n"
        "\n"
        f"{header}"
        "  1.01   Wade Receiver (WR)                   245.00     14      249.67       -4.67"
        "  Sore Catcher 336.00, picked 1.02, and 1 other scored more too\n"
        "  2.02   Flex Option (WR)                     147.00     14      218.75      -71.75"
        "  Wire Wonder 266.00, picked 3.02\n"
        "  3.01   Rush Carrier (RB)                     70.00     14                        "
        "  Spare Back 126.00, picked 4.01\n"
        "  3.02*  Wire Wonder (WR)                     266.00     14      189.00      +77.00"
        "  nobody scored more\n"
        "  4.02   Sam Signal (QB)                      207.20     14                        "
        "  nobody scored more\n"
        "  * made with a pick your team traded for.\n"
        "\n"
        "  Picks your team traded away, and what was taken with them\n"
        f"{header}"
        "  5.01   Last Man (WR)                         28.00     14      249.67     -221.67"
        "  nobody scored more\n"
        "\n"
        f"{DRAFT_FOOTER}\n"
    )


def test_review_draft_takes_neither_a_week_nor_a_source(
    draft: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    message = (
        "error: --week and --source belong to `review lineups`. A draft is graded on every "
        "finished week, and the tool made no pick of its own.\n"
    )

    assert draft("--week", "5") == 2
    assert capsys.readouterr().err == message
    assert draft("--source", "model") == 2
    assert capsys.readouterr().err == message


def test_review_draft_needs_a_finished_week(
    draft: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = draft(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )


def test_review_lineups_is_what_review_alone_does(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review() == 0
    alone = capsys.readouterr().out

    assert review("lineups") == 0

    assert capsys.readouterr().out == alone


def test_review_takes_no_other_kind(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["review", "keepers"])

    assert exc.value.code == 2
    assert "invalid choice: 'keepers'" in capsys.readouterr().err


TRADE_FOOTER = "\n".join(
    (
        *trade_report.NOTES,
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
    )
)


@pytest.fixture
def trades(settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", "trades", *options],
            settings=settings,
            client=trade_sleeper().client(),
            dataset=dataset or waiver_dataset(),
        )

    return run


def test_review_trades_grades_each_trade_on_what_followed(
    trades: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert trades("--league", "synthetic") == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of your teams' trades in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Your team made 2 trades. The players you got scored 54.00 points in your lineup, "
        "and the players you gave up 44.00 in the lineups of the teams that got them: +10.00 "
        "to you. By that measure you came out ahead in 1 and behind in 1.\n"
        "\n"
        "  Week 1 trade with Rival Manager, graded on weeks 1 to 14.\n"
        "    You got 24.00 points in your lineup from it, and Rival Manager got 28.00 in "
        "theirs from the players you gave up: -4.00 against you.\n"
        "    Since the trade, wherever they played, the players you got scored 266.00 and the "
        "ones you gave up 28.00.\n"
        f"{trade_report.HEADER}\n"
        "    You got\n"
        "      Wire Wonder (WR)                            24.00        2 of 14           266.00\n"
        "    You gave up\n"
        "      Last Man (WR)                               28.00       14 of 14            28.00\n"
        "    Wire Wonder was taken with Rival Manager's 2026 round 3 pick, and Last Man with "
        "your 2026 round 5 pick.\n"
        "\n"
        "  Week 10 trade with Rival Manager, graded on weeks 11 to 14.\n"
        "    You got 30.00 points in your lineup from it, and Rival Manager got 16.00 in "
        "theirs from the players you gave up: +14.00 to you.\n"
        "    Since the trade, wherever they played, the players you got scored 42.00 and the "
        "ones you gave up or released 40.00.\n"
        f"{trade_report.HEADER}\n"
        "    You got\n"
        "      Flex Option (WR)                            30.00         3 of 4            42.00\n"
        "    You gave up\n"
        "      Tad Ender (TE)                              16.00         2 of 4            40.00\n"
        "    To make room you released Hurt Runner (RB), who scored 0.00 since.\n"
        "    You also got Rival Manager's 2027 round 2 pick, not valued here.\n"
        "    You sent $10 of waiver budget to Rival Manager.\n"
        "\n"
        f"{TRADE_FOOTER}\n"
    )


def test_review_trades_says_when_a_team_made_none(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = trade_sleeper()
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []

    code = main(
        ["review", "trades"], settings=settings, client=sleeper.client(), dataset=waiver_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Review of your teams' trades in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Sleeper lists no trade of your team's in the weeks read.\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{TRADE_FOOTER}\n"
    )


def test_review_trades_takes_neither_a_week_nor_a_source(
    trades: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    message = (
        "error: --week and --source belong to `review lineups`. A trade is graded on every "
        "finished week after it, and the tool made no trade.\n"
    )

    assert trades("--week", "5") == 2
    assert capsys.readouterr().err == message
    assert trades("--source", "model") == 2
    assert capsys.readouterr().err == message


def test_review_trades_needs_a_finished_week(
    trades: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = trades(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    assert capsys.readouterr().err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )


WAIVER_FOOTER = "\n".join(
    (
        *waiver_report.NOTES,
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
    )
)


@pytest.fixture
def waivers(settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", "waivers", *options],
            settings=settings,
            client=waiver_moves_sleeper().client(),
            dataset=dataset or waiver_moves_dataset(),
        )

    return run


def test_review_waivers_grades_each_move_on_what_followed(
    waivers: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert waivers("--league", "synthetic") == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of your teams' waiver claims and free-agent moves in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Your team made 2 moves that went through, picking up 2 players and dropping 1, for "
        "$15 of waiver budget. 1 claim failed.\n"
        "  The players you picked up scored 86.00 points in your lineup. Since the moves, "
        "wherever they played, the players you picked up scored 123.00 and the players you "
        "dropped 0.00: +123.00 to you.\n"
        "  With the results in hand, 1 of your 2 graded pickups was the best free agent at his "
        "position, and a free agent of the same position outscored the other 1.\n"
        "\n"
        "  Week 3 waiver claim for $15, graded on weeks 3 to 14.\n"
        f"{waiver_report.HEADER}\n"
        "      Deep Reserve (TE)                           14.00        4 of 12           42.00"
        "  nobody scored more\n"
        "    You dropped Hurt Runner (RB), who scored 0.00 since.\n"
        "\n"
        "  Week 6 free-agent move, graded on weeks 6 to 14.\n"
        f"{waiver_report.HEADER}\n"
        "      Spare Back (RB)                             72.00         8 of 9           81.00"
        "  Hot Hand 126.00\n"
        "\n"
        "  Week 9 waiver claim for $30 that failed. Rival Manager's claim for $35 took him. "
        "Sleeper says: Another team bid more.\n"
        "    Sore Catcher (WR) scored 144.00 since.\n"
        "    You would have dropped Flex Option (WR), who scored 63.00 since.\n"
        "\n"
        f"{WAIVER_FOOTER}\n"
    )


def test_review_waivers_says_when_a_team_made_none(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_moves_sleeper()
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []

    code = main(
        ["review", "waivers"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_moves_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Review of your teams' waiver claims and free-agent moves in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Sleeper lists no waiver claim or free-agent move of your team's in the weeks read.\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{WAIVER_FOOTER}\n"
    )


def test_review_waivers_takes_neither_a_week_nor_a_source(
    waivers: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    message = (
        "error: --week and --source belong to `review lineups`. A move is graded on every "
        "finished week after it.\n"
    )

    assert waivers("--week", "5") == 2
    assert capsys.readouterr().err == message
    assert waivers("--source", "model") == 2
    assert capsys.readouterr().err == message


def test_review_waivers_needs_a_finished_week(
    waivers: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = waivers(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    assert capsys.readouterr().err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )
