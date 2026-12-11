"""Made-up waiver claims and free-agent moves for the review tests. Nothing here is real."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sports_tools.projections.models import Dataset
from tests.fakes import LEAGUE_ID, RIVAL_ID, FakeSleeper, log
from tests.review.trade_builders import millis, transaction_json, transactions_path
from tests.waivers.builders import waiver_dataset, waiver_sleeper

# Each move goes through on the Wednesday before its week's games. Week 1 kicks off on
# Sunday 2026-09-13 in the standard dataset.
CLAIM_MADE = datetime(2026, 9, 23, 12, tzinfo=UTC)
MOVE_MADE = datetime(2026, 10, 14, 12, tzinfo=UTC)
FAILED_MADE = datetime(2026, 11, 4, 12, tzinfo=UTC)

CLAIM_ID = "610000000000000001"
MOVE_ID = "610000000000000002"
FAILED_ID = "610000000000000003"
RIVAL_CLAIM_ID = "610000000000000004"

# What each player scores a week in the lineups below.
POINTS = {
    "101": 18.0,
    "102": 5.0,
    "103": 17.0,
    "105": 14.0,
    "106": 8.0,
    "107": 0.0,
    "108": 10.0,
    "109": 2.0,
    "201": 12.0,
    "202": 9.0,
    "203": 3.5,
    "204": 24.0,
}


def claim_json(**overrides: Any) -> dict[str, Any]:
    """Week 3: a $15 claim on Deep Reserve (203), dropping Hurt Runner (107)."""
    claim = transaction_json(
        CLAIM_ID,
        3,
        type="waiver",
        status_updated=millis(CLAIM_MADE),
        roster_ids=[1],
        consenter_ids=[1],
        settings={"waiver_bid": 15, "seq": 1},
        adds={"203": 1},
        drops={"107": 1},
    )
    return claim | overrides


def move_json(**overrides: Any) -> dict[str, Any]:
    """Week 6: Spare Back (202) picked up as a free agent, with nobody dropped."""
    move = transaction_json(
        MOVE_ID,
        6,
        type="free_agent",
        status_updated=millis(MOVE_MADE),
        roster_ids=[1],
        consenter_ids=[1],
        adds={"202": 1},
    )
    return move | overrides


def failed_json(**overrides: Any) -> dict[str, Any]:
    """Week 9: a $30 claim on Sore Catcher (204) that failed, and would have dropped 108."""
    failed = transaction_json(
        FAILED_ID,
        9,
        type="waiver",
        status="failed",
        status_updated=millis(FAILED_MADE),
        roster_ids=[1],
        consenter_ids=[1],
        settings={"waiver_bid": 30},
        metadata={"notes": "Another team bid more."},
        adds={"204": 1},
        drops={"108": 1},
    )
    return failed | overrides


def rival_claim_json(**overrides: Any) -> dict[str, Any]:
    """Week 9: the rival's $35 claim on Sore Catcher, which took him."""
    claim = transaction_json(
        RIVAL_CLAIM_ID,
        9,
        type="waiver",
        status_updated=millis(FAILED_MADE),
        roster_ids=[2],
        consenter_ids=[2],
        creator=RIVAL_ID,
        settings={"waiver_bid": 35},
        adds={"204": 2},
    )
    return claim | overrides


def side_json(roster_id: int, starters: Sequence[str], players: Sequence[str]) -> dict[str, Any]:
    return {
        "roster_id": roster_id,
        "matchup_id": 1,
        "starters": list(starters),
        "players": list(players),
        "starters_points": [POINTS[player_id] for player_id in starters],
        "players_points": {player_id: POINTS[player_id] for player_id in players},
        "points": round(sum(POINTS[player_id] for player_id in starters), 2),
        "custom_points": None,
    }


def move_weeks(week: int) -> list[dict[str, Any]]:
    """Both teams' sides of a week, with the rosters as the moves leave them.

    The test manager starts Deep Reserve in weeks 3 to 6 and Spare Back from week 7, and
    Flex Option (108) in the other weeks. Hurt Runner is on the roster until week 2. The
    rival has Sore Catcher from week 9 and starts him.
    """
    mine = ["101", "102", "103", "105", "106", "108"]
    if week < 3:
        mine.append("107")
    else:
        mine.append("203")
    if week >= 6:
        mine.append("202")
    if week < 3:
        flex = "108"
    elif week <= 6:
        flex = "203"
    else:
        flex = "202"
    theirs = ["109", "201"]
    if week >= 9:
        theirs.append("204")
    return [
        side_json(1, ["101", "102", "103", flex, "105"], mine),
        side_json(2, theirs, theirs),
    ]


def waiver_moves_sleeper() -> FakeSleeper:
    """The waiver tests' fake Sleeper, with the test manager's moves and fourteen weeks.

    Other transactions are listed too, which the review leaves out: a trade, and a
    free-agent move of the rival's. Hot Hand (207) is a running back nobody has.
    """
    fake = waiver_sleeper()
    fake.routes["/players/nfl"]["207"] = {
        "player_id": "207",
        "first_name": "Hot",
        "last_name": "Hand",
        "full_name": "Hot Hand",
        "position": "RB",
        "team": "NYJ",
    }
    for week in range(1, 15):
        fake.routes[transactions_path(week)] = []
        fake.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = move_weeks(week)
    fake.routes[transactions_path(3)] = [
        claim_json(),
        transaction_json(
            "610000000000000005", 3, adds={"109": 1, "106": 2}, drops={"109": 2, "106": 1}
        ),
    ]
    fake.routes[transactions_path(6)] = [
        move_json(),
        transaction_json(
            "610000000000000006",
            6,
            type="free_agent",
            roster_ids=[2],
            adds={"205": 2},
            creator=RIVAL_ID,
        ),
    ]
    fake.routes[transactions_path(9)] = [rival_claim_json(), failed_json()]
    return fake


def waiver_moves_dataset() -> Dataset:
    """The waiver tests' dataset, with games behind Hot Hand (207)."""
    base = waiver_dataset()
    logs = {**base.logs, "207": [log(w, "NYJ", "SEA", rec=8.0, rec_yd=60.0) for w in range(1, 15)]}
    return Dataset(logs, {**base.positions, "207": "RB"}, base.schedule)
