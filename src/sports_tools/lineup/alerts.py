"""Problems with the lineup a team has set, which a change before kickoff can still fix.

These are checked without projections, so they come quickly and cover every starter,
team defences and kickers included:

- A starting slot with nobody in it.
- A starter on a bye, or with no NFL team, who will not score.
- A starter listed as out, doubtful, on injured reserve or suspended, as the start/sit
  engine reads those statuses.
- A starter listed as questionable, who may sit. This one is a warning, not a fault.

A starter whose game has kicked off is locked, so nothing about him is reported. For
each problem the bench players who could take the slot are named: those whose position
fits it, whose game is still to come and who are not ruled out. Which of them to start is
the start/sit report's call, because that needs the projections.

The injury statuses come from Sleeper's player list, which is fetched at most once a day,
so the report says how old they are.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sports_tools.lineup.advice import RULED_OUT
from sports_tools.projections.models import Schedule
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.promos.report import when
from sports_tools.sleeper.lineup import LeagueLineup, LineupPlayer, TeamLineup
from sports_tools.sleeper.models import Matchup, RosterSlots

SLOT_WIDTH = 12

NO_TEAM = "You have no team in this league."
NO_PLAYERS = "This team has no players."
BEST_BALL = "Sleeper sets the lineup itself in a best-ball league, so there is nothing to check."
NO_GAME = (
    "Sleeper lists no game for this team this week, which is in the league's playoffs, "
    "so its lineup decides nothing."
)
LOCKED = "Every game this week has kicked off, so the lineup is locked."
NOTHING_TO_FIX = (
    "Nothing to fix: every starter whose game is still to come has a game and no injury listed."
)
FREE_AGENTS = "`sports-tools waivers` ranks the free agents."
NOBODY_FITS = f"Nobody on your bench fits this slot. {FREE_AGENTS}"
NOBODY_CAN_PLAY = (
    "Nobody on your bench who fits this slot can play: each is on a bye, in a game that "
    f"has kicked off, or ruled out by injury. {FREE_AGENTS}"
)
WHICH_ONE = "`sports-tools start-sit` says which bench player to start, from the projections."


class Problem(StrEnum):
    EMPTY = "empty"
    UNKNOWN = "unknown"
    NO_TEAM = "no team"
    BYE = "bye"
    OUT = "out"
    QUESTIONABLE = "questionable"


@dataclass(frozen=True)
class Alert:
    """One slot whose starter will not score, or may not."""

    slot: str
    # None when the slot is empty.
    player: LineupPlayer | None
    problem: Problem
    message: str
    # The bench players who could take the slot, in the order Sleeper lists the bench.
    options: tuple[LineupPlayer, ...]
    # How many bench players have a position that fits the slot, whether or not they can
    # play. With no options, it tells a bench that cannot help from one that has nobody.
    fitting: int = 0

    @property
    def certain(self) -> bool:
        """Whether the slot will score nothing as it stands, rather than only perhaps."""
        return self.problem is not Problem.QUESTIONABLE


@dataclass(frozen=True)
class TeamAlerts:
    entry: LeagueLineup
    alerts: tuple[Alert, ...] = ()
    # Why the lineup was not checked. None when it was.
    skipped: str | None = None


@dataclass(frozen=True)
class AlertReport:
    context: GameWeek
    teams: Sequence[TeamAlerts]
    # When Sleeper's player list, and so the injury statuses, was fetched.
    statuses_as_of: datetime | None

    @property
    def count(self) -> int:
        return sum(len(team.alerts) for team in self.teams)


def is_ruled_out(player: LineupPlayer) -> bool:
    return (player.injury_status or "").casefold() in RULED_OUT


def describe(player: LineupPlayer) -> str:
    details = ", ".join(part for part in (player.position, player.team) if part)
    text = f"{player.name} ({details})" if details else player.name
    return f"{text} [{player.injury_status}]" if player.injury_status else text


@dataclass(frozen=True)
class GameWeek:
    """The week checked, its games, and the time now, which must carry a time zone."""

    schedule: Schedule
    season: int
    week: int
    now: datetime

    def kickoff(self, player: LineupPlayer) -> datetime | None:
        game = self.schedule.game_for(self.season, self.week, player.team)
        return game.kickoff if game else None

    def has_game(self, player: LineupPlayer) -> bool:
        return self.schedule.game_for(self.season, self.week, player.team) is not None

    def started(self, player: LineupPlayer) -> bool:
        kickoff = self.kickoff(player)
        return kickoff is not None and kickoff <= self.now

    def games_to_come(self) -> bool:
        """Whether any game this week has yet to kick off. A game without a time counts."""
        return any(
            game.season == self.season
            and game.week == self.week
            and (game.kickoff is None or game.kickoff > self.now)
            for game in self.schedule.games
        )

    def can_start(self, player: LineupPlayer) -> bool:
        """Whether a bench player could be put in now and play."""
        return self.has_game(player) and not self.started(player) and not is_ruled_out(player)

    def with_kickoff(self, player: LineupPlayer, sentence: str) -> str:
        """The sentence, followed by when the player's game kicks off if that is known."""
        kickoff = self.kickoff(player)
        if kickoff is None:
            return sentence
        return f"{sentence} His game kicks off {when(kickoff, self.now.tzinfo)}."


def find_alerts(lineup: TeamLineup, context: GameWeek) -> tuple[Alert, ...]:
    """The problems with a lineup, slot by slot."""
    alerts = []
    for item in lineup.starters:
        found = _problem(item.player, context)
        if found is None:
            continue
        problem, message = found
        eligible = RosterSlots.eligible_positions(item.slot)
        fitting = [player for player in lineup.bench if player.position in eligible]
        options = tuple(player for player in fitting if context.can_start(player))
        alerts.append(Alert(item.slot, item.player, problem, message, options, len(fitting)))
    return tuple(alerts)


def _problem(player: LineupPlayer | None, context: GameWeek) -> tuple[Problem, str] | None:
    """What is wrong with a slot's starter, and the sentence that says so."""
    if player is None:
        return Problem.EMPTY, "Nobody starts here."
    if player.team is None:
        return _without_team(player)
    return _this_week(player, context)


def _without_team(player: LineupPlayer) -> tuple[Problem, str]:
    if player.position is None:
        return Problem.UNKNOWN, f"Sleeper's player list has no player {player.player_id}."
    return Problem.NO_TEAM, f"{player.name} has no NFL team, so he will not score."


def _this_week(player: LineupPlayer, context: GameWeek) -> tuple[Problem, str] | None:
    """What his game and his injury status say. Nothing once his game has kicked off."""
    if context.started(player):
        return None
    if not context.has_game(player):
        return Problem.BYE, f"{player.name} is on a bye: {player.team} has no game this week."
    status = player.injury_status
    if is_ruled_out(player):
        return Problem.OUT, context.with_kickoff(player, f"{player.name} is listed {status}.")
    if status:
        sentence = f"{player.name} is listed {status}: check that he is active before kickoff."
        return Problem.QUESTIONABLE, context.with_kickoff(player, sentence)
    return None


def team_alerts(entry: LeagueLineup, matchup: Matchup | None, context: GameWeek) -> TeamAlerts:
    """The alerts for one team. `matchup` is its side of the week, if Sleeper lists one."""
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return TeamAlerts(entry, skipped=NO_TEAM)
    if league.settings.best_ball:
        return TeamAlerts(entry, skipped=BEST_BALL)
    if not any(item.player for item in lineup.starters) and not lineup.bench:
        return TeamAlerts(entry, skipped=NO_PLAYERS)
    # Sleeper gives 0 to a league without playoffs.
    start = league.settings.playoff_week_start or 0
    if 0 < start <= context.week and (matchup is None or matchup.matchup_id is None):
        return TeamAlerts(entry, skipped=NO_GAME)
    if not context.games_to_come():
        return TeamAlerts(entry, skipped=LOCKED)
    return TeamAlerts(entry, find_alerts(lineup, context))


def remedy(alert: Alert) -> str:
    """Who on the bench could take the slot, or why nobody there can."""
    if not alert.options:
        return NOBODY_CAN_PLAY if alert.fitting else NOBODY_FITS
    lead = "If he sits, you could start" if not alert.certain else "You could start"
    return f"{lead}: {', '.join(describe(player) for player in alert.options)}."


def remark(team: TeamAlerts) -> str | None:
    """What to say in place of a team's alerts. None when it has alerts.

    That is why the lineup was not checked, or that nothing in it needs fixing.
    """
    if team.skipped is not None:
        return team.skipped
    return None if team.alerts else NOTHING_TO_FIX


def _text_alert(alert: Alert) -> list[str]:
    indent = " " * (2 + SLOT_WIDTH)
    return [f"  {alert.slot:<{SLOT_WIDTH}}{alert.message}", f"{indent}{remedy(alert)}"]


def _text_team(team: TeamAlerts) -> str:
    league, lineup = team.entry.league, team.entry.lineup
    title = f"{league.name} ({league.season})"
    if lineup is not None:
        title += f": {lineup.team_name}"
    instead = remark(team)
    if instead is not None:
        return f"{title}\n  {instead}"
    lines = [title]
    for alert in team.alerts:
        lines += _text_alert(alert)
    return "\n".join(lines)


def notes(report: AlertReport) -> list[str]:
    zone = report.context.now.tzinfo
    fetched = (
        f" as of {when(report.statuses_as_of, zone)}" if report.statuses_as_of is not None else ""
    )
    lines = [
        f"Injury statuses come from Sleeper's player list{fetched}. It is fetched at most "
        "once a day, as Sleeper asks, so check the latest news before kickoff.",
        "A starter whose game has kicked off is locked, so he is not checked.",
    ]
    if report.count:
        lines.append(WHICH_ONE)
    lines.append(ATTRIBUTION)
    return lines


def heading(report: AlertReport) -> str:
    alerts = report.count
    return (
        f"Lineup alerts for week {report.context.week} of {report.context.season}: "
        f"{alerts or 'none'}{'' if not alerts else ' to look at'}"
    )


def render_text(report: AlertReport) -> str:
    sections = [heading(report), *(_text_team(team) for team in report.teams)]
    return "\n\n".join(sections) + "\n\n" + "\n".join(notes(report))
