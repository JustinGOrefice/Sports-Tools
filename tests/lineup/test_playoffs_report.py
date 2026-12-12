from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from sports_tools.lineup.playoffs import title_odds, title_path
from sports_tools.lineup.playoffs_report import (
    IN_FINAL,
    NAME_WIDTH,
    NO_BRACKET,
    NO_TEAM,
    NOT_IN_YET,
    NOTES,
    OUT,
    RACE_LEAD,
    RACE_LEAD_BYE,
    RACE_SEEDS,
    TABLE_LEAD,
    TWO_WEEKS,
    YOU_WON,
    PlayoffOutlook,
    PlayoffRace,
    PlayoffsReport,
    TeamPlayoffs,
    cautions,
    chance_text,
    headline,
    notes,
    race_headline,
    race_lead,
    race_rows,
    race_table,
    render_text,
    table,
    table_rows,
    weeks_label,
)
from sports_tools.lineup.race import RaceOdds, Record, SeededTitle
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import League
from tests.fakes import league_json
from tests.lineup.builders import player, team_lineup
from tests.lineup.test_playoffs import WEEKS, lower_wins, match, six_teams

NAMES = {
    1: "First Seed",
    2: "Second Seed",
    3: "Synthetic Squad",
    4: "Fourth Team",
    5: "Fifth Team",
    6: "Sixth Team",
}


def outlook(
    mine: int = 3,
    *,
    week: int = 15,
    weeks: dict[int, tuple[int, ...]] | None = None,
    **decided: dict[str, Any],
) -> PlayoffOutlook:
    odds = title_odds(title_path(six_teams(**decided)), weeks or WEEKS, lower_wins)
    return PlayoffOutlook(mine, NAMES, odds, week, first_week=15)


def test_a_certain_chance_is_shown_as_certain() -> None:
    assert [chance_text(chance) for chance in (0.0, 1.0, 0.999, 0.001, 0.25)] == [
        "0%",
        "100%",
        ">99%",
        "<1%",
        "25%",
    ]


def test_weeks_are_named_one_or_two_at_a_time() -> None:
    assert weeks_label([15]) == "week 15"
    assert weeks_label([14, 15]) == "weeks 14 and 15"


def test_the_headline_gives_the_title_and_the_next_match() -> None:
    assert headline(outlook()) == [
        "Chance to win the title: 7%. Chance to reach the final: 19%.",
        "Next: round 1, in week 15, against Sixth Team. Chance to win it: 75%.",
    ]


def test_a_team_with_a_bye_may_meet_more_than_one_team_next() -> None:
    assert headline(outlook(1))[1] == (
        "Next: round 2, in week 16, against Synthetic Squad (75%) or Sixth Team (25%). "
        "Chance to win it: 75%."
    )


def test_a_team_in_the_final_is_told_so() -> None:
    lines = headline(outlook(1, m1={"w": 3, "l": 6}, m3={"t2": 3, "w": 1, "l": 3}, m6={"t1": 1}))

    assert lines[0] == f"Chance to win the title: 75%. {IN_FINAL}"
    assert lines[1].startswith("Next: the final, in week 17, against Second Seed (75%) or ")


def test_a_bye_names_no_opponent() -> None:
    # Team 3 has a bye in round 1, so it is sure of the final, where team 1 waits.
    bracket = [match(1, 1, t1=3), match(2, 2, t1_from={"w": 1}, t2=1)]
    odds = title_odds(title_path(bracket), {1: (15,), 2: (16,)}, lower_wins)

    assert headline(PlayoffOutlook(3, NAMES, odds, 15, first_week=15)) == [
        f"Chance to win the title: 25%. {IN_FINAL}"
    ]


def test_a_team_knocked_out_is_told_so() -> None:
    assert headline(outlook(6, m1={"w": 3, "l": 6})) == [OUT]


@pytest.mark.parametrize(("mine", "expected"), [(4, YOU_WON), (1, "Fourth Team won the title.")])
def test_once_the_final_is_decided_its_winner_is_named(mine: int, expected: str) -> None:
    decided = outlook(
        mine,
        m1={"w": 3, "l": 6},
        m2={"w": 4, "l": 5},
        m3={"t2": 3, "w": 1, "l": 3},
        m4={"t2": 4, "w": 4, "l": 2},
        m6={"t1": 1, "t2": 4, "w": 4, "l": 1},
    )

    assert headline(decided) == [expected]
    assert table(decided) == []
    assert table_rows(decided) == []
    assert cautions(decided) == []


def test_the_table_lists_each_team_that_can_still_win_it() -> None:
    assert table(outlook()) == [
        "Team                                      Final  Title",
        "First Seed                                  75%    56%",
        "Second Seed                                 75%    28%",
        "Synthetic Squad (you)                       19%     7%",
        "Fourth Team                                 19%     5%",
        "Fifth Team                                   6%     2%",
        "Sixth Team                                   6%     2%",
    ]


def test_the_table_rows_are_its_cells_for_the_web_app() -> None:
    rows = table_rows(outlook())

    assert rows[2] == ("Synthetic Squad (you)", "19%", "7%")
    assert [row[0] for row in rows] == [line[:NAME_WIDTH].rstrip() for line in table(outlook())[1:]]


def test_the_cautions_say_when_the_bracket_may_change_and_when_rounds_last_two_weeks() -> None:
    early = outlook(week=14, weeks={1: (15, 16), 2: (17, 18), 3: (19, 20)})

    assert cautions(early) == [
        "The playoffs start in week 15. The bracket is Sleeper's from the standings as they "
        "are, so the games before then can still change it.",
        TWO_WEEKS,
    ]
    assert cautions(outlook()) == []


def test_the_report_shows_each_league() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0))])
    other = League.model_validate(league_json(league_id="2", name="Commissioner Only"))
    report = PlayoffsReport(
        2026,
        15,
        datetime(2026, 12, 17, 12, tzinfo=UTC),
        [
            TeamPlayoffs(LeagueLineup(league, lineup), outlook()),
            TeamPlayoffs(LeagueLineup(other, None), skipped=NO_TEAM),
        ],
        source_note="What the projections do not know.",
    )

    assert render_text(report) == "\n".join(
        [
            "Chances in the playoffs, from week 15 of 2026",
            "",
            "Synthetic League (2026): Synthetic Squad",
            "  Chance to win the title: 7%. Chance to reach the final: 19%.",
            "  Next: round 1, in week 15, against Sixth Team. Chance to win it: 75%.",
            f"  {TABLE_LEAD}",
            *(f"    {row}" for row in table(outlook())),
            "",
            "Commissioner Only (2026)",
            f"  {NO_TEAM}",
            "",
            *NOTES,
            "What the projections do not know.",
            ATTRIBUTION,
        ]
    )
    assert notes(PlayoffsReport(2026, 15, report.generated, [])) == [*NOTES, ATTRIBUTION]


# Four made-up teams a week from the end of the regular season, two of them in the playoffs.
RECORDS = {
    1: Record(10, 3, 0, 1548.9),
    2: Record(8, 5, 0, 1466.68),
    3: Record(7, 5, 1, 1326.4),
    4: Record(7, 6, 0, 1398.28),
}


def race(bye: dict[int, float] | None = None) -> PlayoffRace:
    made = {1: 1.0, 2: 0.81, 3: 0.4925, 4: 0.6975}
    return PlayoffRace(3, NAMES, RECORDS, RaceOdds(made, bye or {}), 2, (14,))


def test_the_race_gives_the_chance_to_make_the_playoffs_and_how_many_do() -> None:
    assert race_headline(race()) == [
        "Chance to make the playoffs: 49%.",
        "2 of 4 teams make it, after the games of week 14.",
    ]
    assert race_lead(race()) == RACE_LEAD


def test_the_race_gives_the_chance_of_a_bye_while_one_is_in_reach() -> None:
    within = race({1: 0.9, 2: 0.08, 3: 0.02, 4: 0.0})
    beyond = race({1: 0.92, 2: 0.08, 3: 0.0, 4: 0.0})

    assert race_headline(within)[0] == (
        "Chance to make the playoffs: 49%. Chance of a first-round bye: 2%."
    )
    assert race_headline(beyond)[0] == "Chance to make the playoffs: 49%."
    assert race_lead(beyond) == RACE_LEAD_BYE


def test_the_race_table_lists_every_team_the_likeliest_first() -> None:
    assert race_rows(race()) == [
        ("First Seed", "10-3", "1548.90", "100%"),
        ("Second Seed", "8-5", "1466.68", "81%"),
        ("Fourth Team", "7-6", "1398.28", "70%"),
        ("Synthetic Squad (you)", "7-5-1", "1326.40", "49%"),
    ]
    assert race_table(race({1: 0.9, 2: 0.08, 3: 0.02, 4: 0.0})) == [
        "Team                                      Record    Points  Playoffs   Bye",
        "First Seed                                  10-3   1548.90      100%   90%",
        "Second Seed                                  8-5   1466.68       81%    8%",
        "Fourth Team                                  7-6   1398.28       70%    0%",
        "Synthetic Squad (you)                      7-5-1   1326.40       49%    2%",
    ]


def test_the_race_comes_first_and_stands_beside_a_league_without_a_bracket() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0))])
    entry = LeagueLineup(league, lineup)
    report = PlayoffsReport(
        2026,
        14,
        datetime(2026, 12, 10, 12, tzinfo=UTC),
        [
            TeamPlayoffs(entry, skipped=NO_BRACKET, race=race()),
            TeamPlayoffs(entry, skipped=NOT_IN_YET, race_skipped=RACE_SEEDS),
        ],
    )

    sections = render_text(report).split("\n\n")

    assert sections[1].splitlines() == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to make the playoffs: 49%.",
        "  2 of 4 teams make it, after the games of week 14.",
        f"  {RACE_LEAD}",
        *(f"    {row}" for row in race_table(race())),
        f"  {NO_BRACKET}",
    ]
    assert sections[2].splitlines() == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {RACE_SEEDS}",
        f"  {NOT_IN_YET}",
    ]


def seeded(title: float = 0.02) -> PlayoffOutlook:
    """The made-up league a week before its playoffs, over the seedings to come."""
    chances = SeededTitle(
        final={1: 0.62, 2: 0.55, 3: 0.07, 4: 0.4, 5: 0.36, 6: 0.0},
        title={1: 0.4, 2: 0.3, 3: title, 4: 0.16, 5: 0.12, 6: 0.0},
    )
    return replace(outlook(week=14), seeded=chances)


def test_before_the_playoffs_the_title_chance_is_over_every_seeding() -> None:
    found = seeded()

    # No match is named next: who plays whom waits on this week's games.
    assert headline(found) == ["Chance to win the title: 2%. Chance to reach the final: 7%."]
    assert table_rows(found) == [
        ("First Seed", "62%", "40%"),
        ("Second Seed", "55%", "30%"),
        ("Fourth Team", "40%", "16%"),
        ("Fifth Team", "36%", "12%"),
        ("Synthetic Squad (you)", "7%", "2%"),
    ]
    assert cautions(found)[0] == (
        "The playoffs start in week 15. The chance to win the title takes in every bracket "
        "the games before then may seed, each as often as the runs of those games seed it."
    )


def test_a_team_its_wins_leave_out_of_the_playoffs_is_out_of_the_running() -> None:
    assert headline(seeded(title=0.0)) == [OUT]
