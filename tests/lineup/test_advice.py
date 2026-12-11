from datetime import timedelta
from typing import Any

import pytest

from sports_tools.lineup.advice import Advice, Status, advise, best_starters, classify
from sports_tools.lineup.confidence import chance_to_outscore
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup
from sports_tools.sleeper.models import RosterSlots
from tests.lineup.builders import (
    AFTER,
    BEFORE,
    KICKOFF,
    Starters,
    player,
    recommend,
    team_lineup,
)

SHAPE = ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "SUPER_FLEX")
POSITIONS = ("QB", "RB", "WR", "TE")


def started(advice: Advice) -> list[tuple[str, str | None]]:
    return [(call.slot, call.player.name if call.player else None) for call in advice.calls]


def test_the_best_lineup_is_left_alone() -> None:
    advice = recommend(
        [("QB", player("Passer", "QB", 20.0)), ("RB", player("Runner", "RB", 12.0))],
        [player("Backup", "RB", 8.0)],
    )

    assert started(advice) == [("QB", "Passer"), ("RB", "Runner")]
    assert advice.changes == ()
    assert advice.moves == ()
    assert not any(call.changed for call in advice.calls)
    assert advice.current_points == advice.recommended_points == pytest.approx(32.0)
    assert advice.gain == 0.0


def test_a_better_bench_player_is_started() -> None:
    runner, backup = player("Runner", "RB", 8.0), player("Backup", "RB", 12.5)

    advice = recommend([("RB", runner)], [backup])

    (call,) = advice.calls
    assert (call.player, call.was, call.changed) == (backup, runner, True)
    assert call.reasons[0] == "Replaces Runner, who is projected for 8.0 points."
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("RB", backup, runner)
    assert change.gain == pytest.approx(4.5)
    assert (advice.current_points, advice.recommended_points) == (8.0, 12.5)
    assert advice.gain == pytest.approx(4.5)


def test_flex_and_superflex_take_the_best_players_left() -> None:
    advice = recommend(
        [
            ("QB", player("Passer", "QB", 20.0)),
            ("RB", player("Runner", "RB", 14.0)),
            ("WR", player("Catcher", "WR", 13.0)),
            ("FLEX", None),
            ("SUPER_FLEX", None),
        ],
        [
            player("Second Passer", "QB", 16.0),
            player("Tight End", "TE", 9.0),
            player("Second Runner", "RB", 11.0),
            player("Kicker", "K", 12.0),
        ],
    )

    # A quarterback fits the superflex slot but not the flex, and a kicker fits neither.
    assert started(advice)[3:] == [("FLEX", "Second Runner"), ("SUPER_FLEX", "Second Passer")]
    assert [call.player.name for call in advice.bench] == ["Tight End", "Kicker"]
    assert [change.gain for change in advice.changes] == [11.0, 16.0]


def test_a_starter_moves_slot_to_make_room() -> None:
    first, second = player("First", "WR", 10.0), player("Second", "WR", 12.0)
    tight_end = player("Tight End", "TE", 15.0)

    advice = recommend([("WR", first), ("FLEX", second)], [tight_end])

    # The tight end only fits the flex, so the receiver there takes the other's slot.
    assert started(advice) == [("WR", "Second"), ("FLEX", "Tight End")]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("FLEX", tight_end, first)
    assert change.gain == pytest.approx(5.0)
    (move,) = change.moves
    assert (move.player, move.from_slot, move.to_slot) == (second, "FLEX", "WR")
    assert advice.moves == (move,)
    assert advice.calls[1].reasons[0] == "Replaces First, who is projected for 10.0 points."


def test_a_starter_who_only_changes_slot_is_not_a_change() -> None:
    first, second = player("First", "WR", 10.0), player("Second", "WR", 12.0)
    tight_end = player("Tight End", "TE", 15.0)

    advice = recommend([("WR", first), ("FLEX", second)], [tight_end])

    stays, comes_in = advice.calls
    # The receiver starts either way, so his call is not a change, whoever had his slot.
    assert (stays.player, stays.was, stays.changed) == (second, first, False)
    assert stays.moved_from == "FLEX"
    assert stays.reasons[0] == (
        "Already in your lineup at FLEX. He moves here to make room for Tight End."
    )
    assert (comes_in.player, comes_in.changed, comes_in.moved_from) == (tight_end, True, None)
    # One player comes in and one goes out: that is the only change.
    assert [(change.start, change.sit) for change in advice.changes] == [(tight_end, first)]


def test_the_moves_that_make_room_are_in_the_order_to_make_them() -> None:
    receiver, back = player("Receiver", "WR", 11.0), player("Back", "RB", 9.0)
    low_back, tight_end = player("Low Back", "RB", 4.0), player("Tight End", "TE", 12.0)

    advice = recommend([("REC_FLEX", receiver), ("WRRB_FLEX", back), ("RB", low_back)], [tight_end])

    # The tight end only fits the first slot. The receiver there only fits the second,
    # and the back there takes the slot the low back gives up.
    assert started(advice) == [
        ("REC_FLEX", "Tight End"),
        ("WRRB_FLEX", "Receiver"),
        ("RB", "Back"),
    ]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("REC_FLEX", tight_end, low_back)
    assert [(move.player, move.from_slot, move.to_slot) for move in change.moves] == [
        (back, "WRRB_FLEX", "RB"),
        (receiver, "REC_FLEX", "WRRB_FLEX"),
    ]
    assert [call.changed for call in advice.calls] == [True, False, False]
    assert [call.moved_from for call in advice.calls] == [None, "REC_FLEX", "WRRB_FLEX"]


def test_a_newcomer_may_reach_an_empty_slot_through_a_move() -> None:
    passer, tight_end = player("Passer", "QB", 14.0), player("Tight End", "TE", 9.0)

    advice = recommend([("QB", None), ("SUPER_FLEX", passer)], [tight_end])

    # The tight end does not fit the empty slot, so the passer moves into it.
    assert started(advice) == [("QB", "Passer"), ("SUPER_FLEX", "Tight End")]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("SUPER_FLEX", tight_end, None)
    assert [(move.from_slot, move.to_slot) for move in change.moves] == [("SUPER_FLEX", "QB")]
    assert advice.calls[1].reasons[0] == (
        "Comes in with nobody going out, because a slot is empty now."
    )
    assert not advice.calls[0].changed


def test_the_same_starters_in_other_slots_are_left_as_they_are() -> None:
    # Both backs fit both slots, and the lineup is already the best one.
    back, flex = player("Back", "RB", 9.0), player("Flex Back", "RB", 14.0)

    advice = recommend([("RB", back), ("FLEX", flex)], [player("Spare", "RB", 5.0)])

    assert started(advice) == [("RB", "Back"), ("FLEX", "Flex Back")]
    assert (advice.changes, advice.moves) == ((), ())
    assert not any(call.changed or call.moved_from for call in advice.calls)


def made_up_team(seed: int) -> tuple[Starters, list[PlayerOutlook]]:
    """A lineup and a bench that follow from the seed, so the test is the same on every run.

    Points are whole numbers, so players worth the same are common, and now and then a
    slot is empty.
    """
    pool = [
        player(f"{position}{index}", position, float((seed * 7 + index * 11 + offset * 5) % 13))
        for offset, position in enumerate(POSITIONS)
        for index in range(4)
    ]
    starters: list[tuple[str, PlayerOutlook | None]] = []
    used: set[str] = set()
    for number, slot in enumerate(SHAPE):
        fits = [
            item
            for item in pool
            if item.player_id not in used and item.position in RosterSlots.eligible_positions(slot)
        ]
        pick = fits[(seed + number * 3) % len(fits)] if (seed + number) % 11 else None
        if pick is not None:
            used.add(pick.player_id)
        starters.append((slot, pick))
    return starters, [item for item in pool if item.player_id not in used]


@pytest.mark.parametrize("seed", range(150))
def test_only_who_starts_and_who_sits_is_ever_a_change(seed: int) -> None:
    starters, bench = made_up_team(seed)
    advice = recommend(starters, bench)

    now = {item.player_id: index for index, (_, item) in enumerate(starters) if item}
    chosen = {
        call.player.player_id: index for index, call in enumerate(advice.calls) if call.player
    }
    # A call is a change exactly when its player comes off the bench.
    for index, call in enumerate(advice.calls):
        assert call.player is not None
        assert call.changed == (call.player.player_id not in now)
        home = now.get(call.player.player_id, index)
        assert call.moved_from == (None if home == index else SHAPE[home])
        # The alternative is always a player who sits, never another starter.
        assert call.alternative is None or call.alternative.player_id not in chosen
    # Each change brings in a player who sat, and takes out a starter who now sits.
    coming_in = [change.start.player_id for change in advice.changes if change.start]
    going_out = [change.sit.player_id for change in advice.changes if change.sit]
    assert sorted(coming_in) == sorted(set(chosen) - set(now))
    assert sorted(going_out) == sorted(set(now) - set(chosen))
    # Every starter who changes slot does it to make room for one of those changes.
    moved = sorted(
        player_id for player_id, index in chosen.items() if now.get(player_id, index) != index
    )
    assert sorted(move.player.player_id for move in advice.moves) == moved
    if set(now) == set(chosen):
        assert (advice.changes, advice.moves) == ((), ())


@pytest.mark.parametrize("bench_first", [True, False])
def test_a_starter_is_not_swapped_for_a_bench_player_worth_the_same(bench_first: bool) -> None:
    low, flex = player("Low Back", "RB", 10.0), player("Flex Back", "RB", 12.0)
    equal, wideout = player("Equal Back", "RB", 12.0), player("Wideout", "WR", 15.0)
    bench = [equal, wideout] if bench_first else [wideout, equal]

    advice = recommend([("RB", low), ("FLEX", flex)], bench)

    # The wideout needs the flex, so the back there moves. He is worth the same as the
    # bench back who could take the other slot instead, and he already starts.
    assert started(advice) == [("RB", "Flex Back"), ("FLEX", "Wideout")]
    assert [(change.start, change.sit) for change in advice.changes] == [(wideout, low)]


@pytest.mark.parametrize(
    ("fields", "status", "why"),
    [
        ({"points": None, "bye": True, "kickoff": None}, Status.BYE, "is on a bye"),
        ({"points": 18.0, "injury_status": "Out"}, Status.OUT, "is listed Out"),
        ({"points": 18.0, "injury_status": "Doubtful"}, Status.OUT, "is listed Doubtful"),
        ({"points": 18.0, "injury_status": "IR"}, Status.OUT, "is listed IR"),
    ],
)
def test_a_starter_who_will_not_play_is_replaced(
    fields: dict[str, Any], status: Status, why: str
) -> None:
    absent = player("Absent", "RB", **fields)
    backup = player("Backup", "RB", 6.0)

    advice = recommend([("RB", absent)], [backup])

    assert started(advice) == [("RB", "Backup")]
    assert advice.calls[0].reasons[0] == f"Replaces Absent, who {why}."
    # He scores nothing if he does not play, so the whole of the backup's projection is gained.
    assert advice.current_points == 0.0
    assert advice.changes[0].gain == pytest.approx(6.0)
    (sitting,) = advice.bench
    assert (sitting.player, sitting.status, sitting.chance) == (absent, status, None)
    assert sitting.reasons == (f"He {why}.",)


def test_a_slot_nobody_can_fill_is_left_empty() -> None:
    resting = player("Resting", "QB", None, bye=True)
    runner = player("Runner", "RB", 9.0)

    advice = recommend([("QB", resting), ("RB", runner)], [player("Backup", "RB", 4.0)])

    call = advice.calls[0]
    assert (call.player, call.status, call.was, call.confidence) == (None, None, resting, None)
    assert call.changed
    assert call.reasons == ("Nobody available can fill this slot.", "Resting is on a bye.")
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit, change.gain) == ("QB", None, resting, 0.0)


def test_a_slot_that_is_empty_and_stays_empty() -> None:
    advice = recommend([("QB", None), ("RB", player("Runner", "RB", 9.0))])

    call = advice.calls[0]
    assert (call.player, call.was, call.changed) == (None, None, False)
    assert call.reasons == ("Nobody available can fill this slot.",)
    assert advice.changes == ()


def test_a_questionable_starter_stays_with_a_warning() -> None:
    doubt = player("Doubt", "WR", 14.0, injury_status="Questionable")
    backup = player("Backup", "WR", 9.0)

    advice = recommend([("WR", doubt)], [backup])

    call = advice.calls[0]
    assert (call.player, call.status, call.alternative) == (doubt, Status.AVAILABLE, backup)
    assert call.reasons[-1] == (
        "Listed Questionable: check that he is active before kickoff. If he is not, start Backup."
    )


def test_a_questionable_starter_without_a_replacement() -> None:
    advice = recommend([("WR", player("Doubt", "WR", 14.0, injury_status="Questionable"))])

    assert advice.calls[0].reasons == (
        "Nobody available on the bench can take his place.",
        "Listed Questionable: check that he is active before kickoff.",
    )


def test_a_starter_whose_game_has_started_is_locked() -> None:
    early = player("Early", "RB", 5.0, kickoff=KICKOFF - timedelta(days=3))
    better = player("Better", "RB", 15.0)

    advice = recommend([("RB", early), ("FLEX", None)], [better])

    locked = advice.calls[0]
    assert (locked.player, locked.status, locked.confidence) == (early, Status.STARTED, None)
    assert locked.reasons == ("His game has started, so this slot is locked.",)
    # The better back cannot take the locked slot, but he fits the open flex.
    assert started(advice) == [("RB", "Early"), ("FLEX", "Better")]
    assert advice.recommended_points == pytest.approx(20.0)


def test_a_bench_player_whose_game_has_started_cannot_come_in() -> None:
    runner = player("Runner", "RB", 5.0)
    early = player("Early", "RB", 15.0, kickoff=KICKOFF - timedelta(days=3))

    advice = recommend([("RB", runner)], [early])

    assert started(advice) == [("RB", "Runner")]
    assert advice.changes == ()
    (sitting,) = advice.bench
    assert sitting.status is Status.STARTED
    assert sitting.reasons == ("He is locked, because his game has started.",)
    # A locked player is not an alternative either.
    assert advice.calls[0].alternative is None


def test_once_every_game_has_started_nothing_changes() -> None:
    advice = recommend(
        [("RB", player("Runner", "RB", 5.0)), ("FLEX", None)],
        [player("Better", "RB", 15.0)],
        now=AFTER,
    )

    assert started(advice) == [("RB", "Runner"), ("FLEX", None)]
    assert advice.changes == ()
    assert advice.gain == 0.0


def test_a_game_without_a_kickoff_time_has_not_started() -> None:
    assert classify(player("Unscheduled", "RB", 5.0, kickoff=None), AFTER) is Status.AVAILABLE
    assert classify(player("Scheduled", "RB", 5.0), KICKOFF) is Status.STARTED


def test_a_starter_without_a_projection_is_left_where_he_is() -> None:
    defence = player("Defence", "DEF", None)
    unknown = player("Unknown", "WR", None)
    proven = player("Proven", "WR", 9.0)

    advice = recommend([("DEF", defence), ("WR", unknown)], [proven])

    assert started(advice) == [("DEF", "Defence"), ("WR", "Unknown")]
    call = advice.calls[1]
    assert (call.status, call.alternative, call.confidence) == (Status.UNPROJECTED, None, None)
    assert call.reasons == ("There is no projection for him, so he is left where you have him.",)
    assert advice.changes == ()
    (sitting,) = advice.bench
    assert sitting.reasons == ("Every slot he could fill is locked or better left as it is.",)
    assert (sitting.instead_of, sitting.chance) == (None, None)


def test_a_bench_player_without_a_projection_only_fills_an_empty_slot() -> None:
    mystery = player("Mystery", "RB", None)
    spare = player("Spare", "RB", None)

    advice = recommend([("RB", player("Runner", "RB", 3.0)), ("FLEX", None)], [mystery, spare])

    assert started(advice) == [("RB", "Runner"), ("FLEX", "Mystery")]
    call = advice.calls[1]
    assert (call.status, call.confidence) == (Status.UNPROJECTED, None)
    assert call.reasons == (
        "There is no projection for him, but the slot would otherwise be empty.",
    )
    # He is not counted as an alternative to the projected starter.
    assert advice.calls[0].alternative is None
    (change,) = advice.changes
    assert (change.start, change.sit, change.gain) == (mystery, None, 0.0)
    (sitting,) = advice.bench
    assert (sitting.player, sitting.reasons) == (spare, ("He has no projection.",))


def test_a_player_without_an_outlook_has_no_projection() -> None:
    known = LineupPlayer("1", "Known", "RB", "KC")
    stranger = LineupPlayer("2", "Stranger", "RB", "DAL", "Questionable")
    lineup = TeamLineup("Synthetic Squad", 0, 0, 0, (LineupSlot("RB", known),), (stranger,), (), ())

    advice = advise(lineup, {}, BEFORE)

    assert advice.calls[0].status is Status.UNPROJECTED
    assert advice.bench[0].player == PlayerOutlook("2", "Stranger", "RB", "DAL", "Questionable")


def test_confidence_is_the_chance_of_outscoring_the_best_alternative() -> None:
    starter = player("Starter", "RB", 14.0, spread=6.0)
    backup = player("Backup", "RB", 9.0, spread=4.0)
    third = player("Third", "RB", 5.0)

    advice = recommend([("RB", starter)], [third, backup])

    call = advice.calls[0]
    assert call.alternative == backup
    assert call.confidence == pytest.approx(chance_to_outscore(14.0, 6.0, 9.0, 4.0))
    assert not call.coin_flip
    assert call.reasons == (
        "Projected for 14.0 points, 5.0 more than Backup, who would come into the lineup "
        "in his place.",
    )
    # The bench is listed from the closest call to the least close.
    assert [item.player.name for item in advice.bench] == ["Backup", "Third"]
    closest = advice.bench[0]
    assert (closest.instead_of, closest.slot) == (starter, "RB")
    assert closest.chance == pytest.approx(1 - call.confidence)
    assert closest.reasons == ("Projected for 9.0 points, 5.0 fewer than Starter at RB.",)


@pytest.mark.parametrize(
    ("team", "opponent"),
    [
        # A teammate, then a player on the other side of the same game.
        ("KC", "DAL"),
        ("DAL", "KC"),
    ],
)
def test_two_players_in_the_same_game_are_linked_by_the_setting(
    monkeypatch: pytest.MonkeyPatch, team: str, opponent: str
) -> None:
    starter = player("Starter", "RB", 14.0, spread=6.0, opponent="DAL")
    backup = player("Backup", "RB", 9.0, spread=4.0, team=team, opponent=opponent)
    independent = chance_to_outscore(14.0, 6.0, 9.0, 4.0)

    # The setting is zero, so a call inside one game is what it would be across two.
    assert recommend([("RB", starter)], [backup]).calls[0].confidence == independent

    monkeypatch.setattr("sports_tools.lineup.advice.SAME_GAME_LINK", 0.4)
    advice = recommend([("RB", starter)], [backup])

    linked = chance_to_outscore(14.0, 6.0, 9.0, 4.0, 0.4)
    assert linked > independent
    assert advice.calls[0].confidence == pytest.approx(linked)
    assert advice.bench[0].chance == pytest.approx(1 - linked)


def test_the_setting_leaves_players_in_different_games_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    starter = player("Starter", "RB", 14.0, spread=6.0, opponent="DAL")
    backup = player("Backup", "RB", 9.0, spread=4.0, team="MIA", opponent="BUF")
    monkeypatch.setattr("sports_tools.lineup.advice.SAME_GAME_LINK", 0.4)

    advice = recommend([("RB", starter)], [backup])

    assert advice.calls[0].confidence == chance_to_outscore(14.0, 6.0, 9.0, 4.0)
    assert advice.bench[0].chance == chance_to_outscore(9.0, 4.0, 14.0, 6.0)


def test_the_alternative_may_reach_the_lineup_through_another_slot() -> None:
    passer = player("Passer", "QB", 20.0)
    second = player("Second Passer", "QB", 15.0)
    tight_end = player("Tight End", "TE", 7.0)

    advice = recommend([("QB", passer), ("SUPER_FLEX", second)], [tight_end])

    # Without the first quarterback the second takes his slot and the tight end comes in.
    call = advice.calls[0]
    assert call.alternative == tight_end
    assert call.confidence == pytest.approx(chance_to_outscore(20.0, 5.0, 7.0, 5.0))
    sitting = advice.bench[0]
    assert (sitting.instead_of, sitting.slot) == (second, "SUPER_FLEX")


def test_a_close_call_is_a_coin_flip() -> None:
    starter = player("Starter", "WR", 10.4, spread=6.0)
    backup = player("Backup", "WR", 10.0, spread=5.5)

    advice = recommend([("WR", starter)], [backup])

    call = advice.calls[0]
    assert call.confidence == pytest.approx(0.52, abs=0.005)
    assert call.coin_flip
    close = (
        "That gap is small next to how far these projections usually miss "
        "(about {} and {} points), so this is close to a coin flip."
    )
    assert call.reasons[1] == close.format("6.0", "5.5")
    sitting = advice.bench[0]
    assert sitting.coin_flip
    assert sitting.reasons[1] == close.format("5.5", "6.0")


def test_calls_without_a_comparison_are_not_coin_flips() -> None:
    advice = recommend([("WR", player("Starter", "WR", 10.0))], [player("Out", "WR", None)])

    assert not advice.calls[0].coin_flip
    assert not advice.bench[0].coin_flip


@pytest.mark.parametrize(
    ("games", "reason"),
    [
        (1, "His projection rests on only 1 past game."),
        (3, "His projection rests on only 3 past games."),
    ],
)
def test_a_projection_from_few_games_is_called_out(games: int, reason: str) -> None:
    advice = recommend([("RB", player("Newcomer", "RB", 8.0, games=games))])

    assert advice.calls[0].reasons[-1] == reason


def test_a_starter_stays_eligible_for_the_slot_sleeper_put_him_in() -> None:
    # Sleeper can list a player at more positions than the one the outlook carries, and
    # lists starters beyond the league's slots under "?".
    convert = player("Convert", "QB", 9.0)
    extra = player("Extra", None, 4.0)

    advice = recommend([("TE", convert), ("?", extra)], [player("Tight End", "TE", 6.0)])

    assert started(advice) == [("TE", "Convert"), ("?", "Extra")]
    assert advice.changes == ()
    assert advice.calls[0].alternative == advice.bench[0].player


def test_a_player_expected_to_lose_points_sits_behind_one_without_a_projection() -> None:
    liability = player("Liability", "RB", -1.0)
    mystery = player("Mystery", "RB", None)

    advice = recommend([("RB", None)], [liability, mystery])

    assert started(advice) == [("RB", "Mystery")]
    sitting = advice.bench[0]
    assert (sitting.player, sitting.instead_of, sitting.chance) == (liability, None, None)
    assert sitting.reasons == ("Every slot he could fill is locked or better left as it is.",)


def test_the_best_starters_are_the_recommended_lineup_without_the_reasons() -> None:
    passer, runner = player("Passer", "QB", 20.0), player("Runner", "RB", 6.0)
    backup = player("Backup", "RB", 8.0)
    starters = [("QB", passer), ("RB", runner), ("K", None)]
    outlooks = {item.player_id: item for item in (passer, runner, backup)}

    best = best_starters(team_lineup(starters, [backup]), outlooks, BEFORE)

    assert [candidate.name if candidate else None for candidate in best] == [
        "Passer",
        "Backup",
        None,
    ]
    assert started(recommend(starters, [backup])) == [
        ("QB", "Passer"),
        ("RB", "Backup"),
        ("K", None),
    ]


def test_a_change_carries_the_chance_that_the_newcomer_outscores_the_player_he_replaces() -> None:
    advice = recommend(
        [("QB", player("Passer", "QB", 18.0)), ("RB", player("Starter", "RB", 9.0))],
        [player("Close", "QB", 18.2), player("Clear", "RB", 16.0)],
    )

    close, clear = advice.changes
    assert (close.start.name, close.sit.name) == ("Close", "Passer")
    assert close.chance == pytest.approx(0.511, abs=0.001)
    assert close.coin_flip
    assert (clear.start.name, clear.sit.name) == ("Clear", "Starter")
    assert clear.chance == pytest.approx(0.839, abs=0.001)
    assert not clear.coin_flip


def test_a_change_with_nobody_to_compare_has_no_chance_and_is_no_coin_flip() -> None:
    hurt = player("Hurt", "RB", 9.0, injury_status="Out")
    advice = recommend(
        [("RB", hurt), ("WR", None), ("TE", player("Gone", "TE", 5.0, injury_status="Out"))],
        [player("Backup", "RB", 9.1), player("Wide", "WR", 7.0)],
    )

    forced, filled, emptied = advice.changes
    # He replaces a player who is ruled out, so there is no call between the two.
    assert (forced.start.name, forced.sit.name, forced.chance) == ("Backup", "Hurt", None)
    assert (filled.start.name, filled.sit, filled.chance) == ("Wide", None, None)
    assert (emptied.start, emptied.sit.name, emptied.chance) == (None, "Gone", None)
    assert not any(change.coin_flip for change in advice.changes)
