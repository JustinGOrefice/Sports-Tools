"""One week's work for a set of leagues: the outlooks, the start/sit calls, the waiver targets
and the alerts on the lineups as they are set.

The command line and the web service both call these, so each shows the same answers.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.lineup.advice import advise
from sports_tools.lineup.alerts import AlertReport, GameWeek, team_alerts
from sports_tools.lineup.report import Report, TeamAdvice, notes_for
from sports_tools.projections.outlook import PlayerOutlook, Projector
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup, find_roster
from sports_tools.sleeper.models import Player, User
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
