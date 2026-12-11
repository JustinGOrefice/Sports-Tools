from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from sports_tools.projections.models import Schedule
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LineupPlayer, TeamLineup
from sports_tools.waivers.targets import (
    MAX_TARGETS,
    MAX_WATCHED,
    NO_PLAYERS,
    WaiverAdvice,
    WeekOutlooks,
    find_targets,
    has_players,
    horizon,
    suggested_bid,
)
from tests.fakes import game
from tests.lineup.builders import AFTER, BEFORE, KICKOFF, player, team_lineup

WEEK = 15


def bye(outlook: PlayerOutlook) -> PlayerOutlook:
    """The player in a week his team does not play, as the projector describes him."""
    return replace(outlook, points=None, spread=None, kickoff=None, games=0, bye=True)


def next_week(outlook: PlayerOutlook, points: float | None = None) -> PlayerOutlook:
    """The same player a week later, projected for the same points unless told otherwise."""
    assert outlook.kickoff is not None
    return replace(
        outlook,
        kickoff=outlook.kickoff + timedelta(weeks=1),
        points=outlook.points if points is None else points,
    )


def weeks(*each: list[PlayerOutlook]) -> list[WeekOutlooks]:
    return [
        WeekOutlooks(WEEK + index, {item.player_id: item for item in outlooks})
        for index, outlooks in enumerate(each)
    ]


def one_receiver_team(
    starter: PlayerOutlook, bench: list[PlayerOutlook] | None = None
) -> TeamLineup:
    return team_lineup([("WR", starter)], bench or [])


def targets(advice: WaiverAdvice) -> list[tuple[str, str | None]]:
    return [
        (target.player.name, target.drop.name if target.drop else None) for target in advice.targets
    ]


def test_the_horizon_runs_to_the_last_week_of_the_fantasy_season() -> None:
    schedule = Schedule([game(week, "KC", "DAL") for week in (15, 16, 17, 18)])

    assert horizon(schedule, 2026, 15) == (15, 16, 17)


def test_the_horizon_leaves_out_weeks_without_games() -> None:
    schedule = Schedule([game(week, "KC", "DAL") for week in (15, 17)])

    assert horizon(schedule, 2026, 15) == (15, 17)
    assert horizon(schedule, 2026, 16) == (16, 17)
    assert horizon(schedule, 2025, 15) == (15,)


def test_the_horizon_after_the_fantasy_season_is_the_week_itself() -> None:
    schedule = Schedule([game(18, "KC", "DAL")])

    assert horizon(schedule, 2026, 18) == (18,)


@pytest.mark.parametrize(
    ("gain", "lineup_points", "budget_left", "bid"),
    [
        (4.0, 100.0, 100, 20),  # 4% of the lineup is worth 20% of the budget
        (4.0, 100.0, 63, 13),
        (50.0, 100.0, 100, 50),  # never more than half of what is left
        (0.01, 100.0, 100, 1),  # a target is worth at least a dollar
        (4.0, 0.0, 100, 50),
        (4.0, 100.0, 0, 0),
    ],
)
def test_a_bid_follows_the_size_of_the_gain(
    gain: float, lineup_points: float, budget_left: int, bid: int
) -> None:
    assert suggested_bid(gain, lineup_points, budget_left) == bid


def test_targets_need_at_least_one_week() -> None:
    with pytest.raises(ValueError, match="at least one week"):
        find_targets(team_lineup([]), [], [], BEFORE)


def test_a_free_agent_who_beats_a_starter_is_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert targets(advice) == [("Wire", "Scrub")]
    target = advice.targets[0]
    assert target.gain == pytest.approx(7.0)
    # Wire comes in and Starter goes out, each with a spread of 5.
    assert target.chance == pytest.approx(0.839, abs=1e-3)
    assert target.adds is None
    assert target.bid is None
    assert target.reasons == (
        "Week 15: starts at WR for a projected 15.0 points, and Starter leaves your lineup (+7.0).",
        "Dropping Scrub costs your lineup nothing in these weeks.",
    )
    assert (advice.weeks, advice.open_spots, advice.budget_left, advice.pool) == ((15,), 0, None, 1)
    assert advice.watched == ()


def test_the_week_s_gain_records_who_comes_in_and_who_goes_out() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    (week,) = advice.targets[0].weeks
    assert (week.week, week.slot, week.points) == (15, "WR", 15.0)
    assert week.gain == pytest.approx(7.0)
    assert week.leaver == starter
    assert week.variance == pytest.approx(50.0)


def test_an_open_roster_spot_needs_no_drop() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter), ["Wire"], weeks([starter, wire]), BEFORE, open_spots=1
    )

    assert targets(advice) == [("Wire", None)]
    assert advice.targets[0].reasons[-1] == (
        "You have an open roster spot, so nobody has to be dropped."
    )
    assert advice.open_spots == 1


def test_a_free_agent_can_fill_an_empty_slot() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)
    lineup = team_lineup([("WR", starter), ("WR", None)])

    advice = find_targets(lineup, ["Wire"], weeks([starter, wire]), BEFORE, open_spots=1)

    assert advice.targets[0].gain == pytest.approx(15.0)
    assert advice.targets[0].reasons[0] == (
        "Week 15: starts at WR for a projected 15.0 points, in a slot that would be empty (+15.0)."
    )


def test_a_team_with_no_players_gets_no_targets_and_is_told_why() -> None:
    wire = player("Wire", "WR", 15.0)
    nobody = team_lineup([("QB", None), ("WR", None)])

    advice = find_targets(
        nobody,
        ["Wire"],
        weeks([wire], [next_week(wire)]),
        BEFORE,
        open_spots=2,
        trending={"Wire": 9},
    )

    assert advice.targets == ()
    assert advice.watched == ()
    assert advice.weeks == (15, 16)
    assert advice.note == NO_PLAYERS


def test_a_player_on_any_list_makes_a_team_one_with_players() -> None:
    nobody = team_lineup([("WR", None)])
    stash = (LineupPlayer("Stash", "Stash", "WR", "KC"),)

    assert not has_players(nobody)
    assert has_players(team_lineup([("WR", player("Starter", "WR", 8.0))]))
    assert has_players(team_lineup([("WR", None)], [player("Spare", "WR", 5.0)]))
    assert has_players(replace(nobody, reserve=stash))
    assert has_players(replace(nobody, taxi=stash))


def test_a_free_agent_who_would_only_sit_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    depth = player("Depth", "WR", 6.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Depth"], weeks([starter, scrub, depth]), BEFORE
    )

    assert advice.targets == ()
    assert advice.pool == 1


def test_a_free_agent_who_barely_beats_a_starter_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    # Half a point better: about 53% to add points, which is a coin flip.
    close = player("Close", "WR", 8.5)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Close"], weeks([starter, scrub, close]), BEFORE
    )

    assert advice.targets == ()


def test_the_drop_is_the_player_projected_for_the_fewest_points() -> None:
    starter = player("Starter", "WR", 8.0)
    bench = [player("Depth", "WR", 3.0), player("Able", "WR", 1.0), player("Scrub", "WR", 1.0)]
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, bench), ["Wire"], weeks([starter, *bench, wire]), BEFORE
    )

    # Able and Scrub are level, so the first by name is dropped.
    assert targets(advice) == [("Wire", "Able")]


def test_the_drop_is_the_player_whose_loss_costs_the_lineup_least() -> None:
    # The starter is on a bye next week, when the backup has to play. The free agent is
    # on a bye that week too, so the backup is worth more to the team than the starter.
    starter, backup = player("Starter", "WR", 12.0), player("Backup", "WR", 5.0)
    wire = player("Wire", "WR", 20.0)

    advice = find_targets(
        one_receiver_team(starter, [backup]),
        ["Wire"],
        weeks([starter, backup, wire], [bye(starter), next_week(backup), bye(wire)]),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Starter")]
    target = advice.targets[0]
    assert target.gain == pytest.approx(8.0)
    assert [week.gain for week in target.weeks] == [pytest.approx(8.0), 0.0]
    assert target.reasons == (
        "Week 15: starts at WR for a projected 20.0 points, in place of Starter (+8.0).",
        "Dropping Starter costs your lineup nothing in these weeks.",
    )
    assert advice.weeks == (15, 16)


def test_a_drop_that_costs_points_is_counted_in_the_gain() -> None:
    # Two receiver slots. Able is on a bye next week and Wire is too, so whoever is
    # dropped for Wire leaves a hole in one of the weeks.
    able, baker = player("Able", "WR", 12.0), player("Baker", "WR", 10.0)
    cover = player("Cover", "WR", 2.0)
    wire = player("Wire", "WR", 20.0)
    lineup = team_lineup([("WR", able), ("WR", baker)], [cover])

    advice = find_targets(
        lineup,
        ["Wire"],
        weeks(
            [able, baker, cover, wire],
            [bye(able), next_week(baker), next_week(cover, 8.0), bye(wire)],
        ),
        BEFORE,
    )

    # Dropping Cover adds 10 now and loses 8 next week, dropping Baker adds 10 and loses
    # 10, and dropping Able adds 8 and loses nothing.
    assert targets(advice) == [("Wire", "Able")]
    assert advice.targets[0].gain == pytest.approx(8.0)
    assert advice.targets[0].reasons == (
        "Week 15: starts at WR for a projected 20.0 points, in place of Able (+8.0).",
        "Dropping Able costs your lineup 2.0 points over these weeks, which the total "
        "already counts. Nobody costs less.",
    )


def test_a_week_the_lineup_is_worse_off_is_given_as_a_reason() -> None:
    # The only player who can be dropped starts next week, when Wire is on a bye.
    starter, wire = player("Starter", "WR", 12.0), player("Wire", "WR", 30.0)

    advice = find_targets(
        one_receiver_team(starter),
        ["Wire"],
        weeks([starter, wire], [next_week(starter), bye(wire)]),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Starter")]
    target = advice.targets[0]
    assert target.gain == pytest.approx(6.0)
    assert [week.slot for week in target.weeks] == ["WR", None]
    assert target.weeks[1].points is None
    assert target.weeks[1].leaver is None
    assert target.reasons[:2] == (
        "Week 15: starts at WR for a projected 30.0 points, in place of Starter (+18.0).",
        "Week 16: your lineup loses 12.0 points without Starter.",
    )


def test_a_move_that_loses_points_over_the_weeks_is_not_a_target() -> None:
    starter, wire = player("Starter", "WR", 12.0), player("Wire", "WR", 20.0)

    advice = find_targets(
        one_receiver_team(starter),
        ["Wire"],
        weeks([starter, wire], [next_week(starter), bye(wire)]),
        BEFORE,
    )

    assert advice.targets == ()


def test_a_free_agent_covers_a_starter_s_bye() -> None:
    starter, scrub = player("Starter", "WR", 12.0), player("Scrub", "WR", 1.0)
    cover = player("Cover", "WR", 10.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Cover"],
        weeks([starter, scrub, cover], [bye(starter), next_week(scrub), next_week(cover)]),
        BEFORE,
    )

    assert targets(advice) == [("Cover", "Scrub")]
    target = advice.targets[0]
    assert [week.gain for week in target.weeks] == [0.0, pytest.approx(9.0)]
    assert target.reasons[0] == (
        "Week 16: starts at WR for a projected 10.0 points, in place of Scrub (+9.0)."
    )


def test_a_target_on_a_bye_this_week_is_described_by_his_next_projection() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire"],
        weeks([starter, scrub, bye(wire)], [next_week(starter), next_week(scrub), wire]),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Scrub")]
    # The bye week's outlook has no games behind it, which says nothing about his projection.
    assert advice.targets[0].reasons == (
        "Week 16: starts at WR for a projected 15.0 points, and Starter leaves your lineup (+7.0).",
        "Dropping Scrub costs your lineup nothing in these weeks.",
    )
    assert advice.targets[0].player.bye


def test_a_starter_out_this_week_counts_in_the_weeks_after() -> None:
    hurt = player("Hurt", "WR", 12.0, injury_status="Doubtful")
    scrub, cover = player("Scrub", "WR", 1.0), player("Cover", "WR", 10.0)

    advice = find_targets(
        one_receiver_team(hurt, [scrub]),
        ["Cover"],
        weeks([hurt, scrub, cover], [next_week(hurt), next_week(scrub), next_week(cover)]),
        BEFORE,
    )

    # Cover starts this week and sits behind Hurt next week.
    assert targets(advice) == [("Cover", "Scrub")]
    assert [week.gain for week in advice.targets[0].weeks] == [pytest.approx(9.0), 0.0]


def test_a_starter_out_for_longer_does_not_count_in_the_weeks_after() -> None:
    hurt = player("Hurt", "WR", 12.0, injury_status="IR")
    scrub, cover = player("Scrub", "WR", 1.0), player("Cover", "WR", 10.0)

    advice = find_targets(
        one_receiver_team(hurt, [scrub]),
        ["Cover"],
        weeks([hurt, scrub, cover], [next_week(hurt), next_week(scrub), next_week(cover)]),
        BEFORE,
    )

    assert [week.gain for week in advice.targets[0].weeks] == [
        pytest.approx(9.0),
        pytest.approx(9.0),
    ]


def test_players_the_tool_cannot_judge_are_never_dropped() -> None:
    starter = player("Starter", "WR", 8.0)
    bench = [
        player("Hurt", "WR", 1.0, injury_status="IR"),
        player("Unknown", "WR", None),
        player("Locked", "WR", 2.0, kickoff=BEFORE - timedelta(hours=1)),
    ]
    wire = player("Wire", "WR", 20.0)

    advice = find_targets(
        one_receiver_team(starter, bench), ["Wire"], weeks([starter, *bench, wire]), BEFORE
    )

    assert targets(advice) == [("Wire", "Starter")]


def test_a_player_without_an_outlook_is_never_dropped() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 20.0)
    lineup = one_receiver_team(starter, [player("Missing", "WR", 1.0)])

    advice = find_targets(lineup, ["Wire"], weeks([starter, wire]), BEFORE)

    assert targets(advice) == [("Wire", "Starter")]


def test_there_is_no_target_when_nobody_can_be_dropped() -> None:
    unknown, wire = player("Unknown", "WR", None), player("Wire", "WR", 20.0)
    lineup = team_lineup([("WR", None)], [unknown])

    advice = find_targets(lineup, ["Wire"], weeks([unknown, wire]), BEFORE)

    assert advice.targets == ()


def test_a_free_agent_whose_game_has_started_adds_nothing_this_week() -> None:
    late = KICKOFF + timedelta(days=1)
    starter = player("Starter", "WR", 8.0, kickoff=late)
    scrub = player("Scrub", "WR", 1.0, kickoff=late)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire"],
        weeks([starter, scrub, wire], [next_week(starter), next_week(scrub), next_week(wire)]),
        AFTER,
    )

    assert targets(advice) == [("Wire", "Scrub")]
    target = advice.targets[0]
    assert [week.gain for week in target.weeks] == [0.0, pytest.approx(7.0)]
    assert target.reasons[-1] == (
        "His game this week has started, so he adds nothing until next week."
    )


def test_a_free_agent_ruled_out_by_injury_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    sore = player("Sore", "WR", 30.0, injury_status="Out")

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Sore"],
        weeks([starter, scrub, sore], [next_week(starter), next_week(scrub), next_week(sore)]),
        BEFORE,
    )

    assert advice.targets == ()


def test_free_agents_without_a_projection_or_an_outlook_are_not_targets() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    unknown = player("Unknown", "WR", None)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Unknown", "Ghost"],
        weeks([starter, scrub, unknown]),
        BEFORE,
    )

    assert advice.targets == ()
    assert advice.pool == 2


def test_a_questionable_target_carries_a_warning() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, injury_status="Questionable")

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].reasons[-1] == (
        "Listed Questionable: check that he is expected to play before you pick him up."
    )


@pytest.mark.parametrize(
    ("games", "reason"),
    [
        (1, "His projection rests on only 1 past game."),
        (3, "His projection rests on only 3 past games."),
    ],
)
def test_a_target_projected_from_few_games_is_called_out(games: int, reason: str) -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, games=games)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].reasons[-1] == reason


def test_targets_are_ranked_by_the_points_they_add() -> None:
    passer, starter = player("Passer", "QB", 18.0), player("Starter", "WR", 8.0)
    scrub = player("Scrub", "WR", 1.0)
    free = [player("Good", "WR", 12.0), player("Best", "QB", 30.0), player("Better", "WR", 15.0)]
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])

    advice = find_targets(
        lineup,
        [item.player_id for item in free],
        weeks([passer, starter, scrub, *free]),
        BEFORE,
    )

    # Each is judged alone against the roster as it is, so they share a drop.
    assert targets(advice) == [("Best", "Scrub"), ("Better", "Scrub"), ("Good", "Scrub")]
    assert [target.gain for target in advice.targets] == [
        pytest.approx(12.0),
        pytest.approx(7.0),
        pytest.approx(4.0),
    ]


def test_trending_adds_settle_a_tie_and_are_given_as_a_reason() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    able, baker = player("Able", "WR", 15.0), player("Baker", "WR", 15.0)
    lineup, outlooks = one_receiver_team(starter, [scrub]), weeks([starter, scrub, able, baker])

    plain = find_targets(lineup, ["Baker", "Able"], outlooks, BEFORE)
    trending = find_targets(lineup, ["Baker", "Able"], outlooks, BEFORE, trending={"Baker": 2600})

    assert [name for name, _ in targets(plain)] == ["Able", "Baker"]
    assert [name for name, _ in targets(trending)] == ["Baker", "Able"]
    assert [target.adds for target in trending.targets] == [2600, None]
    assert trending.targets[0].reasons[-1] == (
        "Trending on Sleeper: added 2,600 times in the last 24 hours."
    )
    # Trending adds never move a player past one who adds more points.
    assert trending.targets[0].gain == trending.targets[1].gain


def test_only_the_best_few_targets_are_listed() -> None:
    passer, starter = player("Passer", "QB", 18.0), player("Starter", "WR", 8.0)
    scrub = player("Scrub", "WR", 1.0)
    receivers = [player(f"Receiver {rank}", "WR", 20.0 - rank) for rank in range(7)]
    passers = [player(f"Passer {rank}", "QB", 26.5 - rank) for rank in range(3)]
    free = [*receivers, *passers]
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])

    advice = find_targets(
        lineup,
        [item.player_id for item in free],
        weeks([passer, starter, scrub, *free]),
        BEFORE,
    )

    assert len(advice.targets) == MAX_TARGETS
    assert [target.player.name for target in advice.targets] == [
        "Receiver 0",
        "Receiver 1",
        "Receiver 2",
        "Receiver 3",
        "Passer 0",
    ]
    assert advice.pool == 10


def test_a_bid_is_suggested_where_the_league_has_a_budget() -> None:
    passer, starter = player("Passer", "QB", 27.0), player("Starter", "WR", 8.0)
    scrub, wire = player("Scrub", "WR", 1.0), player("Wire", "WR", 15.0)
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])
    outlooks = weeks([passer, starter, scrub, wire])

    advice = find_targets(lineup, ["Wire"], outlooks, BEFORE, budget_left=63)
    spent = find_targets(lineup, ["Wire"], outlooks, BEFORE, budget_left=0)

    # Seven points on a lineup worth 35 is a fifth of it, which the cap holds to half of
    # the budget left.
    assert advice.targets[0].bid == suggested_bid(7.0, 35.0, 63) == 32
    assert advice.budget_left == 63
    assert spent.targets[0].bid == 0


def test_trending_free_agents_who_are_not_targets_are_listed_with_the_reason() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)
    sore = player("Sore", "WR", 30.0, injury_status="Out")
    unknown, depth = player("Unknown", "RB", None), player("Depth", "WR", 6.0)
    trending = {
        "Wire": 5000,  # a target
        "Scrub": 4000,  # on the team
        "Ghost": 3000,  # no outlook
        "Elsewhere": 2500,  # on another team in the league
        "Sore": 900,
        "Depth": 2000,
        "Unknown": 700,
    }

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire", "Sore", "Unknown", "Depth", "Ghost"],
        weeks([starter, scrub, wire, sore, unknown, depth, player("Elsewhere", "WR", 9.0)]),
        BEFORE,
        trending=trending,
    )

    assert targets(advice) == [("Wire", "Scrub")]
    assert [(item.player.name, item.adds, item.why) for item in advice.watched] == [
        ("Depth", 2000, "The projections do not rate him among the best pickups for your team."),
        ("Sore", 900, "He is listed Out."),
        ("Unknown", 700, "He has no projection."),
    ]


def test_only_the_most_added_free_agents_are_listed() -> None:
    starter = player("Starter", "WR", 8.0)
    free = [player(f"Depth {rank}", "WR", 1.0) for rank in range(7)]
    trending = {item.player_id: 100 * (rank + 1) for rank, item in enumerate(free)}

    advice = find_targets(
        one_receiver_team(starter),
        [item.player_id for item in free],
        weeks([starter, *free]),
        BEFORE,
        trending=trending,
    )

    assert len(advice.watched) == MAX_WATCHED
    assert [item.player.name for item in advice.watched] == [
        f"Depth {rank}" for rank in (6, 5, 4, 3, 2)
    ]


def test_a_time_without_a_zone_is_refused() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)

    with pytest.raises(TypeError):
        find_targets(
            one_receiver_team(starter),
            ["Wire"],
            weeks([starter, wire]),
            datetime(2026, 12, 18),  # noqa: DTZ001 - the naive time is the point
        )
