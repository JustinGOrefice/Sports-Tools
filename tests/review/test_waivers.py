"""Adding a season's waiver moves up, on made-up players."""

from datetime import UTC, datetime

from sports_tools.review.draft import Outcome
from sports_tools.review.waivers import Dropped, Move, Pickup, summarize

MADE = datetime(2026, 10, 1, tzinfo=UTC)


def outcome(name: str, points: float, position: str = "RB", games: int = 4) -> Outcome:
    return Outcome(name.lower(), name, position, points, games)


def pickup(
    name: str,
    *,
    started: float = 0.0,
    since: float | None = None,
    outscored_by: int | None = None,
) -> Pickup:
    return Pickup(
        name.lower(),
        name,
        "RB",
        None if since is None else outcome(name, since),
        started=started,
        rostered=started,
        weeks_started=1 if started else 0,
        weeks_rostered=1 if started else 0,
        outscored_by=outscored_by,
    )


def dropped(name: str, since: float | None = None) -> Dropped:
    return Dropped(name.lower(), name, "RB", None if since is None else outcome(name, since))


def move(
    *adds: Pickup,
    drops: tuple[Dropped, ...] = (),
    weeks: tuple[int, ...] = (5, 6),
    kind: str = "waiver",
    bid: int | None = None,
    failed: bool = False,
) -> Move:
    return Move("1", kind, 4, MADE, weeks, adds, drops, bid=bid, failed=failed)


def test_a_pickup_is_unbeaten_only_when_nobody_available_outscored_him() -> None:
    assert pickup("Ace", outscored_by=0).unbeaten
    assert not pickup("Ace", outscored_by=2).unbeaten
    # Not known is not the same as unbeaten.
    assert not pickup("Ace").unbeaten


def test_a_move_knows_whether_it_was_a_claim() -> None:
    assert move().is_claim
    assert not move(kind="free_agent").is_claim


def test_the_summary_adds_the_moves_that_went_through_and_have_a_week_since() -> None:
    claim = move(
        pickup("Ace", started=20.0, since=30.0, outscored_by=0),
        drops=(dropped("Bob", 5.5),),
        bid=15,
    )
    free = move(
        pickup("Cal", started=8.0, since=12.0, outscored_by=3),
        pickup("Dan", since=None),
        kind="free_agent",
    )
    failed = move(pickup("Eve", since=99.0), drops=(dropped("Fay", 1.0),), bid=40, failed=True)
    ungraded = move(pickup("Gil", since=0.0), drops=(dropped("Hal"),), weeks=(), bid=5)

    summary = summarize([claim, free, failed, ungraded])

    assert (summary.moves, summary.adds, summary.drops) == (3, 4, 2)
    assert (summary.graded, summary.failed) == (2, 1)
    # The failed claim's bid was not spent; the ungraded move's was.
    assert summary.spent == 20
    assert summary.started == 28.0
    assert (summary.adds_since, summary.drops_since) == (42.0, 5.5)
    assert summary.since_margin == 36.5
    # Dan has no statistics, so he is not set against the free agents.
    assert (summary.compared, summary.unbeaten) == (2, 1)


def test_the_summary_of_no_moves() -> None:
    summary = summarize([])

    assert (summary.moves, summary.graded, summary.failed, summary.spent) == (0, 0, 0, 0)
    assert summary.since_margin == 0.0


def test_sums_are_rounded_to_the_two_places_a_score_has() -> None:
    moves = [
        move(pickup("Ace", started=0.1, since=0.1)),
        move(pickup("Bob", started=0.2, since=0.2), drops=(dropped("Cal", 0.3),)),
    ]

    summary = summarize(moves)

    assert summary.started == 0.3
    assert summary.since_margin == 0.0
