"""The review of the waiver moves as text, on made-up moves."""

from datetime import UTC, datetime

from sports_tools.review.draft import Outcome
from sports_tools.review.waiver_report import (
    HEADER,
    KEEPER_NOTE,
    NOTES,
    best_free_agent,
    drops_line,
    heading,
    hindsight_line,
    missed_line,
    move_lines,
    pickup_row,
    render_text,
    summary_lines,
    taken_by,
    title,
)
from sports_tools.review.waiver_review import NO_MOVES, TeamWaivers, WaiversReview
from sports_tools.review.waivers import Dropped, Move, Pickup, WaiversSummary
from sports_tools.sleeper.lineup import LeagueLineup, TeamLineup
from tests.review.builders import league

NAMES = {1: "your team", 2: "Rival Manager"}
MADE = datetime(2026, 10, 14, 12, tzinfo=UTC)

HOT_HAND = Outcome("207", "Hot Hand", "RB", 126.0, 9)
BACK = Pickup(
    "202",
    "Spare Back",
    "RB",
    Outcome("202", "Spare Back", "RB", 81.0, 9),
    started=72.0,
    rostered=81.0,
    weeks_started=8,
    weeks_rostered=9,
    outscored_by=1,
    best_available=HOT_HAND,
)
RESERVE = Pickup(
    "203",
    "Deep Reserve",
    "TE",
    Outcome("203", "Deep Reserve", "TE", 42.0, 12),
    started=14.0,
    rostered=42.0,
    weeks_started=4,
    weeks_rostered=12,
    outscored_by=0,
)
DEFENCE = Pickup(
    "DET", "Detroit Lions", "DEF", None, started=20.0, weeks_started=2, weeks_rostered=2
)
UNKNOWN_POOL = Pickup("1", "Someone", "WR", Outcome("1", "Someone", "WR", 5.0, 1))
RUNNER = Dropped("107", "Hurt Runner", "RB", Outcome("107", "Hurt Runner", "RB", 0.0, 12))
NOBODY = Dropped("DET", "Detroit Lions", "DEF", None)


def move(*adds: Pickup, **fields: object) -> Move:
    values: dict[str, object] = {
        "transaction_id": "1",
        "kind": "waiver",
        "week": 6,
        "made": MADE,
        "weeks": tuple(range(6, 15)),
        "adds": adds,
        "bid": 15,
    }
    return Move(**(values | fields))  # type: ignore[arg-type]


def test_the_title_names_the_season() -> None:
    assert title(WaiversReview(2026, [1], [])) == (
        "Review of your teams' waiver claims and free-agent moves in 2026"
    )


def test_the_heading_says_what_when_and_for_how_much() -> None:
    assert heading(move(), 1, NAMES) == "Week 6 waiver claim for $15, graded on weeks 6 to 14."
    assert heading(move(kind="free_agent", bid=None, weeks=(14,)), 1, NAMES) == (
        "Week 6 free-agent move, graded on week 14."
    )
    assert heading(move(week=None, bid=None), 1, NAMES) == "Waiver claim, graded on weeks 6 to 14."
    assert heading(move(weeks=()), 1, NAMES) == (
        "Week 6 waiver claim for $15. No week has finished since, so there is nothing to grade."
    )
    assert heading(move(weeks=(), out_after=5), 1, NAMES) == (
        "Week 6 waiver claim for $15. Your team was out of the league after week 5, so there is "
        "nothing to grade it on."
    )


def test_the_heading_of_a_failed_claim() -> None:
    failed = move(failed=True, bid=30, winning_bid=35, winner=2, notes="Another team bid more.")

    assert heading(failed, 1, NAMES) == (
        "Week 6 waiver claim for $30 that failed. Rival Manager's claim for $35 took him. "
        "Sleeper says: Another team bid more."
    )
    assert heading(move(failed=True, bid=30), 1, NAMES) == (
        "Week 6 waiver claim for $30 that failed."
    )
    assert heading(move(failed=True, bid=None, winning_bid=35), 1, NAMES) == (
        "Week 6 waiver claim that failed. A claim for $35 took him."
    )


def test_whose_claim_took_the_player() -> None:
    assert taken_by(move(failed=True, winning_bid=7, winner=1), 1, NAMES) == (
        "Your other claim for $7 took him."
    )
    assert taken_by(move(failed=True, winning_bid=7, winner=2), 1, NAMES) == (
        "Rival Manager's claim for $7 took him."
    )
    assert taken_by(move(failed=True, winning_bid=7, winner=9), 1, NAMES) == (
        "Team 9's claim for $7 took him."
    )
    assert taken_by(move(failed=True), 1, NAMES) is None


def test_the_best_free_agent_since() -> None:
    assert best_free_agent(BACK) == "Hot Hand 126.00"
    two_more = Pickup("2", "Two", "RB", BACK.since, outscored_by=3, best_available=HOT_HAND)
    assert best_free_agent(two_more) == "Hot Hand 126.00, and 2 others scored more too"
    assert best_free_agent(RESERVE) == "nobody scored more"
    assert best_free_agent(DEFENCE) == "no statistics for his position"
    assert best_free_agent(UNKNOWN_POOL) == "the free agents of that week are not known"


def test_a_pickup_as_a_row_of_the_table() -> None:
    assert pickup_row(BACK) == (
        "      Spare Back (RB)                             72.00         8 of 9           81.00"
        "  Hot Hand 126.00"
    )
    assert pickup_row(DEFENCE) == (
        "      Detroit Lions (DEF)                         20.00         2 of 2                "
        "  no statistics for his position"
    )


def test_what_a_failed_claim_missed() -> None:
    catcher = Pickup("204", "Sore Catcher", "WR", Outcome("204", "Sore Catcher", "WR", 144.0, 6))

    assert missed_line(move(catcher, failed=True)) == "Sore Catcher (WR) scored 144.00 since."
    assert missed_line(move(catcher, DEFENCE, failed=True)) == (
        "Sore Catcher (WR) scored 144.00 since."
    )
    assert missed_line(move(DEFENCE, failed=True)) is None
    assert missed_line(move(catcher, failed=True, weeks=())) is None


def test_the_players_dropped() -> None:
    assert drops_line(move(drops=(RUNNER,))) == (
        "You dropped Hurt Runner (RB), who scored 0.00 since."
    )
    assert drops_line(move(drops=(RUNNER, NOBODY), failed=True)) == (
        "You would have dropped Hurt Runner (RB), who scored 0.00 since and Detroit Lions (DEF)."
    )
    assert drops_line(move(drops=(RUNNER,), weeks=())) == "You dropped Hurt Runner (RB)."
    assert drops_line(move()) is None


def test_a_move_as_lines() -> None:
    assert move_lines(move(BACK, drops=(RUNNER,)), 1, NAMES) == [
        "  Week 6 waiver claim for $15, graded on weeks 6 to 14.",
        HEADER,
        pickup_row(BACK),
        "    You dropped Hurt Runner (RB), who scored 0.00 since.",
    ]
    assert move_lines(move(BACK, drops=()), 1, NAMES) == [
        "  Week 6 waiver claim for $15, graded on weeks 6 to 14.",
        HEADER,
        pickup_row(BACK),
    ]
    # A drop alone, to open a roster spot.
    assert move_lines(move(drops=(RUNNER,), kind="free_agent", bid=None), 1, NAMES) == [
        "  Week 6 free-agent move, graded on weeks 6 to 14.",
        "    You dropped Hurt Runner (RB), who scored 0.00 since.",
    ]


def test_a_failed_claim_as_lines() -> None:
    catcher = Pickup("204", "Sore Catcher", "WR", Outcome("204", "Sore Catcher", "WR", 144.0, 6))
    failed = move(catcher, failed=True, bid=30, winning_bid=35, winner=2, drops=(RUNNER,))

    assert move_lines(failed, 1, NAMES) == [
        "  Week 6 waiver claim for $30 that failed. Rival Manager's claim for $35 took him.",
        "    Sore Catcher (WR) scored 144.00 since.",
        "    You would have dropped Hurt Runner (RB), who scored 0.00 since.",
    ]


def summary(**fields: object) -> WaiversSummary:
    values: dict[str, object] = {
        "moves": 2,
        "adds": 2,
        "drops": 1,
        "graded": 2,
        "failed": 1,
        "spent": 15,
        "started": 86.0,
        "adds_since": 123.0,
        "drops_since": 0.0,
        "compared": 2,
        "unbeaten": 1,
    }
    return WaiversSummary(**(values | fields))  # type: ignore[arg-type]


def test_a_leagues_moves_in_a_few_sentences() -> None:
    assert summary_lines(summary()) == [
        (
            "Your team made 2 moves that went through, picking up 2 players and dropping 1, for "
            "$15 of waiver budget. 1 claim failed."
        ),
        (
            "The players you picked up scored 86.00 points in your lineup. Since the moves, "
            "wherever they played, the players you picked up scored 123.00 and the players you "
            "dropped 0.00: +123.00 to you."
        ),
        (
            "With the results in hand, 1 of your 2 graded pickups was the best free agent at his "
            "position, and a free agent of the same position outscored the other 1."
        ),
    ]
    assert summary_lines(
        summary(moves=1, adds=1, failed=0, spent=0, adds_since=5.0, drops_since=5.0, compared=0)
    ) == [
        "Your team made 1 move that went through, picking up 1 player and dropping 1.",
        (
            "The players you picked up scored 86.00 points in your lineup. Since the moves, "
            "wherever they played, the players you picked up scored 5.00 and the players you "
            "dropped 5.00, which is level."
        ),
    ]
    assert summary_lines(summary(adds_since=1.0, drops_since=9.5, compared=0))[1].endswith(
        "scored 1.00 and the players you dropped 9.50: -8.50 against you."
    )


def test_moves_with_nothing_to_grade() -> None:
    assert summary_lines(summary(moves=0, adds=0, drops=0, graded=0, spent=0, failed=2)) == [
        "No move of your team's went through. 2 claims failed."
    ]
    assert summary_lines(summary(graded=0, failed=0)) == [
        (
            "Your team made 2 moves that went through, picking up 2 players and dropping 1, for "
            "$15 of waiver budget."
        ),
        "No week has finished since any of them, so there is nothing to grade.",
    ]
    assert summary_lines(summary(graded=0, failed=0, spent=0), out_after=4)[1] == (
        "Your team was out of the league after week 4, so there is nothing to grade them on."
    )


def test_the_pickups_with_the_results_in_hand() -> None:
    assert hindsight_line(1, 1) == (
        "With the results in hand, your graded pickup was the best free agent at his position."
    )
    assert hindsight_line(1, 0) == (
        "With the results in hand, your graded pickup was not the best free agent at his position."
    )
    assert hindsight_line(3, 3) == (
        "With the results in hand, each of your 3 graded pickups was the best free agent at "
        "his position."
    )
    assert hindsight_line(3, 0) == (
        "With the results in hand, a free agent of the same position outscored each of your 3 "
        "graded pickups."
    )
    assert hindsight_line(3, 2) == (
        "With the results in hand, 2 of your 3 graded pickups were the best free agent at "
        "their position, and a free agent of the same position outscored the other 1."
    )


def entry(**settings: int) -> LeagueLineup:
    lineup = TeamLineup("Synthetic Squad", 8, 5, 1, (), (), (), ())
    return LeagueLineup(league("QB", "RB", "WR", **settings), lineup)


def test_the_whole_report() -> None:
    mine = TeamWaivers(entry(), 1, (move(BACK),), NAMES, summary())
    none = TeamWaivers(entry(), 1, skipped=NO_MOVES)
    report = WaiversReview(2026, list(range(1, 15)), [mine, none])

    text = render_text(report)

    assert text.startswith(
        "Review of your teams' waiver claims and free-agent moves in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Your team made 2 moves that went through"
    )
    assert "\n\n  Week 6 waiver claim for $15, graded on weeks 6 to 14.\n" in text
    assert f"\n\nSynthetic League (2026): Synthetic Squad\n  {NO_MOVES}\n" in text
    attribution = (
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )
    assert text.endswith("\n".join((*NOTES, attribution)))
    assert KEEPER_NOTE not in text


def test_a_team_the_league_put_out_says_so() -> None:
    mine = TeamWaivers(entry(), 1, (move(BACK),), NAMES, summary(), out_after=7)

    text = render_text(WaiversReview(2026, list(range(1, 15)), [mine]))

    assert (
        "\n  Sleeper shows your team without players from week 8 on, so nothing after week 7 "
        "is graded.\n\n  Week 6 waiver claim"
    ) in text


def test_a_keeper_league_gets_its_note() -> None:
    mine = TeamWaivers(entry(type=2), 1, (move(BACK),), NAMES, summary())

    text = render_text(WaiversReview(2026, [1], [mine]))

    assert text.count(f"\n\n  {KEEPER_NOTE}\n") == 1


def test_a_team_without_a_league_entry_shows_only_why() -> None:
    skipped = TeamWaivers(LeagueLineup(league("QB"), None), skipped="You have no team here.")

    text = render_text(WaiversReview(2026, [1], [skipped]))

    assert "Synthetic League (2026)\n  You have no team here.\n" in text
