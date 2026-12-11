"""Made-up trades for the review tests. Nothing here is real league data."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from tests.fakes import LEAGUE_ID, FakeSleeper
from tests.review.builders import draft_sleeper, set_draft, traded_picks_json

# When the synthetic draft's last pick was made.
DRAFT_ENDED = datetime(2026, 9, 1, 1, tzinfo=UTC)

# The pick swap goes through before the draft, and the players' trade on the Tuesday after
# week 10's games.
SWAP_MADE = datetime(2026, 8, 20, 12, tzinfo=UTC)
TRADE_MADE = datetime(2026, 11, 17, 12, tzinfo=UTC)

SWAP_ID = "600000000000000001"
TRADE_ID = "600000000000000002"


def millis(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def transactions_path(week: int) -> str:
    return f"/league/{LEAGUE_ID}/transactions/{week}"


def transaction_json(transaction_id: str, week: int, **fields: Any) -> dict[str, Any]:
    """A completed trade between the test manager's roster and the rival's, in Sleeper's format."""
    transaction: dict[str, Any] = {
        "type": "trade",
        "transaction_id": transaction_id,
        "status": "complete",
        "status_updated": None,
        "created": None,
        "settings": None,
        "roster_ids": [1, 2],
        "metadata": None,
        "leg": week,
        "adds": None,
        "drops": None,
        "draft_picks": [],
        "creator": "900000000000000001",
        "consenter_ids": [1, 2],
        "waiver_budget": [],
    }
    return transaction | fields


def traded_pick(
    season: str, round_number: int, first: int, before: int, after: int
) -> dict[str, Any]:
    return {
        "season": season,
        "round": round_number,
        "roster_id": first,
        "previous_owner_id": before,
        "owner_id": after,
    }


def swap_json(**overrides: Any) -> dict[str, Any]:
    """Before the draft, the rival's round 3 pick for the test manager's round 5 pick."""
    swap = transaction_json(
        SWAP_ID,
        1,
        status_updated=millis(SWAP_MADE),
        draft_picks=[traded_pick("2026", 3, 2, 2, 1), traded_pick("2026", 5, 1, 1, 2)],
    )
    return swap | overrides


def trade_json(**overrides: Any) -> dict[str, Any]:
    """In week 10, Flex Option (108) for Tad Ender (106), with more besides.

    The test manager releases Hurt Runner (107) to make room, gets the rival's 2027 round 2
    pick and sends him $10 of waiver budget.
    """
    trade = transaction_json(
        TRADE_ID,
        10,
        status_updated=millis(TRADE_MADE),
        adds={"108": 1, "106": 2},
        drops={"108": 2, "106": 1, "107": 1},
        draft_picks=[traded_pick("2027", 2, 2, 2, 1)],
        waiver_budget=[{"sender": 1, "receiver": 2, "amount": 10}],
    )
    return trade | overrides


def team_week(
    roster_id: int, starters: Sequence[str], bench: Mapping[str, float], scored: Mapping[str, float]
) -> dict[str, Any]:
    """One team's side of a week: `scored` gives the starters' points."""
    points = {**scored, **bench}
    return {
        "roster_id": roster_id,
        "matchup_id": 1,
        "starters": list(starters),
        "players": list(points),
        "starters_points": [scored[player_id] for player_id in starters],
        "players_points": points,
        "points": round(sum(scored.values()), 2),
        "custom_points": None,
    }


def trade_weeks(week: int) -> list[dict[str, Any]]:
    """Both teams' sides of a week.

    Flex Option scores 10 each week, Tad Ender 8, Hurt Runner 5, Wire Wonder (201) 12 and
    Last Man (109) 2. Until the trade the test manager starts Tad Ender, and the rival Flex
    Option. After it the test manager starts Flex Option in weeks 11 to 13 and benches him
    in week 14, and the rival starts Tad Ender in weeks 11 and 12 only. The test manager
    starts Wire Wonder in weeks 1 and 2, and the rival starts Last Man every week.
    """
    before = week <= 10
    mine_started = {"106": 8.0} if before else ({"108": 10.0} if week <= 13 else {})
    mine_bench = {"107": 5.0} if before else ({"108": 10.0} if week == 14 else {})
    if week <= 2:
        mine_started["201"] = 12.0
    else:
        mine_bench["201"] = 12.0
    theirs_started = {"108": 10.0, "109": 2.0} if before else {"109": 2.0}
    theirs_bench: dict[str, float] = {}
    if not before:
        (theirs_started if week <= 12 else theirs_bench)["106"] = 8.0
    return [
        team_week(1, list(mine_started), mine_bench, mine_started),
        team_week(2, list(theirs_started), theirs_bench, theirs_started),
    ]


def trade_sleeper() -> FakeSleeper:
    """The draft tests' fake Sleeper, with the two trades and fourteen weeks of lineups.

    The draft follows the pick swap: the test manager makes the rival's round 3 pick, on
    Wire Wonder, and the rival makes the test manager's round 5 pick, on Last Man.

    Other transactions are listed too, which the review leaves out: a waiver claim, a
    trade that failed, a trade between two other teams, and the week 10 trade listed again
    in week 11.
    """
    fake = draft_sleeper()
    set_draft(fake, last_picked=millis(DRAFT_ENDED))
    fake.routes[f"/draft/{fake.routes[f'/league/{LEAGUE_ID}/drafts'][0]['draft_id']}/picks"] = (
        traded_picks_json()
    )
    for week in range(1, 15):
        fake.routes[transactions_path(week)] = []
        fake.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = trade_weeks(week)
    fake.routes[transactions_path(1)] = [
        swap_json(),
        transaction_json("600000000000000003", 1, type="waiver", adds={"110": 1}),
    ]
    fake.routes[transactions_path(10)] = [
        transaction_json("600000000000000004", 10, status="failed", adds={"101": 2}),
        trade_json(),
        transaction_json("600000000000000005", 10, roster_ids=[2, 3], adds={"202": 3}),
    ]
    fake.routes[transactions_path(11)] = [trade_json()]
    return fake
