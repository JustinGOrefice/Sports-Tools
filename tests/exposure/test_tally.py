from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from sports_tools.bets.models import Bet
from sports_tools.exposure.tally import Stake, game_of, is_over, name_key, tally, to_win
from sports_tools.lineup.matchup import GAME_LENGTH, Basis, Entry
from sports_tools.lineup.matchup_report import NO_OPPONENT, NO_TEAM
from sports_tools.promos.models import PENNSYLVANIA
from tests.bets.builders import bet, settled
from tests.exposure.builders import GAMES, LATE, SCHEDULE, report, skipped, starter, team
from tests.lineup.builders import KICKOFF

KC_GAME, LATE_GAME, UNTIMED_GAME, THURSDAY_GAME, LAST_WEEK = GAMES
SUNDAY = datetime(2026, 12, 20, 13, tzinfo=PENNSYLVANIA)


def wager(**fields: Any) -> Bet:
    """An open bet on KC to cover in this week's Sunday game, unless the fields say otherwise."""
    return bet(**({"kickoff": KICKOFF} | fields))


def prop(player: str, **fields: Any) -> Bet:
    """An open prop on a player's passing yards, on this week's Sunday game of KC and DAL."""
    values = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": player}
    return wager(**(values | fields))


def summary(held: tuple[Stake, ...]) -> list[tuple[str, str, float]]:
    return [(stake.league, stake.player.name, stake.to_come) for stake in held]


def test_each_starter_rides_on_his_game_for_you_or_against_you() -> None:
    alpha = team(
        "Alpha League",
        [
            starter("Backer", "KC", 10.0),
            starter("Carrier", "DAL", 18.0),
            starter("Wade", "MIA", 9.0),
        ],
        [starter("Rival Back", "KC", 12.0)],
    )

    found = tally(report(alpha), SCHEDULE, None)

    first, late = found.games
    assert (first.game, late.game) == (KC_GAME, LATE_GAME)
    # The most points to come first.
    assert summary(first.mine) == [
        ("Alpha League", "Carrier", 18.0),
        ("Alpha League", "Backer", 10.0),
    ]
    assert summary(first.theirs) == [("Alpha League", "Rival Back", 12.0)]
    assert (first.mine_to_come, first.theirs_to_come) == (28.0, 12.0)
    assert not first.on
    assert summary(late.mine) == [("Alpha League", "Wade", 9.0)]
    assert late.theirs == ()
    assert (found.season, found.week, found.left_out, found.players) == (2026, 15, (), ())


def test_a_starter_who_will_not_score_rides_on_nothing() -> None:
    mine = [
        starter("Hurt", "KC", 0.0, basis=Basis.OUT, injury_status="Out"),
        starter("Idle", "SEA", 0.0, basis=Basis.BYE, bye=True),
        starter("Free", "KC", 0.0, basis=Basis.NO_TEAM),
        starter("Shield", "KC", 0.0, basis=Basis.UNPROJECTED, position="DEF"),
        Entry("FLEX", None, Basis.EMPTY, 0.0),
    ]

    found = tally(report(team("Alpha League", mine, [])), SCHEDULE, None)

    # A team defence has no projection and plays all the same.
    (game,) = found.games
    assert summary(game.mine) == [("Alpha League", "Shield", 0.0)]
    assert game.mine[0].basis is Basis.UNPROJECTED


def test_a_starter_in_a_game_on_now_counts_for_what_is_left() -> None:
    playing = starter("Playing", "KC", 11.75, basis=Basis.LIVE, so_far=4.25)
    now = KICKOFF + timedelta(hours=1)

    found = tally(report(team("Alpha League", [playing], []), now=now), SCHEDULE, None)

    (game,) = found.games
    assert game.on
    (stake,) = game.mine
    assert (stake.to_come, stake.so_far, stake.basis) == (7.5, 4.25, Basis.LIVE)


def test_a_game_that_is_over_is_left_out() -> None:
    mine = [starter("Done", "NYJ", 9.5, basis=Basis.SCORED), starter("Backer", "KC", 10.0)]
    now = KICKOFF + GAME_LENGTH

    found = tally(report(team("Alpha League", mine, []), now=now), SCHEDULE, None)

    # The one o'clock game is over by now too, and the late game has no starter.
    assert found.games == ()


def test_is_over_by_the_result_or_by_the_clock() -> None:
    assert is_over(THURSDAY_GAME, SUNDAY)
    assert not is_over(KC_GAME, KICKOFF + GAME_LENGTH - timedelta(minutes=1))
    assert is_over(KC_GAME, KICKOFF + GAME_LENGTH)
    assert not is_over(UNTIMED_GAME, KICKOFF + timedelta(days=30))


def test_a_game_without_a_kickoff_time_comes_last() -> None:
    mine = [starter("Lion", "DET", 8.0), starter("Wade", "MIA", 9.0), starter("Backer", "KC", 10)]

    found = tally(report(team("Alpha League", mine, [])), SCHEDULE, None)

    assert [game.game for game in found.games] == [KC_GAME, LATE_GAME, UNTIMED_GAME]


def test_a_player_in_more_than_one_lineup_is_listed_with_each() -> None:
    teams = [
        team("Alpha League", [starter("Quinn", "KC", 19.5), starter("Solo", "KC", 3.0)], []),
        team("Beta League", [starter("Quinn", "KC", 18.0)], [starter("Twice", "DAL", 7.0)]),
        team("Gamma League", [starter("Twice", "DAL", 8.0)], [starter("Quinn", "KC", 19.5)]),
    ]

    found = tally(report(*teams), SCHEDULE, None)

    # Solo starts only once, so he is not listed.
    quinn, twice = found.players
    assert quinn.player.name == "Quinn"
    assert quinn.places == 3
    assert summary(quinn.mine) == [("Alpha League", "Quinn", 19.5), ("Beta League", "Quinn", 18.0)]
    assert summary(quinn.theirs) == [("Gamma League", "Quinn", 19.5)]
    assert summary(twice.mine) == [("Gamma League", "Twice", 8.0)]
    assert summary(twice.theirs) == [("Beta League", "Twice", 7.0)]


def test_players_in_as_many_lineups_come_by_their_points_for_you() -> None:
    teams = [
        team("Alpha League", [starter("Low", "KC", 5.0), starter("High", "MIA", 15.0)], []),
        team("Beta League", [starter("Low", "KC", 5.0), starter("High", "MIA", 15.0)], []),
    ]

    found = tally(report(*teams), SCHEDULE, None)

    assert [player.player.name for player in found.players] == ["High", "Low"]


def test_a_league_without_a_matchup_is_left_out_with_the_reason() -> None:
    found = tally(
        report(skipped("Alpha League", NO_TEAM), skipped("Beta League", NO_OPPONENT)),
        SCHEDULE,
        [],
    )

    assert [(item.league, item.reason) for item in found.left_out] == [
        ("Alpha League", NO_TEAM),
        ("Beta League", NO_OPPONENT),
    ]
    assert found.games == ()
    assert found.open_bets == ()


def test_an_open_bet_rides_on_its_game() -> None:
    on_kc = wager(id=1)

    found = tally(report(), SCHEDULE, [on_kc, settled("won", id=2, kickoff=KICKOFF)])

    (game,) = found.games
    assert game.game == KC_GAME
    assert game.bets == (on_kc,)
    assert (game.mine, game.theirs) == ((), ())
    assert game.staked == 20.0
    assert game.to_win == pytest.approx(18.18, abs=0.005)
    # A settled bet rides on nothing.
    assert found.open_bets == (on_kc,)
    assert found.other_bets == ()


def test_a_bet_in_the_owners_words_is_tied_by_a_nickname_and_the_day() -> None:
    typed = wager(event="Cowboys @ Chiefs", kickoff="2026-12-20", event_id=None)
    one_team = wager(event="Chiefs team total", kickoff="2026-12-20", market="team_totals")
    same_game = wager(event="Same-game parlay: Chiefs and Cowboys", market="parlay", point=None)

    assert game_of(typed, GAMES) == KC_GAME
    assert game_of(one_team, GAMES) == KC_GAME
    assert game_of(same_game, GAMES) == KC_GAME


@pytest.mark.parametrize(
    "fields",
    [
        # Without a kickoff, the week is unknown.
        {"kickoff": None},
        # Another sport.
        {"sport": "basketball_nba"},
        # Another day than the game's.
        {"kickoff": "2026-12-21"},
        # A parlay on two games of the same day.
        {"event": "Parlay: Chiefs and Dolphins", "market": "parlay", "point": None},
        # A parlay with its legs on different days: the Chiefs on Sunday and the Jets, who
        # played on Thursday.
        {"event": "Parlay: Chiefs and Jets", "market": "parlay", "point": None},
        # No NFL team at all.
        {"event": "Made-up Bowl"},
        # A game nobody plays this week.
        {"event": "Arizona Cardinals at Denver Broncos"},
    ],
)
def test_a_bet_that_cannot_be_tied_to_one_game_is_kept_apart(fields: dict[str, object]) -> None:
    loose = wager(**fields)

    found = tally(report(), SCHEDULE, [loose])

    assert game_of(loose, GAMES) is None
    assert found.games == ()
    assert found.other_bets == (loose,)


def test_a_bet_on_a_game_that_is_over_is_kept_apart() -> None:
    thursday = wager(event="New York Jets at Seattle Seahawks", kickoff=THURSDAY_GAME.kickoff)

    found = tally(report(), SCHEDULE, [thursday])

    assert game_of(thursday, GAMES) == THURSDAY_GAME
    assert found.games == ()
    assert found.other_bets == (thursday,)


def test_a_bonus_bet_puts_none_of_your_own_money_at_risk() -> None:
    bonus = wager(bonus_bet=True, odds=150, stake=10)

    found = tally(report(), SCHEDULE, [bonus])

    (game,) = found.games
    assert game.staked == 0.0
    assert game.to_win == 15.0
    assert to_win(bet(odds=-200, stake=30)) == 15.0


def test_without_the_bet_log_no_bet_is_counted() -> None:
    found = tally(report(), SCHEDULE, None)

    assert found.open_bets is None
    assert found.other_bets == ()
    assert found.games == ()


def test_two_ways_of_writing_a_name_share_a_key() -> None:
    assert name_key("D.J. Moore Jr.") == name_key("DJ Moore") == "dj moore"
    assert name_key("Amon-Ra St. Brown") == "amon ra st brown"
    assert name_key("Kenneth Walker III") == "kenneth walker"
    assert name_key("Ja'Marr Chase") == "jamarr chase"


def test_a_prop_rides_on_its_player_and_on_his_game() -> None:
    alpha = team("Alpha League", [starter("Quinn Backer", "KC", 19.5, position="QB")], [])
    on_him = prop("QUINN BACKER", id=4)
    on_nobody = prop("Not Started", id=5)

    found = tally(report(alpha), SCHEDULE, [on_him, on_nobody])

    (game,) = found.games
    assert game.bets == (on_him, on_nobody)
    # One lineup and one prop are two places, so he is listed.
    (player,) = found.players
    assert player.player.name == "Quinn Backer"
    assert (player.bets, player.places, player.staked) == ((on_him,), 2, 20.0)
    assert player.to_win == pytest.approx(18.18, abs=0.005)


def test_a_prop_in_other_words_is_tied_to_its_game_through_its_player() -> None:
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    typed = prop("Wade Receiver", event="Receiving yards", kickoff=LATE)
    undated = prop("Wade Receiver", id=2, event="Receiving yards", kickoff=None)

    found = tally(report(alpha), SCHEDULE, [typed, undated])

    (game,) = found.games
    assert (game.game, game.bets) == (LATE_GAME, (typed,))
    assert found.players[0].bets == (typed,)
    # Without a kickoff, the week is unknown.
    assert found.other_bets == (undated,)


@pytest.mark.parametrize(
    "fields",
    [
        # Another sport, on the same Sunday, with a player who shares a starter's name.
        {"sport": "basketball_nba", "event": "Made-up Hoops at Other Hoops"},
        # A parlay over two games of the day, one of them his.
        {"event": "Parlay: Chiefs and Dolphins", "market": "parlay", "point": None},
        # A game the week has not got.
        {"event": "Arizona Cardinals at Denver Broncos"},
    ],
)
def test_a_prop_apart_from_every_game_is_not_tied_to_a_player_either(
    fields: dict[str, object],
) -> None:
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    apart = prop("Wade Receiver", **fields)

    found = tally(report(alpha), SCHEDULE, [apart])

    (game,) = found.games
    assert game.bets == ()
    assert found.players == ()
    assert found.other_bets == (apart,)


def test_a_prop_is_not_tied_to_a_player_outside_its_game() -> None:
    # The bet is on the KC game, and the only Wade Receiver plays in the late game.
    alpha = team("Alpha League", [starter("Wade Receiver", "MIA", 9.0)], [])
    elsewhere = prop("Wade Receiver")

    found = tally(report(alpha), SCHEDULE, [elsewhere])

    first, late = found.games
    assert (first.game, first.bets) == (KC_GAME, (elsewhere,))
    assert (late.game, late.bets) == (LATE_GAME, ())
    assert found.players == ()


def test_a_prop_on_a_name_two_starters_share_is_tied_to_neither() -> None:
    first = starter("Same Name", "KC", 10.0)
    second = starter("Same Name", "DAL", 8.0)
    assert second.player is not None
    second = replace(second, player=replace(second.player, player_id="same-name-2"))
    shared = prop("Same Name")

    found = tally(report(team("Alpha League", [first], [second])), SCHEDULE, [shared])

    (game,) = found.games
    assert game.bets == (shared,)
    assert found.players == ()
