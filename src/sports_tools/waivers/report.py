"""The waiver targets for a week, as text for the terminal and as a section of the HTML page.

Like the start/sit report, everything shown comes from the owner's leagues, so the output is
real league data and belongs outside the repository.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

from sports_tools.lineup.report import (
    describe,
    html_card,
    html_figures,
    html_player,
    html_prose,
    html_tag,
    percent,
    team_title,
)
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import League
from sports_tools.waivers.targets import TRENDING_HOURS, Target, WaiverAdvice, Watched

# Sleeper's league types whose rosters carry over to the next season.
KEEPER_TYPES = frozenset({1, 2})

NO_MOVE = "No move this week: nobody available clearly beats your bench."

KEEPER_NOTE = (
    "This is a keeper or dynasty league. The values only cover these weeks, so a drop can "
    "cost more than it shows."
)

# Sleeper asks for the credit in the last line wherever its trending data is shown.
NOTES = (
    "A target's points are the expected points the move adds to your best lineup over the "
    "weeks shown. Each target is judged alone, against your roster as it is now.",
    "The percentage is the probability that the move adds points. A move within 5 percentage "
    "points of 50% is left out, so no move is a normal result.",
    "A dropped player's worth as cover for an injury is not counted, so look at the drop "
    "before you make it.",
    "A bid is a rule of thumb from the size of the gain. It knows nothing about how your "
    "league bids.",
    "The projections are slow to notice a change in a player's role, which is often why a "
    "player is being added. Check the news on the most-added players.",
    "Trending adds: Sleeper.",
)

# What the backtest covers here. It grades projections and start/sit calls, not waiver moves.
CHECKS = (
    "These figures are estimates. `sports-tools backtest` checks the projections behind them "
    "against past seasons, but not the waiver percentages or the bids."
)

# Every note in the order it is shown, without the credit for the statistics.
FOOTNOTES = (*NOTES[:2], CHECKS, *NOTES[2:])


@dataclass(frozen=True)
class TeamWaivers:
    entry: LeagueLineup
    # None when the user has no team in the league.
    advice: WaiverAdvice | None


@dataclass(frozen=True)
class WaiverReport:
    season: int
    week: int
    teams: Sequence[TeamWaivers]


def weeks_label(weeks: Sequence[int]) -> str:
    if len(weeks) == 1:
        return f"week {weeks[0]}"
    return f"weeks {weeks[0]} to {weeks[-1]}"


def describe_move(target: Target) -> str:
    add = f"Add {describe(target.player)}"
    return f"{add}, drop {describe(target.drop)}" if target.drop else add


def verdict(target: Target) -> str:
    return f"{target.gain:+.1f} points, {percent(target.chance)} to add points"


def describe_bid(target: Target, budget_left: int | None) -> str | None:
    if target.bid is None or budget_left is None:
        return None
    if budget_left == 0:
        return "Suggested bid: $0, because your budget is spent."
    return f"Suggested bid: ${target.bid} of the ${budget_left} you have left."


def describe_watched(watched: Watched) -> str:
    return f"{watched.adds:,} adds in the last {TRENDING_HOURS} hours. {watched.why}"


def _heading(advice: WaiverAdvice) -> str:
    return f"Waiver targets for {weeks_label(advice.weeks)}"


def _target_reasons(target: Target, budget_left: int | None) -> list[str]:
    bid = describe_bid(target, budget_left)
    return [*([bid] if bid else []), *target.reasons]


def _is_keeper(league: League) -> bool:
    return league.settings.type in KEEPER_TYPES


def _text_team(team: TeamWaivers, week: int) -> str:
    lines = [team_title(team.entry, week)]
    advice = team.advice
    if advice is None:
        return "\n".join([*lines, "  You have no team in this league."])
    if not advice.targets:
        lines.append(f"  {advice.note or NO_MOVE}")
    else:
        lines.append(f"  {_heading(advice)}")
        for rank, target in enumerate(advice.targets, start=1):
            lines.append(f"    {rank}. {describe_move(target)}: {verdict(target)}")
            lines += [
                f"         - {reason}" for reason in _target_reasons(target, advice.budget_left)
            ]
        if _is_keeper(team.entry.league):
            lines.append(f"  {KEEPER_NOTE}")
    if advice.watched:
        lines.append("  Most added on Sleeper and free in this league")
        lines += [
            f"    {describe(watched.player)}: {describe_watched(watched)}"
            for watched in advice.watched
        ]
    return "\n".join(lines)


def render_text(report: WaiverReport) -> str:
    """The waiver targets for the terminal."""
    sections = [_text_team(team, report.week) for team in report.teams]
    notes = "\n".join((*FOOTNOTES, ATTRIBUTION))
    return "\n\n".join([*sections, notes])


def _html_target(rank: int, target: Target, budget_left: int | None) -> str:
    tags = [html_tag("Trending", "new")] if target.adds is not None else []
    figures = (
        f'<span class="figures">{target.gain:+.1f} points · '
        f"<strong>{escape(percent(target.chance))}</strong></span>"
    )
    drop = f"Drop {describe(target.drop)}." if target.drop else None
    reasons = [*([drop] if drop else []), *_target_reasons(target, budget_left)]
    return html_card(f"Add {rank}", html_player(target.player, tags) + figures, reasons)


def _html_watched(watched: Watched) -> str:
    body = html_player(watched.player, []) + html_figures(watched.player, "")
    return html_card("Trending", body, [describe_watched(watched)])


def html_section(league: League, advice: WaiverAdvice) -> str:
    """A team's waiver targets, to go under its lineup on the HTML page."""
    parts = [f"<h3>{_heading(advice)}</h3>"]
    if not advice.targets:
        parts.append(f"<p>{html_prose(advice.note or NO_MOVE)}</p>")
    else:
        parts.append(
            '<p class="soft">The points each move adds to your best lineup, and the '
            "probability that it adds any.</p>"
        )
        parts += [
            _html_target(rank, target, advice.budget_left)
            for rank, target in enumerate(advice.targets, start=1)
        ]
        if _is_keeper(league):
            parts.append(f'<p class="soft">{html_prose(KEEPER_NOTE)}</p>')
    if advice.watched:
        parts.append("<h3>Most added on Sleeper and free in this league</h3>")
        parts += [_html_watched(watched) for watched in advice.watched]
    return "\n".join(parts)
