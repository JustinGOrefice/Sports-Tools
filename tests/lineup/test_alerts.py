from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sports_tools.lineup.alerts import (
    BEST_BALL,
    LOCKED,
    NO_GAME,
    NO_PLAYERS,
    NO_TEAM,
    NOTHING_TO_FIX,
    AlertReport,
    GameWeek,
    Problem,
    TeamAlerts,
    find_alerts,
    remark,
    render_text,
    team_alerts,
)
from sports_tools.projections.models import Game, Schedule
from sports_tools.sleeper.lineup import LeagueLineup, TeamLineup
from sports_tools.sleeper.models import League, Matchup
from tests.fakes import league_json
from tests.lineup.builders import BEFORE, KICKOFF, player, team_lineup

EARLY = KICKOFF - timedelta(hours=3)
SCHEDULE = Schedule(
    [
        Game(2026, 15, "KC", "DAL", kickoff=KICKOFF),
        Game(2026, 15, "GB", "DET", kickoff=EARLY),
        Game(2026, 15, "MIA", "BUF", kickoff=None),
    ]
)
WEEK = GameWeek(SCHEDULE, 2026, 15, BEFORE)


def problems(lineup: TeamLineup, context: GameWeek = WEEK) -> list[tuple[str, Problem, str]]:
    return [(alert.slot, alert.problem, alert.message) for alert in find_alerts(lineup, context)]


def test_a_healthy_lineup_has_no_alerts() -> None:
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0)), ("RB", player("Rush", "RB", 9.0))])

    assert find_alerts(lineup, WEEK) == ()


def test_each_kind_of_problem_is_named() -> None:
    lineup = team_lineup(
        [
            ("QB", None),
            ("RB", player("Rest", "RB", 9.0, team="SEA")),
            ("RB", player("Hurt", "RB", 9.0, injury_status="Out")),
            ("WR", player("Maybe", "WR", 9.0, injury_status="Questionable")),
            ("WR", player("Cut", "WR", 9.0, team=None)),
            ("TE", player("Ghost", None, None, team=None)),
            ("K", player("Doubt", "K", 9.0, injury_status="Doubtful", team="MIA")),
        ]
    )

    assert problems(lineup) == [
        ("QB", Problem.EMPTY, "Nobody starts here."),
        ("RB", Problem.BYE, "Rest is on a bye: SEA has no game this week."),
        (
            "RB",
            Problem.OUT,
            "Hurt is listed Out. His game kicks off Sun Dec 20, 6:00 PM UTC.",
        ),
        (
            "WR",
            Problem.QUESTIONABLE,
            "Maybe is listed Questionable: check that he is active before kickoff. "
            "His game kicks off Sun Dec 20, 6:00 PM UTC.",
        ),
        ("WR", Problem.NO_TEAM, "Cut has no NFL team, so he will not score."),
        ("TE", Problem.UNKNOWN, "Sleeper's player list has no player Ghost."),
        # Without a kickoff time the sentence stops at the status.
        ("K", Problem.OUT, "Doubt is listed Doubtful."),
    ]


@pytest.mark.parametrize("status", ["IR", "sus", "PUP", "NA"])
def test_every_status_the_engine_rules_out_scores_nothing(status: str) -> None:
    lineup = team_lineup([("RB", player("Hurt", "RB", 9.0, injury_status=status))])

    [alert] = find_alerts(lineup, WEEK)
    assert alert.problem is Problem.OUT
    assert alert.certain


def test_a_questionable_starter_is_only_a_warning() -> None:
    lineup = team_lineup([("WR", player("Maybe", "WR", 9.0, injury_status="Questionable"))])

    [alert] = find_alerts(lineup, WEEK)
    assert not alert.certain


def test_a_starter_whose_game_has_kicked_off_is_not_checked() -> None:
    lineup = team_lineup(
        [
            ("WR", player("Early", "WR", 9.0, team="GB", injury_status="Out")),
            ("RB", player("Late", "RB", 9.0, injury_status="Out")),
        ]
    )
    after_early = GameWeek(SCHEDULE, 2026, 15, EARLY)

    assert [slot for slot, _, _ in problems(lineup, after_early)] == ["RB"]


def test_the_options_are_bench_players_who_fit_and_can_still_play() -> None:
    lineup = team_lineup(
        [("FLEX", None), ("QB", player("Hurt", "QB", 9.0, injury_status="IR"))],
        bench=[
            player("Fits", "RB", 5.0),
            player("Maybe", "TE", 5.0, injury_status="Questionable"),
            player("Passer", "QB", 5.0),
            player("Resting", "WR", 5.0, team="SEA"),
            player("Ruled", "WR", 5.0, injury_status="Doubtful"),
            player("Started", "WR", 5.0, team="GB"),
            player("Gone", "WR", 5.0, team=None),
        ],
    )
    after_early = GameWeek(SCHEDULE, 2026, 15, EARLY + timedelta(minutes=1))

    flex, quarterback = find_alerts(lineup, after_early)
    assert [option.name for option in flex.options] == ["Fits", "Maybe"]
    assert [option.name for option in quarterback.options] == ["Passer"]


def test_a_bench_that_fits_the_slot_but_cannot_play_is_told_from_one_with_nobody() -> None:
    lineup = team_lineup(
        [("RB", None), ("TE", None), ("K", None)],
        bench=[
            player("Ruled", "RB", 5.0, injury_status="Out"),
            player("Resting", "RB", 5.0, team="SEA"),
            player("Started", "TE", 5.0, team="GB"),
        ],
    )
    after_early = GameWeek(SCHEDULE, 2026, 15, EARLY)

    back, end, kicker = find_alerts(lineup, after_early)
    assert (back.options, back.fitting) == ((), 2)
    assert (end.options, end.fitting) == ((), 1)
    assert (kicker.options, kicker.fitting) == ((), 0)
    report = render_text(
        AlertReport(after_early, [TeamAlerts(entry(lineup), (back, kicker))], None)
    )
    assert (
        "  RB          Nobody starts here.\n"
        "              Nobody on your bench who fits this slot can play: each is on a bye, in "
        "a game that has kicked off, or ruled out by injury. `sports-tools waivers` ranks the "
        "free agents.\n"
        "  K           Nobody starts here.\n"
        "              Nobody on your bench fits this slot. `sports-tools waivers` ranks the "
        "free agents.\n"
    ) in report


def league(**settings: object) -> League:
    data = league_json()
    return League.model_validate(data | {"settings": data["settings"] | settings})


def named(name: str) -> League:
    return league().model_copy(update={"name": name})


def entry(lineup: TeamLineup | None, **settings: object) -> LeagueLineup:
    return LeagueLineup(league(**settings), lineup)


SIDE = Matchup(roster_id=1, matchup_id=3)
EMPTY_SLOT_LINEUP = team_lineup([("QB", None)], bench=[player("Passer", "QB", 5.0)])


def test_a_league_without_a_team_is_skipped() -> None:
    assert team_alerts(entry(None), None, WEEK).skipped == NO_TEAM


def test_a_best_ball_league_is_skipped() -> None:
    assert team_alerts(entry(EMPTY_SLOT_LINEUP, best_ball=1), SIDE, WEEK).skipped == BEST_BALL


def test_a_team_without_players_is_skipped() -> None:
    nobody = team_lineup([("QB", None), ("RB", None)])

    assert team_alerts(entry(nobody), SIDE, WEEK).skipped == NO_PLAYERS


@pytest.mark.parametrize("matchup", [None, Matchup(roster_id=1)])
def test_a_team_without_a_game_in_the_playoffs_is_skipped(matchup: Matchup | None) -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=15), matchup, WEEK)

    assert team.skipped == NO_GAME


@pytest.mark.parametrize("start", [16, 0, None])
def test_a_regular_season_week_is_checked_with_or_without_a_game(start: int | None) -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=start), None, WEEK)

    assert team.skipped is None
    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]


def test_the_remark_is_why_a_team_was_skipped_or_that_nothing_needs_fixing() -> None:
    healthy = team_lineup([("QB", player("Quinn", "QB", 20.0))])

    assert remark(team_alerts(entry(None), None, WEEK)) == NO_TEAM
    assert remark(team_alerts(entry(healthy), SIDE, WEEK)) == NOTHING_TO_FIX
    assert remark(team_alerts(entry(EMPTY_SLOT_LINEUP), SIDE, WEEK)) is None


def test_a_playoff_week_with_a_game_is_checked() -> None:
    team = team_alerts(entry(EMPTY_SLOT_LINEUP, playoff_week_start=15), SIDE, WEEK)

    assert [alert.problem for alert in team.alerts] == [Problem.EMPTY]


def test_once_every_game_has_kicked_off_nothing_can_be_fixed() -> None:
    every_game_started = Schedule(
        [Game(2026, 15, "KC", "DAL", kickoff=EARLY), Game(2026, 14, "GB", "DET", kickoff=None)]
    )
    context = GameWeek(every_game_started, 2026, 15, KICKOFF)

    assert team_alerts(entry(EMPTY_SLOT_LINEUP), SIDE, context).skipped == LOCKED


def test_a_game_without_a_kickoff_time_is_still_to_come() -> None:
    no_time = GameWeek(Schedule([Game(2026, 15, "KC", "DAL")]), 2026, 15, KICKOFF)

    assert team_alerts(entry(EMPTY_SLOT_LINEUP), SIDE, no_time).skipped is None


AS_OF = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)


def test_the_report_lists_each_alert_with_who_could_take_the_slot() -> None:
    lineup = team_lineup(
        [
            ("QB", player("Quinn", "QB", 20.0)),
            ("RB", player("Hurt", "RB", 9.0, injury_status="Out")),
            ("WR", player("Maybe", "WR", 9.0, injury_status="Questionable")),
            ("TE", None),
        ],
        bench=[player("Spare", "RB", 5.0), player("Other", "WR", 5.0, team="DAL")],
    )
    healthy = team_lineup([("QB", player("Quinn", "QB", 20.0))], team_name="Second Squad")
    report = AlertReport(
        WEEK,
        [
            team_alerts(entry(lineup), SIDE, WEEK),
            TeamAlerts(
                LeagueLineup(league().model_copy(update={"name": "Second League"}), healthy)
            ),
            TeamAlerts(
                LeagueLineup(league().model_copy(update={"name": "Third League"}), None),
                skipped=NO_TEAM,
            ),
        ],
        AS_OF,
    )

    assert render_text(report) == (
        "Lineup alerts for week 15 of 2026: 3 to look at\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  RB          Hurt is listed Out. His game kicks off Sun Dec 20, 6:00 PM UTC.\n"
        "              You could start: Spare (RB, KC).\n"
        "  WR          Maybe is listed Questionable: check that he is active before kickoff. "
        "His game kicks off Sun Dec 20, 6:00 PM UTC.\n"
        "              If he sits, you could start: Other (WR, DAL).\n"
        "  TE          Nobody starts here.\n"
        "              Nobody on your bench fits this slot. `sports-tools waivers` ranks the "
        "free agents.\n"
        "\n"
        "Second League (2026): Second Squad\n"
        "  Nothing to fix: every starter whose game is still to come has a game and no injury "
        "listed.\n"
        "\n"
        "Third League (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        "Injury statuses come from Sleeper's player list as of Fri Dec 18, 9:30 AM UTC. It is "
        "fetched at most once a day, as Sleeper asks, so check the latest news before kickoff.\n"
        "A starter whose game has kicked off is locked, so he is not checked.\n"
        "`sports-tools start-sit` says which bench player to start, from the projections.\n"
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )


def test_a_report_without_alerts_says_so() -> None:
    report = AlertReport(WEEK, [TeamAlerts(entry(None), skipped=NO_TEAM)], None)

    assert render_text(report) == (
        "Lineup alerts for week 15 of 2026: none\n"
        "\n"
        "Synthetic League (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        "Injury statuses come from Sleeper's player list. It is fetched at most once a day, as "
        "Sleeper asks, so check the latest news before kickoff.\n"
        "A starter whose game has kicked off is locked, so he is not checked.\n"
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )


def test_a_kickoff_is_shown_in_the_time_zone_of_now() -> None:
    eastern = datetime(2026, 12, 18, 7, tzinfo=UTC).astimezone(ZoneInfo("America/New_York"))
    lineup = team_lineup([("RB", player("Hurt", "RB", 9.0, injury_status="Out"))])

    [alert] = find_alerts(lineup, GameWeek(SCHEDULE, 2026, 15, eastern))
    assert alert.message == "Hurt is listed Out. His game kicks off Sun Dec 20, 1:00 PM EST."
