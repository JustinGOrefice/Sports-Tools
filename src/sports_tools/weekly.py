"""One week's work for a set of leagues: the outlooks, the start/sit calls, the waiver targets,
the alerts on the lineups as they are set, the chance to win each matchup and what rides on
each game.

The command line and the web service both call these, so each shows the same answers.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.bets.models import Bet
from sports_tools.exposure.tally import Exposure, tally
from sports_tools.lineup import matchup_report
from sports_tools.lineup.advice import advise
from sports_tools.lineup.alerts import AlertReport, GameWeek, team_alerts
from sports_tools.lineup.matchup import assess, side
from sports_tools.lineup.matchup_report import MatchupReport, TeamMatchup
from sports_tools.lineup.report import Report, TeamAdvice, notes_for
from sports_tools.projections.outlook import PlayerOutlook, Projector
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import UNKNOWN_SLOT, LeagueLineup, find_opponent, find_roster
from sports_tools.sleeper.models import EMPTY_SLOT, League, Matchup, Player, Roster, User
from sports_tools.waivers.pool import budget_left, free_agents, open_spots
from sports_tools.waivers.report import TeamWaivers, WaiverReport
from sports_tools.waivers.targets import (
    TRENDING_HOURS,
    WaiverAdvice,
    WeekOutlooks,
    find_targets,
    has_players,
    horizon,
    without_players,
)

# How many of Sleeper's most-added players are asked for. Many are taken in any one league.
TRENDING_LIMIT = 50


@dataclass(frozen=True)
class Week:
    """What the commands that look at one week share."""

    client: SleeperClient
    user: User
    projector: Projector
    players: Mapping[str, Player]
    season: int
    week: int
    now: datetime

    def game_week(self) -> GameWeek:
        """The week as the lineup alerts check it: its games, without projections."""
        return GameWeek(self.projector.dataset.schedule, self.season, self.week, self.now)


def places(entry: LeagueLineup) -> dict[str, str]:
    """Where each of a team's players sits now: a starting slot, the bench, reserve or taxi."""
    lineup = entry.lineup
    if lineup is None:
        return {}
    spots = {item.player.player_id: item.slot for item in lineup.starters if item.player}
    for label, group in (("BN", lineup.bench), ("IR", lineup.reserve), ("TAXI", lineup.taxi)):
        spots.update({player.player_id: label for player in group})
    return spots


def roster_outlooks(context: Week, entry: LeagueLineup) -> list[PlayerOutlook]:
    """The outlook for each of a team's players this week."""
    return context.projector.outlooks(
        entry.league, places(entry), context.players, context.season, context.week
    )


def team_waivers(
    context: Week, entry: LeagueLineup, trending: Mapping[str, int]
) -> WaiverAdvice | None:
    """The waiver targets for a team. None when the user has no team in the league."""
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return None
    ahead = horizon(context.projector.dataset.schedule, context.season, context.week)
    if not has_players(lineup):
        # Nothing is projected for a team that can claim nobody.
        return without_players(ahead)
    rosters = context.client.rosters(league.league_id)
    pool = free_agents(league, rosters, context.players)
    wanted = [*places(entry), *pool]
    weeks = [
        WeekOutlooks(
            week,
            {
                outlook.player_id: outlook
                for outlook in context.projector.outlooks(
                    league, wanted, context.players, context.season, week
                )
            },
        )
        for week in ahead
    ]
    return find_targets(
        lineup,
        pool,
        weeks,
        context.now,
        open_spots=open_spots(league, lineup),
        trending=trending,
        budget_left=budget_left(league, find_roster(rosters, context.user.user_id)),
    )


def waiver_targets(context: Week, lineups: Sequence[LeagueLineup]) -> WaiverReport:
    adds = context.client.trending("add", lookback_hours=TRENDING_HOURS, limit=TRENDING_LIMIT)
    trending = {player.player_id: player.count for player in adds}
    teams = [TeamWaivers(entry, team_waivers(context, entry, trending)) for entry in lineups]
    return WaiverReport(context.season, context.week, teams)


def start_sit(context: Week, lineups: Sequence[LeagueLineup]) -> Report:
    teams = [
        TeamAdvice(
            entry,
            advise(
                entry.lineup,
                {outlook.player_id: outlook for outlook in roster_outlooks(context, entry)},
                context.now,
            )
            if entry.lineup
            else None,
        )
        for entry in lineups
    ]
    notes = notes_for(context.projector.source)
    return Report(context.season, context.week, context.now, teams, notes=notes)


def lineup_alerts(
    client: SleeperClient, user: User, context: GameWeek, lineups: Sequence[LeagueLineup]
) -> AlertReport:
    """What needs fixing in each lineup as it is set now. It needs no projections."""
    teams = []
    for entry in lineups:
        matchup = None
        if entry.lineup is not None:
            roster = find_roster(client.rosters(entry.league.league_id), user.user_id)
            mine = roster.roster_id if roster else None
            matchup = next(
                (
                    side
                    for side in client.matchups(entry.league.league_id, context.week)
                    if side.roster_id == mine
                ),
                None,
            )
        teams.append(team_alerts(entry, matchup, context))
    return AlertReport(context, teams, client.players_as_of)


def team_name(
    client: SleeperClient, league: League, rosters: Sequence[Roster], roster_id: int
) -> str:
    """The name a roster's owner gives his team, or his name, or the roster's number."""
    roster = next((roster for roster in rosters if roster.roster_id == roster_id), None)
    owner = roster.owner_id if roster else None
    if owner is not None:
        for member in client.league_users(league.league_id):
            if member.user_id == owner:
                return member.team_name or member.display_name or f"Team {roster_id}"
    return f"Team {roster_id}"


def _opponent_starters(league: League, theirs: Matchup) -> list[tuple[str, str | None]]:
    """The opponent's starters by slot, with None for an empty slot."""
    slots = league.roster_slots.starting
    starters: list[tuple[str, str | None]] = [
        (slots[index] if index < len(slots) else UNKNOWN_SLOT, None if pid == EMPTY_SLOT else pid)
        for index, pid in enumerate(theirs.starters)
    ]
    starters += [(slot, None) for slot in slots[len(theirs.starters) :]]
    return starters


def _no_matchup(context: Week, entry: LeagueLineup, *, locked: bool) -> str | None:
    """Why a team's matchup is not worth judging, before anything is read for it.

    With `locked`, a week whose every game has kicked off is judged all the same.
    """
    if entry.lineup is None:
        return matchup_report.NO_TEAM
    if entry.league.settings.best_ball:
        return matchup_report.BEST_BALL
    if not has_players(entry.lineup):
        return matchup_report.NO_PLAYERS
    schedule = context.projector.dataset.schedule
    week = GameWeek(schedule, context.season, context.week, context.now)
    if not locked and not week.games_to_come():
        return matchup_report.LOCKED
    return None


def team_matchup(context: Week, entry: LeagueLineup, *, locked: bool = False) -> TeamMatchup:
    """The chance to win a team's matchup this week, or why there is none.

    Once every game of the week has kicked off, nothing is left to choose, so the matchup
    is skipped unless `locked` asks for it all the same.
    """
    league, lineup = entry.league, entry.lineup
    skipped = _no_matchup(context, entry, locked=locked)
    if skipped is not None or lineup is None:
        return TeamMatchup(entry, skipped=skipped)
    rosters = context.client.rosters(league.league_id)
    roster = find_roster(rosters, context.user.user_id)
    sides = context.client.matchups(league.league_id, context.week)
    mine = next((item for item in sides if roster and item.roster_id == roster.roster_id), None)
    theirs = find_opponent(sides, mine) if mine else None
    if mine is None or theirs is None:
        return TeamMatchup(entry, skipped=matchup_report.NO_OPPONENT)
    starters = _opponent_starters(league, theirs)
    their_ids = [player_id for _, player_id in starters if player_id is not None]
    if not their_ids:
        return TeamMatchup(entry, skipped=matchup_report.NO_STARTERS)
    # One run of the projections for both teams, because each run projects every player.
    outlooks = {
        outlook.player_id: outlook
        for outlook in context.projector.outlooks(
            league, [*places(entry), *their_ids], context.players, context.season, context.week
        )
    }
    scored = {**theirs.players_points, **mine.players_points}
    now = context.now
    ours = side(
        lineup.team_name,
        [
            (item.slot, outlooks[item.player.player_id] if item.player else None)
            for item in lineup.starters
        ],
        now,
        scored,
    )
    rival = side(
        team_name(context.client, league, rosters, theirs.roster_id),
        [(slot, outlooks[player_id] if player_id else None) for slot, player_id in starters],
        now,
        scored,
    )
    mine_only = {player_id: outlooks[player_id] for player_id in places(entry)}
    outlook = assess(ours, advise(lineup, mine_only, now), rival, now, scored)
    return TeamMatchup(entry, outlook, median=bool(league.settings.league_average_match))


def matchup_chances(
    context: Week, lineups: Sequence[LeagueLineup], *, locked: bool = False
) -> MatchupReport:
    """The chance to win each team's matchup this week, and after every kickoff if `locked`."""
    teams = [team_matchup(context, entry, locked=locked) for entry in lineups]
    source_note = notes_for(context.projector.source)[-1]
    return MatchupReport(context.season, context.week, context.now, teams, source_note)


def exposure(
    context: Week, lineups: Sequence[LeagueLineup], bets: Sequence[Bet] | None
) -> Exposure:
    """What rides on each game this week. `bets` is the bet log, or None to leave it out.

    A game on Monday night still rides on its starters once it has kicked off, so the
    matchups are read after every kickoff too.
    """
    matchups = matchup_chances(context, lineups, locked=True)
    return tally(matchups, context.projector.dataset.schedule, bets)
