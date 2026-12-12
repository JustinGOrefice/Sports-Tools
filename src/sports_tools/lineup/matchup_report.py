"""The chance to win each league's matchup this week, as text for the terminal.

The web service takes its words from here too, so the app says what the terminal says.

Everything shown comes from the owner's leagues, opponents included, so the output is
real league data and belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.lineup.confidence import SAME_GAME_LINK
from sports_tools.lineup.matchup import (
    MIN_GAIN,
    Basis,
    Counted,
    Entry,
    MatchupOutlook,
    OtherWeek,
    Side,
    Swap,
)
from sports_tools.lineup.report import describe, describe_change, opponent, percent
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.sleeper.lineup import LeagueLineup

SLOT_WIDTH = 12
NAME_WIDTH = 44

NO_TEAM = "You have no team in this league."
NO_PLAYERS = "This team has no players."
BEST_BALL = (
    "Sleeper sets the lineup itself in a best-ball league, so the chance to win is left out."
)
LOCKED = "Every game this week has kicked off, so nothing is left to choose. Sleeper has the score."
NO_OPPONENT = "Sleeper lists no opponent for this team this week."
NO_STARTERS = "Sleeper lists no starters for your opponent this week."
MEDIAN = (
    "This league also plays each team against the league's median score each week. That "
    "game is left out."
)
BEST_ALREADY = (
    f"No bench player raises the chance to win by {MIN_GAIN * 100:g} percentage points or "
    "more, so the lineup with the most expected points also gives the best chance."
)
ROUND = (
    "This playoff round goes to the team that scores more over both of its weeks, so the "
    "chance to win is for the round. The two weeks are taken as independent of each other."
)
MINE_TITLE = "Your starters as set"
UNDERDOG = "You are expected to lose, so a score that can swing high helps."
FAVOURITE = "You are expected to win, so a steadier score helps."

NOTES = (
    "The chance to win treats each starter's score as the start/sit calls do: spread "
    "normally around his projection, and independent of the others except that two players "
    f"in one game, on either team, are linked by the same setting as those calls, which is "
    f"{SAME_GAME_LINK:g}. A team's score is the sum of its starters'.",
    "A starter whose game is over counts at his points in Sleeper. One whose game is on counts "
    "at his points so far and the share of his projection for the time left, taking a game to "
    "last three and a half hours from kickoff and to score at an even rate. A starter on a bye, "
    "without an NFL team, ruled out or without a projection counts as 0. A questionable starter "
    "counts in full.",
    "Your opponent's lineup counts as it is set now.",
    "These figures are estimates. `sports-tools backtest` checks the start/sit calls against "
    "past seasons, and not this chance to win.",
)


@dataclass(frozen=True)
class TeamMatchup:
    entry: LeagueLineup
    outlook: MatchupOutlook | None = None
    # Why there is no chance to win. None when there is one.
    skipped: str | None = None
    # Whether the league also plays each team against its median score.
    median: bool = False
    # The other week of a playoff round over two weeks, when Sleeper does not pair the same
    # two teams in it, so the chance is for this week alone. None otherwise.
    unpaired: int | None = None


@dataclass(frozen=True)
class MatchupReport:
    season: int
    week: int
    generated: datetime
    teams: Sequence[TeamMatchup]
    # The last note: what the source of the projections does not know.
    source_note: str = ""


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def their_title(team_name: str) -> str:
    """The title of the opponent's starters."""
    return f"Starters for {team_name}"


def label(entry: Entry) -> str:
    """What a starter's points are, when they are not his projection. Empty when they are."""
    if entry.basis is Basis.LIVE:
        return f"{entry.so_far:.1f} so far, game on"
    labels = {
        Basis.SCORED: "scored",
        Basis.OUT: "ruled out",
        Basis.BYE: "bye",
        Basis.NO_TEAM: "no NFL team",
        Basis.UNPROJECTED: "no projection",
    }
    return labels.get(entry.basis, "")


def _row(entry: Entry) -> str:
    slot = f"    {entry.slot:<{SLOT_WIDTH}}"
    if entry.player is None:
        return f"{slot}{'(nobody)':<{NAME_WIDTH}}{'':<6}{entry.points:>6.1f}"
    spread = f"{entry.spread:.1f}" if entry.spread else ""
    row = (
        f"{slot}{describe(entry.player):<{NAME_WIDTH}}{opponent(entry.player):<6}"
        f"{entry.points:>6.1f}{spread:>6}  {label(entry)}"
    )
    return row.rstrip()


HEADER = f"{'Slot':<{SLOT_WIDTH}}{'Player':<{NAME_WIDTH}}{'Opp':<6}{'Points':>6}{'+/-':>6}"


def _starters(title: str, team: Side) -> list[str]:
    return [f"  {title}", f"    {HEADER}", *(_row(entry) for entry in team.entries)]


def _score(team: Side) -> str:
    return f"{team.points:.1f} ± {team.spread:.1f}"


def _weeks(weeks: Sequence[int]) -> str:
    return " and ".join(str(week) for week in weeks)


def _other_score(other: OtherWeek) -> str:
    """The round's other week: its score, or the score projected for it."""
    mine, theirs, week = other.mine, other.opponent, other.week
    if other.counted is Counted.PLAYED:
        # To the hundredth, as Sleeper scores, so that a close week is not shown as level.
        lead = round(mine.points - theirs.points, 2)
        where = f"{abs(lead):.2f} points {'ahead' if lead > 0 else 'behind'}" if lead else "level"
        return (
            f"Final score in week {week}: {mine.points:.2f} against {theirs.points:.2f}, so you "
            f"start week {other.this_week} {where}."
        )
    how = (
        "as set, with the points so far"
        if other.counted is Counted.SET
        else "with the lineup the start/sit engine would set for each team"
    )
    return f"Projected score in week {week}, {how}: {_score(mine)} against {_score(theirs)}."


def headline(outlook: MatchupOutlook) -> list[str]:
    """The chance to win and the projected scores, as set and with the changes.

    In a playoff round over two weeks the chance is for the round, and the other week's score
    follows this week's in the order the weeks are played.
    """
    other = outlook.other
    what = (
        "Chance to win"
        if other is None
        else f"Chance to win the round of weeks {_weeks(other.weeks)}"
    )
    score = "Projected score" if other is None else f"Projected score in week {other.this_week}"
    if outlook.recommended is None or outlook.recommended_chance is None:
        lines = [
            f"{what}: {percent(outlook.chance)} with your lineup as set.",
            f"{score}: {_score(outlook.mine)} against {_score(outlook.opponent)}.",
        ]
    else:
        lines = [
            f"{what}: {percent(outlook.chance)} with your lineup as set, "
            f"{percent(outlook.recommended_chance)} with the start/sit changes.",
            f"{score}: {_score(outlook.mine)} as set and {_score(outlook.recommended)} "
            f"with the changes, against {_score(outlook.opponent)}.",
        ]
    if other is None:
        return lines
    if other.week < other.this_week:
        return [lines[0], _other_score(other), lines[1]]
    return [*lines, _other_score(other)]


def describe_swap(swap: Swap, chance: float) -> str:
    """A swap that raises the chance to win, and what it costs."""
    cost = (
        f"gives up {swap.cost:.1f} expected points"
        if swap.cost >= 0.05  # noqa: PLR2004 - what rounds to 0.1 points or more
        else "gives up no expected points"
    )
    return (
        f"Starting {describe(swap.start)} in place of {swap.sit.name} at {swap.slot} {cost} "
        f"and raises the chance to win from {percent(chance)} to {percent(swap.chance)}: his "
        f"projection typically misses by {swap.start.spread or 0.0:.1f} points, against "
        f"{swap.sit.spread or 0.0:.1f}."
    )


def risk(outlook: MatchupOutlook) -> list[str]:
    """Whether a riskier or a steadier choice than the most expected points helps."""
    if not outlook.swaps:
        return [BEST_ALREADY]
    lead = UNDERDOG if outlook.best_chance < 0.5 else FAVOURITE  # noqa: PLR2004 - an even game
    return [lead, *(describe_swap(swap, outlook.best_chance) for swap in outlook.swaps)]


def _named(entries: Sequence[Entry]) -> str:
    """The players in the entries, each named once, in their order."""
    named = {entry.player.player_id: entry.player for entry in entries if entry.player}
    return ", ".join(describe(player) for player in named.values())


def _round_cautions(other: OtherWeek | None, unpaired: int | None) -> list[str]:
    """What the chance over a playoff round of two weeks rests on, or why it is left out."""
    if unpaired is not None:
        return [
            f"This playoff round lasts two weeks, but Sleeper does not pair the same two teams "
            f"in week {unpaired}, so the chance is for this week alone."
        ]
    if other is None:
        return []
    lines = [ROUND]
    if other.counted is Counted.ADVISED:
        lines.append(
            f"Nobody has set a lineup for week {other.week} yet, so each team counts as the "
            "start/sit engine would set it, with the injury statuses of today. Either may "
            "change."
        )
    return lines


def cautions(outlook: MatchupOutlook, *, median: bool, unpaired: int | None = None) -> list[str]:
    """What the figures leave out or rest on, for this matchup."""
    lines = []
    theirs = outlook.opponent
    missing = len(theirs.without_scores())
    if missing:
        lines.append(
            f"{theirs.team_name} starts {_plural(missing, 'slot')} that will not score as it "
            "stands, so they may still change their lineup."
        )
    other = outlook.other
    weeks = [(outlook.best, theirs)]
    if other is not None:
        weeks.append((other.mine, other.opponent))
    unprojected = [
        entry for mine, rival in weeks for entry in (*mine.unprojected(), *rival.unprojected())
    ]
    if unprojected:
        lines.append(f"No projection, so each counts as 0: {_named(unprojected)}.")
    live = [entry for mine, rival in weeks for entry in (*mine.live(), *rival.live())]
    if live:
        lines.append(
            f"Games on now, counted at the points so far and the share of each projection for "
            f"the time left, which is rough: {_named(live)}. Run this again once they end."
        )
    lines += _round_cautions(other, unpaired)
    if median:
        lines.append(MEDIAN)
    return lines


def _text_team(team: TeamMatchup, week: int) -> str:
    league, lineup, outlook = team.entry.league, team.entry.lineup, team.outlook
    title = f"{league.name} ({league.season}), week {week}"
    if lineup is not None:
        title += f": {lineup.team_name}"
    if outlook is None:
        return f"{title}\n  {team.skipped or ''}".rstrip()
    lines = [f"{title} against {outlook.opponent.team_name}"]
    lines += [f"  {line}" for line in headline(outlook)]
    if outlook.changes:
        lines.append("  The start/sit changes")
        lines += [f"    {describe_change(change)}" for change in outlook.changes]
    lines.append("  A riskier or steadier choice")
    lines += [f"    {line}" for line in risk(outlook)]
    lines += _starters(MINE_TITLE, outlook.mine)
    lines += _starters(their_title(outlook.opponent.team_name), outlook.opponent)
    lines += [
        f"  - {line}" for line in cautions(outlook, median=team.median, unpaired=team.unpaired)
    ]
    return "\n".join(lines)


def notes(report: MatchupReport) -> list[str]:
    lines = list(NOTES)
    if report.source_note:
        lines.append(report.source_note)
    lines.append(ATTRIBUTION)
    return lines


def render_text(report: MatchupReport) -> str:
    heading = f"Chance to win in week {report.week} of {report.season}"
    sections = [heading, *(_text_team(team, report.week) for team in report.teams)]
    return "\n\n".join(sections) + "\n\n" + "\n".join(notes(report))
