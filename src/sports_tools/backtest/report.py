"""The backtest's results, as text for the terminal and as one HTML page with a chart.

The HTML page stands alone: its styles and its chart are inline and it loads nothing.
Everything in it is a total across many players and made-up teams, built from nflverse's
public results, so it holds no league data unless a league's name is in the scoring line.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from html import escape

from sports_tools.backtest.leagues import same_game_pairs
from sports_tools.backtest.models import GradedCall, WeekReplay
from sports_tools.backtest.scores import (
    EVEN_BRIER,
    EVEN_LOG_LOSS,
    Accuracy,
    Band,
    GapCheck,
    Link,
    SpreadFit,
    Verdict,
    accuracy,
    bands,
    brier_score,
    calibration_gap,
    check_gap,
    fit_spread_scale,
    log_loss,
    measure_link,
    summarize,
)
from sports_tools.lineup.confidence import SAME_GAME_LINK
from sports_tools.lineup.report import CSS
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.projections.sources import DEFAULT_SOURCE, DESCRIPTIONS
from sports_tools.projections.spread import SPREAD_SCALE
from sports_tools.sleeper.models import RosterSlots

TITLE = "Backtest of the projections and the start/sit confidence"

NO_CALLS = "No start/sit call could be graded."

# A best-fitting spread within this of 1 is called about right, when it has no range.
ABOUT_RIGHT = 0.05

# A best-fitting spread that chance could move by more than this multiple either way has
# a wide range, and the line says what would narrow it.
WIDE_RANGE = 1.05

# Past this multiple either way, the range says only that the weeks are too few.
NO_RANGE = 1.5

# A measured same-game link within this of the setting fits it, whatever the margin. A
# link of this size moves the spread of a call by less than 3%.
LINK_ABOUT_RIGHT = 0.05

NOTES = (
    "Each week is projected from only what was known before it, with the data cut down to "
    "that season and the one before, which is what the weekly commands load.",
    "The one figure from the week itself is each game's betting line, which nflverse keeps "
    "as it stood near kickoff. The weekly commands see an earlier line.",
    "Only players who went on to play are counted, because a projection assumes the player "
    "plays. So this says nothing about injuries and late scratches.",
    "The leagues are made up: the best-projected players at each position, dealt at random "
    "into teams. Your own rosters are not used, and their calls can differ.",
    "Calls from one week share players and games, so each margin treats a week as one "
    "unit. A difference inside its margin is what chance alone would do.",
    "So the figures rest on the weeks replayed, not on the number of calls. More made-up "
    "leagues deal the same weeks again and steady the figures only a little. More "
    "seasons, with --seasons, are what narrow a margin.",
)


@dataclass(frozen=True)
class Setup:
    """What was replayed, and how."""

    seasons: Sequence[int]
    # The scoring rules, as the end of "Scoring: ...".
    scoring: str
    slots: RosterSlots
    teams: int
    leagues: int
    seed: int
    first_week: int = 1
    # The smallest projection counted in the accuracy table.
    min_points: float = 0.0
    # How much wider the spreads the replay used are than the typical miss.
    applied_scale: float = SPREAD_SCALE
    # The link the calls put between two players in the same game.
    applied_link: float = SAME_GAME_LINK
    # The projection source replayed, by its name in `projections/sources.py`.
    source: str = DEFAULT_SOURCE


@dataclass(frozen=True)
class BacktestReport:
    generated: datetime
    setup: Setup
    # How many weeks were replayed, and how many projections were graded in them.
    weeks: int
    projections: int
    bands: Sequence[Band]
    # Every call together. None when no call was graded.
    overall: Band | None
    # The calls between two players in the same game, and the rest.
    same_game: Band | None
    other_games: Band | None
    brier: float | None
    log_loss: float | None
    calibration_gap: float | None
    # The multiple of every spread that fitted the calls best, with its range.
    spread_fit: SpreadFit | None
    accuracy: Sequence[Accuracy]
    # The link measured between two players in the same game: across every pair who could
    # have met in one call, then across the teammates and the opponents among them.
    link: Link | None = None
    teammates: Link | None = None
    opponents: Link | None = None
    # The gap the confident calls projected against the gap the players finished with.
    gap: GapCheck | None = None


def build_report(
    weeks: Sequence[WeekReplay], calls: Sequence[GradedCall], setup: Setup, generated: datetime
) -> BacktestReport:
    """Score a replay and the calls graded from it."""
    players = [player for week in weeks for player in week.players]
    found = bands(calls)
    pairs = same_game_pairs(weeks, setup.slots, teams=setup.teams)
    return BacktestReport(
        generated=generated,
        setup=setup,
        weeks=len(weeks),
        projections=len(players),
        bands=found,
        overall=summarize(calls),
        same_game=summarize([call for call in calls if call.same_game]),
        other_games=summarize([call for call in calls if not call.same_game]),
        brier=brier_score(calls),
        log_loss=log_loss(calls),
        calibration_gap=calibration_gap(found),
        spread_fit=fit_spread_scale(calls),
        accuracy=accuracy(players, setup.min_points),
        link=measure_link(pairs),
        teammates=measure_link([pair for pair in pairs if pair.teammates]),
        opponents=measure_link([pair for pair in pairs if not pair.teammates]),
        gap=check_gap(calls),
    )


def join(items: Sequence[str]) -> str:
    """A list as it is written in a sentence: "a", "a and b", "a, b and c"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def band_label(band: Band) -> str:
    return f"{band.low:.0%} to {band.high:.0%}"


def difference(band: Band) -> str:
    """A band's difference in percentage points, with its margin when there is one."""
    text = f"{band.difference * 100:+.1f}"
    return text if band.margin is None else f"{text} ± {band.margin * 100:.1f}"


def setup_lines(report: BacktestReport) -> list[str]:
    setup = report.setup
    seasons = join([str(season) for season in setup.seasons])
    start = f", from week {setup.first_week}" if setup.first_week > 1 else ""
    slots = ", ".join(setup.slots.starting)
    return [
        f"Season{'' if len(setup.seasons) == 1 else 's'} {seasons}{start}: "
        f"{report.weeks:,} finished week{'' if report.weeks == 1 else 's'} replayed, "
        f"{report.projections:,} projections graded.",
        f"Scoring: {setup.scoring}.",
        f"Projections: {DESCRIPTIONS.get(setup.source, setup.source)}.",
        f"Made-up leagues: {setup.leagues:,} a week, each of {setup.teams:,} teams starting "
        f"{slots} with a bench of {setup.slots.bench} (seed {setup.seed}).",
        f"Spreads: the typical past miss times {setup.applied_scale:.2f}, the setting the "
        "weekly commands use (SPREAD_SCALE).",
    ]


def headline(overall: Band) -> str:
    """What the calls as a whole came to, in a sentence."""
    start = (
        f"The calls said {overall.stated:.1%} on average and were right "
        f"{overall.right:.1%} of the time"
    )
    endings = {
        Verdict.IN_LINE: "which is in line with each other.",
        Verdict.TOO_CONFIDENT: "so the confidence figures ran too high.",
        Verdict.TOO_CAUTIOUS: "so the confidence figures ran too low.",
        Verdict.TOO_FEW: "over too few weeks to say whether that gap is chance.",
    }
    return f"{start}, {endings[overall.verdict]}"


def spread_line(fit: SpreadFit, applied: float = SPREAD_SCALE) -> str:
    """What the best-fitting spread says about the spreads the calls used.

    The fit is measured against the spreads as used, which already hold the `applied`
    setting, so the setting that would have fitted best is the two multiplied. With a
    range, the verdict is whether the spreads as used are inside it.
    """
    scale = fit.scale
    start = f"Best-fitting spread: {scale:.2f} times the spreads used"
    holds = f"The spreads used already hold the setting of {applied:.2f} (SPREAD_SCALE)"
    if fit.low is None or fit.high is None or fit.margin is None:
        if abs(scale - 1.0) <= ABOUT_RIGHT:
            verdict = "so the spreads are about the right size for these calls"
        elif scale > 1.0:
            verdict = (
                f"so the calls would have fitted best with every spread {scale - 1.0:.0%} wider"
            )
        else:
            verdict = (
                f"so the calls would have fitted best with every spread {1.0 - scale:.0%} narrower"
            )
        return (
            f"{start}, {verdict}. {holds}, so the setting that fits these calls best is "
            f"{scale * applied:.2f}. These calls cannot say how steady that figure is."
        )
    if fit.margin > NO_RANGE:
        return (
            f"{start}, but these {fit.weeks:,} weeks are too few to pin it down: spreads "
            f"far narrower and far wider fit them about as well. {holds}, so the setting "
            f"that fits best is {scale * applied:.2f}, which says little yet."
        )
    if fit.fits(1.0):
        verdict = "so the spreads are the right size as far as these weeks can tell"
    else:
        verdict = (
            f"so the calls would have fitted better with {'wider' if scale > 1.0 else 'narrower'} "
            "spreads"
        )
    line = (
        f"{start}. Anything from {fit.low:.2f} to {fit.high:.2f} fits these {fit.weeks:,} "
        f"weeks about as well, {verdict}. {holds}, so the setting that fits best is "
        f"{scale * applied:.2f}, and {fit.low * applied:.2f} to {fit.high * applied:.2f} "
        "would do about as well."
    )
    if fit.margin > WIDE_RANGE:
        line += (
            " That range is wide because the weeks are few: more seasons narrow it, and "
            "more leagues hardly do."
        )
    return line


def _against(miss: float) -> str:
    """A miss as it reads in a sentence: "1.2 points below"."""
    return f"{abs(miss):.1f} points {'below' if miss < 0.0 else 'above'}"


def gap_line(gap: GapCheck) -> str:
    """Whether the gaps the confident calls projected were there in the results."""
    shortfall = f"{gap.shortfall:+.1f}"
    if gap.margin is not None:
        shortfall += f" ± {gap.margin:.1f}"
    start = (
        f"Calls stated at {gap.floor:.0%} or more: across {gap.calls:,} "
        f"call{'' if gap.calls == 1 else 's'} the starter was projected {gap.projected:.1f} "
        f"points ahead and finished {gap.finished:.1f} ahead ({shortfall})"
    )
    if gap.held is None:
        return f"{start}, over too few weeks to say whether that is chance."
    if gap.held:
        return f"{start}, which is inside its margin, so the projected gaps held up."
    misses = (
        f"The starter scored {_against(gap.starter_miss)} his projection and the other "
        f"player {_against(gap.other_miss)} his."
    )
    if gap.shortfall < 0.0:
        return (
            f"{start}. {misses} So the gaps these calls rest on were projected too wide, "
            "which makes the calls too confident. That is a matter for the projections: a "
            "wider spread offsets it on average and does not cure it."
        )
    return (
        f"{start}. {misses} So the gaps these calls rest on were projected too narrow, "
        "which makes the calls too cautious. That is a matter for the projections and not "
        "the spreads."
    )


def signed(value: float) -> str:
    """A link to two decimal places with its sign, and never "-0.00"."""
    return f"{round(value, 2) + 0.0:+.2f}"


def link_line(report: BacktestReport) -> str | None:
    """What the pairs in one game say about the link the calls put between them.

    The measured link is the setting that would fit best. When it fits the setting in use
    and the same-game calls are still outside their margin, the line says that the link
    is not why. None when no pair could be measured.
    """
    link = report.link
    if link is None:
        return None
    applied = report.setup.applied_link
    parts = [
        (name, part)
        for name, part in (("teammates", report.teammates), ("opponents", report.opponents))
        if part is not None
    ]
    measured = signed(link.value)
    if link.margin is not None:
        measured += f" ± {link.margin:.2f}"
    split = join([f"{name} {signed(part.value)}" for name, part in parts])
    start = (
        f"Link between two players in the same game: {measured} across {link.pairs:,} "
        f"pair{'' if link.pairs == 1 else 's'} who could meet in one call"
        f"{f' ({split})' if split else ''}. 0 is no link, and 1 is two scores that "
        f"rise and fall as one. The calls use a link of {applied:.2f} (SAME_GAME_LINK)"
    )
    fits = link.fits(applied, LINK_ABOUT_RIGHT)
    if fits is None:
        return f"{start}, and these are too few weeks to say whether that fits."
    if not fits:
        return f"{start}, and the setting that fits these pairs best is {signed(link.value)}."
    apart = [name for name, part in parts if part.fits(applied, LINK_ABOUT_RIGHT) is False]
    if apart:
        return (
            f"{start}, which fits the pairs taken together but not the {join(apart)} "
            "alone, so one setting may not be enough for both."
        )
    line = f"{start}, which fits these pairs."
    same_game = report.same_game
    if same_game is not None and same_game.verdict in (Verdict.TOO_CAUTIOUS, Verdict.TOO_CONFIDENT):
        line += (
            " So the link is not why the same-game calls above are outside their margin. "
            "They are few and change with the teams dealt: try more --leagues or another "
            "--seed before reading much into them."
        )
    return line


def score_lines(report: BacktestReport) -> list[str]:
    """The scores under the calibration table, one sentence each."""
    lines = []
    if report.overall is not None:
        lines.append(headline(report.overall))
    if report.brier is not None:
        lines.append(
            f"Brier score: {report.brier:.3f}. A 50% guess on every call scores "
            f"{EVEN_BRIER:.3f}, and lower is better."
        )
    if report.log_loss is not None:
        lines.append(f"Log loss: {report.log_loss:.3f}. A 50% guess scores {EVEN_LOG_LOSS:.3f}.")
    if report.calibration_gap is not None:
        lines.append(
            "Average gap between stated and right across the bands: "
            f"{report.calibration_gap * 100:.1f} points."
        )
    if report.spread_fit is not None:
        lines.append(spread_line(report.spread_fit, report.setup.applied_scale))
    if report.gap is not None:
        lines.append(gap_line(report.gap))
    for title, band in (
        ("Two players in the same game", report.same_game),
        ("Two players in different games", report.other_games),
    ):
        if band is not None:
            lines.append(
                f"{title}: {band.calls:,} calls, stated {band.stated:.1%}, "
                f"right {band.right:.1%} ({difference(band)}, {band.verdict})."
            )
    link = link_line(report)
    if link is not None and report.overall is not None:
        lines.append(link)
    return lines


def accuracy_title(report: BacktestReport) -> str:
    floor = report.setup.min_points
    if floor <= 0:
        return "Projections against results"
    return f"Projections against results, for players projected for {floor:g} points or more"


def _band_row(label: str, band: Band) -> str:
    return (
        f"  {label:<12}{band.calls:>9,}{band.stated:>10.1%}{band.right:>9.1%}"
        f"   {difference(band):<16}{band.verdict}"
    )


def _accuracy_row(row: Accuracy) -> str:
    return (
        f"  {row.position:<5}{row.players:>8,}{row.projected:>11.1f}{row.scored:>8.1f}"
        f"{row.bias:>+7.1f}{row.typical_miss:>14.1f}{row.average_miss:>14.1f}"
        f"{row.within_one:>10.0%}{row.within_two:>10.0%}"
    )


def render_text(report: BacktestReport) -> str:
    """The results for the terminal."""
    lines = [TITLE, *setup_lines(report), ""]
    if report.overall is None:
        lines.append(NO_CALLS)
    else:
        lines.append(f"Start/sit calls: {report.overall.calls:,} graded")
        lines.append(
            f"  {'Stated':<12}{'Calls':>9}{'Average':>10}{'Right':>9}   {'Difference':<16}Verdict"
        )
        lines += [_band_row(band_label(band), band) for band in report.bands]
        lines.append(_band_row("All calls", report.overall))
        lines += ["", *(f"  {line}" for line in score_lines(report))]
    if report.accuracy:
        lines += ["", accuracy_title(report)]
        lines.append(
            f"  {'Pos':<5}{'Players':>8}{'Projected':>11}{'Scored':>8}{'Bias':>7}"
            f"{'Typical miss':>14}{'Average miss':>14}{'Within 1':>10}{'Within 2':>10}"
        )
        lines += [_accuracy_row(row) for row in report.accuracy]
        lines.append(
            "  Within 1 and Within 2 are the share of results inside one spread of the "
            "projection and inside two. Normal scores would give about 68% and 95%."
        )
    lines += ["", *NOTES, ATTRIBUTION]
    return "\n".join(lines)


# The chart's size and the range of both its axes, in its own units.
CHART_SIZE = 320
CHART_PAD = 40
CHART_LOW, CHART_HIGH = 0.4, 1.0
CHART_TICKS = (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)

BACKTEST_CSS = """
table { border-collapse: collapse; font-variant-numeric: tabular-nums; margin: 0.5rem 0;
  width: 100%; }
th, td { border-bottom: 1px solid var(--line); padding: 0.3rem 0.4rem; text-align: right; }
th:first-child, td:first-child, th:last-child, td:last-child { text-align: left; }
.scroll { overflow-x: auto; }
svg { display: block; height: auto; margin: 0.5rem 0; max-width: 24rem; width: 100%; }
svg text { fill: currentColor; font-size: 11px; }
svg .axis { stroke: var(--soft); stroke-width: 1; }
svg .grid { stroke: var(--line); stroke-width: 1; }
svg .even { stroke: var(--soft); stroke-dasharray: 4 4; stroke-width: 1; }
svg .band { fill: var(--new); stroke: var(--new); stroke-width: 2; }
""".strip()


def _place(chance: float) -> float:
    """Where a probability sits along either axis of the chart, from 0 to 1."""
    held = min(max(chance, CHART_LOW), CHART_HIGH)
    return (held - CHART_LOW) / (CHART_HIGH - CHART_LOW)


def _across(chance: float) -> float:
    return CHART_PAD + _place(chance) * (CHART_SIZE - 2 * CHART_PAD)


def _up(chance: float) -> float:
    return CHART_SIZE - CHART_PAD - _place(chance) * (CHART_SIZE - 2 * CHART_PAD)


def chart(found: Sequence[Band]) -> str:
    """The calibration chart: each band's share of right calls against what it stated."""
    low, high = CHART_PAD, CHART_SIZE - CHART_PAD
    parts = [
        f'<svg viewBox="0 0 {CHART_SIZE} {CHART_SIZE}" role="img" '
        'aria-label="Calibration chart: how often the calls in each band were right, '
        'against the confidence they stated">'
    ]
    for tick in CHART_TICKS:
        x, y = _across(tick), _up(tick)
        parts.append(f'<line class="grid" x1="{x:.1f}" y1="{low}" x2="{x:.1f}" y2="{high}"/>')
        parts.append(f'<line class="grid" x1="{low}" y1="{y:.1f}" x2="{high}" y2="{y:.1f}"/>')
        parts.append(f'<text x="{x:.1f}" y="{high + 14}" text-anchor="middle">{tick:.0%}</text>')
        parts.append(f'<text x="{low - 6}" y="{y + 4:.1f}" text-anchor="end">{tick:.0%}</text>')
    parts.append(f'<line class="axis" x1="{low}" y1="{high}" x2="{high}" y2="{high}"/>')
    parts.append(f'<line class="axis" x1="{low}" y1="{low}" x2="{low}" y2="{high}"/>')
    # Calls on this line were right exactly as often as they said they would be.
    parts.append(
        f'<line class="even" x1="{_across(CHART_LOW):.1f}" y1="{_up(CHART_LOW):.1f}" '
        f'x2="{_across(CHART_HIGH):.1f}" y2="{_up(CHART_HIGH):.1f}"/>'
    )
    for band in found:
        x = _across(band.stated)
        if band.margin is not None:
            top, bottom = _up(band.right + band.margin), _up(band.right - band.margin)
            parts.append(
                f'<line class="band" x1="{x:.1f}" y1="{top:.1f}" x2="{x:.1f}" y2="{bottom:.1f}"/>'
            )
        parts.append(
            f'<circle class="band" cx="{x:.1f}" cy="{_up(band.right):.1f}" r="4">'
            f"<title>{escape(band_label(band))}: stated {band.stated:.1%}, "
            f"right {band.right:.1%}</title></circle>"
        )
    parts.append(
        f'<text x="{CHART_SIZE / 2}" y="{CHART_SIZE - 4}" text-anchor="middle">'
        "Confidence stated</text>"
    )
    parts.append(
        f'<text x="12" y="{CHART_SIZE / 2}" text-anchor="middle" '
        f'transform="rotate(-90 12 {CHART_SIZE / 2})">Calls that were right</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def _html_table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    head = "".join(f"<th>{escape(cell)}</th>" for cell in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


CALLS_HEADER = ("Stated", "Calls", "Average stated", "Right", "Difference", "Verdict")

CHART_NOTE = (
    "Each dot is one band of calls, with a bar for its margin of error. A dot on the "
    "dashed line was right as often as it said. Below the line the calls were too "
    "confident, and above it too cautious."
)

ACCURACY_HEADER = (
    "Position",
    "Players",
    "Projected",
    "Scored",
    "Bias",
    "Typical miss",
    "Average miss",
    "Within 1 spread",
    "Within 2 spreads",
)

ACCURACY_NOTE = (
    "Points are fantasy points. The typical miss is the root mean square of the misses, "
    "which is what the spread estimates. Normal scores would land within one spread "
    "about 68% of the time and within two about 95%."
)


def _html_band(label: str, band: Band) -> list[str]:
    return [
        label,
        f"{band.calls:,}",
        f"{band.stated:.1%}",
        f"{band.right:.1%}",
        difference(band),
        str(band.verdict),
    ]


def calls_title(report: BacktestReport) -> str:
    if report.overall is None:
        return "Start/sit calls"
    return f"Start/sit calls: {report.overall.calls:,} graded"


def calls_rows(report: BacktestReport) -> list[list[str]]:
    """The calibration table under `CALLS_HEADER`: a row for each band, then every call."""
    if report.overall is None:
        return []
    rows = [_html_band(band_label(band), band) for band in report.bands]
    rows.append(_html_band("All calls", report.overall))
    return rows


def accuracy_rows(report: BacktestReport) -> list[list[str]]:
    """The accuracy table under `ACCURACY_HEADER`: a row for each position."""
    return [
        [
            row.position,
            f"{row.players:,}",
            f"{row.projected:.1f}",
            f"{row.scored:.1f}",
            f"{row.bias:+.1f}",
            f"{row.typical_miss:.1f}",
            f"{row.average_miss:.1f}",
            f"{row.within_one:.0%}",
            f"{row.within_two:.0%}",
        ]
        for row in report.accuracy
    ]


def _html_calls(report: BacktestReport) -> str:
    if report.overall is None:
        return f"<h2>{calls_title(report)}</h2>\n<p>{NO_CALLS}</p>"
    scores = "".join(f"<li>{escape(line)}</li>" for line in score_lines(report))
    return "\n".join(
        [
            f"<h2>{calls_title(report)}</h2>",
            chart(report.bands),
            f'<p class="soft">{CHART_NOTE}</p>',
            _html_table(CALLS_HEADER, calls_rows(report)),
            f"<ul>{scores}</ul>",
        ]
    )


def _html_accuracy(report: BacktestReport) -> str:
    if not report.accuracy:
        return ""
    return (
        f"<h2>{escape(accuracy_title(report))}</h2>\n"
        f"{_html_table(ACCURACY_HEADER, accuracy_rows(report))}\n"
        f'<p class="soft">{ACCURACY_NOTE}</p>'
    )


def render_html(report: BacktestReport) -> str:
    """The results as one self-contained HTML page."""
    setup = "".join(f"<p>{escape(line)}</p>" for line in setup_lines(report))
    notes = "".join(f"<p>{escape(note)}</p>" for note in (*NOTES, ATTRIBUTION))
    generated = report.generated.strftime("%Y-%m-%d %H:%M %Z").strip()
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(TITLE)}</title>\n<style>\n{CSS}\n{BACKTEST_CSS}\n</style>\n"
        "</head>\n<body>\n"
        f'<header><h1>{escape(TITLE)}</h1><p class="soft">Generated {escape(generated)}.</p>'
        f"{setup}</header>\n"
        f"<main>\n{_html_calls(report)}\n{_html_accuracy(report)}\n</main>\n"
        f'<footer class="soft">{notes}</footer>\n</body>\n</html>\n'
    )
