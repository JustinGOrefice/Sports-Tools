"""Made-up leagues for a past week, and the start/sit calls the lineup engine makes in them.

The owner's real rosters from past weeks are not available, and would be real league data
if they were. So each replayed week is dealt into made-up teams: the best-projected players
at each position, as many as a league of that shape would roster, shared out at random.
The lineup engine then picks each team's starters exactly as `sports-tools start-sit` does,
and each call's confidence is graded against what the two players went on to score.
"""

import math
import random
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from sports_tools.backtest.models import GradedCall, GradedPlayer, WeekReplay
from sports_tools.lineup.advice import advise
from sports_tools.projections.models import POSITIONS
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup
from sports_tools.sleeper.models import RosterSlots

# The lineup shape when no league is named.
DEFAULT_SLOTS = RosterSlots(("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K"), bench=6)
DEFAULT_TEAMS = 12
# How many made-up leagues each week is dealt into.
DEFAULT_LEAGUES = 5
DEFAULT_SEED = 1

# The positions bench spots go to, in turn, among the positions the league starts.
BENCH_ORDER = ("RB", "WR", "RB", "WR", "QB", "TE")

# No replayed player has a kickoff time, so nobody is locked whatever the time is.
_NOW = datetime(2000, 1, 1, tzinfo=UTC)


def playable_slots(slots: RosterSlots) -> tuple[str, ...]:
    """The starting slots a projected position can fill, which leaves out team defences."""
    return tuple(
        slot for slot in slots.starting if RosterSlots.eligible_positions(slot) & set(POSITIONS)
    )


def _flex_position(eligible: frozenset[str], counts: dict[str, int]) -> str:
    """The position a made-up team rosters one more of for a slot that takes several."""
    if "QB" in eligible:
        return "QB"
    backs = [position for position in ("RB", "WR") if position in eligible]
    if backs:
        return min(backs, key=lambda position: counts[position])
    return next(position for position in POSITIONS if position in eligible)


def roster_counts(slots: RosterSlots) -> dict[str, int]:
    """How many players of each position a made-up team holds in a league of this shape.

    One for each slot of that position, one for each flex slot (a quarterback for a
    superflex, otherwise a running back or a receiver), and the bench spots shared out in
    `BENCH_ORDER`.
    """
    counts = dict.fromkeys(POSITIONS, 0)
    flexes = []
    for slot in playable_slots(slots):
        if slot in counts:
            counts[slot] += 1
        else:
            flexes.append(RosterSlots.eligible_positions(slot))
    for eligible in flexes:
        counts[_flex_position(eligible, counts)] += 1
    benched = [position for position in BENCH_ORDER if counts[position]]
    for spot in range(slots.bench if benched else 0):
        counts[benched[spot % len(benched)]] += 1
    return {position: count for position, count in counts.items() if count}


def deal(
    players: Iterable[GradedPlayer], slots: RosterSlots, teams: int, rng: random.Random
) -> list[list[GradedPlayer]]:
    """Share the best-projected players at each position out at random between the teams."""
    everyone = list(players)
    rosters: list[list[GradedPlayer]] = [[] for _ in range(teams)]
    for position, count in roster_counts(slots).items():
        ranked = sorted(
            (player for player in everyone if player.position == position),
            key=lambda player: (-player.projected, player.player_id),
        )
        pool = ranked[: teams * count]
        rng.shuffle(pool)
        for index, player in enumerate(pool):
            rosters[index % teams].append(player)
    return rosters


def _outcome(starter: float, alternative: float) -> float:
    if starter == alternative:
        return 0.5
    return float(starter > alternative)


def team_calls(roster: Sequence[GradedPlayer], slots: RosterSlots) -> list[GradedCall]:
    """The calls the lineup engine makes for one made-up team, each with its result.

    Only a call with a confidence is graded: a starter with nobody to come in for him has
    none.
    """
    by_id = {player.player_id: player for player in roster}
    lineup = TeamLineup(
        team_name="",
        wins=0,
        losses=0,
        ties=0,
        # Every slot starts empty, so the engine chooses the whole lineup.
        starters=tuple(LineupSlot(slot, None) for slot in playable_slots(slots)),
        bench=tuple(
            LineupPlayer(player.player_id, player.player_id, player.position, player.team)
            for player in roster
        ),
        reserve=(),
        taxi=(),
    )
    outlooks = {
        player.player_id: PlayerOutlook(
            player.player_id,
            player.player_id,
            player.position,
            player.team,
            points=player.projected,
            spread=player.spread,
            opponent=player.opponent,
            games=player.games,
        )
        for player in roster
    }
    calls = []
    for call in advise(lineup, outlooks, _NOW).calls:
        if call.player is None or call.alternative is None or call.confidence is None:
            continue
        starter, other = by_id[call.player.player_id], by_id[call.alternative.player_id]
        calls.append(
            GradedCall(
                season=starter.season,
                week=starter.week,
                slot=call.slot,
                position=starter.position,
                confidence=call.confidence,
                gap=starter.projected - other.projected,
                spread=math.hypot(starter.spread, other.spread),
                outcome=_outcome(starter.actual, other.actual),
                same_game=starter.same_game(other),
            )
        )
    return calls


def grade(
    weeks: Iterable[WeekReplay],
    slots: RosterSlots = DEFAULT_SLOTS,
    *,
    teams: int = DEFAULT_TEAMS,
    leagues: int = DEFAULT_LEAGUES,
    seed: int = DEFAULT_SEED,
) -> list[GradedCall]:
    """Every call made across `leagues` made-up leagues of `teams` teams, in each week.

    The same seed deals the same leagues, whichever other weeks are replayed with them.
    """
    calls = []
    for week in weeks:
        for league in range(leagues):
            # Not for security: the seed only makes the made-up leagues repeatable.
            rng = random.Random(f"{seed}:{week.season}:{week.week}:{league}")  # noqa: S311
            for roster in deal(week.players, slots, teams, rng):
                calls += team_calls(roster, slots)
    return calls
