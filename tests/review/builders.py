"""Made-up leagues, weeks and players for the review tests. Nothing here is real league data."""

from collections.abc import Mapping, Sequence
from typing import Any

from sports_tools.projections.models import Dataset
from sports_tools.review.lineups import Scored, Swap, WeekReview
from sports_tools.sleeper.models import League, Matchup, Player
from tests.fakes import LEAGUE_ID, FakeSleeper, standard_dataset, standard_sleeper


def league(*slots: str, **settings: int) -> League:
    """A made-up league with these roster positions, in Sleeper's order."""
    return League.model_validate(
        {
            "league_id": LEAGUE_ID,
            "name": "Synthetic League",
            "season": "2026",
            "roster_positions": list(slots),
            "settings": settings,
        }
    )


def people(**positions: str | None) -> dict[str, Player]:
    """Made-up players by id, each named after his id, at the position given."""
    return {
        player_id: Player(player_id=player_id, full_name=player_id.title(), position=position)
        for player_id, position in positions.items()
    }


def week_json(
    starters: Sequence[str], scored: Mapping[str, float], **fields: Any
) -> dict[str, Any]:
    """One team's side of a week in Sleeper's format.

    `starters` are in slot order, with "0" for an empty slot, and `scored` gives the points
    of everyone on the team, bench included.
    """
    week: dict[str, Any] = {
        "roster_id": 1,
        "matchup_id": 1,
        "starters": list(starters),
        "players": list(scored),
        "starters_points": [scored.get(player_id, 0.0) for player_id in starters],
        "players_points": dict(scored),
        "points": round(sum(scored.get(player_id, 0.0) for player_id in starters), 2),
        "custom_points": None,
    }
    return week | fields


def side(starters: Sequence[str], scored: Mapping[str, float], **fields: Any) -> Matchup:
    """One team's side of a week, as the client gives it."""
    return Matchup.model_validate(week_json(starters, scored, **fields))


def week(number: int, **fields: Any) -> WeekReview:
    """A made-up reviewed week: 100 points, 110 for the best lineup and 100 for the tool's."""
    values: dict[str, Any] = {
        "points": 100.0,
        "best_points": 110.0,
        "best_swaps": (),
        "tool_points": 100.0,
        "tool_swaps": (),
    }
    return WeekReview(week=number, **(values | fields))


def swap(start: float | None, sit: float | None, slot: str = "FLEX", **fields: Any) -> Swap:
    """A made-up swap: Wade Receiver in for Rush Carrier, who scored these points.

    None for `start` takes the starter out with nobody coming in, and None for `sit` fills
    a slot that was empty.
    """
    return Swap(
        slot,
        None if start is None else Scored("103", "Wade Receiver", "WR", start),
        None if sit is None else Scored("102", "Rush Carrier", "RB", sit),
        **fields,
    )


def rival_json(points: float, **fields: Any) -> dict[str, Any]:
    """The other team's side of a week: only its score matters here."""
    week: dict[str, Any] = {
        "roster_id": 2,
        "matchup_id": 1,
        "points": points,
        "custom_points": None,
        "starters": None,
        "players": None,
    }
    return week | fields


def matchups_path(week: int) -> str:
    return f"/league/{LEAGUE_ID}/matchups/{week}"


def review_sleeper() -> FakeSleeper:
    """The standard fake Sleeper, with the lineups the test manager set in three past weeks.

    The league starts QB, RB, WR, FLEX and SUPER_FLEX. Tad Ender (106, a tight end) and
    Flex Option (108, a receiver) compete for FLEX, and the projections always rate Flex
    Option a little higher.

    - Week 5: Tad Ender starts and is outscored by Flex Option, and Hurt Runner (107)
      outscores the starting running back from the bench. The game is lost by a point.
    - Week 13: Flex Option starts, and no other lineup would have scored more. Won.
    - Week 14: Tad Ender starts and outscores Flex Option. Rush Carrier (102) starts and
      has no statistics in `review_dataset`. The rival has another game, so there is no
      opponent.

    Every other finished week has no lineup.
    """
    fake = standard_sleeper()
    for week in range(1, 15):
        fake.routes[matchups_path(week)] = []
    fake.routes[matchups_path(5)] = [
        week_json(
            ["101", "102", "103", "106", "105"],
            {
                "101": 18.2,
                "102": 5.0,
                "103": 17.0,
                "105": 14.8,
                "106": 4.0,
                "107": 9.1,
                "108": 12.5,
                "999": 0.0,
            },
        ),
        rival_json(60.0),
    ]
    fake.routes[matchups_path(13)] = [
        week_json(
            ["101", "102", "103", "108", "105"],
            {"101": 18.52, "102": 5.0, "103": 18.6, "105": 14.8, "106": 10.0, "108": 10.5},
        ),
        rival_json(50.0),
    ]
    fake.routes[matchups_path(14)] = [
        week_json(
            ["101", "102", "103", "106", "105"],
            {
                "101": 18.56,
                "102": 0.0,
                "103": 18.8,
                "105": 14.8,
                "106": 15.0,
                "107": 6.0,
                "108": 3.0,
            },
        ),
        rival_json(70.0, matchup_id=2),
    ]
    return fake


def review_dataset() -> Dataset:
    """The standard dataset, in which Rush Carrier (102) has no statistics in week 14."""
    standard = standard_dataset()
    logs = dict(standard.logs)
    logs["102"] = [log for log in logs["102"] if log.week != 14]
    return Dataset(logs, standard.positions, standard.schedule)
