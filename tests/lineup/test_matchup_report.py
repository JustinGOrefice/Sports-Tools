from typing import Any

from sports_tools.lineup.advice import Change
from sports_tools.lineup.matchup import Basis, Counted, Entry, MatchupOutlook, OtherWeek, Side, Swap
from sports_tools.lineup.matchup_report import (
    BEST_ALREADY,
    FAVOURITE,
    MEDIAN,
    NO_OPPONENT,
    NOTES,
    ROUND,
    UNDERDOG,
    MatchupReport,
    TeamMatchup,
    cautions,
    describe_swap,
    headline,
    render_text,
    risk,
)
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import League
from tests.fakes import league_json
from tests.lineup.builders import BEFORE, player, team_lineup

ATTRIBUTION = "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."


def entry(slot: str, name: str, points: float, spread: float = 5.0, **fields: Any) -> Entry:
    basis = fields.pop("basis", Basis.PROJECTED)
    so_far = fields.pop("so_far", 0.0)
    position = fields.pop("position", "WR")
    outlook = player(name, position, points, spread=spread, **fields)
    counted = basis in (Basis.PROJECTED, Basis.LIVE)
    return Entry(slot, outlook, basis, points, spread if counted else 0.0, so_far)


MINE = Side(
    "Synthetic Squad", (entry("QB", "Passer", 20.0, 3.0), entry("WR", "Catcher", 12.0, 4.0))
)
RIVAL = Side("Rival Squad", (entry("QB", "Other", 18.0, 3.0), entry("WR", "Wideout", 11.0, 4.0)))


def test_the_headline_with_the_lineup_as_set_only() -> None:
    outlook = MatchupOutlook(MINE, RIVAL, 0.6382)

    assert headline(outlook) == [
        "Chance to win: 64% with your lineup as set.",
        "Projected score: 32.0 ± 5.0 against 29.0 ± 5.0.",
    ]


def test_the_headline_with_the_start_sit_changes() -> None:
    better = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Better", 15.0, 4.0)))
    change = Change("WR", better.entries[1].player, MINE.entries[1].player, 3.0)
    outlook = MatchupOutlook(MINE, RIVAL, 0.6382, (change,), better, 0.8)

    assert headline(outlook) == [
        "Chance to win: 64% with your lineup as set, 80% with the start/sit changes.",
        "Projected score: 32.0 ± 5.0 as set and 35.0 ± 5.0 with the changes, against 29.0 ± 5.0.",
    ]


def test_without_a_swap_the_most_points_is_the_best_chance() -> None:
    assert risk(MatchupOutlook(MINE, RIVAL, 0.6382)) == [BEST_ALREADY]
    assert BEST_ALREADY.startswith(
        "No bench player raises the chance to win by 0.5 percentage points or more"
    )


def test_an_underdog_is_told_why_a_riskier_player_helps() -> None:
    steady = player("Steady", "RB", 12.0, spread=3.0)
    risky = player("Risky", "RB", 11.0, team="DAL", spread=12.0)
    swap = Swap(risky, steady, "RB", 1.0, 0.063)
    outlook = MatchupOutlook(RIVAL, MINE, 0.031, swaps=(swap,))

    assert risk(outlook) == [
        UNDERDOG,
        (
            "Starting Risky (RB, DAL) in place of Steady at RB gives up 1.0 expected points and "
            "raises the chance to win from 3% to 6%: his projection typically misses by 12.0 "
            "points, against 3.0."
        ),
    ]


def test_a_favourite_is_told_a_steadier_score_helps() -> None:
    swap = Swap(
        player("Steady", "RB", 29.98, spread=2.0), player("Risky", "RB", 30.0), "RB", 0.02, 0.9
    )
    outlook = MatchupOutlook(MINE, RIVAL, 0.8, swaps=(swap,))

    lead, text = risk(outlook)
    assert lead == FAVOURITE
    assert "gives up no expected points and raises the chance to win from 80% to 90%" in text
    assert describe_swap(swap, 0.8) == text


def other(week: int, counted: Counted, mine: Side = MINE, theirs: Side = RIVAL) -> OtherWeek:
    return OtherWeek((15, 16), week, counted, mine, theirs)


def scored(team_name: str, points: float) -> Side:
    return Side(team_name, (Entry("", None, Basis.SCORED, points, so_far=points),))


def test_the_headline_of_a_round_s_first_week_follows_with_the_next() -> None:
    better = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Better", 15.0, 4.0)))
    change = Change("WR", better.entries[1].player, MINE.entries[1].player, 3.0)
    next_week = other(16, Counted.ADVISED)
    outlook = MatchupOutlook(MINE, RIVAL, 0.71, (change,), better, 0.85, other=next_week)

    assert headline(outlook) == [
        (
            "Chance to win the round of weeks 15 and 16: 71% with your lineup as set, 85% with the "
            "start/sit changes."
        ),
        (
            "Projected score in week 15: 32.0 ± 5.0 as set and 35.0 ± 5.0 with the changes, "
            "against 29.0 ± 5.0."
        ),
        (
            "Projected score in week 16, with the lineup the start/sit engine would set for each "
            "team: 32.0 ± 5.0 against 29.0 ± 5.0."
        ),
    ]


def test_the_headline_of_a_round_s_second_week_starts_from_the_first() -> None:
    first = OtherWeek(
        (15, 16), 15, Counted.PLAYED, scored("Synthetic Squad", 90.25), scored("Rival", 101.5)
    )

    assert headline(MatchupOutlook(MINE, RIVAL, 0.02, other=first)) == [
        "Chance to win the round of weeks 15 and 16: 2% with your lineup as set.",
        "Final score in week 15: 90.25 against 101.50, so you start week 16 11.25 points behind.",
        "Projected score in week 16: 32.0 ± 5.0 against 29.0 ± 5.0.",
    ]
    on = other(15, Counted.SET)
    assert headline(MatchupOutlook(MINE, RIVAL, 0.6, other=on))[1] == (
        "Projected score in week 15, as set, with the points so far: 32.0 ± 5.0 against 29.0 ± 5.0."
    )


def test_cautions_say_what_the_chance_over_a_round_rests_on() -> None:
    defence = entry("DEF", "Defence", 0.0, position="DEF", basis=Basis.UNPROJECTED)
    playing = entry("QB", "Playing", 14.5, basis=Basis.LIVE, so_far=4.5)
    mine = Side("Synthetic Squad", (defence,))
    earlier = other(15, Counted.SET, Side("Synthetic Squad", (defence, playing)))
    later = other(16, Counted.ADVISED)

    assert cautions(MatchupOutlook(mine, RIVAL, 0.5, other=earlier), median=False) == [
        # The defence counts as 0 in both weeks, and is named once.
        "No projection, so each counts as 0: Defence (DEF, KC).",
        (
            "Games on now, counted at the points so far and the share of each projection for the "
            "time left, which is rough: Playing (WR, KC). Run this again once they end."
        ),
        ROUND,
    ]
    assert cautions(MatchupOutlook(MINE, RIVAL, 0.5, other=later), median=False) == [
        ROUND,
        (
            "Nobody has set a lineup for week 16 yet, so each team counts as the start/sit "
            "engine would set it, with the injury statuses of today. Either may change."
        ),
    ]
    assert cautions(MatchupOutlook(MINE, RIVAL, 0.5), median=False, unpaired=16) == [
        (
            "This playoff round lasts two weeks, but Sleeper does not pair the same two teams in "
            "week 16, so the chance is for this week alone."
        )
    ]


def test_cautions_name_what_the_figures_rest_on() -> None:
    theirs = Side(
        "Rival Squad",
        (
            Entry("FLEX", None, Basis.EMPTY, 0.0),
            entry("RB", "Hurt", 0.0, injury_status="Out", basis=Basis.OUT),
            entry("DEF", "Defence", 0.0, position="DEF", basis=Basis.UNPROJECTED),
            entry("QB", "Playing", 14.5, basis=Basis.LIVE, so_far=4.5),
        ),
    )
    mine = Side(
        "Synthetic Squad", (entry("K", "Kicker", 0.0, position="K", basis=Basis.UNPROJECTED),)
    )

    assert cautions(MatchupOutlook(mine, theirs, 0.5), median=True) == [
        (
            "Rival Squad starts 2 slots that will not score as it stands, so they may still change "
            "their lineup."
        ),
        "No projection, so each counts as 0: Kicker (K, KC), Defence (DEF, KC).",
        (
            "Games on now, counted at the points so far and the share of each projection for the "
            "time left, which is rough: Playing (WR, KC). Run this again once they end."
        ),
        MEDIAN,
    ]
    assert cautions(MatchupOutlook(MINE, RIVAL, 0.5), median=False) == []


def test_the_report_lists_both_lineups_and_the_notes() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", MINE.entries[0].player), ("WR", MINE.entries[1].player)])
    theirs = Side(
        "Rival Squad",
        (
            entry("QB", "Other", 18.0, 3.0, opponent="DAL", home=True),
            entry("WR", "Done", 9.5, basis=Basis.SCORED, opponent="DAL", home=False),
            Entry("FLEX", None, Basis.EMPTY, 0.0),
        ),
    )
    teams = [
        TeamMatchup(LeagueLineup(league, lineup), MatchupOutlook(MINE, theirs, 0.9123)),
        TeamMatchup(LeagueLineup(league, lineup), skipped=NO_OPPONENT),
        TeamMatchup(LeagueLineup(league, None), skipped="You have no team in this league."),
    ]
    report = MatchupReport(2026, 15, BEFORE, teams, "Projections assume the player plays.")

    assert render_text(report) == "\n".join(
        [
            "Chance to win in week 15 of 2026",
            "",
            "Synthetic League (2026), week 15: Synthetic Squad against Rival Squad",
            "  Chance to win: 91% with your lineup as set.",
            "  Projected score: 32.0 ± 5.0 against 27.5 ± 3.0.",
            "  A riskier or steadier choice",
            f"    {BEST_ALREADY}",
            "  Your starters as set",
            "    Slot        Player                                      Opp   Points   +/-",
            "    QB          Passer (WR, KC)                                     20.0   3.0",
            "    WR          Catcher (WR, KC)                                    12.0   4.0",
            "  Starters for Rival Squad",
            "    Slot        Player                                      Opp   Points   +/-",
            "    QB          Other (WR, KC)                              DAL     18.0   3.0",
            (
                "    WR          Done (WR, KC)                               @DAL     9.5"
                "        scored"
            ),
            "    FLEX        (nobody)                                             0.0",
            (
                "  - Rival Squad starts 1 slot that will not score as it stands, so they may still "
                "change their lineup."
            ),
            "",
            "Synthetic League (2026), week 15: Synthetic Squad",
            f"  {NO_OPPONENT}",
            "",
            "Synthetic League (2026), week 15",
            "  You have no team in this league.",
            "",
            *NOTES,
            "Projections assume the player plays.",
            ATTRIBUTION,
        ]
    )


def test_a_starter_in_a_game_on_now_shows_his_points_so_far() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", MINE.entries[0].player)])
    playing = entry("RB", "Playing", 11.75, 3.5, basis=Basis.LIVE, so_far=4.25, opponent="DAL")
    outlook = MatchupOutlook(Side("Synthetic Squad", (playing,)), RIVAL, 0.2)
    report = MatchupReport(2026, 15, BEFORE, [TeamMatchup(LeagueLineup(league, lineup), outlook)])

    text = render_text(report)

    row = "    RB          Playing (WR, KC)                            @DAL    11.8   3.5"
    assert f"{row}  4.2 so far, game on\n" in text
    assert "  - Games on now, counted at the points so far" in text
    assert text.endswith(f"{NOTES[-1]}\n{ATTRIBUTION}")
