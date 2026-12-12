"""The reviews as HTML pages: `sports-tools review --html`.

Each page says what the command prints for the same review, laid out as the web app's
Review page lays it out: a section for each league, and a card for each week, draft, trade
or waiver move. The words are the report modules' own.

Everything shown comes from the owner's leagues, so a page is real league data and belongs
outside the repository.
"""

from collections.abc import Sequence
from html import escape

from sports_tools.lineup.report import CSS, html_prose
from sports_tools.outline import Item, nest
from sports_tools.review import report as review_report
from sports_tools.review.layout import Layout, Section, Table, TeamLayout
from sports_tools.review.season import SeasonReview, TeamReview
from sports_tools.sleeper.lineup import LeagueLineup

# What the review pages add to the start/sit page's styles: tables, as the web app draws
# them, and a sentence in a table's last column that wraps rather than widening the page.
TABLE_CSS = """
.scroll { overflow-x: auto; }
table { border-collapse: collapse; font-size: 0.9rem; font-variant-numeric: tabular-nums;
  margin: 0.5rem 0; width: 100%; }
th, td { border-bottom: 1px solid var(--line); padding: 0.3rem 0.4rem; text-align: right;
  white-space: nowrap; }
th { color: var(--soft); font-weight: 600; vertical-align: bottom; white-space: normal; }
th:first-child, td:first-child, th:last-child, td:last-child { text-align: left; }
th:first-child, td:first-child { padding-left: 0; }
td:last-child { min-width: 9rem; white-space: normal; }
.picks th:nth-child(2), .picks td:nth-child(2) { min-width: 7rem; text-align: left;
  white-space: normal; }
.picks td:last-child, .pickups td:last-child { min-width: 12rem; }
.card h3 { margin: 0 0 0.25rem; }
h4 { font-size: 0.95rem; margin: 0.75rem 0 0; }
""".strip()


def _page(title: str, about: str, body: str, notes: Sequence[str]) -> str:
    """A whole page, which needs nothing from outside it."""
    footer = "".join(f"<p>{html_prose(note)}</p>" for note in notes)
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>\n{CSS}\n{TABLE_CSS}\n</style>\n</head>\n<body>\n"
        f'<header><h1>{escape(title)}</h1><p class="soft">{html_prose(about)}</p></header>\n'
        f"<main>\n{body}\n</main>\n"
        f'<footer class="soft">{footer}</footer>\n</body>\n</html>\n'
    )


def _paragraphs(lines: Sequence[str], css: str = "") -> str:
    kind = f' class="{css}"' if css else ""
    return "".join(f"<p{kind}>{html_prose(line)}</p>" for line in lines)


def _list(items: Sequence[Item]) -> str:
    """Lines and the lines under them, as nested lists."""
    entries = "".join(
        f"<li>{html_prose(item.text)}{_list(item.items) if item.items else ''}</li>"
        for item in items
    )
    return f"<ul>{entries}</ul>"


def _outline(items: Sequence[Item], *, cards: bool) -> str:
    """Each line as a paragraph, with the lines under it as a list: in a card if `cards`."""
    parts = []
    for item in items:
        if not item.items:
            parts.append(f"<p>{html_prose(item.text)}</p>")
        elif cards:
            parts.append(
                f'<div class="card"><h3>{html_prose(item.text)}</h3>{_list(item.items)}</div>'
            )
        else:
            parts.append(f"<p>{html_prose(item.text)}</p>{_list(item.items)}")
    return "".join(parts)


def _table(header: Sequence[str], rows: Sequence[Sequence[str]], label: str, css: str) -> str:
    head = "".join(f"<th>{escape(cell)}</th>" for cell in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    kind = f' class="{css}"' if css else ""
    return (
        f'<div class="scroll"><table{kind} aria-label="{escape(label)}"><thead><tr>{head}</tr>'
        f"</thead><tbody>{body}</tbody></table></div>"
    )


def _league(entry: LeagueLineup) -> str:
    """A league's name, with the owner's team and the season under it."""
    league, lineup = entry.league, entry.lineup
    heading = f"<h2>{escape(league.name)}</h2>"
    if lineup is None:
        return heading
    return f'{heading}<p class="soft">{escape(lineup.team_name)} · {escape(league.season)}</p>'


def _lineups_team(team: TeamReview) -> str:
    parts = [_league(team.entry)]
    if team.skipped is not None:
        return "<section>" + "".join([*parts, _paragraphs([team.skipped])]) + "</section>"
    weeks = team.weeks
    rows = [review_report.table_row(week) for week in weeks]
    label = f"Week by week in {team.entry.league.name}"
    parts += [
        _outline(nest(review_report.summary_lines(weeks)), cards=False),
        _table(review_report.TABLE_HEADER, rows, label, ""),
        _outline(
            nest(line for week in weeks for line in review_report.week_lines(week)), cards=True
        ),
    ]
    return "<section>" + "".join(parts) + "</section>"


def lineups_html(report: SeasonReview) -> str:
    """The review of a season's lineups, as `sports-tools review` prints it."""
    teams = "\n".join(_lineups_team(team) for team in report.teams)
    return _page(
        review_report.title(report),
        review_report.source_line(report),
        teams,
        review_report.notes(),
    )


def _roster_table(table: Table, section: Section, css: str) -> str:
    title = f"<h4>{escape(table.title)}</h4>" if table.title else ""
    note = _paragraphs([table.note], "soft") if table.note else ""
    return title + _table(table.header, table.rows, table.title or section.heading, css) + note


def _section(section: Section, css: str) -> str:
    tables = "".join(_roster_table(table, section, css) for table in section.tables)
    return (
        f'<div class="card"><h3>{html_prose(section.heading)}</h3>'
        f"{_paragraphs(section.lines)}{tables}{_paragraphs(section.after)}</div>"
    )


def _roster_team(team: TeamLayout, css: str) -> str:
    parts = [_league(team.entry)]
    if team.skipped is not None:
        parts.append(_paragraphs([team.skipped]))
    else:
        parts.append(_paragraphs(team.summary))
        parts += [_section(section, css) for section in team.sections]
        parts.append(_paragraphs(team.closing, "soft"))
    return "<section>" + "".join(parts) + "</section>"


def roster_html(layout: Layout, *, tables: str = "") -> str:
    """The review of a season's draft, trades or waiver moves, as the command prints it.

    `tables` is the class of its tables: "picks" for a draft's, whose player is in the
    second column, and "picks" or "pickups" for those whose last column is a sentence.
    """
    teams = "\n".join(_roster_team(team, tables) for team in layout.teams)
    return _page(layout.title, layout.graded, teams, layout.notes)
