"""One week's work for a set of leagues: the outlooks, the start/sit calls, the waiver targets,
the alerts on the lineups as they are set, the chance to win each matchup, the chance to win
each title and what rides on each game.

The command line and the web service both call these, so each shows the same answers.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from sports_tools.bets.models import Bet
from sports_tools.exposure.tally import Exposure, tally
from sports_tools.lineup import matchup_report, playoffs_report
from sports_tools.lineup.advice import advise
from sports_tools.lineup.alerts import AlertReport, GameWeek, team_alerts
from sports_tools.lineup.matchup import GAME_LENGTH, Counted, OtherWeek, Side, assess, gap, side
from sports_tools.lineup.matchup_report import MatchupReport, TeamMatchup
from sports_tools.lineup.playoffs import round_chance, round_weeks, scored, title_odds, title_path
from sports_tools.lineup.playoffs_report import (
    PlayoffOutlook,
    PlayoffRace,
    PlayoffsReport,
    TeamPlayoffs,
)
from sports_tools.lineup.race import (
    Game,
    RaceWeek,
    Record,
    Score,
    race_odds,
    seeded_in_order,
    seeded_title,
    seeds,
)
from sports_tools.lineup.report import Report, TeamAdvice, notes_for
from sports_tools.projections.outlook import PlayerOutlook, Projector
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import (
    UNKNOWN_SLOT,
    LeagueLineup,
    build_lineup,
    find_opponent,
    find_roster,
)
from sports_tools.sleeper.models import (
    EMPTY_SLOT,
    RESEEDED,
    TWO_WEEK_FINAL,
    TWO_WEEK_ROUNDS,
    BracketMatch,
    League,
    Matchup,
    NflState,
    Player,
    Roster,
    User,
)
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

# The most rounds a bracket can have and play the same games re-seeded or not: semifinals
# and a final.
SAME_RESEEDED = 2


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


def week_over(state: NflState, season: int, week: int) -> str | None:
    """Why a week is not looked at, because it is over. None for this week or a later one.

    Each lineup is read as it is set now, so an earlier week would put today's lineup in
    games that are over. The review grades the lineups that were set in them.
    """
    current = int(state.season)
    if season < current:
        return (
            f"the {season} season is over. Each lineup is read as it is set now, so only "
            f"this season can be looked at. `sports-tools review --season {season}` grades "
            "the lineups you set in it."
        )
    if season == current and week < state.week:
        return (
            f"week {week} of {season} is over. Each lineup is read as it is set now, so "
            f"only week {state.week} and later can be looked at. `sports-tools review "
            f"--week {week}` grades the lineup you set in week {week}."
        )
    return None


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
    """A team's starters as set for a week, by slot, with None for an empty slot."""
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


def _round_partner(context: Week, league: League) -> tuple[tuple[int, ...], int] | None:
    """The weeks of the playoff round this week is in and its other week, when it lasts two.

    None when the round lasts one week, and outside the playoffs.
    """
    settings = league.settings
    start, kind = settings.playoff_week_start, settings.playoff_round_type
    if not start or context.week < start or kind not in {TWO_WEEK_FINAL, TWO_WEEK_ROUNDS}:
        return None
    bracket = context.client.winners_bracket(league.league_id)
    if not bracket:
        return None
    rounds = max(match.round_number for match in bracket)
    for weeks in round_weeks(start, kind, rounds).values():
        if context.week in weeks and len(weeks) > 1:
            return weeks, next(week for week in weeks if week != context.week)
    return None


def _other_week(
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    weeks: tuple[tuple[int, ...], int],
    names: Mapping[int, str],
) -> OtherWeek | None:
    """The round's other week, or None when Sleeper does not pair the same two teams in it.

    `weeks` is the round's weeks and its other week, and `names` the two teams' names by
    roster id, yours first.
    """
    (played, week), (mine, theirs) = weeks, names
    sides = context.client.matchups(league.league_id, week)
    ours = next((item for item in sides if item.roster_id == mine), None)
    paired = find_opponent(sides, ours) if ours else None
    if paired is None or paired.roster_id != theirs:
        return None
    found = _LeagueWeeks(context, league, rosters, names)
    return OtherWeek(
        played, week, found.counted(week), found.side(mine, week), found.side(theirs, week)
    )


def team_matchup(
    context: Week, entry: LeagueLineup, *, locked: bool = False, whole_round: bool = True
) -> TeamMatchup:
    """The chance to win a team's matchup this week, or why there is none.

    Once every game of the week has kicked off, nothing is left to choose, so the matchup
    is skipped unless `locked` asks for it all the same. In a playoff round over two weeks
    the chance is for the round, unless `whole_round` is False.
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
    weeks = _round_partner(context, league) if whole_round else None
    other = unpaired = None
    if weeks is not None:
        names = {mine.roster_id: ours.team_name, theirs.roster_id: rival.team_name}
        other = _other_week(context, league, rosters, weeks, names)
        unpaired = weeks[1] if other is None else None
    mine_only = {player_id: outlooks[player_id] for player_id in places(entry)}
    outlook = assess(ours, advise(lineup, mine_only, now), rival, now, scored, other)
    median = bool(league.settings.league_average_match)
    return TeamMatchup(entry, outlook, median=median, unpaired=unpaired)


def matchup_chances(
    context: Week,
    lineups: Sequence[LeagueLineup],
    *,
    locked: bool = False,
    whole_round: bool = True,
) -> MatchupReport:
    """The chance to win each team's matchup this week, and after every kickoff if `locked`.

    In a playoff round over two weeks the chance is for the round, unless `whole_round` is
    False.
    """
    teams = [
        team_matchup(context, entry, locked=locked, whole_round=whole_round) for entry in lineups
    ]
    source_note = notes_for(context.projector.source)[-1]
    return MatchupReport(context.season, context.week, context.now, teams, source_note)


class _LeagueWeeks:
    """Each team's starters in a week, worked out once each, for the playoffs, the race and a
    playoff round over two weeks.

    A week before this one counts at Sleeper's points once its games are over, and as each
    lineup is set, with the points so far, until then. This week counts as each lineup is set,
    and a later week as the start/sit engine would set each lineup, because nobody has set
    it yet.
    """

    def __init__(
        self, context: Week, league: League, rosters: Sequence[Roster], names: Mapping[int, str]
    ) -> None:
        self.context = context
        self.league = league
        self.names = names
        self.rosters = {roster.roster_id: roster for roster in rosters if roster.roster_id in names}
        self._sides: dict[tuple[int, int], Side] = {}
        self._chances: dict[tuple[tuple[int, ...], int, int], float] = {}
        self._matchups: dict[int, dict[int, Matchup]] = {}
        self._outlooks: dict[int, dict[str, PlayerOutlook]] = {}

    def chance(self, weeks: tuple[int, ...], first: int, second: int) -> float:
        """The chance the first team outscores the second over a round's weeks.

        Each pair is worked out once: before the playoffs, every seeding the regular season
        may end with asks again for the same few.
        """
        key = (weeks, first, second)
        if key not in self._chances:
            sides = [(self.side(first, week), self.side(second, week)) for week in weeks]
            self._chances[key] = round_chance(sides)
        return self._chances[key]

    def pairs(self, week: int) -> list[tuple[int, int]] | None:
        """The games of a week, or None when Sleeper does not pair every team in it."""
        found = self._matchups_in(week)
        games: dict[int, list[int]] = {}
        for roster_id in self.rosters:
            item = found.get(roster_id)
            if item is None or item.matchup_id is None:
                return None
            games.setdefault(item.matchup_id, []).append(roster_id)
        if any(len(teams) != 2 for teams in games.values()):  # noqa: PLR2004 - two teams a game
            return None
        return [(first, second) for first, second in games.values()]

    def race_week(self, week: int, pairs: Sequence[tuple[int, int]]) -> RaceWeek:
        """Every team's score in a week of the regular season, and its games."""
        sides = {team: self.side(team, week) for team in self.rosters}
        scores = {team: Score(found.points, found.spread) for team, found in sides.items()}
        games = []
        for first, second in pairs:
            one, other = sides[first], sides[second]
            # What the gap's variance leaves out of the two teams' own is what they share.
            _, variance = gap(one, other)
            shared = (one.spread**2 + other.spread**2 - variance) / 2
            games.append(Game(first, second, shared))
        median = bool(self.league.settings.league_average_match)
        return RaceWeek(week, scores, games, median=median)

    def counted(self, week: int) -> Counted:
        """How a week counts: at Sleeper's points, as set, or as the start/sit engine would set it.

        A week counts as played once every game of it has been on for as long as a game
        lasts. A week the schedule has no games for counts as played too.
        """
        context = self.context
        if week > context.week:
            return Counted.ADVISED
        if week == context.week:
            return Counted.SET
        end = context.now - GAME_LENGTH
        games = context.projector.dataset.schedule.games
        on = any(
            game.kickoff is None or game.kickoff > end
            for game in games
            if game.season == context.season and game.week == week
        )
        return Counted.SET if on else Counted.PLAYED

    def side(self, roster_id: int, week: int) -> Side:
        key = (roster_id, week)
        if key not in self._sides:
            self._sides[key] = self._work_out(roster_id, week)
        return self._sides[key]

    def _work_out(self, roster_id: int, week: int) -> Side:
        name = self.names.get(roster_id, f"Team {roster_id}")
        now = self.context.now
        counted = self.counted(week)
        if counted is not Counted.ADVISED:
            played = self._matchups_in(week).get(roster_id)
            if counted is Counted.PLAYED:
                return scored(name, played.points or 0.0 if played else 0.0)
            if played is not None:
                outlooks = self._outlooks_in(week)
                starters = [
                    (slot, outlooks[player_id] if player_id else None)
                    for slot, player_id in _opponent_starters(self.league, played)
                ]
                return side(name, starters, now, played.players_points)
        roster = self.rosters.get(roster_id)
        if roster is None:
            return Side(name, ())
        lineup = build_lineup(self.league, roster, self.context.players, name)
        advice = advise(lineup, self._outlooks_in(week), now)
        return side(name, [(call.slot, call.player) for call in advice.calls], now, {})

    def _matchups_in(self, week: int) -> dict[int, Matchup]:
        if week not in self._matchups:
            found = self.context.client.matchups(self.league.league_id, week)
            self._matchups[week] = {item.roster_id: item for item in found}
        return self._matchups[week]

    def _outlooks_in(self, week: int) -> dict[str, PlayerOutlook]:
        """Every bracket team's players in a week, in one run of the projections."""
        if week not in self._outlooks:
            ids = {player_id for roster in self.rosters.values() for player_id in roster.players}
            if week <= self.context.week:
                ids |= {
                    player_id
                    for item in self._matchups_in(week).values()
                    for player_id in item.starters
                    if player_id != EMPTY_SLOT
                }
            found = self.context.projector.outlooks(
                self.league, sorted(ids), self.context.players, self.context.season, week
            )
            self._outlooks[week] = {outlook.player_id: outlook for outlook in found}
        return self._outlooks[week]


def _record(roster: Roster) -> Record:
    found = roster.settings
    return Record(found.wins, found.losses, found.ties, found.points_for)


def _weeks_left(context: Week, league: League, records: Mapping[int, Record]) -> range | str:
    """The regular season's weeks still to play, or why they cannot be told.

    Sleeper adds a week's results to its standings once the week is over, so the games the
    standings hold say whether this week is still to play.
    """
    settings = league.settings
    per_week = 2 if settings.league_average_match else 1
    done = (context.week - (settings.start_week or 1)) * per_week
    last = (settings.playoff_week_start or 0) - 1
    counted = {record.wins + record.losses + record.ties for record in records.values()}
    if counted == {done}:
        return range(context.week, last + 1)
    if counted == {done + per_week}:
        return range(context.week + 1, last + 1)
    return playoffs_report.RACE_UNEVEN


def _bracket_places(bracket: Sequence[BracketMatch]) -> tuple[set[int], set[int]]:
    """The teams Sleeper's bracket holds before the playoffs, and those of them with a bye."""
    teams = {team for match in bracket for team in match.teams}
    byes = {team for match in bracket if match.round_number > 1 for team in match.teams}
    return teams, byes


def _race_reason(
    league: League, records: Mapping[int, Record], bracket: Sequence[BracketMatch]
) -> str | None:
    """Why the chance to make the playoffs cannot be given, or None when it can."""
    settings = league.settings
    if settings.divisions:
        return playoffs_report.RACE_DIVISIONS
    spots = settings.playoff_teams
    if not spots:
        return playoffs_report.RACE_NO_SPOTS
    teams, byes = _bracket_places(bracket)
    order = seeds(records)
    # Sleeper fills its bracket from the standings as they are, which checks the ranking.
    if teams and (
        teams != set(order[:spots])
        or byes != set(order[: len(byes)])
        or not seeded_in_order(bracket, order)
    ):
        return playoffs_report.RACE_SEEDS
    return None


def _race(
    context: Week,
    league: League,
    mine: int,
    bracket: Sequence[BracketMatch],
    weeks: _LeagueWeeks,
) -> PlayoffRace | str | None:
    """The chance each team makes the playoffs, or why it cannot be given.

    None once the regular season's games are all played.
    """
    records = {roster_id: _record(roster) for roster_id, roster in weeks.rosters.items()}
    left = _weeks_left(context, league, records)
    if isinstance(left, str):
        return left
    if not left:
        return None
    reason = _race_reason(league, records, bracket)
    if reason is not None:
        return reason
    pairs = {week: weeks.pairs(week) for week in left}
    for week, found in pairs.items():
        if found is None:
            return playoffs_report.race_no_games(week)
    played = [weeks.race_week(week, found) for week, found in pairs.items() if found is not None]
    spots = league.settings.playoff_teams or 0
    byes = len(_bracket_places(bracket)[1])
    odds = race_odds(records, played, spots, byes)
    return PlayoffRace(mine, weeks.names, records, odds, spots, tuple(left))


def _no_title(entry: LeagueLineup) -> str | None:
    """Why a league has no chance at the title to give, before its bracket is read."""
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return playoffs_report.NO_TEAM
    if league.settings.best_ball:
        return playoffs_report.BEST_BALL
    if not has_players(lineup):
        return playoffs_report.NO_PLAYERS
    if not league.settings.playoff_week_start:
        return playoffs_report.NO_PLAYOFFS
    return None


def team_playoffs(context: Week, entry: LeagueLineup) -> TeamPlayoffs:
    """The chance to win a league's title from this week, or why there is none."""
    league, lineup = entry.league, entry.lineup
    skipped = _no_title(entry)
    first_week = league.settings.playoff_week_start
    if skipped is not None or lineup is None or not first_week:
        return TeamPlayoffs(entry, skipped=skipped)
    rosters = context.client.rosters(league.league_id)
    roster = find_roster(rosters, context.user.user_id)
    if roster is None:
        return TeamPlayoffs(entry, skipped=playoffs_report.NOT_IN)
    names = {
        found.roster_id: team_name(context.client, league, rosters, found.roster_id)
        for found in rosters
    }
    names[roster.roster_id] = lineup.team_name
    weeks = _LeagueWeeks(context, league, rosters, names)
    bracket = context.client.winners_bracket(league.league_id)
    race = None
    if context.week < first_week:
        race = _race(context, league, roster.roster_id, bracket, weeks)
    if isinstance(race, str):
        return replace(_title(context, entry, roster, bracket, weeks), race_skipped=race)
    return replace(_title(context, entry, roster, bracket, weeks, race), race=race)


def _title(  # noqa: PLR0913, PLR0917 - what `team_playoffs` has read, passed on whole
    context: Week,
    entry: LeagueLineup,
    roster: Roster,
    bracket: Sequence[BracketMatch],
    weeks: _LeagueWeeks,
    race: PlayoffRace | None = None,
) -> TeamPlayoffs:
    """The chance to win the title through the bracket.

    With the chance to make the playoffs, it is through each bracket the regular season may
    end with. Without, it is through the bracket as Sleeper has it now.
    """
    first_week = entry.league.settings.playoff_week_start or 0
    path = title_path(bracket)
    teams = {team for match in path for team in match.teams}
    # A bracket Sleeper has laid out but not filled has no places to seed or follow yet.
    if not teams:
        return TeamPlayoffs(entry, skipped=playoffs_report.NO_BRACKET)
    if race is None and roster.roster_id not in teams:
        early = context.week < first_week
        return TeamPlayoffs(
            entry, skipped=playoffs_report.NOT_IN_YET if early else playoffs_report.NOT_IN
        )
    rounds = max(match.round_number for match in bracket)
    round_type = entry.league.settings.playoff_round_type
    played = round_weeks(first_week, round_type, rounds)
    odds = title_odds(path, played, weeks.chance)
    # Re-seeding pairs the best seed left with the worst after each round, which the path
    # through the bracket as drawn does not follow. It leaves alone who has won the title
    # and who is out. Before the playoffs, a team outside the bracket now may still make it.
    reseeds = entry.league.settings.playoff_seed_type == RESEEDED and rounds > SAME_RESEEDED
    if reseeds and not odds.final.decided and (race is not None or odds.alive(roster.roster_id)):
        return TeamPlayoffs(entry, skipped=playoffs_report.RESEEDS)
    seeded = None
    if race is not None:
        order = seeds(race.records)
        slots = {team: order.index(team) for team in teams}
        seeded = seeded_title(path, slots, race.odds, played, weeks.chance)
        teams |= set(seeded.title)
    names = {team: weeks.names.get(team, f"Team {team}") for team in teams}
    outlook = PlayoffOutlook(roster.roster_id, names, odds, context.week, first_week, seeded)
    return TeamPlayoffs(entry, outlook)


def title_chances(context: Week, lineups: Sequence[LeagueLineup]) -> PlayoffsReport:
    """The chance to win each league's title, through its playoff bracket."""
    teams = [team_playoffs(context, entry) for entry in lineups]
    source_note = notes_for(context.projector.source)[-1]
    return PlayoffsReport(context.season, context.week, context.now, teams, source_note)


def exposure(
    context: Week, lineups: Sequence[LeagueLineup], bets: Sequence[Bet] | None
) -> Exposure:
    """What rides on each game this week. `bets` is the bet log, or None to leave it out.

    A game on Monday night still rides on its starters once it has kicked off, so the
    matchups are read after every kickoff too.
    """
    matchups = matchup_chances(context, lineups, locked=True, whole_round=False)
    return tally(matchups, context.projector.dataset.schedule, bets)
