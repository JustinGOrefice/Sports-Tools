"""The shapes the web service answers in, and how the engine's results become them.

The wording comes from the report modules, so the web app says what the command line says.
`web/src/types.ts` mirrors these models for the front end.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from sports_tools.lineup import alerts as lineup_alerts
from sports_tools.lineup import matchup_report, playoffs_report
from sports_tools.lineup import report as lineup_report
from sports_tools.lineup.advice import Advice, BenchCall, Call, Change, Status
from sports_tools.lineup.alerts import Alert, AlertReport, TeamAlerts
from sports_tools.lineup.matchup import Entry, MatchupOutlook, Side
from sports_tools.lineup.matchup_report import MatchupReport
from sports_tools.lineup.playoffs_report import PlayoffOutlook, PlayoffRace, PlayoffsReport
from sports_tools.lineup.report import Report, TeamAdvice
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.projections.outlook import PlayerOutlook
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.waivers import report as waiver_report
from sports_tools.waivers.report import TeamWaivers
from sports_tools.waivers.targets import Target, WaiverAdvice, Watched


class Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


@dataclass(frozen=True)
class Weeks:
    """The weeks a page can show, for its week picker."""

    # This week and the later ones that have regular-season games, in order. The weeks
    # before are over, and each lineup is read as it is set now.
    choices: Sequence[int]
    # The week it is now, by Sleeper. It may have no games, as in the offseason.
    current: int


class PlayerOut(Schema):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury_status: str | None
    # Expected fantasy points under the league's scoring, and one standard deviation.
    points: float | None
    spread: float | None
    # The opponent as the reports show it: "@DAL" away, "DAL" at home, "bye" on a bye.
    game: str
    kickoff: datetime | None
    bye: bool


class CallOut(Schema):
    slot: str
    player: PlayerOut | None
    was: PlayerOut | None
    alternative: PlayerOut | None
    confidence: float | None
    # The confidence as the reports print it, such as "62%" or ">99%". Empty without one.
    confidence_text: str
    coin_flip: bool
    changed: bool
    # His game has kicked off, so he stays where he is.
    locked: bool
    reasons: list[str]


class BenchOut(Schema):
    player: PlayerOut
    instead_of: PlayerOut | None
    chance: float | None
    # Such as "41% to outscore Rush Carrier". Empty when there is nobody to compare with.
    verdict: str
    coin_flip: bool
    reasons: list[str]


class ChangeOut(Schema):
    # Who to start and who to sit, in words.
    text: str
    # The starters who change slot to make room for it, in words and in the order to make
    # the moves in. They start either way, so none of them is a change.
    room: list[str]


class LineupOut(Schema):
    current_points: float
    recommended_points: float
    gain: float
    summary: str
    # What to change in Sleeper: who comes into the lineup and who goes out of it.
    changes: list[ChangeOut]
    calls: list[CallOut]
    bench: list[BenchOut]


class LeagueOut(Schema):
    league_id: str
    name: str
    season: str
    # None when the user has no team in the league.
    team_name: str | None
    record: str | None


class TeamSummary(Schema):
    league: LeagueOut
    # None when the user has no team in the league, or the team has no players.
    summary: str | None
    recommended_points: float | None
    changes: int
    coin_flips: int
    # How many alerts its lineup has as it is set: a slot that will not score, or a starter
    # to check. 0 when the lineup was not checked, as in a best-ball league.
    alerts: int


class OverviewOut(Schema):
    user: str
    season: int
    # The week shown, the season's weeks that have games, and the week it is now.
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    teams: list[TeamSummary]


class LineupPage(Schema):
    league: LeagueOut
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    # None when the user has no team in the league, or the team has no players.
    lineup: LineupOut | None
    notes: list[str]


class TargetOut(Schema):
    player: PlayerOut
    drop: PlayerOut | None
    gain: float
    chance: float
    chance_text: str
    trending: bool
    reasons: list[str]


class WatchedOut(Schema):
    player: PlayerOut
    note: str


class WaiversOut(Schema):
    heading: str
    targets: list[TargetOut]
    # Why there are no targets. None when there are some.
    no_move: str | None
    keeper_note: str | None
    # The most-added free agents the projections do not rate. Sleeper is credited in `notes`.
    watched: list[WatchedOut]


class WaiversPage(Schema):
    league: LeagueOut
    season: int
    week: int
    weeks: list[int]
    current_week: int
    # None when the user has no team in the league.
    waivers: WaiversOut | None
    notes: list[str]


class StarterOut(Schema):
    slot: str
    # None when the slot is empty.
    player: PlayerOut | None
    # The points the slot counts for, and one standard deviation around them. The spread is
    # None when nothing about them is left to chance: a game over, or a starter who will not
    # score.
    points: float
    spread: float | None
    # What the points are when they are not the projection, such as "scored", "bye" or
    # "4.2 so far, game on". Empty when they are the projection.
    label: str


class SideOut(Schema):
    team_name: str
    # The title the command line gives this team's starters.
    title: str
    points: float
    spread: float
    starters: list[StarterOut]


class MatchupOut(Schema):
    opponent: str
    # The chance to win and the projected scores, as set and with the changes, in words. In a
    # playoff round over two weeks the chance is for the round, with the other week's score.
    headline: list[str]
    # For the round, in a playoff round over two weeks, as is the recommended lineup's.
    chance: float
    chance_text: str
    # None, and empty, when the start/sit engine would start the same players.
    recommended_chance: float | None
    recommended_chance_text: str
    # The start/sit changes, as the lineup page words them.
    changes: list[ChangeOut]
    # Whether a riskier or a steadier bench player raises the chance to win, in words.
    risk: list[str]
    mine: SideOut
    theirs: SideOut
    # What the figures leave out or rest on, for this matchup.
    cautions: list[str]


class MatchupPage(Schema):
    league: LeagueOut
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    # None when there is no chance to win to give, and `skipped` says why.
    matchup: MatchupOut | None
    skipped: str | None
    notes: list[str]


class TableOut(Schema):
    """A table as the engine words it: every cell is already text."""

    header: list[str]
    rows: list[list[str]]


class PlayoffsOut(Schema):
    # The chance to win the title and the next match on the way, or who won it, in words.
    headline: list[str]
    # Every team that can still win the title, with its chance to reach the final and to win
    # it, and the line that leads into them. No rows once the title is decided.
    table_lead: str
    table: TableOut
    # What the figures rest on, for this league.
    cautions: list[str]


class RaceOut(Schema):
    # The chance to make the playoffs, and of a bye while one is in reach, and how many
    # teams make it, in words.
    headline: list[str]
    # Every team, with its record and points and its chances, and the line that leads into
    # them.
    table_lead: str
    table: TableOut


class PlayoffsPage(Schema):
    league: LeagueOut
    season: int
    # The week the figures are from: always the week it is now.
    week: int
    generated: datetime
    # The chance to make the playoffs, while the regular season has games left. None, and
    # `race_skipped` empty, once it has none, or when there is no chance at all to give.
    race: RaceOut | None
    # Why there is no chance to make the playoffs, when the regular season has games left.
    race_skipped: str | None
    # None when there is no chance at the title to give, and `skipped` says why.
    playoffs: PlayoffsOut | None
    skipped: str | None
    notes: list[str]


class AlertOut(Schema):
    slot: str
    # Whether the slot will score nothing as it stands, rather than only perhaps, as with a
    # questionable starter.
    certain: bool
    # What is wrong, in a sentence or two.
    message: str
    # Who on the bench could take the slot, or why nobody there can.
    remedy: str


class TeamAlertsOut(Schema):
    league: LeagueOut
    alerts: list[AlertOut]
    # What to say in place of alerts: why the lineup was not checked, or that nothing in it
    # needs fixing. None when there are alerts.
    remark: str | None


class AlertsPage(Schema):
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    heading: str
    teams: list[TeamAlertsOut]
    notes: list[str]


class SettingsOut(Schema):
    version: str
    sleeper_username: str | None
    # Whether a key is set. The key itself is never sent.
    odds_api_key_set: bool
    credits: list[str]


class NoticeOut(Schema):
    lines: list[str]


def player_out(player: PlayerOutlook) -> PlayerOut:
    return PlayerOut(
        player_id=player.player_id,
        name=player.name,
        position=player.position,
        team=player.team,
        injury_status=player.injury_status,
        points=player.points,
        spread=player.spread,
        game=lineup_report.opponent(player),
        kickoff=player.kickoff,
        bye=player.bye,
    )


def _optional(player: PlayerOutlook | None) -> PlayerOut | None:
    return player_out(player) if player else None


def call_out(call: Call) -> CallOut:
    return CallOut(
        slot=call.slot,
        player=_optional(call.player),
        was=_optional(call.was),
        alternative=_optional(call.alternative),
        confidence=call.confidence,
        confidence_text=lineup_report.percent(call.confidence)
        if call.confidence is not None
        else "",
        coin_flip=call.coin_flip,
        changed=call.changed,
        locked=call.status is Status.STARTED,
        reasons=list(call.reasons),
    )


def bench_out(call: BenchCall) -> BenchOut:
    return BenchOut(
        player=player_out(call.player),
        instead_of=_optional(call.instead_of),
        chance=call.chance,
        verdict=lineup_report.bench_verdict(call),
        coin_flip=call.coin_flip,
        reasons=list(call.reasons),
    )


def change_out(change: Change) -> ChangeOut:
    return ChangeOut(
        text=lineup_report.describe_change(change),
        room=[lineup_report.describe_move(move) for move in change.moves],
    )


def lineup_out(advice: Advice | None) -> LineupOut | None:
    if advice is None or not lineup_report.has_players(advice):
        return None
    return LineupOut(
        current_points=advice.current_points,
        recommended_points=advice.recommended_points,
        gain=advice.gain,
        summary=lineup_report.summary(advice),
        changes=[change_out(change) for change in advice.changes],
        calls=[call_out(call) for call in advice.calls],
        bench=[bench_out(call) for call in advice.bench],
    )


def league_out(entry: LeagueLineup) -> LeagueOut:
    league, lineup = entry.league, entry.lineup
    record = None
    if lineup is not None:
        record = f"{lineup.wins}-{lineup.losses}"
        if lineup.ties:
            record += f"-{lineup.ties}"
    return LeagueOut(
        league_id=league.league_id,
        name=league.name,
        season=league.season,
        team_name=lineup.team_name if lineup else None,
        record=record,
    )


def team_summary(team: TeamAdvice, alerts: int = 0) -> TeamSummary:
    lineup = lineup_out(team.advice)
    return TeamSummary(
        league=league_out(team.entry),
        summary=lineup.summary if lineup else None,
        recommended_points=lineup.recommended_points if lineup else None,
        changes=len(lineup.changes) if lineup else 0,
        coin_flips=sum(call.coin_flip for call in lineup.calls) if lineup else 0,
        alerts=alerts,
    )


def overview_out(
    user: str, report: Report, weeks: Weeks, alerts: AlertReport | None = None
) -> OverviewOut:
    """Every league with its start/sit summary, and with its alerts when they are given."""
    counts = {
        team.entry.league.league_id: len(team.alerts) for team in (alerts.teams if alerts else ())
    }
    return OverviewOut(
        user=user,
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        teams=[
            team_summary(team, counts.get(team.entry.league.league_id, 0)) for team in report.teams
        ],
    )


def alert_out(alert: Alert) -> AlertOut:
    return AlertOut(
        slot=alert.slot,
        certain=alert.certain,
        message=alert.message,
        remedy=lineup_alerts.remedy(alert),
    )


def team_alerts_out(team: TeamAlerts) -> TeamAlertsOut:
    return TeamAlertsOut(
        league=league_out(team.entry),
        alerts=[alert_out(alert) for alert in team.alerts],
        remark=lineup_alerts.remark(team),
    )


def alerts_page(report: AlertReport, weeks: Weeks) -> AlertsPage:
    """What needs fixing in every league's lineup, as `sports-tools alerts` prints it."""
    context = report.context
    return AlertsPage(
        season=context.season,
        week=context.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=context.now,
        heading=lineup_alerts.heading(report),
        teams=[team_alerts_out(team) for team in report.teams],
        notes=lineup_alerts.notes(report),
    )


def lineup_page(report: Report, weeks: Weeks) -> LineupPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    return LineupPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        lineup=lineup_out(team.advice),
        notes=[*report.notes, ATTRIBUTION],
    )


def target_out(target: Target, budget_left: int | None) -> TargetOut:
    bid = waiver_report.describe_bid(target, budget_left)
    return TargetOut(
        player=player_out(target.player),
        drop=_optional(target.drop),
        gain=target.gain,
        chance=target.chance,
        chance_text=lineup_report.percent(target.chance),
        trending=target.adds is not None,
        reasons=[*([bid] if bid else []), *target.reasons],
    )


def watched_out(watched: Watched) -> WatchedOut:
    return WatchedOut(
        player=player_out(watched.player), note=waiver_report.describe_watched(watched)
    )


def waivers_out(team: TeamWaivers) -> WaiversOut | None:
    advice: WaiverAdvice | None = team.advice
    if advice is None:
        return None
    keeper = bool(advice.targets) and team.entry.league.settings.type in waiver_report.KEEPER_TYPES
    return WaiversOut(
        heading=f"Waiver targets for {waiver_report.weeks_label(advice.weeks)}",
        targets=[target_out(target, advice.budget_left) for target in advice.targets],
        no_move=None if advice.targets else advice.note or waiver_report.NO_MOVE,
        keeper_note=waiver_report.KEEPER_NOTE if keeper else None,
        watched=[watched_out(watched) for watched in advice.watched],
    )


def waivers_page(report: waiver_report.WaiverReport, weeks: Weeks) -> WaiversPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    return WaiversPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        waivers=waivers_out(team),
        # The notes the command line prints, in its order. One of them credits Sleeper.
        notes=[*waiver_report.FOOTNOTES, ATTRIBUTION],
    )


def starter_out(entry: Entry) -> StarterOut:
    return StarterOut(
        slot=entry.slot,
        player=_optional(entry.player),
        points=entry.points,
        spread=entry.spread or None,
        label=matchup_report.label(entry),
    )


def side_out(side: Side, title: str) -> SideOut:
    return SideOut(
        team_name=side.team_name,
        title=title,
        points=side.points,
        spread=side.spread,
        starters=[starter_out(entry) for entry in side.entries],
    )


def matchup_out(
    outlook: MatchupOutlook, *, median: bool, unpaired: int | None = None
) -> MatchupOut:
    later = outlook.recommended_chance
    theirs = outlook.opponent
    return MatchupOut(
        opponent=theirs.team_name,
        headline=matchup_report.headline(outlook),
        chance=outlook.chance,
        chance_text=lineup_report.percent(outlook.chance),
        recommended_chance=later,
        recommended_chance_text=lineup_report.percent(later) if later is not None else "",
        changes=[change_out(change) for change in outlook.changes],
        risk=matchup_report.risk(outlook),
        mine=side_out(outlook.mine, matchup_report.MINE_TITLE),
        theirs=side_out(theirs, matchup_report.their_title(theirs.team_name)),
        cautions=matchup_report.cautions(outlook, median=median, unpaired=unpaired),
    )


def matchup_page(report: MatchupReport, weeks: Weeks) -> MatchupPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    return MatchupPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        matchup=(
            matchup_out(team.outlook, median=team.median, unpaired=team.unpaired)
            if team.outlook
            else None
        ),
        skipped=team.skipped,
        notes=matchup_report.notes(report),
    )


def playoffs_out(outlook: PlayoffOutlook) -> PlayoffsOut:
    return PlayoffsOut(
        headline=playoffs_report.headline(outlook),
        table_lead=playoffs_report.TABLE_LEAD,
        table=TableOut(
            header=list(playoffs_report.TABLE_HEADER),
            rows=[list(row) for row in playoffs_report.table_rows(outlook)],
        ),
        cautions=playoffs_report.cautions(outlook),
    )


def race_out(race: PlayoffRace) -> RaceOut:
    return RaceOut(
        headline=playoffs_report.race_headline(race),
        table_lead=playoffs_report.race_lead(race),
        table=TableOut(
            header=list(playoffs_report.race_header(race)),
            rows=[list(row) for row in playoffs_report.race_rows(race)],
        ),
    )


def playoffs_page(report: PlayoffsReport) -> PlayoffsPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    return PlayoffsPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        generated=report.generated,
        race=race_out(team.race) if team.race else None,
        race_skipped=team.race_skipped,
        playoffs=playoffs_out(team.outlook) if team.outlook else None,
        skipped=team.skipped,
        notes=playoffs_report.notes(report),
    )
