from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from sports_tools import cli
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.lineup import playoffs_report
from sports_tools.lineup.playoffs_report import NOTES, RACE_LEAD, TABLE_LEAD, TWO_WEEKS
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.projections.outlook import Projector
from sports_tools.sleeper.lineup import fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import RESEEDED, TWO_WEEK_FINAL
from sports_tools.weekly import Week, team_matchup, team_playoffs
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    roster_json,
    standard_sleeper,
)
from tests.test_cli_matchups import (
    ATTRIBUTION,
    FRIDAY,
    RIVAL_STARTERS,
    SOURCE_NOTE,
    rival_dataset,
    with_rival,
)

FOOT = "\n".join([*NOTES, SOURCE_NOTE, ATTRIBUTION]) + "\n"
BRACKET = f"/league/{LEAGUE_ID}/winners_bracket"
# The final between the two made-up teams, as Sleeper lists a bracket of two.
FINAL = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "w": None, "l": None, "p": 1}]
# A bracket of six with byes for the first two seeds, which re-seeding would pair otherwise.
SIX_TEAMS = [
    {"r": 1, "m": 1, "t1": 3, "t2": 6},
    {"r": 1, "m": 2, "t1": 4, "t2": 5},
    {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}},
    {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
    {"r": 3, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
]
# Two rounds: the user against team 3, and the winner against the rival on a bye.
TWO_ROUNDS = [
    {"r": 1, "m": 1, "t1": 1, "t2": 3},
    {"r": 2, "m": 2, "t1": 2, "t2": None, "t2_from": {"w": 1}, "p": 1},
]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


@pytest.fixture
def sleeper() -> FakeSleeper:
    """The made-up league in its playoffs: a rival with a lineup and a roster, and a final."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    fake.routes[BRACKET] = FINAL
    return fake


def league_settings(sleeper: FakeSleeper, **settings: Any) -> None:
    """Change the made-up league's settings wherever Sleeper sends the league."""
    leagues = [
        sleeper.routes[f"/league/{LEAGUE_ID}"],
        *sleeper.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"],
    ]
    for league in leagues:
        if league["league_id"] == LEAGUE_ID:
            league["settings"] = league["settings"] | settings


def later_weeks() -> Dataset:
    """The rival's made-up past, with week 15's games played again in weeks 16 and 17."""
    base = rival_dataset()
    week_15 = [game for game in base.schedule.games if game.week == 15]
    later = [
        replace(game, week=week, kickoff=game.kickoff + timedelta(weeks=week - 15))
        for week in (16, 17)
        for game in week_15
        if game.kickoff is not None
    ]
    return replace(base, schedule=Schedule([*base.schedule.games, *later]))


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["playoffs", *argv], settings=settings, client=sleeper.client(), dataset=later_weeks()
    )


def test_a_final_this_week_has_the_chance_to_win_the_matchup(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sleeper, settings) == 0

    # The same lineups as `matchups` counts as set, so the same 7%.
    assert capsys.readouterr().out == (
        "Chances in the playoffs, from week 15 of 2026\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Chance to win the title: 7%. You are in the final.\n"
        "  Next: the final, in week 15, against Rival Manager. Chance to win it: 7%.\n"
        f"  {TABLE_LEAD}\n"
        "    Team                                      Final  Title\n"
        "    Rival Manager                              100%    93%\n"
        "    Synthetic Squad (you)                      100%     7%\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{FOOT}"
    )


def test_one_week_of_a_round_gives_exactly_the_chance_to_win_the_matchup(
    sleeper: FakeSleeper,
) -> None:
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        dataset = later_weeks()
        context = Week(client, user, Projector(dataset), client.players(), 2026, 15, FRIDAY)

        playoffs = team_playoffs(context, entry).outlook
        matchup = team_matchup(context, entry).outlook

    assert playoffs is not None
    assert matchup is not None
    assert playoffs.odds.title(1) == matchup.chance


def test_a_final_over_two_weeks_counts_the_lineups_each_team_would_set_next_week(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_round_type=TWO_WEEK_FINAL)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    # 2.3 behind as week 15 is set, and 8.6 ahead in week 16 with the empty flex filled: 6.3
    # ahead over both weeks, with a spread of about 2.4.
    assert "  Chance to win the title: >99%. You are in the final.\n" in out
    assert "  Next: the final, in weeks 15 and 16, against Rival Manager." in out
    assert f"  {TWO_WEEKS}\n" in out


def test_a_week_of_the_round_already_played_counts_at_sleeper_s_points(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=14, playoff_round_type=TWO_WEEK_FINAL)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/14"] = [
        {"roster_id": 1, "matchup_id": 1, "points": 95.0},
        {"roster_id": 2, "matchup_id": 1, "points": 120.0},
    ]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    # 25 behind after week 14, and 2.3 more behind as week 15 is set: no chance to speak of.
    assert "  Chance to win the title: <1%. You are in the final.\n" in capsys.readouterr().out


def test_a_team_sleeper_lists_no_lineup_for_counts_for_nothing(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A team with no roster and no side of this week's matchups, as a made-up third team.
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 1, "t2": 3, "p": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Next: the final, in week 15, against Team 3. Chance to win it: >99%.\n" in out


def test_before_the_playoffs_the_bracket_may_still_change(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=16)
    sleeper.routes[BRACKET] = TWO_ROUNDS

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Next: round 1, in week 16, against Team 3. Chance to win it: " in out
    assert (
        "  The playoffs start in week 16. The bracket is Sleeper's from the standings as they "
        "are, so the games before then can still change it.\n"
    ) in out


@pytest.mark.parametrize(
    ("settings_changed", "bracket", "expected"),
    [
        ({"playoff_week_start": 0}, FINAL, playoffs_report.NO_PLAYOFFS),
        ({"best_ball": 1}, FINAL, playoffs_report.BEST_BALL),
        ({}, None, playoffs_report.NO_BRACKET),
        ({}, [{"r": 1, "m": 1, "t1": 3, "t2": 4}], playoffs_report.NOT_IN),
        ({"playoff_seed_type": RESEEDED}, SIX_TEAMS, playoffs_report.RESEEDS),
    ],
)
def test_a_league_without_a_chance_to_give_says_why(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    bracket: list[dict[str, Any]] | None,
    expected: str,
) -> None:
    league_settings(sleeper, **settings_changed)
    sleeper.routes[BRACKET] = bracket

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


def test_re_seeding_two_rounds_changes_no_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Semifinals and a final are played alike re-seeded or not, so the chance is given."""
    league_settings(sleeper, playoff_week_start=16)
    sleeper.routes[BRACKET] = TWO_ROUNDS
    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0
    as_drawn = capsys.readouterr().out

    league_settings(sleeper, playoff_seed_type=RESEEDED)
    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out == as_drawn
    assert "  Chance to win the title: " in as_drawn


@pytest.mark.parametrize(
    ("bracket", "expected"),
    [
        # The user lost in round 1, which re-seeding does not change.
        (
            [
                {"r": 1, "m": 1, "t1": 1, "t2": 6, "w": 6, "l": 1},
                {"r": 1, "m": 2, "t1": 4, "t2": 5},
                {"r": 2, "m": 3, "t1": 3, "t2": None, "t2_from": {"w": 2}},
                {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
                {"r": 3, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
            ],
            playoffs_report.OUT,
        ),
        # The final has been played, and the user won it.
        (
            [
                {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
                {"r": 1, "m": 2, "t1": 4, "t2": 5, "w": 4, "l": 5},
                {"r": 2, "m": 3, "t1": 1, "t2": 4, "w": 1, "l": 4},
                {"r": 2, "m": 4, "t1": 2, "t2": 3, "w": 2, "l": 3},
                {"r": 3, "m": 5, "t1": 1, "t2": 2, "w": 1, "l": 2, "p": 1},
            ],
            playoffs_report.YOU_WON,
        ),
    ],
)
def test_a_re_seeding_bracket_still_says_who_is_out_and_who_won(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    bracket: list[dict[str, Any]],
    expected: str,
) -> None:
    league_settings(sleeper, playoff_seed_type=RESEEDED)
    sleeper.routes[BRACKET] = bracket

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


def test_a_team_without_players_has_no_chance_to_give(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0] |= {
        "starters": [],
        "players": [],
        "reserve": [],
    }

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert f"  {playoffs_report.NO_PLAYERS}\n" in capsys.readouterr().out


def test_once_the_final_is_decided_its_winner_is_named(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[BRACKET] = [FINAL[0] | {"w": 2, "l": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Rival Manager won the title.\n" in out
    assert TABLE_LEAD not in out


def test_a_week_without_games_is_refused_without_offering_another(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes["/state/nfl"] |= {"week": 18}

    assert run(sleeper, settings) == 1

    assert capsys.readouterr().err == (
        "error: the schedule has no regular-season games in week 18 of 2026.\n"
    )


def before_the_playoffs(sleeper: FakeSleeper, **settings: Any) -> None:
    """The made-up league's last week of the regular season is this one: one place to win."""
    league_settings(sleeper, **({"playoff_week_start": 16, "playoff_teams": 1} | settings))
    sleeper.routes[BRACKET] = None


def test_before_the_playoffs_the_game_this_week_decides_who_makes_them(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Both made-up teams are 8-5-1 with the same points, so this week's game decides it.
    before_the_playoffs(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    # The exact chance to win the game is 6.6%, which `matchups` shows as 7%; the simulation
    # comes to 6.5%, within its reach of that, and shows 6%.
    assert capsys.readouterr().out.splitlines()[2:10] == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to make the playoffs: 6%.",
        "  1 of 2 teams make it, after the games of week 15.",
        f"  {RACE_LEAD}",
        "    Team                                      Record    Points  Playoffs",
        "    Rival Manager                              8-5-1   1450.62       94%",
        "    Synthetic Squad (you)                      8-5-1   1450.62        6%",
        f"  {playoffs_report.NO_BRACKET}",
    ]


def test_a_place_decided_by_one_game_is_the_chance_to_win_it(sleeper: FakeSleeper) -> None:
    before_the_playoffs(sleeper)
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        context = Week(client, user, Projector(later_weeks()), client.players(), 2026, 15, FRIDAY)

        race = team_playoffs(context, entry).race
        matchup = team_matchup(context, entry).outlook

    assert race is not None
    assert matchup is not None
    # Within the simulation's reach of the exact chance to win the game.
    assert race.odds.made[1] == pytest.approx(matchup.chance, abs=0.01)


def test_a_place_no_other_team_can_reach_is_certain(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper, playoff_teams=2)
    sleeper.routes[BRACKET] = [FINAL[0] | {"t1": 2, "t2": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to make the playoffs: 100%.\n" in out
    assert "  Chance to win the title: " in out


def test_a_bracket_sleeper_has_not_filled_yet_gives_no_title_chance(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper, playoff_teams=2)
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": None, "t2": None, "p": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to make the playoffs: 100%.\n" in out
    assert f"  {playoffs_report.NO_BRACKET}\n" in out
    assert "Chance to win the title" not in out


def test_once_this_week_is_counted_the_regular_season_is_over(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper)
    for roster in sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]:
        roster["settings"] = roster["settings"] | {"wins": 9}

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "Chance to make the playoffs" not in out
    assert f"  {playoffs_report.NO_BRACKET}\n" in out


def unpaired(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1]["matchup_id"] = None


def alone(sleeper: FakeSleeper) -> None:
    """Each team in a game of its own, as in a league without head-to-head games."""
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1]["matchup_id"] = 2


def uneven(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1]["settings"]["wins"] = 9


def unseeded(sleeper: FakeSleeper) -> None:
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 2, "t2": 3}]


def nothing(_: FakeSleeper) -> None:
    pass


@pytest.mark.parametrize(
    ("settings_changed", "change", "expected"),
    [
        ({"divisions": 2}, nothing, playoffs_report.RACE_DIVISIONS),
        ({"playoff_teams": None}, nothing, playoffs_report.RACE_NO_SPOTS),
        ({}, uneven, playoffs_report.RACE_UNEVEN),
        ({}, unpaired, playoffs_report.race_no_games(15)),
        ({}, alone, playoffs_report.race_no_games(15)),
        ({}, unseeded, playoffs_report.RACE_SEEDS),
    ],
)
def test_a_race_without_a_chance_to_give_says_why(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    change: Callable[[FakeSleeper], None],
    expected: str,
) -> None:
    before_the_playoffs(sleeper, **settings_changed)
    change(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


def test_a_team_whose_roster_has_gone_is_not_in_the_bracket(sleeper: FakeSleeper) -> None:
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
    # The roster changes hands after the lineup was read.
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]["owner_id"] = "someone-else"
    with sleeper.client() as client:
        context = Week(client, user, Projector(later_weeks()), client.players(), 2026, 15, FRIDAY)

        found = team_playoffs(context, entry)

    assert (found.outlook, found.skipped) == (None, playoffs_report.NOT_IN)


def four_teams(sleeper: FakeSleeper) -> None:
    """Two more made-up teams with nobody on them, and the rival ahead on points.

    Team 3 leads at 9-5 and the rival is second on points at 8-5-1, so Sleeper's final is
    theirs, but this week's games still to play can change it.
    """
    before_the_playoffs(sleeper, playoff_teams=2)
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1]["settings"] = rosters[1]["settings"] | {"fpts": 1460, "fpts_decimal": 0}
    for roster_id, wins, points in ((3, 9, 1300), (4, 2, 1100)):
        rosters.append(
            roster_json(
                roster_id=roster_id,
                owner_id=None,
                starters=[],
                players=[],
                reserve=[],
                settings={"wins": wins, "losses": 14 - wins, "ties": 0, "fpts": points},
            )
        )
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"].append(
            {"roster_id": roster_id, "matchup_id": 2, "points": 0.0, "starters": [], "players": []}
        )
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 3, "t2": 2, "p": 1}]


def test_before_the_playoffs_a_re_seeding_bracket_gives_no_title_chance(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user is fifth, outside the bracket now, and may still make it this week."""
    before_the_playoffs(sleeper, playoff_teams=4, playoff_seed_type=RESEEDED)
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1]["settings"] = rosters[1]["settings"] | {"fpts": 1460, "fpts_decimal": 0}
    for roster_id, wins, points, matchup in (
        (3, 10, 1500, 2),
        (4, 10, 1400, 2),
        (5, 9, 1300, 3),
        (6, 2, 1100, 3),
    ):
        rosters.append(
            roster_json(
                roster_id=roster_id,
                owner_id=None,
                starters=[],
                players=[],
                reserve=[],
                settings={"wins": wins, "losses": 14 - wins, "ties": 0, "fpts": points},
            )
        )
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"].append(
            {"roster_id": roster_id, "matchup_id": matchup, "points": 0.0, "starters": []}
            | {"players": []}
        )
    # Sleeper's bracket from the standings now: the third and fourth seeds meet, the second
    # seed meets the winner, and the first seed meets the winner of that in the final.
    sleeper.routes[BRACKET] = [
        {"r": 1, "m": 1, "t1": 5, "t2": 2},
        {"r": 2, "m": 2, "t1": 4, "t2": None, "t2_from": {"w": 1}},
        {"r": 3, "m": 3, "t1": 3, "t2": None, "t2_from": {"w": 2}, "p": 1},
    ]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to make the playoffs: " in out
    assert f"  {playoffs_report.RESEEDS}\n" in out
    assert "Chance to win the title" not in out


def test_a_team_outside_the_bracket_now_has_a_chance_at_the_title(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    four_teams(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    # The user makes the final only by beating the rival this week, and then meets team 3,
    # which has nobody to score: the chance at the title is the chance to make it.
    lines = capsys.readouterr().out.splitlines()
    assert lines[4:15] == [
        "  2 of 4 teams make it, after the games of week 15.",
        f"  {RACE_LEAD}",
        "    Team                                      Record    Points  Playoffs",
        "    Team 3                                       9-5   1300.00      >99%",
        "    Rival Manager                              8-5-1   1460.00       93%",
        "    Synthetic Squad (you)                      8-5-1   1450.62        7%",
        "    Team 4                                      2-12   1100.00        0%",
        "  Chance to win the title: 7%. Chance to reach the final: 7%.",
        f"  {TABLE_LEAD}",
        "    Team                                      Final  Title",
        "    Rival Manager                               93%    93%",
    ]
    assert lines[16] == "    Team 3                                     >99%    <1%"
    assert lines[17].startswith("  The playoffs start in week 16. The chance to win the title")
