"""Made-up players and teams for the lineup tests. Nothing here is real league data."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sports_tools.lineup.advice import Advice, advise
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup

KICKOFF = datetime(2026, 12, 20, 18, tzinfo=UTC)
BEFORE = KICKOFF - timedelta(days=2)
AFTER = KICKOFF + timedelta(minutes=1)

Starters = Sequence[tuple[str, PlayerOutlook | None]]


def player(name: str, position: str | None, points: float | None, **fields: Any) -> PlayerOutlook:
    """A made-up player whose id is his name, projected from ten games with a spread of 5."""
    values: dict[str, Any] = {
        "team": "KC",
        "spread": None if points is None else 5.0,
        "kickoff": KICKOFF,
        "games": 10,
    }
    return PlayerOutlook(name, name, position, points=points, **(values | fields))


def team_lineup(
    starters: Starters, bench: Sequence[PlayerOutlook] = (), team_name: str = "Synthetic Squad"
) -> TeamLineup:
    def listed(item: PlayerOutlook) -> LineupPlayer:
        return LineupPlayer(item.player_id, item.name, item.position, item.team, item.injury_status)

    return TeamLineup(
        team_name=team_name,
        wins=0,
        losses=0,
        ties=0,
        starters=tuple(LineupSlot(slot, listed(item) if item else None) for slot, item in starters),
        bench=tuple(listed(item) for item in bench),
        reserve=(),
        taxi=(),
    )


def recommend(
    starters: Starters, bench: Sequence[PlayerOutlook] = (), now: datetime = BEFORE
) -> Advice:
    everyone = [*(item for _, item in starters if item is not None), *bench]
    outlooks = {item.player_id: item for item in everyone}
    return advise(team_lineup(starters, bench), outlooks, now)
