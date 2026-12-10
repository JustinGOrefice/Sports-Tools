"""A made-up league with free agents, for the waiver tests. Nothing here is real league data."""

from datetime import timedelta
from typing import Any

from sports_tools.projections.models import Dataset, Schedule
from tests.fakes import (
    LEAGUE_ID,
    FakeSleeper,
    game,
    log,
    standard_dataset,
    standard_sleeper,
)


def free_agents_json() -> dict[str, Any]:
    """Players nobody in the synthetic league has."""

    def player(player_id: str, first: str, last: str, position: str, team: str) -> dict[str, Any]:
        return {
            "player_id": player_id,
            "first_name": first,
            "last_name": last,
            "full_name": f"{first} {last}",
            "position": position,
            "fantasy_positions": [position],
            "team": team,
            "status": "Active",
            "active": True,
            "injury_status": None,
        }

    return {
        "201": player("201", "Wire", "Wonder", "WR", "DET"),
        "202": player("202", "Spare", "Back", "RB", "GB"),
        "203": player("203", "Deep", "Reserve", "TE", "MIA"),
        "204": player("204", "Sore", "Catcher", "WR", "BUF") | {"injury_status": "Out"},
        # A new signing with no games behind him, and a kicker the league cannot start.
        "205": player("205", "New", "Signing", "RB", "KC"),
        "206": player("206", "Kick", "Booter", "K", "KC"),
    }


def waiver_sleeper() -> FakeSleeper:
    """The standard fake Sleeper, with free agents and a full roster for the test manager.

    The manager's FLEX slot is filled and the bench is full, so a pickup needs a drop.
    """
    fake = standard_sleeper()
    fake.routes["/players/nfl"] |= free_agents_json()
    roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "108", "105"]
    roster["players"] = ["101", "102", "103", "105", "106", "107", "108", "109", "999"]
    fake.routes["/players/nfl"]["109"] = {
        "player_id": "109",
        "first_name": "Last",
        "last_name": "Man",
        "full_name": "Last Man",
        "position": "WR",
        "team": "DAL",
    }
    fake.routes["/players/nfl/trending/add"] = [
        {"player_id": "110", "count": 4200},
        {"player_id": "202", "count": 2600},
        {"player_id": "204", "count": 900},
        {"player_id": "205", "count": 700},
        {"player_id": "203", "count": 300},
        {"player_id": "106", "count": 100},
    ]
    return fake


def waiver_dataset() -> Dataset:
    """The standard dataset, with games behind the free agents and weeks 16 and 17 to come.

    DET and GB, who meet every week, are on a bye in week 16.
    """
    standard = standard_dataset()
    weeks = range(1, 15)
    logs = {
        "109": [log(w, "DAL", "KC", rec=1.0, rec_yd=10.0) for w in weeks],
        "201": [log(w, "DET", "GB", rec=7.0, rec_yd=90.0, rec_td=0.5) for w in weeks],
        "202": [log(w, "GB", "DET", rush_yd=50.0, rec=5.0, rec_yd=40.0) for w in weeks],
        "203": [log(w, "MIA", "BUF", rec=2.0, rec_yd=15.0) for w in weeks],
        "204": [log(w, "BUF", "MIA", rec=8.0, rec_yd=100.0, rec_td=1.0) for w in weeks],
    }
    positions = {"109": "WR", "201": "WR", "202": "RB", "203": "TE", "204": "WR"}
    first = standard.schedule.games[0].kickoff
    assert first is not None
    later = [
        game(
            week,
            home,
            away,
            kickoff=first + timedelta(weeks=week - 1),
            home_implied=24.0,
            away_implied=21.0,
        )
        for week in (16, 17)
        for home, away in [("KC", "DAL"), ("MIA", "BUF"), ("DET", "GB")]
        if not (week == 16 and home == "DET")
    ]
    return Dataset(
        {**standard.logs, **logs},
        {**standard.positions, **positions},
        Schedule([*standard.schedule.games, *later]),
    )
