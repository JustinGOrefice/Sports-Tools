"""A league's transactions, read from Sleeper week by week.

Sleeper's documented transactions call answers for one week of a league with every trade,
waiver claim and free-agent move. The reviews of the trades and the waiver moves both read
it, from the first week to the last finished one.
"""

from collections.abc import Mapping, Sequence

from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.models import League, Transaction


def _order(transaction: Transaction) -> tuple[float, int]:
    made = transaction.made
    return (made.timestamp() if made else 0.0, transaction.leg or 0)


def league_transactions(
    client: SleeperClient, league: League, weeks: Sequence[int]
) -> dict[int, list[Transaction]]:
    """Every transaction of the league, by the week Sleeper lists it under.

    The weeks read run from week 1 to the last week given. A transaction listed under
    more than one week is kept under the first.
    """
    seen: set[str] = set()
    listed: dict[int, list[Transaction]] = {}
    for week in range(1, max(weeks, default=0) + 1):
        kept = []
        for transaction in client.transactions(league.league_id, week):
            if transaction.transaction_id not in seen:
                seen.add(transaction.transaction_id)
                kept.append(transaction)
        listed[week] = kept
    return listed


def owner_transactions(
    client: SleeperClient, league: League, roster_id: int, weeks: Sequence[int]
) -> list[Transaction]:
    """The transactions the owner's roster was in, in the order they went through."""
    listed = league_transactions(client, league, weeks)
    return involving(listed, roster_id)


def let_go(
    listed: Mapping[int, Sequence[Transaction]],
    player_id: str,
    roster_id: int,
    after: Transaction,
) -> int | None:
    """The week a roster next dropped or traded a player away, after a transaction.

    None when it kept him through the weeks read. A team's lineup credit for a player it
    acquired stops there, so that getting him back later does not count the weeks twice.
    """
    since = _order(after)
    for transaction in involving(listed, roster_id):
        if (
            _order(transaction) > since
            and transaction.is_complete
            and transaction.leg is not None
            and transaction.drops.get(player_id) == roster_id
        ):
            return transaction.leg
    return None


def involving(listed: Mapping[int, Sequence[Transaction]], roster_id: int) -> list[Transaction]:
    """The transactions a roster was in, in the order they went through."""
    found = [
        transaction
        for transactions in listed.values()
        for transaction in transactions
        if roster_id in transaction.roster_ids
    ]
    return sorted(found, key=_order)
