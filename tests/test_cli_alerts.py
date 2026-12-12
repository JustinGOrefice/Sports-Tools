from datetime import UTC, datetime
from pathlib import Path

import pytest

from sports_tools import cli
from sports_tools.cli import main
from sports_tools.config import Settings
from tests.fakes import LEAGUE_ID, FakeSleeper, set_week, standard_dataset

# Every synthetic game in week 15 kicks off at 18:00 UTC on 20 December 2026.
FRIDAY = datetime(2026, 12, 18, 12, tzinfo=UTC)
FETCHED = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)

NOTES = (
    "Injury statuses come from Sleeper's player list as of Fri Dec 18, 9:30 AM UTC. It is "
    "fetched at most once a day, as Sleeper asks, so check the latest news before kickoff.\n"
    "A starter whose game has kicked off is locked, so he is not checked.\n"
)
ATTRIBUTION = "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.\n"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    client = sleeper.client(clock=FETCHED.timestamp)
    return main(["alerts", *argv], settings=settings, client=client, dataset=standard_dataset())


def test_alerts_flag_an_empty_slot_with_the_bench_players_who_could_fill_it(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sleeper, settings) == 0

    assert capsys.readouterr().out == (
        "Lineup alerts for week 15 of 2026: 1 to look at\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  FLEX        Nobody starts here.\n"
        "              You could start: Tad Ender (TE, DET), Flex Option (WR, GB) "
        "[Questionable].\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{NOTES}"
        "`sports-tools start-sit` says which bench player to start, from the projections.\n"
        f"{ATTRIBUTION}"
    )


def test_alerts_flag_starters_who_will_not_play(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The hurt runner starts, and his team, SEA, has a bye in week 15. The runner and the
    # receiver he and the questionable receiver replace go to the bench.
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "107", "108", "106", "105"]

    assert run(sleeper, settings, "--league", "Synthetic") == 0

    assert capsys.readouterr().out == (
        "Lineup alerts for week 15 of 2026: 2 to look at\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  RB          Hurt Runner is on a bye: SEA has no game this week.\n"
        "              You could start: Rush Carrier (RB, DAL).\n"
        "  WR          Flex Option is listed Questionable: check that he is active before "
        "kickoff. His game kicks off Sun Dec 20, 6:00 PM UTC.\n"
        "              If he sits, you could start: Wade Receiver (WR, MIA).\n"
        "\n"
        f"{NOTES}"
        "`sports-tools start-sit` says which bench player to start, from the projections.\n"
        f"{ATTRIBUTION}"
    )


def test_alerts_skip_a_team_with_no_game_in_the_playoffs(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out == (
        "Lineup alerts for week 15 of 2026: none\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Sleeper lists no game for this team this week, which is in the league's playoffs, "
        "so its lineup decides nothing.\n"
        "\n"
        f"{NOTES}"
        f"{ATTRIBUTION}"
    )


def test_alerts_once_every_game_of_the_week_has_kicked_off_say_the_lineup_is_locked(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper still says week 14 after its games, until it moves on to the next.
    set_week(sleeper, 14)
    # Week 14 is in the regular season, so it counts without a game in Sleeper's matchups.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/14"] = []

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out == (
        "Lineup alerts for week 14 of 2026: none\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Every game this week has kicked off, so the lineup is locked.\n"
        "\n"
        f"{NOTES}"
        f"{ATTRIBUTION}"
    )
    assert sleeper.requests.count(f"/league/{LEAGUE_ID}/matchups/14") == 1


def test_alerts_need_a_week_with_games(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sleeper, settings, "--week", "16") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: the schedule has no regular-season games in week 16 of 2026. "
        "Pass --week to choose another.\n"
    )
