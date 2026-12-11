"""The recommended lineup for one team in one week, with a confidence and reasons for each call.

The lineup that maximizes expected points is chosen from the players who can still be
moved: the current starters and the bench. Players on the reserve and taxi lists are left
out, because starting one takes a roster move first.

Four things limit the choice:

- A player whose game has kicked off is locked where he is, in the lineup or on the bench.
- A player ruled out by his injury status, or on a bye, is not started.
- A starter without a projection is left where the owner has him, because there is nothing
  to compare him with. A bench player without one only fills a slot that would be empty.
- A player listed as questionable stays eligible at his full projection, with a warning.

The confidence in a call is the probability that the starter outscores the best
alternative: the player who would come into the lineup if the starter were taken out.
Two players in the same game are linked by `SAME_GAME_LINK`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from sports_tools.lineup.confidence import SAME_GAME_LINK, chance_to_outscore, is_coin_flip
from sports_tools.lineup.optimizer import Option, best_lineup
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LineupPlayer, TeamLineup
from sports_tools.sleeper.models import RosterSlots

# Sleeper's injury statuses for a player who will not play, compared without case.
# "Doubtful" is included because players listed as doubtful very rarely play.
RULED_OUT = frozenset({"out", "doubtful", "ir", "pup", "sus", "cov", "na", "dnr"})

# A projection resting on fewer past games than this is called out as uncertain.
THIN_HISTORY = 4

# Added to a bench player's points to find the starter he would replace. Larger than any
# real lineup's total, so the best lineup that includes him is found.
_FORCE = 10_000.0


class Status(StrEnum):
    AVAILABLE = "available"
    STARTED = "started"
    OUT = "out"
    BYE = "bye"
    UNPROJECTED = "unprojected"


@dataclass(frozen=True)
class Candidate:
    """A player who starts now or sits on the bench, and whether he can be moved."""

    outlook: PlayerOutlook
    status: Status
    # The index of the slot he starts in now. None on the bench.
    slot: int | None = None

    @property
    def player_id(self) -> str:
        return self.outlook.player_id

    @property
    def name(self) -> str:
        return self.outlook.name

    @property
    def expected(self) -> float:
        """The points he is expected to add to a lineup he starts in."""
        if self.outlook.bye or is_ruled_out(self.outlook):
            return 0.0
        return self.outlook.points or 0.0


@dataclass(frozen=True)
class Call:
    """Who to start in one slot."""

    slot: str
    # None when nobody available can fill the slot.
    player: PlayerOutlook | None
    status: Status | None
    # Who is in the slot now.
    was: PlayerOutlook | None
    # The player who would come into the lineup if the starter were taken out.
    alternative: PlayerOutlook | None
    # The probability the starter outscores the alternative. None without both projections.
    confidence: float | None
    reasons: tuple[str, ...]

    @property
    def changed(self) -> bool:
        now = self.player.player_id if self.player else None
        before = self.was.player_id if self.was else None
        return now != before

    @property
    def coin_flip(self) -> bool:
        return self.confidence is not None and is_coin_flip(self.confidence)


@dataclass(frozen=True)
class BenchCall:
    """Why a player sits."""

    player: PlayerOutlook
    status: Status
    # The starter he would replace if he were started, and the slot that starter is in.
    instead_of: PlayerOutlook | None
    slot: str | None
    # The probability he outscores that starter.
    chance: float | None
    reasons: tuple[str, ...]

    @property
    def coin_flip(self) -> bool:
        return self.chance is not None and is_coin_flip(self.chance)


@dataclass(frozen=True)
class Change:
    """A player to bring in, the player he replaces, or both."""

    slot: str
    # None when a starter comes out and nobody can replace him.
    start: PlayerOutlook | None
    # None when the player coming in fills a slot that is empty now.
    sit: PlayerOutlook | None
    # The expected points the change adds.
    gain: float


@dataclass(frozen=True)
class Move:
    """A starter who stays in the lineup but changes slot, to make room for a change."""

    player: PlayerOutlook
    from_slot: str
    to_slot: str


@dataclass(frozen=True)
class Advice:
    calls: tuple[Call, ...]
    bench: tuple[BenchCall, ...]
    changes: tuple[Change, ...]
    moves: tuple[Move, ...]
    # The expected points of the lineup as it is now, and as recommended.
    current_points: float
    recommended_points: float

    @property
    def gain(self) -> float:
        return self.recommended_points - self.current_points


def is_ruled_out(outlook: PlayerOutlook) -> bool:
    return (outlook.injury_status or "").casefold() in RULED_OUT


def classify(outlook: PlayerOutlook, now: datetime) -> Status:
    """Whether a player can be moved and started. `now` must carry a time zone."""
    if outlook.kickoff is not None and outlook.kickoff <= now:
        return Status.STARTED
    if is_ruled_out(outlook):
        return Status.OUT
    if outlook.bye:
        return Status.BYE
    if outlook.points is None or outlook.spread is None:
        return Status.UNPROJECTED
    return Status.AVAILABLE


def advise(lineup: TeamLineup, outlooks: Mapping[str, PlayerOutlook], now: datetime) -> Advice:
    """The recommended lineup for a team, given each player's outlook for the week."""
    plan = _Plan(lineup, outlooks, now)
    return Advice(
        calls=plan.calls(),
        bench=plan.bench_calls(),
        changes=plan.changes(),
        moves=plan.moves(),
        current_points=sum(candidate.expected for candidate in plan.current.values()),
        recommended_points=sum(plan.candidates[item].expected for item in plan.chosen.values()),
    )


def best_starters(
    lineup: TeamLineup, outlooks: Mapping[str, PlayerOutlook], now: datetime
) -> tuple[Candidate | None, ...]:
    """The recommended starter for each slot, without the comparisons behind each call.

    It follows the same rules as `advise` and costs far less, for callers that compare many
    versions of a roster. None marks a slot nobody available can fill.
    """
    plan = _Plan(lineup, outlooks, now)
    return tuple(
        plan.candidates[plan.chosen[index]] if index in plan.chosen else None
        for index in range(len(plan.slots))
    )


def _outlook(player: LineupPlayer, outlooks: Mapping[str, PlayerOutlook]) -> PlayerOutlook:
    """The player's outlook, or one without a projection when none was given."""
    return outlooks.get(player.player_id) or PlayerOutlook(
        player.player_id, player.name, player.position, player.team, player.injury_status
    )


def _unavailable(candidate: Candidate) -> str | None:
    """Why a player cannot be started, as the end of a sentence about him."""
    if candidate.status is Status.STARTED:
        return "is locked, because his game has started"
    if candidate.status is Status.OUT:
        return f"is listed {candidate.outlook.injury_status}"
    if candidate.status is Status.BYE:
        return "is on a bye"
    if candidate.status is Status.UNPROJECTED:
        return "has no projection"
    return None


def _chance(first: Candidate, second: Candidate) -> float:
    """The probability the first player outscores the second. Both must be available."""
    return chance_to_outscore(
        first.expected,
        first.outlook.spread or 0.0,
        second.expected,
        second.outlook.spread or 0.0,
        SAME_GAME_LINK if first.outlook.same_game(second.outlook) else 0.0,
    )


def _close_call(first: Candidate, second: Candidate) -> str:
    return (
        "That gap is small next to how far these projections usually miss "
        f"(about {first.outlook.spread:.1f} and {second.outlook.spread:.1f} points), "
        "so this is close to a coin flip."
    )


class _Plan:
    """The best lineup for one team, and the comparisons behind each call."""

    def __init__(
        self, lineup: TeamLineup, outlooks: Mapping[str, PlayerOutlook], now: datetime
    ) -> None:
        self.slots = tuple(item.slot for item in lineup.starters)
        # The current starters by slot index. An empty slot has no entry.
        self.current = {
            index: Candidate(outlook, classify(outlook, now), index)
            for index, item in enumerate(lineup.starters)
            if item.player is not None
            for outlook in [_outlook(item.player, outlooks)]
        }
        self.bench = [
            Candidate(outlook, classify(outlook, now))
            for player in lineup.bench
            for outlook in [_outlook(player, outlooks)]
        ]
        self.candidates = {
            candidate.player_id: candidate for candidate in (*self.current.values(), *self.bench)
        }
        # Starters who stay where they are: their game has started, or they cannot be judged.
        self.fixed = {
            index: candidate.player_id
            for index, candidate in self.current.items()
            if candidate.status in (Status.STARTED, Status.UNPROJECTED)
        }
        keep = {index: candidate.player_id for index, candidate in self.current.items()}
        self.chosen = self._solve(self._options(fillers=True), keep)
        self.slot_of = {player_id: index for index, player_id in self.chosen.items()}
        self._replaced = self._replacements()

    def _eligible(self, candidate: Candidate) -> frozenset[int]:
        """The open slots a player may fill: those for his position, and the one he is in."""
        return frozenset(
            index
            for index, slot in enumerate(self.slots)
            if index not in self.fixed
            and (
                index == candidate.slot
                or candidate.outlook.position in RosterSlots.eligible_positions(slot)
            )
        )

    def _options(self, *, fillers: bool) -> list[Option]:
        """The players who may be started. `fillers` adds bench players with no projection."""
        fixed = set(self.fixed.values())
        return [
            Option(candidate.player_id, candidate.expected, self._eligible(candidate))
            for candidate in self.candidates.values()
            if candidate.player_id not in fixed
            and (
                candidate.status is Status.AVAILABLE
                or (fillers and candidate.status is Status.UNPROJECTED)
            )
        ]

    def _solve(self, options: list[Option], keep: Mapping[int, str]) -> dict[int, str]:
        return self.fixed | best_lineup(len(self.slots), options, keep)

    def _replacements(self) -> dict[str, Candidate | None]:
        """For each player coming into the lineup, the player who leaves it to make room.

        The newcomer's slot may belong to a starter who moves to another slot, so the
        moves are followed until they reach a player who leaves or a slot that was empty.
        """
        replaced: dict[str, Candidate | None] = {}
        for index, player_id in sorted(self.chosen.items()):
            if self.candidates[player_id].slot is not None:
                continue
            leaver = self.current.get(index)
            while leaver is not None and leaver.player_id in self.slot_of:
                leaver = self.current.get(self.slot_of[leaver.player_id])
            replaced[player_id] = leaver
        return replaced

    def _alternative(self, player_id: str) -> Candidate | None:
        """The player who would come into the lineup if this starter were taken out."""
        options = [
            option for option in self._options(fillers=False) if option.player_id != player_id
        ]
        without = self._solve(options, self.chosen)
        newcomers = [
            self.candidates[other] for other in without.values() if other not in self.slot_of
        ]
        return max(newcomers, key=lambda candidate: candidate.expected, default=None)

    def _displaced_by(self, player_id: str) -> Candidate | None:
        """The starter who would leave the lineup if this bench player were started."""
        options = [
            replace(option, points=option.points + _FORCE)
            if option.player_id == player_id
            else option
            for option in self._options(fillers=True)
        ]
        forced = self._solve(options, self.chosen)
        if player_id not in forced.values():
            return None
        staying = set(forced.values())
        leavers = [self.candidates[other] for other in self.chosen.values() if other not in staying]
        return min(leavers, key=lambda candidate: candidate.expected, default=None)

    def calls(self) -> tuple[Call, ...]:
        return tuple(self._call(index) for index in range(len(self.slots)))

    def _call(self, index: int) -> Call:
        was = self.current.get(index)
        player_id = self.chosen.get(index)
        if player_id is None:
            return Call(
                slot=self.slots[index],
                player=None,
                status=None,
                was=was.outlook if was else None,
                alternative=None,
                confidence=None,
                reasons=self._empty_reasons(was),
            )
        starter = self.candidates[player_id]
        judged = starter.status is Status.AVAILABLE
        alternative = self._alternative(player_id) if judged else None
        confidence = _chance(starter, alternative) if alternative else None
        return Call(
            slot=self.slots[index],
            player=starter.outlook,
            status=starter.status,
            was=was.outlook if was else None,
            alternative=alternative.outlook if alternative else None,
            confidence=confidence,
            reasons=(
                self._start_reasons(starter, alternative, confidence)
                if judged
                else self._held_reasons(starter)
            ),
        )

    def _empty_reasons(self, was: Candidate | None) -> tuple[str, ...]:
        reasons = ["Nobody available can fill this slot."]
        if was is not None and was.player_id not in self.slot_of:
            reasons.append(f"{was.name} {_unavailable(was)}.")
        return tuple(reasons)

    def _held_reasons(self, starter: Candidate) -> tuple[str, ...]:
        """The reasons for a starter the optimizer did not choose between."""
        if starter.status is Status.STARTED:
            return ("His game has started, so this slot is locked.",)
        if starter.slot is not None:
            return ("There is no projection for him, so he is left where you have him.",)
        return ("There is no projection for him, but the slot would otherwise be empty.",)

    def _start_reasons(
        self, starter: Candidate, alternative: Candidate | None, confidence: float | None
    ) -> tuple[str, ...]:
        reasons = []
        if starter.slot is None:
            reasons.append(self._arrival(starter))
        if alternative is None:
            reasons.append("Nobody available on the bench can take his place.")
        else:
            gap = starter.expected - alternative.expected
            reasons.append(
                f"Projected for {starter.expected:.1f} points, {gap:.1f} more than "
                f"{alternative.name}, who would come into the lineup in his place."
            )
            if confidence is not None and is_coin_flip(confidence):
                reasons.append(_close_call(starter, alternative))
        status = starter.outlook.injury_status
        if status:
            fallback = f" If he is not, start {alternative.name}." if alternative else ""
            reasons.append(f"Listed {status}: check that he is active before kickoff.{fallback}")
        if starter.outlook.games < THIN_HISTORY:
            games = starter.outlook.games
            reasons.append(
                f"His projection rests on only {games} past game{'' if games == 1 else 's'}."
            )
        return tuple(reasons)

    def _arrival(self, starter: Candidate) -> str:
        """Who a player coming into the lineup replaces, and why that player leaves."""
        leaver = self._replaced[starter.player_id]
        if leaver is None:
            return "Fills a slot that is empty now."
        why = _unavailable(leaver) or f"is projected for {leaver.expected:.1f} points"
        return f"Replaces {leaver.name}, who {why}."

    def bench_calls(self) -> tuple[BenchCall, ...]:
        sitting = [
            candidate
            for candidate in self.candidates.values()
            if candidate.player_id not in self.slot_of
        ]
        calls = [self._bench_call(candidate) for candidate in sitting]
        # The closest calls first, then the players with nobody to be compared with.
        calls.sort(key=lambda call: (call.chance is None, -(call.chance or 0.0)))
        return tuple(calls)

    def _bench_call(self, candidate: Candidate) -> BenchCall:
        why = _unavailable(candidate)
        if why is not None:
            return BenchCall(candidate.outlook, candidate.status, None, None, None, (f"He {why}.",))
        starter = self._displaced_by(candidate.player_id)
        # A starter without a projection cannot be compared with him either.
        if starter is None or starter.status is not Status.AVAILABLE:
            return BenchCall(
                candidate.outlook,
                candidate.status,
                None,
                None,
                None,
                ("Every slot he could fill is locked or better left as it is.",),
            )
        slot = self.slots[self.slot_of[starter.player_id]]
        chance = _chance(candidate, starter)
        gap = starter.expected - candidate.expected
        reasons = [
            f"Projected for {candidate.expected:.1f} points, {gap:.1f} fewer than "
            f"{starter.name} at {slot}."
        ]
        if is_coin_flip(chance):
            reasons.append(_close_call(candidate, starter))
        return BenchCall(
            candidate.outlook, candidate.status, starter.outlook, slot, chance, tuple(reasons)
        )

    def changes(self) -> tuple[Change, ...]:
        changes = []
        for player_id, leaver in self._replaced.items():
            starter = self.candidates[player_id]
            changes.append(
                Change(
                    slot=self.slots[self.slot_of[player_id]],
                    start=starter.outlook,
                    sit=leaver.outlook if leaver else None,
                    gain=starter.expected - (leaver.expected if leaver else 0.0),
                )
            )
        replaced = {leaver.player_id for leaver in self._replaced.values() if leaver}
        for index, candidate in sorted(self.current.items()):
            if candidate.player_id not in self.slot_of and candidate.player_id not in replaced:
                changes.append(
                    Change(self.slots[index], None, candidate.outlook, -candidate.expected)
                )
        return tuple(changes)

    def moves(self) -> tuple[Move, ...]:
        return tuple(
            Move(candidate.outlook, self.slots[candidate.slot], self.slots[index])
            for index, player_id in sorted(self.chosen.items())
            for candidate in [self.candidates[player_id]]
            if candidate.slot is not None and candidate.slot != index
        )
