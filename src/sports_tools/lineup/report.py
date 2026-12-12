"""The start/sit report for a week, as text for the terminal and as one HTML page.

The HTML page stands alone: its styles are inline and it loads nothing, so it can be opened
from a file on a phone. Everything shown comes from the owner's leagues, so the page is
real league data and belongs outside the repository.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from html import escape

from sports_tools.lineup.advice import Advice, BenchCall, Call, Change, Move, Status
from sports_tools.projections.base import ProjectionSource
from sports_tools.projections.model import UsageModel
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LeagueLineup

SLOT_WIDTH = 12
NAME_WIDTH = 44

# Beyond these a probability is shown as a bound, because the model is not that precise.
NEAR_CERTAIN = 0.995

NOTES = (
    "Confidence is the probability that the starter outscores the best alternative: the "
    "player who would come into the lineup in his place.",
    "A call within 5 percentage points of 50% is a coin flip.",
    "These figures are estimates. `sports-tools backtest` checks them against past seasons, "
    "on made-up leagues and not your own rosters, counting only players who went on to play, "
    "with each game's betting line as it stood near kickoff.",
    "Projections assume the player plays, and do not know about snap counts or the "
    "opposing defence.",
)

# The last note when the usage model made the projections, in place of the baseline's.
MODEL_NOTE = (
    "Projections are from the usage model. They assume the player plays, and do not know "
    "who is injured, so an absent teammate's chances are not handed to anyone."
)


def notes_for(source: ProjectionSource) -> tuple[str, ...]:
    """The start/sit notes, with what the source of the projections does not know."""
    return (*NOTES[:-1], MODEL_NOTE) if isinstance(source, UsageModel) else NOTES


@dataclass(frozen=True)
class TeamAdvice:
    entry: LeagueLineup
    # None when the user has no team in the league.
    advice: Advice | None
    # More of the team's section of the HTML page, already rendered: the waiver targets.
    extra_html: str = ""


@dataclass(frozen=True)
class Report:
    season: int
    week: int
    generated: datetime
    teams: Sequence[TeamAdvice]
    title: str = "Start/sit report"
    # The start/sit notes, which depend on the source of the projections.
    notes: Sequence[str] = NOTES
    # Notes for the foot of the HTML page, after the start/sit notes.
    extra_notes: Sequence[str] = ()


def percent(chance: float) -> str:
    if chance >= NEAR_CERTAIN:
        return ">99%"
    if chance <= 1 - NEAR_CERTAIN:
        return "<1%"
    return f"{chance:.0%}"


def describe(player: PlayerOutlook) -> str:
    details = ", ".join(part for part in (player.position, player.team) if part)
    text = f"{player.name} ({details})" if details else player.name
    return f"{text} [{player.injury_status}]" if player.injury_status else text


def opponent(player: PlayerOutlook) -> str:
    if player.bye:
        return "bye"
    if player.opponent is None:
        return ""
    return f"{'' if player.home else '@'}{player.opponent}"


def describe_change(change: Change) -> str:
    sit = describe(change.sit) if change.sit else None
    if change.start is None:
        return f"Take {sit} out of {change.slot}: nobody available can replace him"
    start = f"Start {describe(change.start)} at {change.slot}"
    if sit is None and change.moves:
        # The slot he takes is not the empty one: a starter moves out of it to make room.
        return f"{start}, with nobody going out ({change.gain:+.1f})"
    if sit is None:
        return f"{start}, which is empty now ({change.gain:+.1f})"
    # A change the two players' spreads cannot tell apart is listed, and marked.
    flip = ", a coin flip" if change.coin_flip else ""
    return f"{start} in place of {sit} ({change.gain:+.1f}{flip})"


def describe_move(move: Move) -> str:
    """A starter's change of slot, as the step that makes room for a change."""
    return (
        f"To make room, move {move.player.name} from {move.from_slot} to {move.to_slot}. "
        "He starts either way."
    )


def call_verdict(call: Call) -> str:
    """The confidence in a call, or why it has none."""
    if call.status is Status.STARTED:
        return "locked"
    if call.confidence is None:
        return ""
    return f"{percent(call.confidence)}{' coin flip' if call.coin_flip else ''}"


def bench_verdict(call: BenchCall) -> str:
    if call.chance is None or call.instead_of is None:
        return ""
    flip = ", a coin flip" if call.coin_flip else ""
    return f"{percent(call.chance)} to outscore {call.instead_of.name}{flip}"


def summary(advice: Advice) -> str:
    if not advice.changes:
        return f"Projected points: {advice.recommended_points:.1f}. No changes to make."
    return (
        f"Projected points: {advice.current_points:.1f} now, "
        f"{advice.recommended_points:.1f} with these changes ({advice.gain:+.1f})."
    )


def has_players(advice: Advice) -> bool:
    return bool(advice.bench) or any(call.player or call.was for call in advice.calls)


def team_title(entry: LeagueLineup, week: int) -> str:
    team = f": {entry.lineup.team_name}" if entry.lineup else ""
    return f"{entry.league.name} ({entry.league.season}), week {week}{team}"


def _figures(player: PlayerOutlook) -> str:
    if player.points is None or player.spread is None:
        return f"{opponent(player):<6}{'':>12}"
    return f"{opponent(player):<6}{player.points:>6.1f}{player.spread:>6.1f}"


def _text_call(call: Call) -> list[str]:
    if call.player is None:
        row = f"    {call.slot:<{SLOT_WIDTH}}(nobody available)"
    else:
        row = (
            f"    {call.slot:<{SLOT_WIDTH}}{describe(call.player):<{NAME_WIDTH}}"
            f"{_figures(call.player)}  {call_verdict(call)}"
        )
        if call.changed:
            row = f"{row.rstrip()}  NEW"
    return [row.rstrip(), *(f"      {'':<{SLOT_WIDTH}}- {reason}" for reason in call.reasons)]


def _text_bench(call: BenchCall) -> list[str]:
    row = (
        f"    {'BN':<{SLOT_WIDTH}}{describe(call.player):<{NAME_WIDTH}}"
        f"{_figures(call.player)}  {bench_verdict(call)}"
    )
    return [row.rstrip(), *(f"      {'':<{SLOT_WIDTH}}- {reason}" for reason in call.reasons)]


def _text_team(team: TeamAdvice, week: int) -> str:
    lines = [team_title(team.entry, week)]
    advice = team.advice
    if advice is None:
        return "\n".join([*lines, "  You have no team in this league."])
    if not has_players(advice):
        return "\n".join([*lines, "  This team has no players."])
    lines.append(f"  {summary(advice)}")
    if advice.changes:
        lines.append("  Changes from your current lineup")
        for change in advice.changes:
            lines.append(f"    {describe_change(change)}")
            lines += [f"      {describe_move(move)}" for move in change.moves]
    header = f"{'Slot':<{SLOT_WIDTH}}{'Start':<{NAME_WIDTH}}{'Opp':<6}{'Points':>6}{'+/-':>6}"
    lines += ["  Recommended lineup", f"    {header}  Confidence"]
    for call in advice.calls:
        lines += _text_call(call)
    if advice.bench:
        lines.append("  Bench")
        for sitting in advice.bench:
            lines += _text_bench(sitting)
    return "\n".join(lines)


def render_text(report: Report) -> str:
    """The report for the terminal."""
    sections = [_text_team(team, report.week) for team in report.teams]
    notes = "\n".join((*report.notes, ATTRIBUTION))
    return "\n\n".join([*sections, notes])


CSS = """
:root { color-scheme: light dark; --line: #d0d7de; --soft: #57606a; --new: #1a7f37;
  --flip: #9a6700; --card: #f6f8fa; }
@media (prefers-color-scheme: dark) {
  :root { --line: #30363d; --soft: #8b949e; --new: #3fb950; --flip: #d29922; --card: #161b22; }
}
body { font: 16px/1.45 system-ui, sans-serif; margin: 0 auto; max-width: 44rem; padding: 1rem; }
h1 { font-size: 1.5rem; margin: 0; }
h2 { font-size: 1.25rem; margin: 2rem 0 0; border-top: 2px solid var(--line); padding-top: 1rem; }
h3 { font-size: 1rem; margin: 1.25rem 0 0.5rem; }
p { margin: 0.25rem 0; }
ul { margin: 0.25rem 0; padding-left: 1.25rem; }
.soft, .reasons { color: var(--soft); font-size: 0.9rem; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 8px;
  margin: 0.5rem 0; padding: 0.6rem 0.8rem; }
.card.changed { border-left: 4px solid var(--new); }
.top { display: flex; flex-wrap: wrap; gap: 0.25rem 0.75rem; align-items: baseline; }
.slot { font-weight: 600; min-width: 5.5rem; font-size: 0.85rem; }
.name { font-weight: 600; flex: 1 1 12rem; }
.room { color: var(--soft); font-size: 0.9rem; }
.figures { font-variant-numeric: tabular-nums; white-space: nowrap; }
.tag { border: 1px solid var(--line); border-radius: 999px; font-size: 0.75rem;
  font-weight: 400; padding: 0 0.45rem; white-space: nowrap; }
.tag.new { border-color: var(--new); color: var(--new); }
.tag.flip, .tag.injury { border-color: var(--flip); color: var(--flip); }
footer { border-top: 2px solid var(--line); margin-top: 2rem; padding-top: 1rem; }
code { background: rgb(127 127 127 / 15%); border-radius: 4px; font-size: 0.9em;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; padding: 0.05em 0.3em; }
""".strip()

# Text between two backticks, which a sentence uses to name a command, as in "run
# `sports-tools backtest`". The text between them is captured.
CODE = re.compile(r"`([^`]+)`")


def html_prose(text: str) -> str:
    """A sentence for the page, escaped, with a command between backticks shown as code.

    The web app shows these sentences the same way. A backtick with no partner is shown as
    it came.
    """
    # Splitting on a pattern that captures puts the commands at the odd places.
    return "".join(
        f"<code>{escape(part)}</code>" if place % 2 else escape(part)
        for place, part in enumerate(CODE.split(text))
    )


def html_tag(text: str, kind: str = "") -> str:
    return f'<span class="{f"tag {kind}".strip()}">{escape(text)}</span>'


def html_player(player: PlayerOutlook, tags: Sequence[str]) -> str:
    game = f"vs {player.opponent}" if player.home and player.opponent else opponent(player)
    details = " · ".join(escape(part) for part in (player.position, player.team, game) if part)
    injury = html_tag(player.injury_status, "injury") if player.injury_status else ""
    return (
        f'<span class="name">{escape(player.name)} '
        f'<span class="soft">{details}</span> {injury}{"".join(tags)}</span>'
    )


def html_figures(player: PlayerOutlook, verdict: str) -> str:
    if player.points is None or player.spread is None:
        figures = ""
    else:
        figures = f'{player.points:.1f} <span class="soft">± {player.spread:.1f}</span>'
    confidence = f" · <strong>{escape(verdict)}</strong>" if verdict else ""
    return f'<span class="figures">{figures}{confidence}</span>'


def html_reasons(reasons: Sequence[str]) -> str:
    items = "".join(f"<li>{html_prose(reason)}</li>" for reason in reasons)
    return f'<ul class="reasons">{items}</ul>' if items else ""


def html_card(slot: str, body: str, reasons: Sequence[str], *, changed: bool = False) -> str:
    kind = "card changed" if changed else "card"
    return (
        f'<div class="{kind}"><div class="top"><span class="slot">{escape(slot)}</span>'
        f"{body}</div>{html_reasons(reasons)}</div>"
    )


def _html_call(call: Call) -> str:
    if call.player is None:
        body = '<span class="name">Nobody available</span>'
        return html_card(call.slot, body, call.reasons, changed=call.changed)
    tags = []
    if call.changed:
        tags.append(html_tag("New", "new"))
    if call.coin_flip:
        tags.append(html_tag("Coin flip", "flip"))
    verdict = call_verdict(call).removesuffix(" coin flip")
    body = html_player(call.player, tags) + html_figures(call.player, verdict)
    return html_card(call.slot, body, call.reasons, changed=call.changed)


def _html_bench(call: BenchCall) -> str:
    tags = [html_tag("Coin flip", "flip")] if call.coin_flip else []
    body = html_player(call.player, tags) + html_figures(call.player, "")
    verdict = bench_verdict(call)
    reasons = [f"{verdict}.", *call.reasons] if verdict else call.reasons
    return html_card("Bench", body, reasons)


def _html_change(change: Change) -> str:
    room = "".join(
        f'<div class="room">{html_prose(describe_move(move))}</div>' for move in change.moves
    )
    return f"<li>{html_prose(describe_change(change))}{room}</li>"


def _html_team(team: TeamAdvice, week: int) -> str:
    entry, advice = team.entry, team.advice
    parts = [f"<section><h2>{escape(entry.league.name)}</h2>"]
    if entry.lineup is None or advice is None:
        return "\n".join([*parts, "<p>You have no team in this league.</p></section>"])
    parts.append(f'<p class="soft">{escape(entry.lineup.team_name)} · week {week}</p>')
    extra = [team.extra_html] if team.extra_html else []
    if not has_players(advice):
        return "\n".join([*parts, "<p>This team has no players.</p>", *extra, "</section>"])
    parts.append(f"<p><strong>{html_prose(summary(advice))}</strong></p>")
    if advice.changes:
        items = "".join(_html_change(change) for change in advice.changes)
        parts.append(f"<h3>Changes from your current lineup</h3><ul>{items}</ul>")
    parts.append("<h3>Recommended lineup</h3>")
    parts += [_html_call(call) for call in advice.calls]
    if advice.bench:
        parts.append("<h3>Bench</h3>")
        parts += [_html_bench(call) for call in advice.bench]
    return "\n".join([*parts, *extra, "</section>"])


def render_html(report: Report) -> str:
    """The report as one self-contained HTML page."""
    title = f"{report.title}: week {report.week} of {report.season}"
    teams = "\n".join(_html_team(team, report.week) for team in report.teams)
    every_note = (*report.notes, *report.extra_notes, ATTRIBUTION)
    notes = "".join(f"<p>{html_prose(note)}</p>" for note in every_note)
    generated = report.generated.strftime("%Y-%m-%d %H:%M %Z").strip()
    about = html_prose(
        f"Generated {generated}. Points are expected fantasy points under each league's "
        "scoring, ± one standard deviation. The confidence figures are estimates, which "
        "`sports-tools backtest` checks against past seasons on made-up leagues, not on your "
        "own rosters."
    )
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>\n{CSS}\n</style>\n</head>\n<body>\n"
        f'<header><h1>{escape(title)}</h1><p class="soft">{about}</p></header>\n'
        f"<main>\n{teams}\n</main>\n"
        f'<footer class="soft">{notes}</footer>\n</body>\n</html>\n'
    )
