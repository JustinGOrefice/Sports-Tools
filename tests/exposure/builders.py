"""Made-up leagues, games and bets for the exposure tests. Nothing here is real data."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sports_tools.lineup.matchup import Basis, Entry, MatchupOutlook, Side
from sports_tools.lineup.matchup_report import MatchupReport, TeamMatchup
from sports_tools.projections.models import Game, Schedule
from sports_tools.promos.models import PENNSYLVANIA
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import League
from tests.fakes import league_json
from tests.lineup.builders import KICKOFF, player, team_lineup

# The Friday before the week's Sunday games, in the owner's time zone.
FRIDAY = (KICKOFF - timedelta(days=2)).astimezone(PENNSYLVANIA)
LATE = KICKOFF + timedelta(hours=3, minutes=25)

# Week 15: KC and DAL at one o'clock Eastern, BUF at MIA in the late window, GB at DET
# without a time yet, and NYJ at SEA on the Thursday before, long over.
GAMES = (
    Game(2026, 15, "KC", "DAL", kickoff=KICKOFF),
    Game(2026, 15, "MIA", "BUF", kickoff=LATE),
    Game(2026, 15, "DET", "GB"),
    Game(2026, 15, "SEA", "NYJ", kickoff=KICKOFF - timedelta(days=3), played=True),
    # The week before, which nothing here looks at.
    Game(2026, 14, "KC", "DAL", kickoff=KICKOFF - timedelta(weeks=1), played=True),
)
SCHEDULE = Schedule(GAMES)


def starter(name: str, team: str, points: float, **fields: Any) -> Entry:
    """A made-up starter on `team`, counted for `points` on the basis given (projected)."""
    basis = fields.pop("basis", Basis.PROJECTED)
    so_far = fields.pop("so_far", 0.0)
    position = fields.pop("position", "WR")
    projected = None if basis is Basis.UNPROJECTED else points
    outlook = player(name, position, projected, team=team, **fields)
    spread = 5.0 if basis in (Basis.PROJECTED, Basis.LIVE) else 0.0
    return Entry("FLEX", outlook, basis, points, spread, so_far)


def team(league: str, mine: Sequence[Entry], theirs: Sequence[Entry]) -> TeamMatchup:
    """A matchup in a league of that name, with each side's starters."""
    found = League.model_validate(league_json(name=league))
    lineup = team_lineup([(item.slot, item.player) for item in mine])
    sides = Side("Synthetic Squad", tuple(mine)), Side("Rival", tuple(theirs))
    outlook = MatchupOutlook(*sides, chance=0.5)
    return TeamMatchup(LeagueLineup(found, lineup), outlook)


def skipped(league: str, reason: str) -> TeamMatchup:
    found = League.model_validate(league_json(name=league))
    return TeamMatchup(LeagueLineup(found, None), skipped=reason)


def report(*teams: TeamMatchup, now: datetime = FRIDAY) -> MatchupReport:
    return MatchupReport(2026, 15, now, teams, "Projections assume the player plays.")
