"""The review of a season's lineups, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository. Projections are estimates and get one decimal place in the
other reports. The figures here are results, so they keep Sleeper's two.
"""

from collections.abc import Sequence

from sports_tools.lineup.report import percent
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.projections.sources import DESCRIPTIONS
from sports_tools.review.lineups import Calls, Scored, Summary, Swap, WeekReview, summarize
from sports_tools.review.season import SeasonReview, TeamReview
from sports_tools.waivers.report import weeks_label

NOTES = (
    "Points are what each player scored under the league's own rules, as Sleeper recorded them.",
    "The best lineup is picked with the results in hand. Nobody could have set it every "
    "week: it shows what was there, not what could have been known.",
    "The tool's lineup is the one `sports-tools start-sit` would have picked from your "
    "lineup and bench, with each week projected from only the results before it.",
    "A stated percentage is the probability the tool gave that its pick would outscore "
    "yours. One season of calls is too few to judge those figures by: `sports-tools "
    "backtest` checks them on many more.",
    "A player did not play when his team had a game and nflverse has no statistics for him "
    "that week, which is also true of a player who was on the field and recorded none. The "
    "replay sits such a starter. The tool could only have sat him if Sleeper listed him as "
    "out before kickoff.",
    "The replay uses each game's betting line as it stood near kickoff, and each player's "
    "position as Sleeper lists it now.",
    "Sleeper's past weeks do not say who was on the reserve or taxi list, so every player "
    "who was not starting counts as bench.",
)

TABLE_HEADER = ("Week", "Yours", "Best", "On bench", "Tool", "Tool - yours", "Result")
# How wide each of the table's columns is in the terminal, the result aside.
WIDTHS = (4, 10, 10, 10, 10, 14)

HEADER = (
    "  "
    + "".join(f"{name:>{width}}" for name, width in zip(TABLE_HEADER[:-1], WIDTHS, strict=True))
    + f"  {TABLE_HEADER[-1]}"
)


def title(report: SeasonReview) -> str:
    return f"Review of the lineups you set in {weeks_label(report.weeks)} of {report.season}"


def source_line(report: SeasonReview) -> str:
    """The projections the tool's lineups were picked with."""
    return f"Projections: {DESCRIPTIONS[report.source]}."


def nothing_finished(season: int) -> str:
    """Why a season has nothing to review yet, as a clause: the command puts "error:" first."""
    return f"no week of {season} is finished yet, so there is nothing to review."


def not_finished(season: int, week: int) -> str:
    """Why a week has nothing to review, as a clause."""
    return (
        f"week {week} of {season} is not finished, or nflverse has not published its results yet."
    )


def amount(points: float) -> str:
    return f"{points:,.2f}"


def counted(number: int, noun: str) -> str:
    """A count with its noun: "1 call" or "3 calls"."""
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def describe(player: Scored, *, points: bool = True) -> str:
    details = [player.position] if player.position else []
    if points:
        details.append(f"{player.points:.2f}")
    return f"{player.name} ({', '.join(details)})" if details else player.name


def describe_swap(swap: Swap) -> str:
    """One difference from the owner's lineup, with the points it would have added."""
    if swap.start is None:
        change = f"Nobody at {swap.slot}"
    else:
        change = f"{describe(swap.start)} at {swap.slot}"
    if swap.sit is None:
        change += ", which you left empty"
    elif swap.bye:
        change += f" in place of {describe(swap.sit, points=False)}, who was on a bye"
    elif swap.absent:
        change += f" in place of {describe(swap.sit, points=False)}, who did not play"
    else:
        change += f" in place of {describe(swap.sit)}"
    text = f"{change}: {swap.gain:+.2f}"
    if swap.confidence is None:
        return text
    flip = ", a coin flip" if swap.coin_flip else ""
    return f"{text}. It stated {percent(swap.confidence)}{flip}."


def result(week: WeekReview) -> str:
    """How the week's game ended. Empty in a week without an opponent."""
    if week.score is None or week.opponent_score is None:
        return ""
    if week.score == week.opponent_score:
        outcome = "Tied"
    else:
        outcome = "Won" if week.score > week.opponent_score else "Lost"
    return f"{outcome} {week.score:.2f} to {week.opponent_score:.2f}"


def _a_week(points: float, weeks: int) -> str:
    """The same figure for each week, as a clause. Empty for a single week."""
    return f", {amount(points / weeks)} a week" if weeks > 1 else ""


def weeks_line(weeks: tuple[WeekReview, ...]) -> str:
    if len(weeks) == 1:
        return f"1 week reviewed: week {weeks[0].week}."
    return f"{len(weeks)} weeks reviewed, from week {weeks[0].week} to week {weeks[-1].week}."


def best_line(summary: Summary) -> str:
    """The owner's lineups against the best there were."""
    scored = f"Your lineups scored {amount(summary.points)} points"
    left = summary.left_on_bench
    if left <= 0:
        return f"{scored}, and no lineup you could have set would have scored more."
    share = "" if summary.share is None else f": you got {summary.share:.0%} of what was there"
    return (
        f"{scored}. The best lineup there was each week comes to {amount(summary.best_points)}, "
        f"so {amount(left)} points stayed on your bench{_a_week(left, summary.weeks)}{share}."
    )


def tool_line(summary: Summary, swaps: int) -> str:
    """The tool's lineups against the owner's."""
    scored = f"The tool's lineups would have scored {amount(summary.tool_points)}"
    if not swaps:
        return f"{scored}, the same as yours: it would have started the same players."
    share = (
        "" if summary.tool_share is None else f", and {summary.tool_share:.0%} of what was there"
    )
    gain = summary.tool_gain
    if gain == 0:
        # It would have changed starters, and what the changes added and cost came out level.
        return f"{scored}, the same as yours{share}. Its changes cancel out:"
    against = (
        f"which is {amount(abs(gain))} {'more' if gain > 0 else 'fewer'} than yours"
        f"{_a_week(abs(gain), summary.weeks)}"
    )
    return f"{scored}, {against}{share}. That difference is made of:"


def calls_line(calls: Calls) -> str:
    """The calls between two players who both played, and how they went."""
    level = f", with {calls.level} level" if calls.level else ""
    text = (
        f"{calls.points:+,.2f} from {counted(calls.count, 'call')} between two players who "
        f"both played. The tool's pick outscored yours {counted(calls.tool_ahead, 'time')}, "
        f"and yours outscored its pick {counted(calls.owner_ahead, 'time')}{level}."
    )
    if calls.stated is None:
        return text
    if calls.coin_flips == 1:
        flips = ", and 1 of the calls was a coin flip by its own measure"
    elif calls.coin_flips:
        flips = f", and {calls.coin_flips} of the calls were coin flips by its own measure"
    else:
        flips = ""
    return f"{text} It stated {percent(calls.stated)} on average for its picks{flips}."


def breakdown(summary: Summary) -> list[str]:
    """Where the difference between the tool's lineups and the owner's comes from."""
    lines = []
    if summary.calls.count:
        lines.append(calls_line(summary.calls))
    if summary.byes:
        lines.append(
            f"{summary.bye_points:+,.2f} from replacing {counted(summary.byes, 'starter')} "
            f"of yours who {'was' if summary.byes == 1 else 'were'} on a bye. The schedule "
            "says so before the week, and the tool never starts a player on a bye."
        )
    if summary.absent:
        lines.append(
            f"{summary.absent_points:+,.2f} from replacing "
            f"{counted(summary.absent, 'starter')} of yours who did not play. The replay "
            "only knows that afterwards, where the tool sits a player once Sleeper lists "
            "him as out."
        )
    if summary.empty:
        lines.append(
            f"{summary.empty_points:+,.2f} from filling {counted(summary.empty, 'slot')} "
            "you left empty."
        )
    return lines


def record_line(summary: Summary) -> str | None:
    """The record as played and with the other lineups. None without an opponent."""
    if summary.record is None:
        return None
    return (
        f"Record: {summary.record} as played. With the tool's lineups against the same "
        f"opponents' scores: {summary.tool_record}. With the best lineups: {summary.best_record}."
    )


def summary_lines(weeks: tuple[WeekReview, ...]) -> list[str]:
    """A team's season in a few sentences. The breakdown's lines are indented."""
    summary = summarize(weeks)
    swaps = sum(len(week.tool_swaps) for week in weeks)
    lines = [weeks_line(weeks), best_line(summary), tool_line(summary, swaps)]
    lines += [f"  {line}" for line in breakdown(summary)]
    record = record_line(summary)
    return [*lines, record] if record else lines


def table_row(week: WeekReview) -> tuple[str, ...]:
    """A week's row of the table, in the order of `TABLE_HEADER`."""
    return (
        str(week.week),
        f"{week.points:.2f}",
        f"{week.best_points:.2f}",
        f"{week.left_on_bench:.2f}",
        f"{week.tool_points:.2f}",
        f"{week.tool_gain:+.2f}",
        result(week),
    )


def _row(week: WeekReview) -> str:
    *figures, outcome = table_row(week)
    cells = "".join(f"{cell:>{width}}" for cell, width in zip(figures, WIDTHS, strict=True))
    return f"  {cells}  {outcome}".rstrip()


def week_lines(week: WeekReview) -> list[str]:
    """What the tool and the best lineup would have changed in one week."""
    if not week.tool_swaps and not week.best_swaps:
        return [
            f"Week {week.week}: you set the best lineup there was, and the tool would have "
            "set the same one."
        ]
    lines = [f"Week {week.week}"]
    if week.tool_swaps:
        lines.append("  The tool would have started")
        lines += [f"    {describe_swap(swap)}" for swap in week.tool_swaps]
    else:
        lines.append("  The tool would have started the same players.")
    if week.best_swaps:
        lines.append("  The best lineup started")
        lines += [f"    {describe_swap(swap)}" for swap in week.best_swaps]
    else:
        lines.append("  You set the best lineup there was.")
    return lines


def _text_team(team: TeamReview) -> str:
    entry = team.entry
    name = f": {entry.lineup.team_name}" if entry.lineup else ""
    lines = [f"{entry.league.name} ({entry.league.season}){name}"]
    if team.skipped is not None:
        return "\n".join([*lines, f"  {team.skipped}"])
    lines += [f"  {line}" for line in summary_lines(team.weeks)]
    lines += ["", HEADER, *(_row(week) for week in team.weeks), ""]
    lines += [f"  {line}" for week in team.weeks for line in week_lines(week)]
    return "\n".join(lines)


def graded_line(weeks: Sequence[int]) -> str:
    """The weeks a draft, trades or waiver moves are graded on."""
    return f"Graded on {weeks_label(weeks)}."


def notes() -> list[str]:
    """The notes under the review, the credit for the statistics last."""
    return [*NOTES, ATTRIBUTION]


def review_link(season: int, week: int | None) -> str:
    """The words of a link to the review of a week that is over, or of a season."""
    if week is None:
        return f"Review the lineups you set in {season}"
    return f"Review the lineup you set in week {week}"


def render_text(report: SeasonReview) -> str:
    """The review for the terminal."""
    header = f"{title(report)}\n{source_line(report)}"
    sections = [_text_team(team) for team in report.teams]
    return "\n\n".join([header, *sections, "\n".join(notes())])
