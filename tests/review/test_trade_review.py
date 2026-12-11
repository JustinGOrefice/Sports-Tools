"""A league's trades, read from a stand-in for Sleeper and graded on made-up results."""

from datetime import timedelta
from typing import Any

import pytest

from sports_tools.backtest.replay import finished_weeks
from sports_tools.projections.models import Dataset
from sports_tools.review.draft_review import Results
from sports_tools.review.season import NO_TEAM
from sports_tools.review.trade_review import (
    NO_TRADES,
    LeagueWeeks,
    TeamTrades,
    TradesReview,
    owner_trades,
    review_trades,
    team_names,
)
from sports_tools.review.transactions import league_transactions
from sports_tools.sleeper.lineup import fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import League, Matchup, Roster
from tests.fakes import LEAGUE_ID, RIVAL_ID, USER_ID, FakeSleeper, league_json
from tests.review.builders import DRAFT_ID, set_draft
from tests.review.trade_builders import (
    DRAFT_ENDED,
    SWAP_ID,
    TRADE_ID,
    TRADE_MADE,
    millis,
    swap_json,
    trade_json,
    trade_sleeper,
    transaction_json,
    transactions_path,
)
from tests.waivers.builders import waiver_dataset


@pytest.fixture
def sleeper() -> FakeSleeper:
    return trade_sleeper()


def review(sleeper: FakeSleeper, dataset: Dataset | None = None) -> TradesReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    dataset = dataset or waiver_dataset()
    weeks = finished_weeks(dataset.schedule, 2026)
    return review_trades(client, user, lineups, Results(dataset, 2026, weeks))


def my_team(sleeper: FakeSleeper, dataset: Dataset | None = None) -> TeamTrades:
    report = review(sleeper, dataset)
    assert list(report.weeks) == list(range(1, 15))
    return report.teams[0]


def test_only_the_owners_completed_trades_are_reviewed_once_each(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.skipped is None
    assert team.roster == 1
    assert [trade.transaction_id for trade in team.trades] == [SWAP_ID, TRADE_ID]
    assert team.names == {1: "your team", 2: "Rival Manager"}


def test_a_trade_is_graded_on_the_weeks_after_it_went_through(sleeper: FakeSleeper) -> None:
    swap, trade = my_team(sleeper).trades

    assert swap.weeks == tuple(range(1, 15))
    assert (trade.week, trade.made) == (10, TRADE_MADE)
    assert trade.weeks == (11, 12, 13, 14)


def test_players_are_credited_with_their_points_in_the_new_lineup(sleeper: FakeSleeper) -> None:
    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.name, got.position, got.sender, got.receiver) == ("Flex Option", "WR", 2, 1)
    # Started in weeks 11 to 13, on the bench in week 14.
    assert (got.started, got.rostered) == (30.0, 40.0)
    assert (got.weeks_started, got.weeks_rostered) == (3, 4)
    assert got.since is not None
    # 5 receptions and 55 yards under the league's rules, over four weeks.
    assert (got.since.points, got.since.games) == (42.0, 4)
    (gave,) = trade.gave(1)
    assert (gave.name, gave.sender, gave.receiver) == ("Tad Ender", 1, 2)
    assert (gave.started, gave.weeks_started, gave.weeks_rostered) == (16.0, 2, 4)
    assert gave.since is not None
    assert gave.since.points == 40.0


def test_a_player_released_to_make_room_is_listed_with_what_he_scored(
    sleeper: FakeSleeper,
) -> None:
    _, trade = my_team(sleeper).trades

    (released,) = trade.released
    assert (released.name, released.position, released.roster) == ("Hurt Runner", "RB", 1)
    assert released.since is not None
    # Hurt Runner's statistics stop in week 14 of the dataset, which has no rushing scoring.
    assert (released.since.points, released.since.games) == (0.0, 4)
    assert trade.let_go(1) == (released,)
    assert trade.let_go(2) == ()


def test_a_future_pick_and_waiver_budget_are_passed_on_unvalued(sleeper: FakeSleeper) -> None:
    _, trade = my_team(sleeper).trades

    (pick,) = trade.picks
    assert (pick.season, pick.round, pick.roster_id, pick.owner_id) == ("2027", 2, 2, 1)
    (budget,) = trade.budget
    assert (budget.sender, budget.receiver, budget.amount) == (1, 2, 10)


def test_a_pick_of_this_seasons_draft_is_followed_to_its_player(sleeper: FakeSleeper) -> None:
    swap, _ = my_team(sleeper).trades

    assert swap.picks == ()
    (got,) = swap.got(1)
    assert (got.name, got.sender, got.receiver) == ("Wire Wonder", 2, 1)
    assert got.pick is not None
    assert (got.pick.season, got.pick.round, got.pick.roster_id) == ("2026", 3, 2)
    # Started in weeks 1 and 2, on the bench since.
    assert (got.started, got.rostered, got.weeks_started) == (24.0, 168.0, 2)
    assert got.since is not None
    assert got.since.points == 266.0
    (gave,) = swap.gave(1)
    assert (gave.name, gave.started, gave.weeks_started) == ("Last Man", 28.0, 14)


def test_a_player_taken_with_a_pick_counts_from_the_draft_when_it_came_later(
    sleeper: FakeSleeper,
) -> None:
    # The draft ends after week 2's games have kicked off.
    set_draft(sleeper, last_picked=millis(DRAFT_ENDED + timedelta(days=20)))

    swap, _ = my_team(sleeper).trades

    (got,) = swap.got(1)
    # Weeks 3 to 14 only: Wire Wonder was started in weeks 1 and 2.
    assert (got.started, got.weeks_rostered) == (0.0, 12)
    assert got.since is not None
    assert got.since.games == 12
    # The swap itself is graded on every week, since it went through before the season.
    assert swap.weeks == tuple(range(1, 15))


def test_a_pick_of_this_season_is_not_followed_when_the_draft_was_not_held(
    sleeper: FakeSleeper,
) -> None:
    set_draft(sleeper, status="drafting", last_picked=None)

    swap, _ = my_team(sleeper).trades

    assert swap.moved == ()
    assert len(swap.picks) == 2


def test_a_pick_of_this_season_is_not_followed_after_an_auction(sleeper: FakeSleeper) -> None:
    set_draft(sleeper, type="auction")

    swap, _ = my_team(sleeper).trades

    assert swap.moved == ()
    assert len(swap.picks) == 2


def test_a_pick_of_this_season_is_not_followed_without_a_draft_id(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["draft_id"] = None

    swap, _ = my_team(sleeper).trades

    assert swap.moved == ()
    assert len(swap.picks) == 2
    assert not any(request.startswith("/draft/") for request in sleeper.requests)


def test_a_pick_without_a_column_on_the_board_is_not_followed(sleeper: FakeSleeper) -> None:
    picks = sleeper.routes[f"/draft/{DRAFT_ID}/picks"]
    picks[5] = picks[5] | {"draft_slot": None}

    swap, _ = my_team(sleeper).trades

    # Last Man is still followed through the test manager's own round 5 pick.
    assert [player.name for player in swap.moved] == ["Last Man"]
    (pick,) = swap.picks
    assert (pick.round, pick.roster_id) == (3, 2)


def test_the_draft_is_not_read_when_no_trade_names_a_pick_of_this_season(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(1)] = []

    (trade,) = my_team(sleeper).trades

    assert trade.transaction_id == TRADE_ID
    assert not any(request.startswith("/draft/") for request in sleeper.requests)


def test_a_player_added_from_the_other_team_without_a_drop(sleeper: FakeSleeper) -> None:
    # Sleeper lists a drop for every player a trade moves. Should it not, the player came
    # from the one other team.
    sleeper.routes[transactions_path(10)] = [trade_json(drops={"106": 1, "107": 1})]
    sleeper.routes[transactions_path(11)] = []

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.name, got.sender, got.receiver) == ("Flex Option", 2, 1)


def test_a_player_added_without_a_known_sender_in_a_three_team_trade_is_left_out(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(10)] = [
        trade_json(roster_ids=[1, 2, 3], drops={"106": 1, "107": 1})
    ]
    sleeper.routes[transactions_path(11)] = []

    _, trade = my_team(sleeper).trades

    assert trade.got(1) == ()
    assert [player.name for player in trade.gave(1)] == ["Tad Ender"]


def test_a_player_not_in_the_player_list(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(10)] = [
        trade_json(adds={"777": 1, "106": 2}, drops={"777": 2, "106": 1})
    ]
    sleeper.routes[transactions_path(11)] = []

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.name, got.position, got.since) == ("Unknown player 777", None, None)
    assert (got.started, got.weeks_rostered) == (0.0, 0)


def test_the_weeks_after_a_team_is_eliminated_count_for_nobody(sleeper: FakeSleeper) -> None:
    # The rival's roster is empty in week 13, and shows players again in week 14.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/13"][1] |= {"players": None, "starters": None}

    _, trade = my_team(sleeper).trades

    (gave,) = trade.gave(1)
    # Tad Ender started for the rival in weeks 11 and 12 only, and week 14 no longer counts.
    assert (gave.started, gave.weeks_rostered) == (16.0, 2)


def test_nothing_after_the_owners_own_elimination_counts(sleeper: FakeSleeper) -> None:
    # The owner's roster is empty from week 12, and shows players again in week 14.
    for week in (12, 13):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0] |= {
            "players": None,
            "starters": None,
        }

    team = my_team(sleeper)

    assert team.out_after == 11
    swap, trade = team.trades
    assert trade.weeks == (11,)
    assert trade.out_after == 11
    (got,) = trade.got(1)
    assert (got.started, got.weeks_rostered) == (10.0, 1)
    assert got.since is not None
    # Wherever he played, only week 11 counts too.
    assert got.since.games == 1
    (gave,) = trade.gave(1)
    assert (gave.started, gave.weeks_rostered) == (8.0, 1)
    assert swap.weeks == tuple(range(1, 12))


def test_a_trade_after_the_owner_was_out_has_no_week_to_grade(sleeper: FakeSleeper) -> None:
    for week in (11, 12, 13):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0] |= {
            "players": None,
            "starters": None,
        }

    team = my_team(sleeper)

    assert team.out_after == 10
    _, trade = team.trades
    assert (trade.weeks, trade.out_after) == ((), 10)
    assert team.summary is not None
    assert team.summary.graded == 1


def test_a_week_of_the_playoffs_without_a_game_counts_for_nobody(sleeper: FakeSleeper) -> None:
    league = league_json(settings={"playoff_week_start": 14})
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes[f"/league/{LEAGUE_ID}"] = league
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/14"][0]["matchup_id"] = None

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    # Flex Option was on the bench in week 14, which now counts for nobody anyway.
    assert (got.rostered, got.weeks_rostered) == (30.0, 3)


def test_a_trade_with_no_week_since_is_listed_ungraded(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(14)] = [
        trade_json(
            transaction_id="600000000000000009",
            leg=14,
            status_updated=millis(TRADE_MADE + timedelta(days=30)),
        )
    ]

    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.trades, team.summary.graded) == (3, 2)
    last = team.trades[-1]
    assert last.weeks == ()
    (got,) = last.got(1)
    assert (got.started, got.weeks_rostered) == (0.0, 0)
    assert got.since is not None
    assert (got.since.points, got.since.games) == (0.0, 0)


def test_trades_are_ordered_by_when_they_went_through(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(1)] = [
        swap_json() | {"status_updated": millis(TRADE_MADE + timedelta(days=1))}
    ]

    first, second = my_team(sleeper).trades

    assert (first.transaction_id, second.transaction_id) == (TRADE_ID, SWAP_ID)


def test_a_trade_without_a_date_comes_first_and_is_graded_on_every_week(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(10)] = [trade_json(status_updated=None, created=None)]
    sleeper.routes[transactions_path(11)] = []

    first, _ = my_team(sleeper).trades

    assert first.transaction_id == TRADE_ID
    assert first.made is None
    assert first.weeks == tuple(range(1, 15))


def test_the_summary_adds_the_leagues_trades_up(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.trades, team.summary.graded) == (2, 2)
    assert (team.summary.got_started, team.summary.gave_started) == (54.0, 44.0)
    assert (team.summary.ahead, team.summary.behind, team.summary.level) == (1, 1, 0)


def test_a_team_with_no_trades(sleeper: FakeSleeper) -> None:
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []

    team = my_team(sleeper)

    assert (team.skipped, team.trades, team.summary) == (NO_TRADES, (), None)
    assert team.roster == 1
    assert not any("/matchups/" in request for request in sleeper.requests)


def test_a_league_without_a_team(sleeper: FakeSleeper) -> None:
    report = review(sleeper)

    other = report.teams[1]
    assert other.skipped == NO_TEAM
    assert other.roster is None


def test_nothing_is_read_without_a_finished_week(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    before = len(sleeper.requests)

    report = review_trades(client, user, lineups, Results(waiver_dataset(), 2026, []))

    assert report.teams == []
    assert len(sleeper.requests) == before


def test_owner_trades_keeps_the_completed_trades_of_the_roster(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    league = League.model_validate(league_json())

    found = owner_trades(league_transactions(client, league, [3, 5]), 1)

    assert [trade.transaction_id for trade in found] == [SWAP_ID]
    assert [request for request in sleeper.requests if "/transactions/" in request] == [
        transactions_path(week) for week in (1, 2, 3, 4, 5)
    ]


def test_credit_stops_where_the_team_let_the_player_go(sleeper: FakeSleeper) -> None:
    """The test manager drops Flex Option in week 13 and gets him back in week 14, so the
    trade is credited with weeks 11 and 12 only, although week 14 lists him again."""
    for week, change in ((13, {"drops": {"108": 1}}), (14, {"adds": {"108": 1}})):
        sleeper.routes[transactions_path(week)] = [
            transaction_json(
                str(week),
                week,
                type="free_agent",
                status_updated=millis(TRADE_MADE + timedelta(weeks=week - 10)),
                roster_ids=[1],
                consenter_ids=[1],
                **change,
            )
        ]
    week = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/13"][0]
    week["starters"].remove("108")
    week["players"].remove("108")
    del week["players_points"]["108"]

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (20.0, 20.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)
    # Wherever he played, he still scored every week.
    assert got.since is not None
    assert got.since.points == 42.0


def test_team_names_fall_back_to_the_roster_number() -> None:
    rosters = [
        Roster(roster_id=1, owner_id=USER_ID),
        Roster(roster_id=2, owner_id=RIVAL_ID),
        Roster(roster_id=3, owner_id=None),
    ]

    names = team_names(rosters, {RIVAL_ID: "Rival Manager"}, 1)

    assert names == {1: "your team", 2: "Rival Manager", 3: "team 3"}


def side_json(roster_id: int, players: list[str] | None, **fields: Any) -> dict[str, Any]:
    return {
        "roster_id": roster_id,
        "matchup_id": 1,
        "players": players,
        "starters": players,
    } | fields


def test_league_weeks_gives_a_side_only_while_the_team_is_in() -> None:
    league = League.model_validate(league_json(settings={"playoff_week_start": 4}))
    weeks = {
        1: [Matchup.model_validate(side_json(1, None))],
        2: [Matchup.model_validate(side_json(1, ["101"]))],
        3: [Matchup.model_validate(side_json(1, ["101"]))],
        4: [Matchup.model_validate(side_json(1, ["101"], matchup_id=None))],
        5: [Matchup.model_validate(side_json(1, None))],
        6: [Matchup.model_validate(side_json(1, ["101"]))],
    }
    lineups = LeagueWeeks(league, weeks)

    assert lineups.side(1, 1) is None
    assert lineups.side(1, 2) is not None
    assert lineups.side(1, 3) is not None
    # The playoffs without a game.
    assert lineups.side(1, 4) is None
    # Out, and whatever Sleeper shows afterwards.
    assert lineups.side(1, 5) is None
    assert lineups.side(1, 6) is None
    assert lineups.side(2, 2) is None
    assert lineups.side(1, 7) is None
    # A week the matchups were not read for, in a league where nobody is out.
    assert LeagueWeeks(league, {2: weeks[2]}).side(1, 3) is None
    # A week Sleeper has no side for does not put the team out.
    gap = LeagueWeeks(league, {2: weeks[2], 3: [], 4: weeks[6]})
    assert gap.side(1, 3) is None
    assert gap.side(1, 4) is not None


def test_league_weeks_knows_the_last_week_a_team_was_in() -> None:
    league = League.model_validate(league_json())
    out = {
        1: [Matchup.model_validate(side_json(1, None))],
        2: [Matchup.model_validate(side_json(1, ["101"]))],
        3: [Matchup.model_validate(side_json(1, ["101"]))],
        4: [],
        5: [Matchup.model_validate(side_json(1, None))],
        6: [Matchup.model_validate(side_json(1, ["101"]))],
    }

    assert LeagueWeeks(league, out).last_week(1) == 3
    assert LeagueWeeks(league, out).last_week(2) is None
    assert LeagueWeeks(league, {2: out[2], 3: out[3]}).last_week(1) is None
    assert LeagueWeeks(league, {1: out[1]}).last_week(1) is None
