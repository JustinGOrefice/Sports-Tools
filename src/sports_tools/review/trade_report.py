"""The review of the owner's trades, as text for the terminal.

Everything shown comes from the owner's leagues, so the output is real league data and
belongs outside the repository. The figures are results, so they keep two decimal places,
as the other reviews do.
"""

from collections.abc import Mapping, Sequence

from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.review.report import amount, counted, graded_line
from sports_tools.review.trade_review import TeamTrades, TradesReview
from sports_tools.review.trades import Moved, Released, Trade, TradesSummary, ledger
from sports_tools.sleeper.models import BudgetMove, TradedPick
from sports_tools.waivers.report import KEEPER_TYPES, weeks_label

NOTES = (
    "In the lineup means a player's points in the lineup of the team that got him, in the "
    "weeks after the trade, as Sleeper recorded them. Points on the bench, or after he was "
    "traded on or dropped, gave that team nothing.",
    "Since the trade means what a player scored in the weeks after it wherever he played, "
    "worked out from nflverse's statistics under the league's own rules. It is hindsight: "
    "what a team would have had if he had stayed. Players released to make room count "
    "among what a team gave up there.",
    "A week counts when its first game kicked off after the trade went through. A week of "
    "the playoffs without a game, and the weeks after a team was eliminated, count for "
    "nobody. Once your team is out of the league, nothing later counts on any measure.",
    "Both measures are results. An injury after a trade counts as much as a bad choice "
    "does. The tool gave no advice on the trade, so it has nothing of its own to compare.",
    "A pick of this season's draft is followed to the player taken with it. Any other pick "
    "is listed and not valued, because that needs a value for each pick.",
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

# The columns of a table of the players in a trade.
PLAYER_COLUMNS = ("Player", "In the lineup", "Weeks started", "Since the trade")

# Each side of a trade, as the table heads its players.
GOT = "You got"
GAVE = "You gave up"


def _header() -> str:
    player, started, weeks, since = PLAYER_COLUMNS
    return f"      {player:<{PLAYER_WIDTH}}{started:>15}{weeks:>15}{since:>17}"


HEADER = _header()


def title(report: TradesReview) -> str:
    return f"Review of your teams' trades in {report.season}"


def describe(player: Moved | Released) -> str:
    return f"{player.name} ({player.position})" if player.position else player.name


def joined(names: Sequence[str]) -> str:
    """Names in a sentence: "A", "A and B", "A, B and C"."""
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def possessive(name: str) -> str:
    return "your" if name == "your team" else f"{name}'s"


def team(names: Mapping[int, str], roster: int) -> str:
    return names.get(roster, f"team {roster}")


def describe_pick(pick: TradedPick, names: Mapping[int, str]) -> str:
    """A pick by its season, round and the team whose place in the round it is."""
    return f"{possessive(team(names, pick.roster_id))} {pick.season} round {pick.round} pick"


# A row's cells, in the order of `PLAYER_COLUMNS`.
PlayerCells = tuple[str, str, str, str]


def player_cells(player: Moved) -> PlayerCells:
    """A player in a trade as the cells of a row, in the order of `PLAYER_COLUMNS`."""
    since = "" if player.since is None else f"{player.since.points:.2f}"
    started = f"{player.weeks_started} of {player.weeks_rostered}"
    return (describe(player), f"{player.started:.2f}", started, since)


def player_row(player: Moved) -> str:
    label, points, started, since = player_cells(player)
    return f"      {label:<{PLAYER_WIDTH}}{points:>15}{started:>15}{since:>17}"


def heading(trade: Trade, roster: int, names: Mapping[int, str]) -> str:
    partners = joined([team(names, other) for other in trade.partners(roster)])
    when = f"Week {trade.week} trade" if trade.week is not None else "Trade"
    if trade.weeks:
        return f"{when} with {partners}, graded on {weeks_label(trade.weeks)}."
    return f"{when} with {partners}. {nothing_to_grade(trade.out_after)}"


def nothing_to_grade(out_after: int | None, them: str = "it", since: str = "since") -> str:
    """Why a trade or a move, or all of a team's, has no week to be graded on."""
    if out_after is not None:
        return (
            f"Your team was out of the league after week {out_after}, so there is nothing to "
            f"grade {them} on."
        )
    return f"No week has finished {since}, so there is nothing to grade."


def out_line(out_after: int | None) -> str | None:
    """That the league put the team out, and from when nothing is graded."""
    if out_after is None:
        return None
    return (
        f"Sleeper shows your team without players from week {out_after + 1} on, so nothing "
        f"after week {out_after} is graded."
    )


def result_line(trade: Trade, roster: int, names: Mapping[int, str]) -> str:
    """What each side got in its lineup, and who came out ahead by it."""
    side = ledger(trade, roster)
    margin = side.margin
    if margin == 0:
        verdict = "level"
    else:
        verdict = f"{margin:+,.2f} {'to you' if margin > 0 else 'against you'}"
    got = f"You got {amount(side.got_started)} points in your lineup from it"
    receivers = sorted({player.receiver for player in trade.gave(roster)})
    if not receivers:
        return f"{got}, and gave up no player: {verdict}."
    them = team(names, receivers[0]) if len(receivers) == 1 else "the teams that got your players"
    return (
        f"{got}, and {them} got {amount(side.gave_started)} in theirs from the players you "
        f"gave up: {verdict}."
    )


def since_line(trade: Trade, roster: int) -> str | None:
    """What the players on each side scored wherever they played."""
    side = ledger(trade, roster)
    players: list[Moved | Released] = [
        *trade.got(roster),
        *trade.gave(roster),
        *trade.let_go(roster),
    ]
    if all(player.since is None for player in players):
        return None
    released = " or released" if trade.let_go(roster) else ""
    return (
        f"Since the trade, wherever they played, the players you got scored "
        f"{amount(side.got_since)} and the ones you gave up{released} {amount(side.gave_since)}."
    )


def pick_lines(picks: Sequence[TradedPick], roster: int, names: Mapping[int, str]) -> list[str]:
    """The picks that changed hands and are not followed to a player."""
    got = [describe_pick(pick, names) for pick in picks if pick.owner_id == roster]
    gave = [describe_pick(pick, names) for pick in picks if pick.previous_owner_id == roster]
    lines = []
    if got:
        lines.append(f"You also got {joined(got)}, not valued here.")
    if gave:
        lines.append(f"You also gave up {joined(gave)}, not valued here.")
    return lines


def budget_lines(moves: Sequence[BudgetMove], roster: int, names: Mapping[int, str]) -> list[str]:
    lines = []
    for move in moves:
        budget = f"${move.amount} of waiver budget"
        if move.receiver == roster:
            lines.append(f"You got {budget} from {team(names, move.sender)}.")
        elif move.sender == roster:
            lines.append(f"You sent {budget} to {team(names, move.receiver)}.")
    return lines


def drafted_line(trade: Trade, roster: int, names: Mapping[int, str]) -> str | None:
    """Which players came in the trade as picks of this season's draft."""
    taken = [
        (player.name, describe_pick(player.pick, names))
        for player in (*trade.got(roster), *trade.gave(roster))
        if player.pick is not None
    ]
    if not taken:
        return None
    (name, pick), *rest = taken
    first = f"{name} was taken with {pick}"
    if not rest:
        return f"{first}."
    return f"{first}, and {joined([f'{other} with {its}' for other, its in rest])}."


def released_line(released: Sequence[Released]) -> str | None:
    if not released:
        return None
    described = []
    for player in released:
        since = "" if player.since is None else f", who scored {amount(player.since.points)} since"
        described.append(f"{describe(player)}{since}")
    return f"To make room you released {joined(described)}."


def result_lines(trade: Trade, roster: int, names: Mapping[int, str]) -> list[str]:
    """What each side of a trade got, once a week has finished since it."""
    if not trade.weeks:
        return []
    sentences = [result_line(trade, roster, names), since_line(trade, roster)]
    return [line for line in sentences if line]


def sides(trade: Trade, roster: int) -> list[tuple[str, Sequence[Moved]]]:
    """The players each side got, under the words the table heads them with."""
    return [
        (words, players)
        for words, players in ((GOT, trade.got(roster)), (GAVE, trade.gave(roster)))
        if players
    ]


def extra_lines(trade: Trade, roster: int, names: Mapping[int, str]) -> list[str]:
    """What else a trade brought: the picks behind its players, releases, picks and budget."""
    extras = [
        drafted_line(trade, roster, names),
        released_line(trade.let_go(roster)),
        *pick_lines(trade.picks, roster, names),
        *budget_lines(trade.budget, roster, names),
    ]
    return [line for line in extras if line]


def trade_lines(trade: Trade, roster: int, names: Mapping[int, str]) -> list[str]:
    lines = [f"  {heading(trade, roster, names)}"]
    lines += [f"    {line}" for line in result_lines(trade, roster, names)]
    both = sides(trade, roster)
    if both:
        lines.append(HEADER)
        for words, players in both:
            lines.append(f"    {words}")
            lines += [player_row(player) for player in players]
    lines += [f"    {line}" for line in extra_lines(trade, roster, names)]
    return lines


def summary_line(summary: TradesSummary, out_after: int | None = None) -> str:
    """A league's trades in a sentence or two."""
    made = f"Your team made {counted(summary.trades, 'trade')}."
    if not summary.graded:
        return f"{made} {nothing_to_grade(out_after, 'them')}"
    if summary.graded < summary.trades:
        verb = "has" if summary.graded == 1 else "have"
        made += f" {summary.graded} of them {verb} a finished week since."
    margin = summary.margin
    total = (
        f"The players you got scored {amount(summary.got_started)} points in your lineup, and "
        f"the players you gave up {amount(summary.gave_started)} in the lineups of the teams "
        f"that got them"
    )
    if margin == 0:
        total += ", which is level."
    else:
        total += f": {margin:+,.2f} {'to you' if margin > 0 else 'against you'}."
    if summary.graded == 1:
        return f"{made} {total}"
    parts = [
        f"{word} in {number}"
        for word, number in (
            ("ahead", summary.ahead),
            ("behind", summary.behind),
            ("level", summary.level),
        )
        if number
    ]
    record = f"By that measure you came out {joined(parts)}."
    return f"{made} {total} {record}"


def team_lines(summary: TradesSummary, out_after: int | None) -> list[str]:
    """A league's trades in a sentence or two, and from when nothing is graded."""
    out = out_line(out_after)
    return [summary_line(summary, out_after), *([out] if out else [])]


def _text_team(trades: TeamTrades) -> str:
    entry = trades.entry
    name = f": {entry.lineup.team_name}" if entry.lineup else ""
    lines = [f"{entry.league.name} ({entry.league.season}){name}"]
    if trades.skipped is not None or trades.summary is None or trades.roster is None:
        return "\n".join([*lines, f"  {trades.skipped or ''}"])
    lines += [f"  {line}" for line in team_lines(trades.summary, trades.out_after)]
    for trade in trades.trades:
        lines += ["", *trade_lines(trade, trades.roster, trades.names)]
    if entry.league.settings.type in KEEPER_TYPES:
        lines += ["", f"  {KEEPER_NOTE}"]
    return "\n".join(lines)


def render_text(report: TradesReview) -> str:
    """The review for the terminal."""
    header = f"{title(report)}\n{graded_line(report.weeks)}"
    sections = [_text_team(team) for team in report.teams]
    notes = "\n".join((*NOTES, ATTRIBUTION))
    return "\n\n".join([header, *sections, notes])
