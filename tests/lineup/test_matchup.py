import math
from datetime import timedelta
from typing import Any

import pytest

from sports_tools.lineup.advice import Advice, BenchCall, Status, advise
from sports_tools.lineup.matchup import (
    GAME_LENGTH,
    MIN_GAIN,
    Basis,
    Counted,
    Entry,
    MatchupOutlook,
    OtherWeek,
    Side,
    assess,
    count,
    side,
    win_chance,
)
from sports_tools.projections.outlook import PlayerOutlook
from tests.lineup.builders import AFTER, BEFORE, KICKOFF, Starters, player, team_lineup


def projected(
    points: float, spread: float, slot: str = "FLEX", name: str | None = None, **fields: Any
) -> Entry:
    """A starter in a game still to come, projected for `points` give or take `spread`."""
    outlook = player(name or f"P{points:g}", "WR", points, spread=spread, **fields)
    return Entry(slot, outlook, Basis.PROJECTED, points, spread)


def team(*entries: Entry, name: str = "Synthetic Squad") -> Side:
    return Side(name, entries)


def everything(starters: Starters, bench: list[PlayerOutlook]) -> dict[str, PlayerOutlook]:
    players = [item for _, item in starters if item is not None] + bench
    return {item.player_id: item for item in players}


def test_two_teams_projected_the_same_are_even() -> None:
    mine = team(projected(20.0, 6.0), projected(10.0, 4.0))
    theirs = team(projected(15.0, 5.0), projected(15.0, 5.0), name="Rival")

    assert win_chance(mine, theirs) == pytest.approx(0.5)


def test_a_lead_of_one_standard_deviation_of_the_gap() -> None:
    # Spreads of 3 and 4 combine to 5, and a normal variable is below one standard
    # deviation above its mean 84.13% of the time.
    mine = team(projected(105.0, 3.0))
    theirs = team(projected(100.0, 4.0), name="Rival")

    assert win_chance(mine, theirs) == pytest.approx(0.8413, abs=1e-4)
    assert win_chance(theirs, mine) == pytest.approx(1 - 0.8413, abs=1e-4)


def test_a_team_score_is_the_sum_of_its_starters_and_their_spreads_add_in_square() -> None:
    mine = team(projected(20.0, 3.0), projected(12.5, 4.0), Entry("RB", None, Basis.EMPTY, 0.0))

    assert mine.points == pytest.approx(32.5)
    assert mine.spread == pytest.approx(5.0)


def test_scores_already_known_decide_the_game_when_nothing_is_left_to_play() -> None:
    ahead = team(Entry("QB", player("Done", "QB", 20.0), Basis.SCORED, 31.0))
    behind = team(Entry("QB", player("Also", "QB", 20.0), Basis.SCORED, 30.5), name="Rival")
    level = team(Entry("QB", player("Same", "QB", 20.0), Basis.SCORED, 31.0), name="Rival")

    assert win_chance(ahead, behind) == 1.0
    assert win_chance(behind, ahead) == 0.0
    assert win_chance(ahead, level) == 0.5


def test_a_link_between_players_in_one_game_moves_the_spread_of_the_gap() -> None:
    # A teammate pair on one side swings together, which widens that side's spread. A pair
    # on opposite sides in one game swings together too, which narrows the gap's spread.
    passer = projected(20.0, 6.0, "QB", name="Passer", team="KC", opponent="DAL")
    catcher = projected(14.0, 6.0, "WR", name="Catcher", team="KC", opponent="DAL")
    rival = projected(30.0, 6.0, "QB", name="Rival", team="DAL", opponent="KC")
    elsewhere = projected(30.0, 6.0, "QB", name="Elsewhere", team="MIA", opponent="BUF")

    together = team(passer, catcher)
    assert together.spread == pytest.approx(6.0 * math.sqrt(2.0))
    gap = 34.0 - 30.0
    unlinked = win_chance(together, team(elsewhere), link=0.5)
    # Teammates at 0.5: variance 36 + 36 + 2 * 18 = 108, plus 36 for the other team.
    assert unlinked == pytest.approx(0.5 * (1 + math.erf(gap / math.sqrt(144.0) / math.sqrt(2))))
    # Each of the two shares a game with the rival, which takes 2 * 2 * 18 = 72 away.
    linked = win_chance(together, team(rival), link=0.5)
    assert linked == pytest.approx(0.5 * (1 + math.erf(gap / math.sqrt(72.0) / math.sqrt(2))))


def test_what_each_starter_counts_for() -> None:
    scored = {"Locked": 17.25}

    assert count("FLEX", None, BEFORE, scored) == Entry("FLEX", None, Basis.EMPTY, 0.0)
    ready = player("Ready", "WR", 12.0, spread=5.5)
    assert count("WR", ready, BEFORE, scored) == Entry("WR", ready, Basis.PROJECTED, 12.0, 5.5)
    hurt = player("Hurt", "RB", 12.0, injury_status="Out")
    assert count("RB", hurt, BEFORE, scored).basis is Basis.OUT
    resting = player("Resting", "RB", 12.0, bye=True, kickoff=None)
    assert count("RB", resting, BEFORE, scored).basis is Basis.BYE
    unsigned = player("Unsigned", "WR", None, team=None, kickoff=None)
    assert count("WR", unsigned, BEFORE, scored).basis is Basis.NO_TEAM
    defence = player("Defence", "DEF", None)
    assert count("DEF", defence, BEFORE, scored) == Entry("DEF", defence, Basis.UNPROJECTED, 0.0)
    unknown = PlayerOutlook("999", "Unknown player 999")
    assert count("WR", unknown, BEFORE, scored).basis is Basis.UNPROJECTED
    for entry in (count("RB", hurt, BEFORE, scored), count("WR", unsigned, BEFORE, scored)):
        assert (entry.points, entry.spread) == (0.0, 0.0)


def test_a_questionable_starter_counts_in_full() -> None:
    doubt = player("Doubt", "WR", 12.0, injury_status="Questionable")

    assert count("WR", doubt, BEFORE, {}) == Entry("WR", doubt, Basis.PROJECTED, 12.0, 5.0)


def test_a_starter_whose_game_is_over_counts_at_the_points_he_scored() -> None:
    locked = player("Locked", "QB", 20.0)

    after = count("QB", locked, KICKOFF + GAME_LENGTH, {"Locked": 21.5})

    assert after == Entry("QB", locked, Basis.SCORED, 21.5, 0.0, so_far=21.5)
    assert count("QB", locked, KICKOFF + 2 * GAME_LENGTH, {}).points == 0.0


def test_a_starter_whose_game_is_on_adds_his_share_still_to_come() -> None:
    # A quarter of the game has gone: three quarters of the projection of 20 points is still
    # to come, and three quarters of its variance, so the spread is 5 times root 0.75.
    locked = player("Locked", "QB", 20.0, spread=5.0)
    quarter = KICKOFF + GAME_LENGTH / 4

    during = count("QB", locked, quarter, {"Locked": 7.25})

    assert during.basis is Basis.LIVE
    assert during.so_far == 7.25
    assert during.points == pytest.approx(7.25 + 15.0)
    assert during.spread == pytest.approx(5.0 * math.sqrt(0.75))


def test_a_starter_in_a_game_on_now_without_a_projection_counts_his_points_so_far() -> None:
    hurt = player("Hurt", "QB", 20.0, injury_status="Out")
    defence = player("Defence", "DEF", None)

    assert count("QB", hurt, AFTER, {"Hurt": 1.5}) == Entry(
        "QB", hurt, Basis.LIVE, 1.5, 0.0, so_far=1.5
    )
    assert count("DEF", defence, AFTER, {}) == Entry("DEF", defence, Basis.LIVE, 0.0)


def test_a_side_counts_each_starter_by_slot() -> None:
    passer, defence = player("Passer", "QB", 20.0), player("Defence", "DEF", None)

    built = side("Synthetic Squad", [("QB", passer), ("DEF", defence), ("FLEX", None)], BEFORE, {})

    assert [entry.basis for entry in built.entries] == [
        Basis.PROJECTED,
        Basis.UNPROJECTED,
        Basis.EMPTY,
    ]
    assert built.unprojected() == (built.entries[1],)
    assert built.without_scores() == (built.entries[2],)
    assert built.live() == ()


def test_the_lineup_as_set_and_with_the_start_sit_changes() -> None:
    starter, better = player("Starter", "RB", 8.0), player("Better", "RB", 12.0)
    starters: Starters = [("RB", starter)]
    lineup = team_lineup(starters, [better])
    advice = advise(lineup, everything(starters, [better]), BEFORE)
    mine = side("Synthetic Squad", [("RB", starter)], BEFORE, {})
    rival = team(projected(10.0, 5.0), name="Rival")

    outlook = assess(mine, advice, rival, BEFORE, {})

    assert outlook.chance == pytest.approx(win_chance(mine, rival))
    assert outlook.recommended is not None
    assert [entry.player for entry in outlook.recommended.entries] == [better]
    assert outlook.recommended_chance == pytest.approx(win_chance(outlook.recommended, rival))
    assert outlook.chance < 0.5 < outlook.recommended_chance
    assert outlook.changes == advice.changes
    assert outlook.best is outlook.recommended
    assert outlook.best_chance == outlook.recommended_chance


def test_without_changes_there_is_only_the_lineup_as_set() -> None:
    starter, backup = player("Starter", "RB", 12.0), player("Backup", "RB", 8.0)
    starters: Starters = [("RB", starter)]
    advice = advise(team_lineup(starters, [backup]), everything(starters, [backup]), BEFORE)
    mine = side("Synthetic Squad", [("RB", starter)], BEFORE, {})

    outlook = assess(mine, advice, team(projected(10.0, 5.0), name="Rival"), BEFORE, {})

    assert (outlook.recommended, outlook.recommended_chance, outlook.changes) == (None, None, ())
    assert outlook.best is mine
    assert outlook.best_chance == outlook.chance
    assert outlook.swaps == ()


def one_slot(
    starter: PlayerOutlook, backup: PlayerOutlook, rival_points: float, rival_spread: float
) -> MatchupOutlook:
    """One running back against a rival projected for `rival_points`, with one on the bench."""
    starters: Starters = [("RB", starter)]
    advice = advise(team_lineup(starters, [backup]), everything(starters, [backup]), BEFORE)
    mine = side("Synthetic Squad", starters, BEFORE, {})
    rival = team(projected(rival_points, rival_spread), name="Rival")
    return assess(mine, advice, rival, BEFORE, {})


def test_an_underdog_is_shown_a_riskier_player_who_raises_the_chance_to_win() -> None:
    steady = player("Steady", "RB", 12.0, spread=3.0)
    risky = player("Risky", "RB", 11.0, spread=12.0)

    outlook = one_slot(steady, risky, 30.0, 3.0)

    (swap,) = outlook.swaps
    assert (swap.start, swap.sit, swap.slot) == (risky, steady, "RB")
    assert swap.cost == pytest.approx(1.0)
    swapped = win_chance(side("Synthetic Squad", [("RB", risky)], BEFORE, {}), outlook.opponent)
    assert swap.chance == pytest.approx(swapped)
    assert swapped > outlook.chance + MIN_GAIN


def test_a_favourite_is_shown_a_steadier_player_who_raises_the_chance_to_win() -> None:
    risky = player("Risky", "RB", 30.0, spread=10.0)
    steady = player("Steady", "RB", 29.5, spread=2.0)

    outlook = one_slot(risky, steady, 20.0, 2.0)

    (swap,) = outlook.swaps
    assert swap.start == steady
    assert outlook.chance > 0.5
    assert swap.chance > outlook.chance + MIN_GAIN


def test_a_swap_that_barely_helps_or_hurts_is_left_out() -> None:
    starter = player("Starter", "RB", 12.0, spread=5.0)

    # The same spread and fewer points can only lower the chance to win.
    assert one_slot(starter, player("Lesser", "RB", 11.0, spread=5.0), 30.0, 5.0).swaps == ()
    # A wider spread helps an underdog, but by less than MIN_GAIN here.
    wider = player("Wider", "RB", 11.95, spread=5.2)
    outlook = one_slot(starter, wider, 20.0, 5.0)
    swapped = win_chance(side("Synthetic Squad", [("RB", wider)], BEFORE, {}), outlook.opponent)
    assert 0.0 < swapped - outlook.chance < MIN_GAIN
    assert outlook.swaps == ()


def test_a_bench_player_who_cannot_play_is_never_a_swap() -> None:
    steady = player("Steady", "RB", 12.0, spread=3.0)
    gone = player("Gone", "RB", 11.0, spread=12.0, kickoff=BEFORE - timedelta(hours=1))
    hurt = player("Hurt", "RB", 11.0, spread=12.0, injury_status="Out")

    assert one_slot(steady, gone, 30.0, 3.0).swaps == ()
    assert one_slot(steady, hurt, 30.0, 3.0).swaps == ()


def test_swaps_are_ordered_by_the_chance_to_win_they_give() -> None:
    steady = player("Steady", "RB", 12.0, spread=3.0)
    wild = player("Wild", "RB", 11.0, spread=14.0)
    lively = player("Lively", "RB", 11.5, spread=8.0)
    starters: Starters = [("RB", steady)]
    bench = [lively, wild]
    advice = advise(team_lineup(starters, bench), everything(starters, bench), BEFORE)
    mine = side("Synthetic Squad", starters, BEFORE, {})

    outlook = assess(mine, advice, team(projected(30.0, 3.0), name="Rival"), BEFORE, {})

    assert [swap.start for swap in outlook.swaps] == [wild, lively]
    assert outlook.swaps[0].chance > outlook.swaps[1].chance


def test_only_two_players_still_to_play_are_weighed_against_each_other() -> None:
    # The start/sit engine never compares a player who will not score, so this call is made
    # by hand: a bench player on a bye, set against the starter.
    steady = player("Steady", "RB", 12.0, spread=3.0)
    resting = player("Resting", "RB", 11.0, spread=12.0, bye=True)
    call = BenchCall(resting, Status.AVAILABLE, steady, "RB", 0.4, ())
    mine = side("Synthetic Squad", [("RB", steady)], BEFORE, {})
    advice = Advice((), (call,), (), 12.0, 12.0)

    outlook = assess(mine, advice, team(projected(30.0, 3.0), name="Rival"), BEFORE, {})

    assert outlook.swaps == ()


def played(mine: float, theirs: float, week: int = 15) -> OtherWeek:
    """The first week of a round over weeks 15 and 16, over at these scores."""
    return OtherWeek(
        (15, 16),
        week,
        Counted.PLAYED,
        team(Entry("", None, Basis.SCORED, mine, so_far=mine)),
        team(Entry("", None, Basis.SCORED, theirs, so_far=theirs), name="Rival"),
    )


def test_a_round_over_two_weeks_adds_the_other_week_s_gap_and_its_variance() -> None:
    # 5 behind this week and 9 ahead the next, with spreads of 3 and 4 in each team: 4
    # ahead over the round, with the gap's spread at the square root of 50.
    mine = team(projected(100.0, 3.0))
    theirs = team(projected(105.0, 4.0), name="Rival")
    later = OtherWeek(
        (15, 16),
        16,
        Counted.ADVISED,
        team(projected(110.0, 3.0)),
        team(projected(101.0, 4.0), name="Rival"),
    )

    assert later.this_week == 15
    chance = win_chance(mine, theirs, other=later)
    assert chance == pytest.approx(0.5 * (1 + math.erf(4 / math.sqrt(50) / math.sqrt(2))))
    assert win_chance(mine, theirs, other=played(120.0, 100.0)) == pytest.approx(
        win_chance(team(projected(120.0, 3.0)), theirs)
    )


def test_a_team_behind_after_the_first_week_of_a_round_is_shown_a_riskier_player() -> None:
    # Level this week, so the week alone gains nothing from a riskier player. Twenty behind
    # after the first week, only a score that swings high can win the round.
    steady = player("Steady", "RB", 12.0, spread=3.0)
    risky = player("Risky", "RB", 11.0, spread=12.0)
    starters: Starters = [("RB", steady)]
    advice = advise(team_lineup(starters, [risky]), everything(starters, [risky]), BEFORE)
    mine = side("Synthetic Squad", starters, BEFORE, {})
    rival = team(projected(12.0, 3.0), name="Rival")
    behind = played(80.0, 100.0)

    week_alone = assess(mine, advice, rival, BEFORE, {})
    round_ = assess(mine, advice, rival, BEFORE, {}, behind)

    assert week_alone.swaps == ()
    assert round_.other is behind
    assert round_.chance == pytest.approx(win_chance(mine, rival, other=behind))
    (swap,) = round_.swaps
    assert swap.start == risky
    swapped = side("Synthetic Squad", [("RB", risky)], BEFORE, {})
    assert swap.chance == pytest.approx(win_chance(swapped, rival, other=behind))
