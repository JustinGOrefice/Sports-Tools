from sports_tools.sleeper.models import League, Player, Roster
from sports_tools.waivers.pool import (
    budget_left,
    free_agents,
    open_spots,
    rostered,
    startable_positions,
)
from tests.fakes import league_json, players_json, roster_json
from tests.lineup.builders import player, team_lineup
from tests.waivers.builders import free_agents_json

LEAGUE = League.model_validate(league_json())
PLAYERS = {
    player_id: Player.model_validate(row)
    for player_id, row in (players_json() | free_agents_json()).items()
}


def roster(**overrides: object) -> Roster:
    return Roster.model_validate(roster_json(**overrides))


def test_startable_positions_cover_every_starting_slot() -> None:
    assert startable_positions(LEAGUE) == {"QB", "RB", "WR", "TE"}


def test_startable_positions_of_a_league_with_a_kicker_and_no_flex() -> None:
    league = League.model_validate(league_json(roster_positions=["QB", "K", "BN"]))

    assert startable_positions(league) == {"QB", "K"}


def test_rostered_players_include_the_reserve_and_taxi_lists() -> None:
    rosters = [
        roster(),
        roster(roster_id=2, starters=["301", "0"], players=["301"], reserve=None, taxi=["302"]),
    ]

    taken = rostered(rosters)

    assert {"101", "107", "999", "301", "302"} <= taken
    # Sleeper's marker for an empty starting slot is not a player.
    assert "0" not in taken


def test_free_agents_are_every_player_nobody_has() -> None:
    # 110 has no team, the DET defence and the kicker 206 play positions the league cannot
    # start, and everyone below 200 is on the manager's roster.
    assert free_agents(LEAGUE, [roster()], PLAYERS) == ["201", "202", "203", "204", "205"]


def test_a_player_on_another_team_s_roster_is_not_a_free_agent() -> None:
    rosters = [roster(), roster(roster_id=2, starters=None, players=["201"], reserve=["204"])]

    assert free_agents(LEAGUE, rosters, PLAYERS) == ["202", "203", "205"]


def test_a_league_with_a_kicker_slot_has_kickers_in_its_pool() -> None:
    league = League.model_validate(league_json(roster_positions=["QB", "K", "BN"]))

    assert free_agents(league, [roster()], PLAYERS) == ["206"]


def test_open_spots_count_empty_starting_slots_and_bench_places() -> None:
    passer = player("Passer", "QB", 20.0)
    runner = player("Runner", "RB", 10.0)
    slots = ("QB", "RB", "WR", "FLEX", "SUPER_FLEX")

    # The league has five starting slots and a bench of three.
    full = team_lineup([(slot, passer) for slot in slots], [runner] * 3)
    one_short = team_lineup([(slot, passer) for slot in slots], [runner] * 2)
    empty_slot = team_lineup([*((slot, passer) for slot in slots[:4]), (slots[4], None)], [runner])

    assert open_spots(LEAGUE, full) == 0
    assert open_spots(LEAGUE, one_short) == 1
    assert open_spots(LEAGUE, empty_slot) == 3


def test_open_spots_are_never_negative() -> None:
    crowded = team_lineup([("QB", player("Passer", "QB", 20.0))] * 6, [])
    league = League.model_validate(league_json(roster_positions=["QB"]))

    assert open_spots(league, crowded) == 0


def test_the_budget_left_is_the_budget_less_what_was_spent() -> None:
    assert budget_left(LEAGUE, roster()) == 63


def test_the_budget_left_is_never_negative() -> None:
    overspent = roster(settings={"waiver_budget_used": 140})

    assert budget_left(LEAGUE, overspent) == 0


def test_there_is_no_budget_in_a_league_that_does_not_bid() -> None:
    priority = League.model_validate(league_json(settings={"waiver_type": 0, "waiver_budget": 100}))
    unset = League.model_validate(league_json(settings={"waiver_type": 2}))

    assert budget_left(priority, roster()) is None
    assert budget_left(unset, roster()) is None
    assert budget_left(LEAGUE, None) is None
