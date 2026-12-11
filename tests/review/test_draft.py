"""A draft graded pick by pick, on made-up players and points."""

from sports_tools.review.draft import (
    Alternative,
    GradedPick,
    Outcome,
    Pick,
    grade_draft,
    summarize,
)

ME = "me"
RIVAL = "rival"


def outcome(name: str, position: str, points: float, games: int = 10) -> Outcome:
    return Outcome(name, name.title(), position, points, games)


def pick(  # noqa: PLR0913 - a made-up pick, spelt out
    pick_no: int,
    name: str,
    position: str | None,
    points: float | None,
    drafter: str = RIVAL,
    *,
    keeper: bool = False,
) -> Pick:
    """A made-up pick of a four-team draft. None for the points leaves it ungraded."""
    scored = None
    if points is not None and position is not None:
        scored = outcome(name, position, points)
    return Pick(
        pick_no=pick_no,
        round=(pick_no - 1) // 4 + 1,
        slot=(pick_no - 1) % 4 + 1,
        drafter=drafter,
        name=name.title(),
        position=position,
        outcome=scored,
        keeper=keeper,
    )


# Seven receivers in the order they were picked, with a quarterback among them.
RECEIVERS = [
    pick(1, "first", "WR", 200.0),
    pick(2, "second", "WR", 180.0, ME),
    pick(3, "passer", "QB", 300.0),
    pick(4, "third", "WR", 90.0),
    pick(5, "fourth", "WR", 150.0, ME),
    pick(6, "fifth", "WR", 120.0),
    pick(7, "sixth", "WR", 60.0),
    pick(8, "seventh", "WR", 30.0, ME),
]


def by_name(graded: list[GradedPick]) -> dict[str, GradedPick]:
    return {item.pick.name.casefold(): item for item in graded}


def test_the_going_rate_is_the_average_of_the_nearest_picks_of_the_position() -> None:
    graded = by_name(grade_draft(RECEIVERS))

    # Three before and three after, where there are that many: 200, 180, 90, 120, 60, 30.
    assert graded["fourth"].going_rate == 113.33
    assert graded["fourth"].against_rate == 36.67
    # The first pick at a position only has the players picked after him: 180, 90, 150.
    assert graded["first"].going_rate == 140.0
    assert graded["first"].against_rate == 60.0
    # The last only has the players picked before him: 150, 120, 60.
    assert graded["seventh"].going_rate == 110.0
    assert graded["seventh"].against_rate == -80.0
    # One before and three after: 200, 90, 150, 120.
    assert graded["second"].going_rate == 140.0


def test_a_position_with_too_few_picks_has_no_going_rate() -> None:
    graded = by_name(grade_draft([*RECEIVERS, pick(9, "backup", "QB", 100.0)]))

    # Two quarterbacks give each other one neighbour, which is too few.
    assert graded["passer"].going_rate is None
    assert graded["passer"].against_rate is None
    assert graded["backup"].going_rate is None


def test_two_neighbours_are_enough_for_a_going_rate() -> None:
    picks = [pick(1, "a", "TE", 100.0), pick(2, "b", "TE", 80.0), pick(3, "c", "TE", 30.0)]

    graded = by_name(grade_draft(picks))

    assert graded["a"].going_rate == 55.0
    assert graded["b"].going_rate == 65.0
    assert graded["c"].going_rate == 90.0


def test_picks_are_graded_in_the_order_they_were_made() -> None:
    graded = grade_draft(reversed(RECEIVERS))

    assert [item.pick.pick_no for item in graded] == list(range(1, 9))


def test_the_best_still_on_the_board_is_a_later_pick_or_nobody_s() -> None:
    undrafted = [outcome("walk on", "WR", 170.0), outcome("idle", "WR", 5.0)]

    graded = by_name(grade_draft(RECEIVERS, undrafted))

    # Picked after him and scored more: the fourth receiver, and the one nobody drafted.
    third = graded["third"]
    assert third.outscored_by == 3
    assert third.best_available == Alternative(outcome("walk on", "WR", 170.0))
    # A player picked before him was no longer on the board, however he did.
    second = graded["second"]
    assert second.outscored_by == 0
    assert second.best_available is None
    # Without the undrafted receiver the best left is a later pick, with where he went.
    later = by_name(grade_draft(RECEIVERS))["third"]
    assert later.outscored_by == 2
    assert later.best_available == Alternative(outcome("fourth", "WR", 150.0), round=2, slot=1)


def test_only_players_of_the_same_position_are_compared() -> None:
    graded = by_name(grade_draft(RECEIVERS, [outcome("runner", "RB", 400.0)]))

    assert graded["first"].best_available is None
    assert graded["passer"].best_available is None


def test_a_player_who_scored_the_same_did_not_score_more() -> None:
    picks = [pick(1, "a", "TE", 50.0), pick(2, "b", "TE", 50.0), pick(3, "c", "TE", 20.0)]

    graded = by_name(grade_draft(picks, [outcome("d", "TE", 50.0)]))

    assert graded["a"].outscored_by == 0
    assert graded["a"].best_available is None


def test_a_position_the_statistics_do_not_follow_is_not_graded() -> None:
    graded = by_name(grade_draft([*RECEIVERS, pick(9, "lions", "DEF", None)]))

    lions = graded["lions"]
    assert not lions.pick.graded
    assert (lions.going_rate, lions.against_rate, lions.best_available) == (None, None, None)
    assert lions.outscored_by == 0


def test_a_keeper_is_not_graded_and_is_nobody_s_neighbour() -> None:
    kept = pick(4, "third", "WR", 90.0, keeper=True)
    picks = [kept if item.pick_no == kept.pick_no else item for item in RECEIVERS]

    graded = by_name(grade_draft(picks))

    assert not graded["third"].pick.graded
    assert graded["third"].going_rate is None
    # He is left out of the going rate of the picks around him.
    assert graded["fourth"].going_rate == 118.0
    # And he was never on the board for the picks before him.
    assert graded["second"].best_available is None
    assert by_name(grade_draft(picks))["sixth"].outscored_by == 0


def test_a_drafter_s_picks_are_added_up_and_placed() -> None:
    graded = grade_draft(
        [*RECEIVERS, pick(9, "lions", "DEF", None, ME)], [outcome("x", "WR", 99.0)]
    )

    summary = summarize(graded, ME)

    assert summary.picks == 4
    # The defence has no going rate, and cannot be graded on hindsight either.
    assert summary.rated == 3
    assert summary.graded == 3
    assert summary.points == 360.0
    # Their going rates are 140.00, 113.33 and 110.00.
    assert summary.going_rate == 363.33
    assert summary.against_rate == -3.33
    assert (summary.ahead, summary.behind) == (2, 1)
    assert summary.best is not None
    assert summary.best.pick.name == "Second"
    assert summary.worst is not None
    assert summary.worst.pick.name == "Seventh"
    # The rival's receivers come to less against their going rates.
    assert (summary.rank, summary.drafters) == (1, 2)
    assert summarize(graded, RIVAL).rank == 2
    # The undrafted receiver outscored the last pick only.
    assert summary.unbeaten == 2


def test_a_drafter_without_a_rated_pick_has_no_place() -> None:
    graded = grade_draft([*RECEIVERS, pick(9, "lions", "DEF", None, "third team")])

    summary = summarize(graded, "third team")

    assert (summary.picks, summary.rated, summary.graded) == (1, 0, 0)
    assert (summary.points, summary.going_rate, summary.against_rate) == (0.0, 0.0, 0.0)
    assert (summary.best, summary.worst, summary.rank) == (None, None, None)
    # The two drafters with rated picks are the ones there are to be placed among.
    assert summary.drafters == 2


def test_drafters_level_against_the_going_rate_share_a_place() -> None:
    picks = [
        pick(1, "a", "TE", 60.0, "one"),
        pick(2, "b", "TE", 50.0, "two"),
        pick(3, "c", "TE", 60.0, "three"),
        pick(4, "d", "TE", 50.0, "four"),
    ]

    graded = grade_draft(picks)

    assert graded[0].against_rate == graded[2].against_rate
    assert summarize(graded, "one").rank == summarize(graded, "three").rank == 1
    assert summarize(graded, "two").rank == 3


def test_someone_who_made_no_pick() -> None:
    summary = summarize(grade_draft(RECEIVERS), "nobody")

    assert (summary.picks, summary.rank, summary.drafters) == (0, None, 2)
