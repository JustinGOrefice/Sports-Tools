"""The chance to win a playoff round played over two weeks, as `matchups` gives it."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sports_tools import cli
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.lineup.matchup import Counted
from sports_tools.lineup.matchup_report import ROUND
from sports_tools.projections.outlook import Projector
from sports_tools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import TWO_WEEK_FINAL, TWO_WEEK_ROUNDS
from sports_tools.weekly import Week, exposure, team_matchup, team_playoffs
from tests.fakes import LEAGUE_ID, FakeSleeper, set_week, standard_sleeper
from tests.test_cli_matchups import FRIDAY, RIVAL_STARTERS, with_rival
from tests.test_cli_playoffs import BRACKET, FINAL, TWO_ROUNDS, later_weeks, league_settings

MATCHUPS = f"/league/{LEAGUE_ID}/matchups"
# The Friday of week 16, once week 15's games are over.
NEXT_FRIDAY = datetime(2026, 12, 25, 12, tzinfo=UTC)
# What the made-up teams count for in week 15 as set, as `matchups` has it for that week
# alone: 55.3 as set and 66.2 with the empty flex filled, against 57.6.
AS_SET = "55.3 ± 1.0 as set and 66.2 ± 1.4 with the changes, against 57.6 ± 1.2"
ADVISED = (
    "Nobody has set a lineup for week 16 yet, so each team counts as the start/sit engine "
    "would set it, with the injury statuses of today. Either may change."
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


@pytest.fixture
def sleeper() -> FakeSleeper:
    """The made-up league in a final over weeks 15 and 16, with the same game in each."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    fake.routes[BRACKET] = FINAL
    league_settings(fake, playoff_round_type=TWO_WEEK_FINAL)
    fake.routes[f"{MATCHUPS}/16"] = [
        side | {"points": 0.0, "players_points": {}} for side in fake.routes[f"{MATCHUPS}/15"]
    ]
    return fake


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> None:
    code = main(
        ["matchups", "--league", LEAGUE_ID, *argv],
        settings=settings,
        client=sleeper.client(),
        dataset=later_weeks(),
    )
    assert code == 0


def headline(out: str) -> list[str]:
    """The lines under the matchup's title, up to the start/sit changes."""
    lines = out.splitlines()
    start = next(index for index, line in enumerate(lines) if " against " in line) + 1
    end = lines.index("  The start/sit changes")
    return lines[start:end]


def cautions(out: str) -> list[str]:
    return [line.removeprefix("  - ") for line in out.splitlines() if line.startswith("  - ")]


def both(sleeper: FakeSleeper, week: int, now: datetime) -> tuple[float, float]:
    """The chance to win the round, by `matchups` and by `playoffs`, which follows it too."""
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        projector = Projector(later_weeks())
        context = Week(client, user, projector, client.players(), 2026, week, now)
        matchup = team_matchup(context, entry).outlook
        playoffs = team_playoffs(context, entry).outlook
    assert matchup is not None
    assert playoffs is not None
    return matchup.chance, playoffs.odds.title(1)


def test_the_first_week_of_a_round_counts_next_week_as_each_team_would_set_it(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    run(sleeper, settings)

    out = capsys.readouterr().out
    # 2.3 behind as week 15 is set, and 8.6 ahead in week 16 with the empty flex filled: 6.3
    # ahead over both weeks, with a spread of about 2.4.
    assert headline(out) == [
        (
            "  Chance to win the round of weeks 15 and 16: >99% with your lineup as set, >99% with "
            "the start/sit changes."
        ),
        f"  Projected score in week 15: {AS_SET}.",
        (
            "  Projected score in week 16, with the lineup the start/sit engine would set for each "
            "team: 66.2 ± 1.4 against 57.6 ± 1.2."
        ),
    ]
    assert cautions(out) == [ROUND, ADVISED]
    chance, title = both(sleeper, 15, FRIDAY)
    assert chance == title


def test_the_second_week_of_a_round_starts_from_the_first_week_s_final_score(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_week(sleeper, 16)
    monkeypatch.setattr(cli, "current_time", lambda: NEXT_FRIDAY)
    week_15 = sleeper.routes[f"{MATCHUPS}/15"]
    week_15[0]["points"], week_15[1]["points"] = 100.0, 98.0

    run(sleeper, settings)

    out = capsys.readouterr().out
    # 2.0 ahead after week 15 and 2.35 behind as week 16 is set: 0.35 behind, with a spread
    # of about 1.55, is 41%. With the flex filled, 10.6 ahead.
    assert headline(out) == [
        (
            "  Chance to win the round of weeks 15 and 16: 41% with your lineup as set, >99% with "
            "the start/sit changes."
        ),
        "  Final score in week 15: 100.00 against 98.00, so you start week 16 2.00 points ahead.",
        f"  Projected score in week 16: {AS_SET}.",
    ]
    assert cautions(out) == [ROUND]
    chance, title = both(sleeper, 16, NEXT_FRIDAY)
    assert chance == pytest.approx(title)


@pytest.mark.parametrize(
    ("points", "where"),
    [
        ((95.0, 120.0), "25.00 points behind"),
        ((100.0, 100.04), "0.04 points behind"),
        ((100.5, 100.5), "level"),
    ],
)
def test_the_first_week_s_score_says_where_the_second_week_starts(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    points: tuple[float, float],
    where: str,
) -> None:
    set_week(sleeper, 16)
    monkeypatch.setattr(cli, "current_time", lambda: NEXT_FRIDAY)
    week_15 = sleeper.routes[f"{MATCHUPS}/15"]
    week_15[0]["points"], week_15[1]["points"] = points

    run(sleeper, settings)

    mine, theirs = points
    assert headline(capsys.readouterr().out)[1] == (
        f"  Final score in week 15: {mine:.2f} against {theirs:.2f}, so you start week 16 {where}."
    )


def test_a_later_week_of_the_round_counts_this_week_as_set_with_the_points_so_far(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    run(sleeper, settings, "--week", "16")

    out = capsys.readouterr().out
    # Week 15 has not kicked off, so it counts as set, as week 16 does: 2.3 behind in each.
    assert headline(out) == [
        (
            "  Chance to win the round of weeks 15 and 16: 2% with your lineup as set, >99% with "
            "the start/sit changes."
        ),
        (
            "  Projected score in week 15, as set, with the points so far: 55.3 ± 1.0 against "
            "57.6 ± 1.2."
        ),
        f"  Projected score in week 16: {AS_SET}.",
    ]
    assert cautions(out) == [ROUND]


def lineup(sleeper: FakeSleeper, week: int, now: datetime) -> tuple[Week, LeagueLineup]:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    entry = fetch_lineups(client, user, leagues[:1])[0]
    projector = Projector(later_weeks())
    return Week(client, user, projector, client.players(), 2026, week, now), entry


def test_a_week_of_the_round_whose_games_are_on_counts_as_set(sleeper: FakeSleeper) -> None:
    # Sunday evening of week 15, with its games still on, looking ahead to week 16.
    context, entry = lineup(sleeper, 16, datetime(2026, 12, 20, 20, tzinfo=UTC))
    sleeper.routes[f"{MATCHUPS}/15"][0]["players_points"] = {"101": 9.0}

    outlook = team_matchup(context, entry).outlook

    assert outlook is not None
    assert outlook.other is not None
    assert outlook.other.counted is Counted.SET
    passer = outlook.other.mine.entries[0]
    assert (passer.so_far, passer.spread > 0) == (9.0, True)


def test_a_round_sleeper_does_not_pair_the_same_teams_in_is_for_this_week_alone(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"{MATCHUPS}/16"] = []

    run(sleeper, settings)

    out = capsys.readouterr().out
    assert headline(out) == [
        "  Chance to win: 7% with your lineup as set, >99% with the start/sit changes.",
        f"  Projected score: {AS_SET}.",
    ]
    assert cautions(out) == [
        (
            "This playoff round lasts two weeks, but Sleeper does not pair the same two teams in "
            "week 16, so the chance is for this week alone."
        )
    ]


def test_a_round_against_another_team_in_its_other_week_is_for_this_week_alone(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"{MATCHUPS}/16"][1]["roster_id"] = 3

    run(sleeper, settings)

    assert headline(capsys.readouterr().out)[0].startswith("  Chance to win: 7%")


@pytest.mark.parametrize(
    ("start", "kind", "bracket", "whole"),
    [
        # Every round lasts two weeks: the second round is weeks 15 and 16.
        (13, TWO_WEEK_ROUNDS, TWO_ROUNDS, True),
        # Only the final lasts two weeks, and week 15 is the round before it.
        (15, TWO_WEEK_FINAL, TWO_ROUNDS, False),
        # Each round lasts one week.
        (15, None, FINAL, False),
        # Sleeper has no bracket to count the rounds by.
        (15, TWO_WEEK_FINAL, [], False),
    ],
)
def test_the_round_s_weeks_come_from_the_league_s_settings(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    start: int,
    kind: int | None,
    bracket: list[dict[str, Any]],
    whole: bool,
) -> None:
    league_settings(sleeper, playoff_week_start=start, playoff_round_type=kind)
    sleeper.routes[BRACKET] = bracket

    run(sleeper, settings)

    lead = headline(capsys.readouterr().out)[0]
    assert lead.startswith("  Chance to win the round of weeks 15 and 16: ") is whole


def test_before_the_playoffs_no_bracket_is_read(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=16)

    run(sleeper, settings)

    assert headline(capsys.readouterr().out)[0].startswith("  Chance to win: 7%")
    assert BRACKET not in sleeper.requests


def test_exposure_reads_this_week_alone(sleeper: FakeSleeper) -> None:
    context, entry = lineup(sleeper, 15, FRIDAY)

    found = exposure(context, [entry], None)

    assert found.games
    assert BRACKET not in sleeper.requests
    assert f"{MATCHUPS}/16" not in sleeper.requests
