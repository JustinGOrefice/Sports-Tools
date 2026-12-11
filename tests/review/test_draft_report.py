"""The draft review's wording, on made-up picks."""

from typing import Any

import pytest

from sports_tools.review.draft import Alternative, DraftSummary, GradedPick, Outcome, Pick
from sports_tools.review.draft_report import (
    CARRIED_OVER_NOTE,
    describe_alternative,
    describe_draft,
    hindsight_line,
    label,
    late_line,
    ordinal,
    pick_row,
    rate_line,
    spread_line,
    summary_lines,
    title,
    trades_line,
)
from sports_tools.review.draft_review import AUCTION, DraftReview, DraftsReview
from sports_tools.sleeper.models import Draft


def graded(
    name: str = "Wade Receiver",
    position: str | None = "WR",
    points: float | None = 245.0,
    round_number: int = 1,
    *,
    going_rate: float | None = None,
    **fields: Any,
) -> GradedPick:
    outcome = None
    if points is not None and position is not None:
        outcome = Outcome("103", name, position, points, 14)
    pick = Pick(
        pick_no=1,
        round=round_number,
        slot=5,
        drafter="me",
        name=name,
        position=position,
        outcome=outcome,
        keeper=fields.pop("keeper", False),
        traded_from=fields.pop("traded_from", None),
    )
    return GradedPick(pick, going_rate, **fields)


def summary(**fields: Any) -> DraftSummary:
    """A made-up draft of 14 picks, 172.92 points behind the going rate."""
    values: dict[str, Any] = {
        "picks": 14,
        "rated": 14,
        "points": 1490.42,
        "going_rate": 1663.34,
        "ahead": 7,
        "behind": 7,
        "best": graded("Late Passer", "QB", 238.2, 14, going_rate=179.91),
        "worst": graded("Hurt Runner", "RB", 21.1, 2, going_rate=166.21),
        "rank": 10,
        "drafters": 12,
        "graded": 14,
        "unbeaten": 3,
    }
    return DraftSummary(**(values | fields))


def draft(**fields: Any) -> Draft:
    values: dict[str, Any] = {
        "draft_id": "1",
        "type": "snake",
        "status": "complete",
        "settings": {"rounds": 14, "teams": 12},
    }
    return Draft.model_validate(values | fields)


def test_the_title_names_the_season() -> None:
    assert title(DraftsReview(2026, [1, 2], [])) == "Review of your teams' picks in the 2026 drafts"


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (1, "1st"),
        (2, "2nd"),
        (3, "3rd"),
        (4, "4th"),
        (10, "10th"),
        (11, "11th"),
        (12, "12th"),
        (13, "13th"),
        (21, "21st"),
        (22, "22nd"),
        (103, "103rd"),
        (111, "111th"),
    ],
)
def test_a_place_in_an_order(number: int, expected: str) -> None:
    assert ordinal(number) == expected


def test_a_draft_is_described_by_its_kind_and_size() -> None:
    assert describe_draft(DraftReview(draft())) == "A snake draft of 14 rounds and 12 teams."
    assert describe_draft(DraftReview(draft(type="auction"))) == (
        "An auction draft of 14 rounds and 12 teams."
    )
    assert describe_draft(DraftReview(draft(type=None, settings={"rounds": 1, "teams": 1}))) == (
        "A draft of 1 round and 1 team."
    )
    assert describe_draft(DraftReview(draft(type="linear", settings={}))) == "A linear draft."


def test_the_picks_against_their_going_rates() -> None:
    assert rate_line(summary()) == (
        "Your team made 14 picks. They have scored 1,490.42 points where the going rate comes to "
        "1,663.34, so they are 172.92 behind it. That is 10th of the 12 teams."
    )
    assert rate_line(summary(rated=12, points=1700.0, rank=1)) == (
        "Your team made 14 picks. The 12 with a going rate have scored 1,700.00 points where the "
        "going rate comes to 1,663.34, so they are 36.66 ahead of it. That is 1st of the 12 "
        "teams."
    )
    assert rate_line(summary(points=1663.34)).endswith(
        "where the going rate comes to 1,663.34, which is level with it. That is 10th of the "
        "12 teams."
    )


def test_one_rated_pick_is_spoken_of_as_one() -> None:
    assert rate_line(summary(rated=1, points=50.0, going_rate=38.0, rank=3, drafters=8)) == (
        "Your team made 14 picks. The one with a going rate has scored 50.00 points where the "
        "going rate is 38.00, so it is 12.00 ahead of it. That is 3rd of the 8 teams."
    )
    assert rate_line(summary(picks=1, rated=1, points=50.0, going_rate=38.0)).startswith(
        "Your team made 1 pick. It has scored 50.00 points where the going rate is 38.00, so it is "
    )


def test_picks_without_a_going_rate_or_a_league_to_be_placed_in() -> None:
    assert rate_line(summary(rated=0, rank=None)) == (
        "Your team made 14 picks. None has a going rate to be set against."
    )
    # A place among one drafter says nothing.
    assert rate_line(summary(rank=1, drafters=1)).endswith("so they are 172.92 behind it.")
    assert rate_line(summary(rank=None)).endswith("so they are 172.92 behind it.")


def test_a_team_that_made_no_pick() -> None:
    assert rate_line(summary(picks=0, rated=0, rank=None)) == "Your team made no pick."


def test_the_picks_a_team_traded_for_and_traded_away() -> None:
    own = graded()
    acquired = graded("Wire Wonder", traded_from="rival")
    away = graded("Last Man", traded_from="me")

    def line(picks: tuple[GradedPick, ...], traded_away: tuple[GradedPick, ...] = ()) -> str | None:
        return trades_line(DraftReview(draft(), picks, summary(), traded_away=traded_away))

    assert line((own, acquired), (away,)) == (
        "Your team made 1 of those picks with a pick it traded for, and traded 1 pick of its "
        "own away."
    )
    assert line((own, acquired, acquired), (away, away)) == (
        "Your team made 2 of those picks with picks it traded for, and traded 2 picks of its "
        "own away."
    )
    assert line((own, acquired)) == "Your team made 1 of those picks with a pick it traded for."
    assert line((own,), (away, away)) == "Your team traded 2 picks of its own away."
    assert line((own,)) is None


def test_a_pick_the_team_traded_for_is_marked_in_its_own_table() -> None:
    acquired = graded(traded_from="rival")

    assert label(graded()) == "1.05"
    assert label(graded(), mark_trades=True) == "1.05"
    assert label(acquired, mark_trades=True) == "1.05*"
    # Among the picks traded away every row is one, so none is marked.
    assert label(acquired) == "1.05"
    assert pick_row(acquired, mark_trades=True).startswith("  1.05*  Wade Receiver (WR)")
    assert pick_row(acquired).startswith("  1.05   Wade Receiver (WR)")


def test_how_the_picks_are_spread_around_the_going_rate() -> None:
    assert spread_line(summary()) == (
        "7 beat the going rate and 7 fell short of it. The best against it was Late Passer in "
        "round 14 (+58.29), and the worst Hurt Runner in round 2 (-145.11)."
    )
    # One rated pick is covered by the line before, and none has nothing to say.
    assert spread_line(summary(rated=1)) is None
    assert spread_line(summary(rated=0, best=None, worst=None)) is None


def test_the_picks_with_the_results_in_hand() -> None:
    board = "a player of the same position still on the board"

    assert hindsight_line(summary()) == (
        "With the results in hand, 3 of your 14 graded picks were the best left at their "
        f"position, and {board} outscored the other 11."
    )
    assert hindsight_line(summary(unbeaten=1)) == (
        "With the results in hand, 1 of your 14 graded picks was the best left at its "
        f"position, and {board} outscored the other 13."
    )
    assert hindsight_line(summary(unbeaten=0)) == (
        f"With the results in hand, {board} outscored each of your 14 graded picks."
    )
    assert hindsight_line(summary(unbeaten=14)) == (
        "With the results in hand, no player of the same position still on the board "
        "outscored any of your 14 graded picks."
    )
    assert hindsight_line(summary(graded=1, unbeaten=1)) == (
        "With the results in hand, no player of the same position still on the board "
        "outscored your graded pick."
    )
    assert hindsight_line(summary(graded=1, unbeaten=0)) == (
        f"With the results in hand, {board} outscored your graded pick."
    )
    assert hindsight_line(summary(graded=0, unbeaten=0)) is None


def test_a_draft_in_a_few_sentences() -> None:
    review = DraftReview(draft(), (graded(),), summary())

    lines = summary_lines(review)

    assert lines[0] == "A snake draft of 14 rounds and 12 teams."
    assert lines[1].startswith("Your team made 14 picks.")
    assert lines[2].startswith("7 beat the going rate")
    assert lines[3].startswith("With the results in hand,")
    assert len(lines) == 4
    # A league whose rosters carry over says what counts as still on the board.
    carried = DraftReview(draft(), (graded(),), summary(), carried_over=True)
    assert summary_lines(carried) == [*lines, CARRIED_OVER_NOTE]
    # With one rated pick there is no spread to give.
    assert len(summary_lines(DraftReview(draft(), (graded(),), summary(rated=1)))) == 3
    # The trades come straight after the picks they are about.
    traded = DraftReview(draft(), (graded(traded_from="rival"),), summary())
    assert summary_lines(traded)[2] == (
        "Your team made 1 of those picks with a pick it traded for."
    )


def test_a_draft_held_during_the_season_says_which_weeks_count() -> None:
    late = DraftReview(draft(), (graded(),), summary(), late_weeks=(4, 5, 6))
    last = DraftReview(draft(), (graded(),), summary(), late_weeks=(14,))

    assert late_line(late) == (
        "It ended after the season had begun, so its picks are graded on weeks 4 to 6 only."
    )
    assert late_line(last) == (
        "It ended after the season had begun, so its picks are graded on week 14 only."
    )
    assert late_line(DraftReview(draft(), (graded(),), summary())) is None
    # The line comes straight after the draft's description.
    assert summary_lines(late)[:2] == ["A snake draft of 14 rounds and 12 teams.", late_line(late)]


def test_a_draft_that_is_not_reviewed_says_why() -> None:
    review = DraftReview(draft(type="auction"), skipped=AUCTION)

    assert summary_lines(review) == ["An auction draft of 14 rounds and 12 teams.", AUCTION]


def test_the_best_player_still_on_the_board() -> None:
    player = Outcome("204", "Sore Catcher", "WR", 336.0, 14)

    assert describe_alternative(Alternative(player, 1, 2), 0) == "Sore Catcher 336.00, picked 1.02"
    assert describe_alternative(Alternative(player, 12, 11), 1) == (
        "Sore Catcher 336.00, picked 12.11, and 1 other scored more too"
    )
    assert describe_alternative(Alternative(player), 22) == (
        "Sore Catcher 336.00, not drafted, and 22 others scored more too"
    )


def test_a_pick_as_a_row_of_the_table() -> None:
    better = Alternative(Outcome("204", "Sore Catcher", "WR", 336.0, 14), 1, 2)
    start = "  1.05   Wade Receiver (WR)                "

    assert pick_row(graded(going_rate=249.67, outscored_by=2, best_available=better)) == (
        f"{start}   245.00     14      249.67       -4.67  "
        "Sore Catcher 336.00, picked 1.02, and 1 other scored more too"
    )
    # Too few players of his position were picked for a going rate.
    assert pick_row(graded()) == (
        f"{start}   245.00     14                          nobody scored more"
    )
    assert pick_row(graded(keeper=True)) == (
        f"{start}   245.00     14  kept from last season, so not picked from the board"
    )
    assert pick_row(graded("Detroit Lions", "DEF", None)) == (
        "  1.05   Detroit Lions (DEF)               no statistics for his position"
    )
    assert pick_row(graded("Unknown player 9", None, None)) == (
        "  1.05   Unknown player 9                  no statistics for his position"
    )
