"""The pages that show a report's own lines: promotions, smart bets, the bet log, the backtest
and exposure.

Each page carries the lines the command line prints for the same report, as an outline,
so the web app words nothing and works nothing out. What the pages add is where the
prices stand, because the web app never reads them unasked: a read costs credits.

The pages hold the owner's own promotions, bets and bankroll, and the exposure page his
leagues as well. They are sent to the browser and stored nowhere.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.api.schemas import LeagueOut, Schema, TableOut, Weeks, league_out
from sports_tools.backtest.page import BacktestRun
from sports_tools.bets import report as bets_report
from sports_tools.bets import summary as bets_summary
from sports_tools.bets.bankroll import Standing
from sports_tools.bets.models import Bet
from sports_tools.bets.summary import YearSummary
from sports_tools.exposure import report as exposure_report
from sports_tools.exposure.tally import Exposure
from sports_tools.odds.models import Usage
from sports_tools.odds.the_odds_api import API_KEY_SETTING, ODDS_MAX_AGE
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.promos import report as promos_report
from sports_tools.promos.models import AnyPromotion
from sports_tools.promos.report import PromoReport, age, usage_note, when
from sports_tools.review import draft_report, trade_report, waiver_report
from sports_tools.review import report as review_report
from sports_tools.review.draft_review import DraftReview, DraftsReview, TeamDrafts
from sports_tools.review.season import SeasonReview, TeamReview
from sports_tools.review.trade_review import TeamTrades, TradesReview
from sports_tools.review.waiver_review import TeamWaivers, WaiversReview
from sports_tools.review.waivers import Move
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.smart_bets import report as smart_bets_report
from sports_tools.smart_bets.report import SmartBetReport
from sports_tools.waivers.report import KEEPER_TYPES

BACKTEST_HOW = (
    "The backtest replays past seasons week by week, from only what was known before "
    "each week, and checks the projections and the start/sit confidence against what "
    "happened. It uses nflverse's public results and made-up leagues, not your own.",
    "A run from this page uses the defaults: the latest season and the one before, "
    "standard scoring with half a point for each reception. For other seasons, scoring "
    "or one of your leagues, run `sports-tools backtest` with its options; the page "
    "shows the last run from either.",
)

NOT_READ = (
    "Prices have not been read. Opening this page never reads them, because a read can "
    "cost credits: press the button when you want them."
)
NO_KEY = (
    f"No API key for The Odds API is set, so prices cannot be read. Add {API_KEY_SETTING} "
    "to .env and start the service again."
)
NOTHING_TO_READ = "No promotion is active, so there are no prices to read."
REUSED = (
    f"Prices under {ODDS_MAX_AGE / 60:g} minutes old are reused, so reading again now "
    "costs nothing."
)


class ItemOut(Schema):
    """A line of a report, with the lines the command line indents under it."""

    text: str
    items: list[ItemOut]


class PricesOut(Schema):
    """Where a page's prices stand. Only the page's button reads them."""

    # Whether the page holds prices.
    read: bool
    # What to say about them: their age, what a read costs, the credits left.
    lines: list[str]
    # Whether the button can read prices now: there is a key and something to read.
    can_read: bool
    # What a read costs, in credits of The Odds API. 0 when recent prices are reused.
    credits: int


class PromosPage(Schema):
    heading: str
    promotions: list[ItemOut]
    remarks: list[str]
    notes: list[str]
    prices: PricesOut


class SmartBetsPage(Schema):
    heading: str
    summary: list[str]
    bets: list[ItemOut]
    notes: list[str]
    prices: PricesOut


class BetItemOut(Schema):
    id: int
    # Whether the bet is still to be settled.
    open: bool
    item: ItemOut


class BetsPage(Schema):
    heading: str
    # What to say in place of the log, such as that there is none yet.
    notice: str | None
    sections: list[ItemOut]
    open: str | None
    bets: list[BetItemOut]
    notes: list[str]


class BankrollPage(Schema):
    notice: str | None
    sections: list[ItemOut]
    notes: list[str]


class SummaryPage(Schema):
    year: int
    # The years the log holds settled bets for, and this one, earliest first.
    years: list[int]
    title: list[str]
    sections: list[ItemOut]
    remarks: list[str]
    notes: list[str]


class SectionOut(Schema):
    title: str
    items: list[ItemOut]


class ExposurePage(Schema):
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    heading: str
    remarks: list[str]
    sections: list[SectionOut]
    notes: list[str]


class BacktestPage(Schema):
    # The last run kept, if there is one.
    run: BacktestRun | None
    # Whether the service is running one now.
    running: bool
    how: list[str]


@dataclass
class _Node:
    text: str
    items: list[_Node]

    def out(self) -> ItemOut:
        return ItemOut(text=self.text, items=[item.out() for item in self.items])


def outline(lines: Iterable[str]) -> list[ItemOut]:
    """The lines of a report as an outline, each under the line it is indented beneath."""
    roots: list[_Node] = []
    above: list[tuple[int, _Node]] = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        indent = len(line) - len(line.lstrip(" "))
        node = _Node(text, [])
        while above and above[-1][0] >= indent:
            above.pop()
        (above[-1][1].items if above else roots).append(node)
        above.append((indent, node))
    return [node.out() for node in roots]


def sections(texts: Iterable[str]) -> list[ItemOut]:
    """Each section of a report, which starts at the margin, as one item."""
    return [item for text in texts for item in outline(text.splitlines())]


class TeamReviewOut(Schema):
    league: LeagueOut
    # Why there is nothing to review in this league. None when there is a review.
    skipped: str | None
    # The season in a few sentences, with where the tool's difference comes from under the
    # line that leads into it, as `review` prints them.
    summary: list[ItemOut]
    # Each week's figures, then what the tool and the best lineup would have changed.
    table: TableOut
    weeks: list[ItemOut]


class ReviewPage(Schema):
    season: int
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    # The season's finished weeks, any of which can be reviewed alone.
    finished: list[int]
    # The week reviewed alone, or None for every finished week.
    week: int | None
    # Which weeks are reviewed, empty when none is, and the projections behind the tool.
    title: str
    source: str
    teams: list[TeamReviewOut]
    # Why nothing is reviewed, when no week is finished or the week asked for is not.
    message: str | None
    notes: list[str]


def team_review_out(team: TeamReview) -> TeamReviewOut:
    weeks = team.weeks
    rows = [list(review_report.table_row(week)) for week in weeks]
    return TeamReviewOut(
        league=league_out(team.entry),
        skipped=team.skipped,
        summary=outline(review_report.summary_lines(weeks)) if weeks else [],
        table=TableOut(header=list(review_report.TABLE_HEADER), rows=rows),
        weeks=outline(line for week in weeks for line in review_report.week_lines(week)),
    )


def review_page(
    report: SeasonReview,
    *,
    seasons: list[int],
    finished: list[int],
    week: int | None,
    message: str | None,
) -> ReviewPage:
    """The review of a season's lineups, with the seasons and the weeks to choose from."""
    return ReviewPage(
        season=report.season,
        seasons=seasons,
        finished=finished,
        week=week,
        title=review_report.title(report) if report.weeks else "",
        source=review_report.source_line(report),
        teams=[team_review_out(team) for team in report.teams],
        message=message,
        notes=review_report.notes(),
    )


class RosterTableOut(Schema):
    # What the table holds, when the section has more than one: "You got", "You gave up".
    title: str | None
    header: list[str]
    rows: list[list[str]]
    # What a mark in the table means, when a row has one.
    note: str | None = None


class RosterSectionOut(Schema):
    """One draft, trade or waiver move, as the command prints it."""

    heading: str
    # What it came to, in sentences, before its tables.
    lines: list[str]
    tables: list[RosterTableOut]
    # What else it brought, after its tables.
    after: list[str]


class RosterTeamOut(Schema):
    league: LeagueOut
    # Why there is nothing to review in this league. None when there is a review.
    skipped: str | None
    # The league's trades or moves in a few sentences. Each draft has its own.
    summary: list[str]
    sections: list[RosterSectionOut]
    # That a keeper or dynasty league's players can be worth more than this season.
    closing: list[str]


class RosterReviewPage(Schema):
    """The review of a season's draft, trades or waiver moves."""

    season: int
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    # The review's title and the weeks it grades on, empty when no week is finished.
    title: str
    graded: str
    teams: list[RosterTeamOut]
    # Why nothing is reviewed, when no week of the season is finished.
    message: str | None
    notes: list[str]


def _closing(note: str, entry: LeagueLineup) -> list[str]:
    return [note] if entry.league.settings.type in KEEPER_TYPES else []


def _draft_section(review: DraftReview) -> RosterSectionOut:
    heading, *lines = draft_report.summary_lines(review)
    header = list(draft_report.PICK_COLUMNS)
    tables = []
    if review.picks:
        rows = [list(draft_report.pick_cells(pick, mark_trades=True)) for pick in review.picks]
        note = draft_report.traded_for_note(review)
        tables.append(RosterTableOut(title=None, header=header, rows=rows, note=note))
    if review.traded_away:
        rows = [list(draft_report.pick_cells(pick)) for pick in review.traded_away]
        title = draft_report.TRADED_AWAY_TITLE
        tables.append(RosterTableOut(title=title, header=header, rows=rows))
    return RosterSectionOut(heading=heading, lines=lines, tables=tables, after=[])


def _draft_team(team: TeamDrafts) -> RosterTeamOut:
    return RosterTeamOut(
        league=league_out(team.entry),
        skipped=team.skipped,
        summary=[],
        sections=[_draft_section(review) for review in team.drafts],
        closing=_closing(draft_report.KEEPER_NOTE, team.entry) if team.skipped is None else [],
    )


def _trade_team(team: TeamTrades) -> RosterTeamOut:
    roster = team.roster
    if team.skipped is not None or team.summary is None or roster is None:
        return RosterTeamOut(
            league=league_out(team.entry),
            skipped=team.skipped or "",
            summary=[],
            sections=[],
            closing=[],
        )
    header = list(trade_report.PLAYER_COLUMNS)
    sections = [
        RosterSectionOut(
            heading=trade_report.heading(trade, roster, team.names),
            lines=trade_report.result_lines(trade, roster, team.names),
            tables=[
                RosterTableOut(
                    title=words,
                    header=header,
                    rows=[list(trade_report.player_cells(player)) for player in players],
                )
                for words, players in trade_report.sides(trade, roster)
            ],
            after=trade_report.extra_lines(trade, roster, team.names),
        )
        for trade in team.trades
    ]
    return RosterTeamOut(
        league=league_out(team.entry),
        skipped=None,
        summary=trade_report.team_lines(team.summary, team.out_after),
        sections=sections,
        closing=_closing(trade_report.KEEPER_NOTE, team.entry),
    )


def _move_section(move: Move, roster: int, team: TeamWaivers) -> RosterSectionOut:
    heading = waiver_report.heading(move, roster, team.names)
    if move.failed:
        lines = waiver_report.failed_lines(move)
        return RosterSectionOut(heading=heading, lines=lines, tables=[], after=[])
    tables = []
    if move.adds:
        rows = [list(waiver_report.pickup_cells(pickup)) for pickup in move.adds]
        header = list(waiver_report.PICKUP_COLUMNS)
        tables.append(RosterTableOut(title=None, header=header, rows=rows))
    dropped = waiver_report.drops_line(move)
    after = [dropped] if dropped else []
    return RosterSectionOut(heading=heading, lines=[], tables=tables, after=after)


def _waiver_team(team: TeamWaivers) -> RosterTeamOut:
    roster = team.roster
    if team.skipped is not None or team.summary is None or roster is None:
        return RosterTeamOut(
            league=league_out(team.entry),
            skipped=team.skipped or "",
            summary=[],
            sections=[],
            closing=[],
        )
    return RosterTeamOut(
        league=league_out(team.entry),
        skipped=None,
        summary=waiver_report.team_lines(team.summary, team.out_after),
        sections=[_move_section(move, roster, team) for move in team.moves],
        closing=_closing(waiver_report.KEEPER_NOTE, team.entry),
    )


def _roster_page(
    season: int,
    seasons: list[int],
    message: str | None,
    notes: Sequence[str],
    found: tuple[str, Sequence[int], list[RosterTeamOut]] | None,
) -> RosterReviewPage:
    title, weeks, teams = found or ("", (), [])
    return RosterReviewPage(
        season=season,
        seasons=seasons,
        title=title,
        graded=review_report.graded_line(weeks) if weeks else "",
        teams=teams,
        message=message,
        notes=[*notes, ATTRIBUTION],
    )


def draft_page(
    report: DraftsReview | None, *, season: int, seasons: list[int], message: str | None
) -> RosterReviewPage:
    """The review of the picks made in a season's drafts, as `review draft` prints it."""
    found = None
    if report is not None:
        teams = [_draft_team(team) for team in report.teams]
        found = (draft_report.title(report), report.weeks, teams)
    return _roster_page(season, seasons, message, draft_report.NOTES, found)


def trades_page(
    report: TradesReview | None, *, season: int, seasons: list[int], message: str | None
) -> RosterReviewPage:
    """The review of a season's trades, as `review trades` prints it."""
    found = None
    if report is not None:
        teams = [_trade_team(team) for team in report.teams]
        found = (trade_report.title(report), report.weeks, teams)
    return _roster_page(season, seasons, message, trade_report.NOTES, found)


def waivers_page(
    report: WaiversReview | None, *, season: int, seasons: list[int], message: str | None
) -> RosterReviewPage:
    """The review of a season's waiver claims and free-agent moves, as `review waivers`."""
    found = None
    if report is not None:
        teams = [_waiver_team(team) for team in report.teams]
        found = (waiver_report.title(report), report.weeks, teams)
    return _roster_page(season, seasons, message, waiver_report.NOTES, found)


@dataclass(frozen=True)
class PriceState:
    """What the engine knows of a page's prices."""

    # When the oldest of the prices shown was read. None when the page shows none.
    read_at: datetime | None
    # What a read now would cost, in credits.
    cost: int
    key_set: bool
    # The provider's credits, as it last reported them.
    usage: Usage | None = None
    # False when there is nothing to read prices for.
    needed: bool = True


def prices_out(state: PriceState, now: datetime) -> PricesOut:
    """Where the prices stand, in sentences, and whether the button can read them."""
    if not state.needed:
        return PricesOut(read=False, lines=[NOTHING_TO_READ], can_read=False, credits=0)
    zone = now.tzinfo
    lines = []
    if state.read_at is None:
        lines.append(NOT_READ)
    else:
        lines.append(
            f"Prices read {age(now - state.read_at)} ago, at {when(state.read_at, zone)}. "
            "Each price below says how long ago it was seen at its book."
        )
    if not state.key_set:
        lines.append(NO_KEY)
    elif state.cost:
        credit = "1 credit" if state.cost == 1 else f"{state.cost} credits"
        lines.append(f"A new read costs {credit} of The Odds API.")
    else:
        lines.append(REUSED)
    # With prices on the page, its own notes say what credits are left.
    if state.read_at is None and state.usage is not None:
        lines.append(usage_note(state.usage, zone))
    return PricesOut(
        read=state.read_at is not None, lines=lines, can_read=state.key_set, credits=state.cost
    )


def promos_page(report: PromoReport, state: PriceState) -> PromosPage:
    """The promotions with the best use of each, from prices already read."""
    return PromosPage(
        heading=promos_report.title(report),
        promotions=sections(promos_report.sections(report)),
        remarks=promos_report.remarks(report),
        notes=promos_report.footnotes(report),
        prices=prices_out(state, report.generated),
    )


def promos_unread(
    active: Sequence[AnyPromotion],
    expired: Sequence[AnyPromotion],
    now: datetime,
    state: PriceState,
) -> PromosPage:
    """The active promotions as they were entered, while there are no prices to rate them."""
    return PromosPage(
        heading=promos_report.title(PromoReport(now, [])),
        promotions=sections(promos_report.listing(active, now)),
        remarks=[promos_report.expired_line(expired)] if expired else [],
        notes=[],
        prices=prices_out(state, now),
    )


def promos_missing(notice: str, now: datetime) -> PromosPage:
    """The page while there is no promotions file: what to do, and nothing to read."""
    state = PriceState(read_at=None, cost=0, key_set=False, needed=False)
    return PromosPage(
        heading=promos_report.title(PromoReport(now, [])),
        promotions=[],
        remarks=[notice],
        notes=[],
        prices=prices_out(state, now),
    )


def smart_bets_page(report: SmartBetReport, state: PriceState) -> SmartBetsPage:
    """The bets that beat the fair price, from prices already read."""
    return SmartBetsPage(
        heading=smart_bets_report.title(report),
        summary=smart_bets_report.summary(report),
        bets=sections(smart_bets_report.sections(report)),
        notes=smart_bets_report.footnotes(report),
        prices=prices_out(state, report.generated),
    )


def smart_bets_unread(now: datetime, state: PriceState) -> SmartBetsPage:
    """The page before any prices are read. The helpline is shown all the same."""
    return SmartBetsPage(
        heading=smart_bets_report.title(SmartBetReport(now, [], 0)),
        summary=[],
        bets=[],
        notes=[smart_bets_report.HELPLINE],
        prices=prices_out(state, now),
    )


def bets_page(bets: Sequence[Bet], now: datetime, notice: str | None = None) -> BetsPage:
    """The bet log: how it has done, then every bet, newest first."""
    if notice is not None:
        return BetsPage(
            heading="Bet log",
            notice=notice,
            sections=[],
            open=None,
            bets=[],
            notes=list(bets_report.REPORT_NOTES),
        )
    return BetsPage(
        heading=bets_report.report_title(bets, now),
        notice=None,
        sections=sections(bets_report.report_sections(bets)),
        open=bets_report.open_line(bets),
        bets=[
            BetItemOut(
                id=bet.id,
                open=bet.is_open,
                item=outline(bets_report.bet_lines(bet, now))[0],
            )
            for bet in bets_report.newest_first(bets)
        ],
        notes=list(bets_report.REPORT_NOTES),
    )


def bankroll_page(standing: Standing | None, now: datetime, notice: str | None) -> BankrollPage:
    """The bankroll rules and where the bankroll stands, or why there is nothing to show."""
    if standing is None:
        return BankrollPage(notice=notice, sections=[], notes=[bets_report.BANKROLL_NOTE])
    return BankrollPage(
        notice=None,
        sections=sections(bets_report.bankroll_sections(standing, now)),
        notes=[bets_report.BANKROLL_NOTE],
    )


def summary_page(summary: YearSummary, years: Sequence[int], now: datetime) -> SummaryPage:
    """A year's settled bets added up, for tax records."""
    return SummaryPage(
        year=summary.year,
        years=list(years),
        title=bets_summary.summary_title(summary, now),
        sections=sections(bets_summary.summary_sections(summary)),
        remarks=bets_summary.summary_remarks(summary),
        notes=list(bets_summary.NOTES),
    )


def backtest_page(run: BacktestRun | None, running: bool) -> BacktestPage:
    return BacktestPage(run=run, running=running, how=list(BACKTEST_HOW))


BETS_OFF = "Your bets are left out, because the betting pages are off."


def exposure_page(report: Exposure, weeks: Weeks, *, bets_off: bool = False) -> ExposurePage:
    """What rides on each game, as `exposure` prints it. `bets_off` says the bets are left out."""
    remarks = exposure_report.remarks(report)
    return ExposurePage(
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        heading=exposure_report.heading(report),
        remarks=[*remarks, BETS_OFF] if bets_off else remarks,
        sections=[
            SectionOut(title=title, items=outline(lines))
            for title, lines in exposure_report.sections(report)
        ],
        notes=exposure_report.notes(report),
    )
