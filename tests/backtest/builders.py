"""Made-up players, calls and seasons for the backtest tests. Nothing here is a real result."""

from typing import Any

from sports_tools.backtest.models import GradedCall, GradedPair, GradedPlayer
from sports_tools.projections.models import Dataset, Game, GameLog, Schedule

TEAMS = ("KC", "DAL", "MIA", "BUF")

# Each made-up team's players by position, and the stat line each position is built from.
TEAM_POSITIONS = ("QB", "RB", "RB", "WR", "WR", "TE", "K")
STAT_LINES: dict[str, dict[str, float]] = {
    "QB": {"pass_yd": 220.0, "pass_td": 1.5, "pass_int": 1.0},
    "RB": {"rush_yd": 60.0, "rush_td": 0.5, "rec": 2.0, "rec_yd": 15.0},
    "WR": {"rec": 5.0, "rec_yd": 60.0, "rec_td": 0.4},
    "TE": {"rec": 3.0, "rec_yd": 35.0, "rec_td": 0.3},
    "K": {"xpm": 2.0, "fgm_30_39": 1.5},
}


def graded(player_id: str, position: str = "RB", **fields: Any) -> GradedPlayer:
    """A made-up player projected for 10 points with a spread of 5, who scored 10."""
    values: dict[str, Any] = {
        "season": 2026,
        "week": 5,
        "team": "KC",
        "opponent": "DAL",
        "projected": 10.0,
        "spread": 5.0,
        "actual": 10.0,
        "games": 10,
    }
    return GradedPlayer(player_id=player_id, position=position, **(values | fields))


def call(confidence: float, outcome: float, week: int = 5, **fields: Any) -> GradedCall:
    """A made-up call in 2026, with a gap of 2 points and a combined spread of 7."""
    values: dict[str, Any] = {
        "season": 2026,
        "slot": "RB",
        "position": "RB",
        "gap": 2.0,
        "spread": 7.0,
    }
    return GradedCall(week=week, confidence=confidence, outcome=outcome, **(values | fields))


def pair(first: float, second: float, week: int = 5, *, teammates: bool = True) -> GradedPair:
    """Two made-up players in one game of 2026, each with his miss in spreads."""
    return GradedPair(2026, week, first, second, teammates)


def wobble(player: int, season: int, week: int) -> float:
    """A repeatable figure between 0.5 and 1.5, so every game is a little different."""
    return 0.5 + ((player * 37 + season * 11 + week * 17) % 13) / 12.0


def season_dataset(
    seasons: tuple[int, ...] = (2025, 2026), weeks: int = 6, unplayed: int | None = None
) -> Dataset:
    """Four made-up teams of seven players, who meet in two games every week.

    KC plays DAL and MIA plays BUF in the odd weeks, and KC plays MIA and DAL plays BUF in
    the even ones. Each player's level differs, and each game wobbles around it. `unplayed`
    names a week of the last season whose second game has not been played yet.
    """
    games = []
    for season in seasons:
        for week in range(1, weeks + 1):
            pairs = [("KC", "DAL"), ("MIA", "BUF")] if week % 2 else [("KC", "MIA"), ("DAL", "BUF")]
            for index, (home, away) in enumerate(pairs):
                waiting = season == seasons[-1] and week == unplayed and index == 1
                games.append(
                    Game(
                        season,
                        week,
                        home,
                        away,
                        home_implied=24.0,
                        away_implied=21.0,
                        played=not waiting,
                    )
                )
    schedule = Schedule(games)
    logs: dict[str, list[GameLog]] = {}
    positions: dict[str, str] = {}
    number = 0
    for team in TEAMS:
        for position in TEAM_POSITIONS:
            number += 1
            player_id = str(100 + number)
            positions[player_id] = position
            level = 0.6 + (number % 5) * 0.2
            logs[player_id] = [
                GameLog(
                    game.season,
                    game.week,
                    team,
                    game.opponent_of(team),
                    {
                        name: amount * level * wobble(number, game.season, game.week)
                        for name, amount in STAT_LINES[position].items()
                    },
                )
                for game in schedule.games
                if team in (game.home, game.away) and game.played
            ]
    return Dataset(logs, positions, schedule)
