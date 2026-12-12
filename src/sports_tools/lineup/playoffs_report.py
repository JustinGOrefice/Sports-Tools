"""The chance to win each league's championship, as text for the terminal.

Everything shown comes from the owner's leagues, other teams included, so the output is
real league data and belongs outside the repository.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.lineup.confidence import SAME_GAME_LINK
from sports_tools.lineup.playoffs import MatchOdds, TitleOdds
from sports_tools.lineup.race import RUNS, RaceOdds, Record, SeededTitle, seeds
from sports_tools.lineup.report import percent
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.sleeper.lineup import LeagueLineup

NAME_WIDTH = 40

NO_TEAM = "You have no team in this league."
NO_PLAYERS = "This team has no players."
BEST_BALL = (
    "Sleeper sets the lineup itself in a best-ball league, so the chance to win the title is "
    "left out."
)
NO_PLAYOFFS = "This league has no playoffs."
NO_BRACKET = "Sleeper has no playoff bracket for this league yet."
NOT_IN = "Your team is not in the playoff bracket."
NOT_IN_YET = "Your team is not in the playoff bracket as the standings stand now."
OUT = "Your team is out of the running for the title."
YOU_WON = "Your team won the title."
TWO_WEEKS = "A round over two weeks goes to the team that scores more over both of them."
RESEEDS = (
    "This league re-seeds its bracket after each round, which the chance to win the title "
    "does not follow yet, so that chance is left out."
)
IN_FINAL = "You are in the final."
TABLE_LEAD = "Each team that can still win it, with its chance to reach the final and to win it:"
TABLE_HEADER = ("Team", "Final", "Title")

RACE_LEAD = "Each team's record and points, with its chance to make the playoffs:"
RACE_LEAD_BYE = "Each team's record and points, with its chance to make the playoffs and of a bye:"
RACE_HEADER = ("Team", "Record", "Points", "Playoffs")
RACE_HEADER_BYE = (*RACE_HEADER, "Bye")
LEFT_OUT = "so the chance to make the playoffs is left out."
RACE_DIVISIONS = (
    "This league has divisions, and Sleeper does not document how they seed its bracket, "
    f"{LEFT_OUT}"
)
RACE_NO_SPOTS = f"Sleeper does not say how many teams make the playoffs, {LEFT_OUT}"
RACE_UNEVEN = f"Sleeper's standings do not match the weeks played so far, {LEFT_OUT}"
RACE_SEEDS = (
    f"Sleeper's bracket does not follow the standings by record and then points scored, {LEFT_OUT}"
)


def race_no_games(week: int) -> str:
    return f"Sleeper does not pair every team in week {week}, {LEFT_OUT}"


NOTES = (
    "The chance to make the playoffs plays out the regular season's games left "
    f"{RUNS:,} times, with each team's score in a week as below, and ranks the teams by "
    "record, then by points scored, as Sleeper seeds its bracket. A team is shown at 0% or "
    "100% only when its wins alone settle it. Until the playoffs start, the chance to win the "
    "title is the chance through each bracket those runs seed, weighted by how often they "
    "seed it.",
    "The chance to win the title follows each team through the bracket. A match goes to the "
    "team that scores more over its round, and a team's score in a week is treated as the "
    "chance to win a matchup treats it: each starter's score spread normally around his "
    "projection, with two players in one game linked by the same setting as the start/sit "
    f"calls, which is {SAME_GAME_LINK:g}. Weeks and rounds are independent, so the chance "
    "through a bracket is worked out exactly, without a simulation.",
    "This week's lineups count as they are set now, with the points scored so far. In a later "
    "week every team, yours included, counts with the lineup the start/sit engine would set, "
    "with the injury statuses of today. A week of a round already played counts at Sleeper's "
    "points.",
    "A starter on a bye, without an NFL team, ruled out or without a projection, such as a team "
    "defence, counts as 0, for every team.",
    "These figures are estimates. `sports-tools backtest` checks the start/sit calls against "
    "past seasons, and not this chance.",
)


@dataclass(frozen=True)
class PlayoffOutlook:
    """One league's playoffs, from the week it is now."""

    # The user's roster, and every team in the bracket by roster id.
    mine: int
    names: Mapping[int, str]
    odds: TitleOdds
    # The week the figures are from, and the league's first week of playoffs.
    week: int
    first_week: int
    # Before the playoffs, the chances through each bracket the regular season may end
    # with, in place of the bracket as it is now. None once the playoffs are set.
    seeded: SeededTitle | None = None


@dataclass(frozen=True)
class PlayoffRace:
    """The chance each team makes the playoffs, from the regular season's games left."""

    # The user's roster, and every team in the league by roster id.
    mine: int
    names: Mapping[int, str]
    records: Mapping[int, Record]
    odds: RaceOdds
    # How many teams make the playoffs, and the regular season's weeks still to play.
    spots: int
    weeks: tuple[int, ...]


@dataclass(frozen=True)
class TeamPlayoffs:
    entry: LeagueLineup
    outlook: PlayoffOutlook | None = None
    # Why there is no chance at the title to give. None when there is one.
    skipped: str | None = None
    # The chance to make the playoffs, while the regular season has games left.
    race: PlayoffRace | None = None
    # Why there is no chance to make the playoffs to give, when the season has games left.
    race_skipped: str | None = None


@dataclass(frozen=True)
class PlayoffsReport:
    season: int
    week: int
    generated: datetime
    teams: Sequence[TeamPlayoffs]
    # The last note: what the source of the projections does not know.
    source_note: str = ""


def chance_text(chance: float) -> str:
    """A chance as a percentage. One that is certain either way says so, where `percent` hedges."""
    if chance in {0.0, 1.0}:
        return f"{chance:.0%}"
    return percent(chance)


def weeks_label(weeks: Sequence[int]) -> str:
    if len(weeks) == 1:
        return f"week {weeks[0]}"
    return f"weeks {', '.join(str(week) for week in weeks[:-1])} and {weeks[-1]}"


def match_label(outlook: PlayoffOutlook, odds: MatchOdds) -> str:
    """Which match it is, such as "the final, in week 17" or "round 1, in weeks 14 and 15"."""
    final = odds.match.number == outlook.odds.final.match.number
    name = "the final" if final else f"round {odds.match.round_number}"
    return f"{name}, in {weeks_label(odds.weeks)}"


def _opponents(outlook: PlayoffOutlook, odds: MatchOdds) -> str:
    """Who may meet the user in a match. With more than one, each with the chance of it."""
    found = sorted(odds.opponents(outlook.mine).items(), key=lambda item: (-item[1], item[0]))
    if len(found) == 1:
        return outlook.names[found[0][0]]
    return " or ".join(f"{outlook.names[team]} ({chance_text(chance)})" for team, chance in found)


def headline(outlook: PlayoffOutlook) -> list[str]:
    """The user's chance at the title, and at the next match on the way."""
    odds, mine = outlook.odds, outlook.mine
    if outlook.seeded is not None:
        return _seeded_headline(outlook.seeded, mine)
    winner = odds.final.match.winner
    if winner is not None:
        return [YOU_WON if winner == mine else f"{outlook.names[winner]} won the title."]
    if not odds.alive(mine):
        return [OUT]
    final = odds.reach_final(mine)
    reach = IN_FINAL if final == 1.0 else f"Chance to reach the final: {chance_text(final)}."
    lines = [f"Chance to win the title: {chance_text(odds.title(mine))}. {reach}"]
    upcoming = odds.next_match(mine)
    chance = upcoming.chance(mine) if upcoming else None
    if upcoming is not None and chance is not None and upcoming.opponents(mine):
        lines.append(
            f"Next: {match_label(outlook, upcoming)}, against {_opponents(outlook, upcoming)}. "
            f"Chance to win it: {chance_text(chance)}."
        )
    return lines


def _seeded_headline(seeded: SeededTitle, mine: int) -> list[str]:
    """The user's chance at the title before the playoffs, over every seeding to come.

    No match is named next: who plays whom waits on the regular season's games left.
    """
    title = seeded.title.get(mine, 0.0)
    if title == 0.0:
        return [OUT]
    final = chance_text(seeded.final.get(mine, 0.0))
    return [f"Chance to win the title: {chance_text(title)}. Chance to reach the final: {final}."]


def table_rows(outlook: PlayoffOutlook) -> list[tuple[str, str, str]]:
    """Every team that can still win the title, with its chance to reach the final and win it.

    Each row is the team's name, the user's marked, and the two chances as text, in the
    order of `TABLE_HEADER`.
    """
    if outlook.seeded is not None:
        seeded = outlook.seeded
        found = [(team, seeded.final[team], seeded.title[team]) for team in seeded.contenders()]
    else:
        odds = outlook.odds
        found = [(team, odds.reach_final(team), odds.title(team)) for team in odds.contenders()]
    return [
        (
            outlook.names[team] + (" (you)" if team == outlook.mine else ""),
            chance_text(final),
            chance_text(title),
        )
        for team, final, title in found
    ]


def table(outlook: PlayoffOutlook) -> list[str]:
    """The rows of `table_rows` under their header, lined up for the terminal."""
    rows = table_rows(outlook)
    if not rows:
        return []
    return [
        f"{name:<{NAME_WIDTH}}{final:>7}{title:>7}" for name, final, title in [TABLE_HEADER, *rows]
    ]


def race_headline(race: PlayoffRace) -> list[str]:
    """The user's chance to make the playoffs, and to have a bye, and how many teams do."""
    line = f"Chance to make the playoffs: {chance_text(race.odds.made[race.mine])}."
    # A bye out of the user's reach on wins alone goes unsaid.
    bye = race.odds.bye.get(race.mine, 0.0)
    if bye > 0:
        line += f" Chance of a first-round bye: {chance_text(bye)}."
    teams = len(race.records)
    after = f"{race.spots} of {teams} teams make it, after the games of {weeks_label(race.weeks)}."
    return [line, after]


def race_lead(race: PlayoffRace) -> str:
    return RACE_LEAD_BYE if race.odds.bye else RACE_LEAD


def race_header(race: PlayoffRace) -> tuple[str, ...]:
    return RACE_HEADER_BYE if race.odds.bye else RACE_HEADER


def race_rows(race: PlayoffRace) -> list[tuple[str, ...]]:
    """Every team, the likeliest to make the playoffs first, in the order of `race_header`.

    Each row is the team's name, the user's marked, its record and points as they stand,
    and its chances as text.
    """
    odds = race.odds
    place = {team: index for index, team in enumerate(seeds(race.records))}
    teams = sorted(
        race.records,
        key=lambda team: (-odds.made[team], -odds.bye.get(team, 0.0), place[team]),
    )
    rows: list[tuple[str, ...]] = []
    for team in teams:
        record = race.records[team]
        name = race.names[team] + (" (you)" if team == race.mine else "")
        row = (name, record.text, f"{record.points:.2f}", chance_text(odds.made[team]))
        rows.append((*row, chance_text(odds.bye[team])) if odds.bye else row)
    return rows


def race_table(race: PlayoffRace) -> list[str]:
    """The rows of `race_rows` under their header, lined up for the terminal."""
    widths = (8, 10, 10, 6)
    lines = []
    for name, *cells in [race_header(race), *race_rows(race)]:
        figures = "".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=False))
        lines.append(f"{name:<{NAME_WIDTH}}{figures}")
    return lines


def cautions(outlook: PlayoffOutlook) -> list[str]:
    """What the figures for this league rest on, beyond the notes."""
    odds = outlook.odds
    if odds.final.decided:
        return []
    lines = []
    if outlook.seeded is not None:
        lines.append(
            f"The playoffs start in week {outlook.first_week}. The chance to win the title "
            "takes in every bracket the games before then may seed, each as often as the runs "
            "of those games seed it."
        )
    elif outlook.week < outlook.first_week:
        lines.append(
            f"The playoffs start in week {outlook.first_week}. The bracket is Sleeper's from the "
            "standings as they are, so the games before then can still change it."
        )
    if any(len(match.weeks) > 1 for match in odds.matches if not match.decided):
        lines.append(TWO_WEEKS)
    return lines


def _text_team(team: TeamPlayoffs) -> str:
    league, lineup = team.entry.league, team.entry.lineup
    title = f"{league.name} ({league.season})"
    if lineup is not None:
        title += f": {lineup.team_name}"
    lines = [title]
    race = team.race
    if race is not None:
        lines += [f"  {line}" for line in race_headline(race)]
        lines.append(f"  {race_lead(race)}")
        lines += [f"    {row}" for row in race_table(race)]
    elif team.race_skipped is not None:
        lines.append(f"  {team.race_skipped}")
    outlook = team.outlook
    if outlook is None:
        lines.append(f"  {team.skipped}")
        return "\n".join(lines)
    lines += [f"  {line}" for line in headline(outlook)]
    rows = table(outlook)
    if rows:
        lines.append(f"  {TABLE_LEAD}")
        lines += [f"    {row}" for row in rows]
    lines += [f"  {line}" for line in cautions(outlook)]
    return "\n".join(lines)


def notes(report: PlayoffsReport) -> list[str]:
    return [*NOTES, *([report.source_note] if report.source_note else []), ATTRIBUTION]


def heading(report: PlayoffsReport) -> str:
    return f"Chances in the playoffs, from week {report.week} of {report.season}"


def render_text(report: PlayoffsReport) -> str:
    sections = [heading(report), *(_text_team(team) for team in report.teams)]
    return "\n\n".join(sections) + "\n\n" + "\n".join(notes(report))
