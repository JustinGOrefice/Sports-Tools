"""The review of the owner's waiver moves, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository. The figures are results, so they keep two decimal places,
as the other reviews do.
"""

from collections.abc import Mapping

from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.review.draft import Outcome
from sports_tools.review.report import amount, counted, graded_line
from sports_tools.review.trade_report import joined, nothing_to_grade, out_line, possessive, team
from sports_tools.review.waiver_review import TeamWaivers, WaiversReview
from sports_tools.review.waivers import Dropped, Move, Pickup, WaiversSummary
from sports_tools.waivers.report import KEEPER_TYPES, weeks_label

NOTES = (
    "In the lineup means a pickup's points in your lineup in the weeks after the move, as "
    "Sleeper recorded them. Points on the bench, or after he was dropped or traded, gave "
    "your team nothing.",
    "Since the move means what a player scored in the weeks after it wherever he played, "
    "worked out from nflverse's statistics under the league's own rules. It is hindsight: "
    "what you would have had if the pickup, or the player dropped for him, had been started "
    "every week.",
    "Best free agent means the player of the same position who was on nobody's roster that "
    "week, as Sleeper shows the rosters once the week's moves were made, and went on to "
    "score the most, if he scored more than your pickup. That is hindsight too. A player "
    "another team had on IR or its taxi squad that week is not shown on its roster, but he "
    "is not free either: he counts as rostered when a later week lists him on a roster "
    "with no claim or free-agent move putting him there.",
    "A week counts when its first game kicked off after the move went through. A week of "
    "the playoffs without a game, and the weeks after your team was out of the league, "
    "count for nothing on any measure.",
    "All three measures are results. An injury after a pickup counts as much as a bad "
    "choice does. The tool's own waiver call for a past week is not replayed, so there is "
    "nothing of its own to compare.",
    "A claim that failed is listed with its bid, the claim that took the player where "
    "another did, and what he scored since.",
    "Team defences and individual defenders have no statistics here, so they count only in "
    "the lineup.",
    "Weeks started counts the weeks he was in the lineup out of the weeks he was on the "
    "active roster, as Sleeper lists it for each week. That list leaves out the reserve and "
    "taxi lists, so a week a player spent on IR counts as a week he was not on the roster.",
    "Sleeper's transactions are read week by week, from week 1 to the last finished week.",
)

KEEPER_NOTE = (
    "This is a keeper or dynasty league. A player there can be worth more than this "
    "season, which is all that is counted here."
)

PLAYER_WIDTH = 34

# The columns of a table of the players a move picked up.
PICKUP_COLUMNS = (
    "Pickup",
    "In the lineup",
    "Weeks started",
    "Since the move",
    "Best free agent at his position since",
)


def _header() -> str:
    pickup, started, weeks, since, best = PICKUP_COLUMNS
    return f"      {pickup:<{PLAYER_WIDTH}}{started:>15}{weeks:>15}{since:>16}  {best}"


HEADER = _header()


def title(report: WaiversReview) -> str:
    return f"Review of your teams' waiver claims and free-agent moves in {report.season}"


def describe(player: Pickup | Dropped | Outcome) -> str:
    return f"{player.name} ({player.position})" if player.position else player.name


def kind(move: Move) -> str:
    return "waiver claim" if move.is_claim else "free-agent move"


def taken_by(move: Move, roster: int, names: Mapping[int, str]) -> str | None:
    """Whose claim took the player a failed claim asked for, and for how much."""
    if move.winning_bid is None:
        return None
    bid = f"claim for ${move.winning_bid} took him."
    if move.winner == roster:
        return f"Your other {bid}"
    if move.winner is None:
        return f"A {bid}"
    whose = possessive(team(names, move.winner))
    return f"{whose[0].upper()}{whose[1:]} {bid}"


def heading(move: Move, roster: int, names: Mapping[int, str]) -> str:
    """What the move was, when, for how much, and which weeks count."""
    when = f"Week {move.week} {kind(move)}" if move.week is not None else kind(move).capitalize()
    bid = f" for ${move.bid}" if move.bid is not None else ""
    if move.failed:
        taken = taken_by(move, roster, names)
        notes = f"Sleeper says: {move.notes}" if move.notes else None
        return " ".join([f"{when}{bid} that failed.", *(part for part in (taken, notes) if part)])
    if move.weeks:
        return f"{when}{bid}, graded on {weeks_label(move.weeks)}."
    return f"{when}{bid}. {nothing_to_grade(move.out_after)}"


def best_free_agent(pickup: Pickup) -> str:
    """The best free agent still there, and how many others also scored more."""
    if pickup.since is None:
        return "no statistics for his position"
    if pickup.outscored_by is None:
        return "the free agents of that week are not known"
    if pickup.best_available is None:
        return "nobody scored more"
    more = pickup.outscored_by - 1
    others = f", and {counted(more, 'other')} scored more too" if more else ""
    return f"{pickup.best_available.name} {pickup.best_available.points:.2f}{others}"


# A row's cells, in the order of `PICKUP_COLUMNS`.
PickupCells = tuple[str, str, str, str, str]


def pickup_cells(pickup: Pickup) -> PickupCells:
    """A pickup as the cells of a row, in the order of `PICKUP_COLUMNS`."""
    since = "" if pickup.since is None else f"{pickup.since.points:.2f}"
    started = f"{pickup.weeks_started} of {pickup.weeks_rostered}"
    return (describe(pickup), f"{pickup.started:.2f}", started, since, best_free_agent(pickup))


def pickup_row(pickup: Pickup) -> str:
    label, points, started, since, best = pickup_cells(pickup)
    return f"      {label:<{PLAYER_WIDTH}}{points:>15}{started:>15}{since:>16}  {best}"


def missed_line(move: Move) -> str | None:
    """What the players a failed claim asked for scored since."""
    scored = [
        f"{describe(pickup)} scored {amount(pickup.since.points)} since"
        for pickup in move.adds
        if pickup.since is not None
    ]
    if not scored or not move.weeks:
        return None
    return f"{joined(scored)}."


def drops_line(move: Move) -> str | None:
    if not move.drops:
        return None
    described = []
    for dropped in move.drops:
        since = ""
        if dropped.since is not None and move.weeks:
            since = f", who scored {amount(dropped.since.points)} since"
        described.append(f"{describe(dropped)}{since}")
    verb = "would have dropped" if move.failed else "dropped"
    return f"You {verb} {joined(described)}."


def failed_lines(move: Move) -> list[str]:
    """What a failed claim asked for scored since, and whom it would have dropped."""
    return [line for line in (missed_line(move), drops_line(move)) if line]


def move_lines(move: Move, roster: int, names: Mapping[int, str]) -> list[str]:
    lines = [f"  {heading(move, roster, names)}"]
    if move.failed:
        return lines + [f"    {line}" for line in failed_lines(move)]
    if move.adds:
        lines += [HEADER, *(pickup_row(pickup) for pickup in move.adds)]
    dropped = drops_line(move)
    if dropped:
        lines.append(f"    {dropped}")
    return lines


def summary_lines(summary: WaiversSummary, out_after: int | None = None) -> list[str]:
    """A league's moves in a few sentences."""
    if not summary.moves:
        made = "No move of your team's went through."
    else:
        made = (
            f"Your team made {counted(summary.moves, 'move')} that went through, picking up "
            f"{counted(summary.adds, 'player')} and dropping {summary.drops}"
        )
        made += f", for ${summary.spent} of waiver budget." if summary.spent else "."
    if summary.failed:
        made += f" {counted(summary.failed, 'claim')} failed."
    lines = [made]
    if not summary.graded:
        if summary.moves:
            lines.append(nothing_to_grade(out_after, "them", "since any of them"))
        return lines
    since = (
        f"Since the moves, wherever they played, the players you picked up scored "
        f"{amount(summary.adds_since)} and the players you dropped {amount(summary.drops_since)}"
    )
    margin = summary.since_margin
    if margin == 0:
        since += ", which is level."
    else:
        since += f": {margin:+,.2f} {'to you' if margin > 0 else 'against you'}."
    lines.append(
        f"The players you picked up scored {amount(summary.started)} points in your lineup. {since}"
    )
    if summary.compared:
        lines.append(hindsight_line(summary.compared, summary.unbeaten))
    return lines


def hindsight_line(compared: int, unbeaten: int) -> str:
    """How many pickups no free agent of the same position went on to outscore."""
    start = "With the results in hand,"
    best = "the best free agent at"
    rival = "a free agent of the same position outscored"
    if compared == 1:
        verdict = "was" if unbeaten else "was not"
        return f"{start} your graded pickup {verdict} {best} his position."
    pickups = f"your {compared} graded pickups"
    if unbeaten == compared:
        return f"{start} each of {pickups} was {best} his position."
    if not unbeaten:
        return f"{start} {rival} each of {pickups}."
    one = unbeaten == 1
    return (
        f"{start} {unbeaten} of {pickups} {'was' if one else 'were'} {best} "
        f"{'his' if one else 'their'} position, and {rival} the other {compared - unbeaten}."
    )


def team_lines(summary: WaiversSummary, out_after: int | None) -> list[str]:
    """A league's moves in a few sentences, and from when nothing is graded."""
    out = out_line(out_after)
    return [*summary_lines(summary, out_after), *([out] if out else [])]


def _text_team(waivers: TeamWaivers) -> str:
    entry = waivers.entry
    name = f": {entry.lineup.team_name}" if entry.lineup else ""
    lines = [f"{entry.league.name} ({entry.league.season}){name}"]
    if waivers.skipped is not None or waivers.summary is None or waivers.roster is None:
        return "\n".join([*lines, f"  {waivers.skipped or ''}"])
    lines += [f"  {line}" for line in team_lines(waivers.summary, waivers.out_after)]
    for move in waivers.moves:
        lines += ["", *move_lines(move, waivers.roster, waivers.names)]
    if entry.league.settings.type in KEEPER_TYPES:
        lines += ["", f"  {KEEPER_NOTE}"]
    return "\n".join(lines)


def render_text(report: WaiversReview) -> str:
    """The review for the terminal."""
    header = f"{title(report)}\n{graded_line(report.weeks)}"
    sections = [_text_team(team) for team in report.teams]
    notes = "\n".join((*NOTES, ATTRIBUTION))
    return "\n\n".join([header, *sections, notes])
