import pytest

from sports_tools.sleeper.client import SleeperError
from sports_tools.sleeper.lineup import (
    LineupPlayer,
    LineupSlot,
    build_lineup,
    fetch_leagues,
    fetch_lineups,
    find_roster,
    select_leagues,
)
from sports_tools.sleeper.models import League, Player, Roster
from tests.fakes import (
    LEAGUE_ID,
    OTHER_LEAGUE_ID,
    RIVAL_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    league_json,
    players_json,
    roster_json,
)


def players() -> dict[str, Player]:
    return {key: Player.model_validate(row) for key, row in players_json().items()}


def test_build_lineup_pairs_starters_with_slots() -> None:
    league = League.model_validate(league_json())
    roster = Roster.model_validate(roster_json())

    lineup = build_lineup(league, roster, players(), "Synthetic Squad")

    assert lineup.team_name == "Synthetic Squad"
    assert (lineup.wins, lineup.losses, lineup.ties) == (8, 5, 1)
    assert [(item.slot, item.player.name if item.player else None) for item in lineup.starters] == [
        ("QB", "Quinn Backer"),
        ("RB", "Rush Carrier"),
        ("WR", "Wade Receiver"),
        ("FLEX", None),
        ("SUPER_FLEX", "Sam Signal"),
    ]
    assert lineup.starters[0].player == LineupPlayer("101", "Quinn Backer", "QB", "KC", None)
    assert [player.name for player in lineup.bench] == [
        "Tad Ender",
        "Flex Option",
        "Unknown player 999",
    ]
    assert lineup.bench[1].injury_status == "Questionable"
    assert [player.name for player in lineup.reserve] == ["Hurt Runner"]
    assert lineup.taxi == ()


def test_build_lineup_when_sleeper_lists_more_starters_than_slots() -> None:
    league = League.model_validate(league_json(roster_positions=["QB", "BN"]))
    roster = Roster.model_validate(roster_json(starters=["101", "102"]))

    lineup = build_lineup(league, roster, players(), "Team")

    assert [item.slot for item in lineup.starters] == ["QB", "?"]


def test_build_lineup_for_a_roster_with_no_starters_yet() -> None:
    league = League.model_validate(league_json(roster_positions=["QB", "RB", "BN"]))
    roster = Roster.model_validate(roster_json(starters=None, players=None, reserve=None))

    lineup = build_lineup(league, roster, players(), "Team")

    assert lineup.starters == (LineupSlot("QB", None), LineupSlot("RB", None))
    assert lineup.bench == ()


def test_find_roster_matches_owners_and_co_owners() -> None:
    rosters = [
        Roster.model_validate(roster_json(roster_id=1, owner_id=RIVAL_ID)),
        Roster.model_validate(roster_json(roster_id=2, owner_id="someone", co_owners=[USER_ID])),
    ]

    found = find_roster(rosters, USER_ID)

    assert found is not None
    assert found.roster_id == 2
    assert find_roster(rosters, "nobody") is None


def test_select_leagues() -> None:
    leagues = [
        League.model_validate(league_json(league_id="1", name="Synthetic League")),
        League.model_validate(league_json(league_id="2", name="Synthetic Dynasty")),
    ]

    assert select_leagues(leagues, None) == leagues
    assert select_leagues(leagues, "2") == [leagues[1]]
    assert select_leagues(leagues, "dynasty") == [leagues[1]]
    assert select_leagues(leagues, "SYNTHETIC") == leagues
    with pytest.raises(SleeperError, match="No league matches 'keeper'"):
        select_leagues(leagues, "keeper")


def test_fetch_leagues_defaults_to_the_current_season(sleeper: FakeSleeper) -> None:
    user, season, leagues = fetch_leagues(sleeper.client(), "test_manager")

    assert user.user_id == USER_ID
    assert season == SEASON
    assert [league.league_id for league in leagues] == [LEAGUE_ID, OTHER_LEAGUE_ID]


def test_fetch_leagues_for_a_given_season_does_not_ask_for_the_state(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2025"] = [league_json(season="2025")]

    _, season, leagues = fetch_leagues(sleeper.client(), "test_manager", "2025")

    assert season == "2025"
    assert [league.season for league in leagues] == ["2025"]
    assert "/state/nfl" not in sleeper.requests


def test_fetch_lineups(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")

    with_team, without_team = fetch_lineups(client, user, leagues)

    assert with_team.league.league_id == LEAGUE_ID
    assert with_team.lineup is not None
    assert with_team.lineup.team_name == "Synthetic Squad"
    assert without_team.league.league_id == OTHER_LEAGUE_ID
    assert without_team.lineup is None
    # The player list is not needed for a league the user has no team in.
    assert sleeper.requests.count("/players/nfl") == 1


@pytest.mark.parametrize(
    ("members", "expected"),
    [
        ([{"user_id": USER_ID, "display_name": "Shown Name", "metadata": {}}], "Shown Name"),
        ([{"user_id": USER_ID, "metadata": None}], "Test Manager"),
        ([{"user_id": RIVAL_ID, "display_name": "Rival Manager"}], "Test Manager"),
    ],
)
def test_team_name_falls_back_to_the_manager(
    sleeper: FakeSleeper, members: list[dict[str, object]], expected: str
) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/users"] = members
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")

    (entry,) = fetch_lineups(client, user, leagues[:1])

    assert entry.lineup is not None
    assert entry.lineup.team_name == expected
