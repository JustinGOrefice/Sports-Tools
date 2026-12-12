from datetime import UTC, datetime
from pathlib import Path

import pytest

from sports_tools import cli
from sports_tools.bets.log import write_log
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.exposure.report import NO_BETS
from sports_tools.lineup import matchup_report
from tests.bets.builders import bet
from tests.fakes import FakeSleeper
from tests.test_cli_matchups import FRIDAY, rival_dataset, with_rival

# Week 15's synthetic games kick off at 18:00 UTC on Sunday 20 December 2026.
SUNDAY = "2026-12-20T18:00:00+00:00"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        bets_file=tmp_path / "bets.csv",
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["exposure", *argv], settings=settings, client=sleeper.client(), dataset=rival_dataset()
    )


def test_exposure_lists_each_game_with_the_starters_and_the_bets_on_it(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    write_log(
        settings.bets_file,
        [
            bet(id=1, kickoff=SUNDAY, point=-3.5),
            bet(
                id=2,
                event="Parlay: Chiefs and Bills",
                kickoff=None,
                market="parlay",
                selection="Chiefs ML + Bills ML",
                point=None,
                odds=250,
                stake=10,
                book="draftkings",
            ),
            bet(id=3, result="lost", settled="2026-12-13T16:00:00-05:00"),
        ],
    )

    assert run(sleeper, settings) == 0

    out = capsys.readouterr().out
    assert out.startswith(
        "Exposure in week 15 of 2026: what rides on each game, as the lineups are set and the "
        "bets stand\n\nOpen bets: 2, with $30.00 of your own money on them.\n\n"
    )
    # The rival in the made-up league starts players of his own in both of its games.
    assert (
        "\n".join(
            [
                "Games still to finish",
                "  DAL at KC, Sun Dec 20, 6:00 PM UTC",
                "    For you: 22.9 points to come",
                "      Quinn Backer (QB, KC): 18.1 in Synthetic League",
                "      Rush Carrier (RB, DAL): 4.8 in Synthetic League",
                "    Against you: 20.2 points to come",
                "      Rival Passer (QB, DAL): 16.8 in Synthetic League",
                "      Rival Back (RB, KC): 3.4 in Synthetic League",
                "    Open bets: $20.00 of your own money, to win $18.18",
                "      #1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00",
                "  BUF at MIA, Sun Dec 20, 6:00 PM UTC",
            ]
        )
        in out
    )
    assert (
        "Open bets on no game above\n"
        "  #2 open: Chiefs ML + Bills ML (parlay) +250 at DraftKings, $10.00\n"
    ) in out
    assert "#3" not in out
    assert "Leagues left out\n  Commissioner Only: You have no team in this league.\n" in out
    assert "call 1-800-GAMBLER" in out


def test_exposure_without_a_bet_log_counts_the_lineups_alone(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)

    assert run(sleeper, settings, "--league", "Synthetic") == 0

    out = capsys.readouterr().out
    assert f"\n\n{NO_BETS}\n\nGames still to finish\n" in out
    assert "Commissioner Only" not in out
    assert "1-800-GAMBLER" not in out


def test_exposure_counts_the_games_on_after_every_kickoff(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An hour after every game of the made-up week kicked off at once, as on a Monday
    # night: `matchups` has nothing left to choose, and the games still ride on.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 20, 19, tzinfo=UTC))
    with_rival(sleeper)

    assert run(sleeper, settings) == 0

    out = capsys.readouterr().out
    assert "  DAL at KC, on now\n" in out
    assert " scored and " in out
    assert matchup_report.LOCKED not in out


def test_exposure_stops_at_a_bet_log_it_cannot_read(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n")

    assert run(sleeper, settings) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
