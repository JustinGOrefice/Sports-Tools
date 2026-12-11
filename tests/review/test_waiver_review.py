"""A league's waiver moves, read from a stand-in for Sleeper and graded on made-up results."""

from datetime import UTC, datetime, timedelta

import pytest

from sports_tools.backtest.replay import finished_weeks
from sports_tools.projections.models import Dataset
from sports_tools.review.draft import Outcome
from sports_tools.review.draft_review import Results
from sports_tools.review.season import NO_TEAM
from sports_tools.review.trade_review import LeagueWeeks
from sports_tools.review.waiver_review import (
    NO_MOVES,
    TeamWaivers,
    WaiversReview,
    compare_to_free_agents,
    review_waivers,
    rostered_in,
    stashed_in,
    winning_claim,
)
from sports_tools.review.waivers import Pickup
from sports_tools.sleeper.lineup import fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import League, Matchup, Transaction
from tests.fakes import LEAGUE_ID, FakeSleeper, league_json
from tests.review.trade_builders import millis, transaction_json, transactions_path
from tests.review.waiver_builders import (
    CLAIM_ID,
    CLAIM_MADE,
    FAILED_ID,
    MOVE_ID,
    MOVE_MADE,
    claim_json,
    failed_json,
    move_json,
    rival_claim_json,
    waiver_moves_dataset,
    waiver_moves_sleeper,
)


@pytest.fixture
def sleeper() -> FakeSleeper:
    return waiver_moves_sleeper()


def review(sleeper: FakeSleeper, dataset: Dataset | None = None) -> WaiversReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    dataset = dataset or waiver_moves_dataset()
    weeks = finished_weeks(dataset.schedule, 2026)
    return review_waivers(client, user, lineups, Results(dataset, 2026, weeks))


def my_team(sleeper: FakeSleeper, dataset: Dataset | None = None) -> TeamWaivers:
    report = review(sleeper, dataset)
    assert list(report.weeks) == list(range(1, 15))
    return report.teams[0]


def test_only_the_owners_claims_and_moves_are_reviewed(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.skipped is None
    assert team.roster == 1
    assert [move.transaction_id for move in team.moves] == [CLAIM_ID, MOVE_ID, FAILED_ID]
    assert team.names == {1: "your team", 2: "Rival Manager"}


def test_a_claim_is_graded_on_the_weeks_after_it_went_through(sleeper: FakeSleeper) -> None:
    claim, move, failed = my_team(sleeper).moves

    assert (claim.kind, claim.week, claim.made, claim.bid) == ("waiver", 3, CLAIM_MADE, 15)
    assert claim.weeks == tuple(range(3, 15))
    assert not claim.failed
    assert (move.kind, move.week, move.made, move.bid) == ("free_agent", 6, MOVE_MADE, None)
    assert move.weeks == tuple(range(6, 15))
    assert failed.weeks == tuple(range(9, 15))


def test_a_pickup_is_credited_with_his_points_in_the_lineup(sleeper: FakeSleeper) -> None:
    claim, move, _ = my_team(sleeper).moves

    (reserve,) = claim.adds
    assert (reserve.name, reserve.position) == ("Deep Reserve", "TE")
    # Started in weeks 3 to 6, on the bench from week 7 to week 14.
    assert (reserve.started, reserve.rostered) == (14.0, 42.0)
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 12)
    assert reserve.since is not None
    # 2 receptions and 15 yards a week, over twelve weeks.
    assert (reserve.since.points, reserve.since.games) == (42.0, 12)
    (back,) = move.adds
    assert (back.name, back.started, back.rostered) == ("Spare Back", 72.0, 81.0)
    assert (back.weeks_started, back.weeks_rostered) == (8, 9)
    assert back.since is not None
    assert back.since.points == 81.0


def test_a_pickup_is_set_against_the_free_agents_of_his_position(sleeper: FakeSleeper) -> None:
    claim, move, _ = my_team(sleeper).moves

    (reserve,) = claim.adds
    # No other tight end was free that week.
    assert (reserve.outscored_by, reserve.best_available) == (0, None)
    assert reserve.unbeaten
    (back,) = move.adds
    # Hot Hand, a running back nobody had, scored more. Sore Catcher, a free receiver who
    # scored more still, is not of his position.
    assert back.outscored_by == 1
    assert back.best_available is not None
    assert (back.best_available.name, back.best_available.points) == ("Hot Hand", 126.0)
    assert not back.unbeaten


def test_credit_stops_where_the_team_let_the_player_go(sleeper: FakeSleeper) -> None:
    """Deep Reserve is dropped in week 7 and claimed again in week 10. The week 3 claim is
    credited with weeks 3 to 6, and the week 10 claim with weeks 10 to 14, not both with
    the later weeks."""
    sleeper.routes[transactions_path(7)] = [
        move_json(
            transaction_id="610000000000000007",
            leg=7,
            status_updated=millis(datetime(2026, 10, 21, 12, tzinfo=UTC)),
            adds=None,
            drops={"203": 1},
        )
    ]
    sleeper.routes[transactions_path(10)] = [
        claim_json(
            transaction_id="610000000000000010",
            leg=10,
            status_updated=millis(datetime(2026, 11, 11, 12, tzinfo=UTC)),
            adds={"203": 1},
            drops=None,
        )
    ]
    for week in (7, 8, 9):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
        side["players"].remove("203")
        del side["players_points"]["203"]

    first, _, _, _, again = my_team(sleeper).moves

    (reserve,) = first.adds
    assert (reserve.started, reserve.rostered) == (14.0, 14.0)
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 4)
    assert reserve.since is not None
    assert reserve.since.games == 12
    (back,) = again.adds
    assert (back.started, back.rostered) == (0.0, 17.5)
    assert (back.weeks_started, back.weeks_rostered) == (0, 5)


def test_a_player_a_rival_dropped_later_in_the_week_was_not_free(sleeper: FakeSleeper) -> None:
    """Hot Hand is on the rival's roster until the rival drops him the day after the week 6
    pickup. Week 6's list leaves him out, but he was not free when the pickup was made."""
    for week in range(1, 6):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0
    sleeper.routes[transactions_path(6)].append(
        move_json(
            transaction_id="610000000000000008",
            status_updated=millis(MOVE_MADE + timedelta(days=1)),
            roster_ids=[2],
            adds=None,
            drops={"207": 2},
        )
    )

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (0, None)


def test_a_player_a_rival_added_later_in_the_week_was_free(sleeper: FakeSleeper) -> None:
    """The rival signs Hot Hand the day after the week 6 pickup, so week 6's list has him on
    a roster, but he was free when the pickup was made."""
    for week in range(6, 15):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0
    sleeper.routes[transactions_path(6)].append(
        move_json(
            transaction_id="610000000000000008",
            status_updated=millis(MOVE_MADE + timedelta(days=1)),
            roster_ids=[2],
            adds={"207": 2},
        )
    )

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert back.outscored_by == 1
    assert back.best_available is not None
    assert back.best_available.name == "Hot Hand"


def test_a_dropped_player_is_listed_with_what_he_scored(sleeper: FakeSleeper) -> None:
    claim, move, _ = my_team(sleeper).moves

    (runner,) = claim.drops
    assert (runner.name, runner.position) == ("Hurt Runner", "RB")
    assert runner.since is not None
    # Rushing is not scored in the synthetic league.
    assert (runner.since.points, runner.since.games) == (0.0, 12)
    assert move.drops == ()


def test_a_failed_claim_names_the_bid_that_won_and_what_was_missed(sleeper: FakeSleeper) -> None:
    _, _, failed = my_team(sleeper).moves

    assert failed.failed
    assert (failed.bid, failed.winning_bid, failed.winner) == (30, 35, 2)
    assert failed.notes == "Another team bid more."
    (catcher,) = failed.adds
    assert catcher.since is not None
    assert (catcher.name, catcher.since.points, catcher.since.games) == ("Sore Catcher", 144.0, 6)
    # He never joined the team, and is not set against the free agents.
    assert (catcher.started, catcher.weeks_rostered, catcher.outscored_by) == (0.0, 0, None)
    (flex,) = failed.drops
    assert flex.since is not None
    assert (flex.name, flex.since.points) == ("Flex Option", 63.0)


def test_a_failed_claim_nobody_else_won(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(9)] = [failed_json()]

    _, _, failed = my_team(sleeper).moves

    assert (failed.winning_bid, failed.winner) == (None, None)


def test_a_failed_claim_without_a_week_has_no_winner(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(9)] = [rival_claim_json(), failed_json(leg=None)]

    _, _, failed = my_team(sleeper).moves

    assert failed.week is None
    assert failed.winning_bid is None


def test_the_free_agents_are_not_known_without_the_weeks_matchups(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/6"] = []

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (None, None)
    # Week 6 no longer counts in the lineup either.
    assert (back.started, back.weeks_rostered) == (72.0, 8)


def test_a_pickup_the_statistics_do_not_follow(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(adds={"DET": 1})]

    _, move, _ = my_team(sleeper).moves

    (defence,) = move.adds
    assert (defence.name, defence.position, defence.since) == ("Detroit Lions", "DEF", None)
    assert (defence.outscored_by, defence.started) == (None, 0.0)


def test_a_player_not_in_the_player_list(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(adds={"777": 1}, drops={"888": 1})]

    _, move, _ = my_team(sleeper).moves

    (unknown,) = move.adds
    assert (unknown.name, unknown.position, unknown.since) == ("Unknown player 777", None, None)
    (gone,) = move.drops
    assert (gone.name, gone.since) == ("Unknown player 888", None)


def test_a_move_without_a_date_comes_first_and_counts_every_week(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(status_updated=None, created=None)]

    first, *_ = my_team(sleeper).moves

    assert first.transaction_id == MOVE_ID
    assert first.made is None
    assert first.weeks == tuple(range(1, 15))


def test_a_move_with_no_week_since_is_listed_ungraded(sleeper: FakeSleeper) -> None:
    late = move_json(transaction_id="610000000000000009", leg=14, status_updated=None)
    # Fifty days after the failed claim: past the last finished week's games.
    late["created"] = failed_json()["status_updated"] + 50 * 24 * 3600 * 1000
    sleeper.routes[transactions_path(14)] = [late]

    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.moves, team.summary.graded) == (3, 2)
    last = team.moves[-1]
    assert last.weeks == ()
    (back,) = last.adds
    assert back.since is not None
    assert (back.since.points, back.outscored_by) == (0.0, 0)


def test_the_summary_adds_the_leagues_moves_up(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.moves, team.summary.adds, team.summary.drops) == (2, 2, 1)
    assert (team.summary.graded, team.summary.failed, team.summary.spent) == (2, 1, 15)
    assert team.summary.started == 86.0
    assert (team.summary.adds_since, team.summary.drops_since) == (123.0, 0.0)
    assert (team.summary.compared, team.summary.unbeaten) == (2, 1)


def test_nothing_after_the_owners_elimination_counts(sleeper: FakeSleeper) -> None:
    # The owner's roster is empty from week 8 on.
    for week in range(8, 15):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0] |= {
            "players": None,
            "starters": None,
        }

    team = my_team(sleeper)

    assert team.out_after == 7
    claim, move, failed = team.moves
    assert claim.weeks == (3, 4, 5, 6, 7)
    (reserve,) = claim.adds
    assert (reserve.started, reserve.weeks_rostered) == (14.0, 5)
    assert reserve.since is not None
    assert reserve.since.games == 5
    (back,) = move.adds
    assert (back.started, back.weeks_started, back.weeks_rostered) == (9.0, 1, 2)
    # Hot Hand's two weeks, 28 points, still beat Spare Back's 18.
    assert back.best_available is not None
    assert back.best_available.points == 28.0
    # The failed week 9 claim came after the team was out.
    assert (failed.weeks, failed.out_after) == ((), 7)
    (catcher,) = failed.adds
    assert catcher.since is not None
    assert catcher.since.points == 0.0


def test_a_team_with_no_moves(sleeper: FakeSleeper) -> None:
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []
    sleeper.routes[transactions_path(3)] = [
        transaction_json("5", 3, adds={"109": 1, "106": 2}, drops={"109": 2, "106": 1})
    ]

    team = my_team(sleeper)

    assert (team.skipped, team.moves, team.summary) == (NO_MOVES, (), None)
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

    report = review_waivers(client, user, lineups, Results(waiver_moves_dataset(), 2026, []))

    assert report.teams == []
    assert len(sleeper.requests) == before


def test_rostered_in_reads_every_roster_of_the_week() -> None:
    league = League.model_validate(league_json())
    sides = [
        Matchup(roster_id=1, players=["101", "102"]),
        Matchup(roster_id=2, players=["103"]),
    ]
    lineups = LeagueWeeks(league, {5: sides, 6: [], 7: [Matchup(roster_id=1)]})

    assert rostered_in(lineups, 5) == frozenset({"101", "102", "103"})
    assert rostered_in(lineups, 6) is None
    assert rostered_in(lineups, 7) is None
    assert rostered_in(lineups, 8) is None


def test_stashed_in_finds_the_players_a_later_week_lists_without_a_move() -> None:
    league = League.model_validate(league_json())
    week = lambda *players: [Matchup(roster_id=2, players=list(players))]  # noqa: E731
    lineups = LeagueWeeks(
        league,
        {4: week("201"), 5: week("201"), 6: [], 7: week("201", "202", "203", "204")},
    )
    listed = {
        6: [
            Transaction.model_validate(transaction_json("1", 6, type="free_agent", adds={"203": 2}))
        ],
        7: [
            Transaction.model_validate(
                transaction_json("2", 7, type="waiver", status="failed", adds={"204": 2})
            ),
            Transaction.model_validate(
                transaction_json("3", 7, adds={"202": 2, "109": 1}, drops={"202": 1, "109": 2})
            ),
        ],
    }

    # 202 came by trade and 204's claim failed, so both were on a roster in week 5. 203 was
    # signed in week 6, so he was free in week 5 but on the roster from week 6, whose own
    # list would show him. 201 is listed in week 5 itself.
    assert stashed_in(lineups, listed, 5) == frozenset({"201", "202", "204"})
    assert stashed_in(lineups, listed, 6) == frozenset({"201", "202", "203", "204"})
    assert stashed_in(lineups, listed, 7) == frozenset()
    assert stashed_in(lineups, {}, 5) == frozenset({"201", "202", "203", "204"})


def test_a_rivals_player_on_ir_is_not_a_free_agent(sleeper: FakeSleeper) -> None:
    """Hot Hand is on the rival's roster in week 5, then on its IR until he is listed again
    in week 10. Sleeper's lists of weeks 6 to 9 leave him out, so the week 6 pickup would be
    set against him, but no move put him on the roster: he was never free."""
    for week in (5, *range(10, 15)):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (0, None)
    assert back.unbeaten


def test_compare_to_free_agents_counts_the_same_position_only() -> None:
    mine = Outcome("1", "Mine", "RB", 10.0, 2)
    outcomes = {
        "1": mine,
        "2": Outcome("2", "Better Back", "RB", 12.0, 2),
        "3": Outcome("3", "Best Back", "RB", 15.0, 2),
        "4": Outcome("4", "Taken Back", "RB", 20.0, 2),
        "5": Outcome("5", "Star Receiver", "WR", 30.0, 2),
        "6": Outcome("6", "Worse Back", "RB", 9.0, 2),
    }
    pickup = Pickup("1", "Mine", "RB", mine)

    compared = compare_to_free_agents(pickup, frozenset({"1", "2", "3", "5", "6"}), outcomes)

    assert compared.outscored_by == 2
    assert compared.best_available == outcomes["3"]
    assert compare_to_free_agents(pickup, None, outcomes) == pickup
    unknown = Pickup("1", "Mine", "DEF", None)
    assert compare_to_free_agents(unknown, frozenset(), outcomes) == unknown


def test_the_winning_claim_is_of_the_same_kind_and_took_the_same_player() -> None:
    failed = Transaction.model_validate(failed_json())
    rival = Transaction.model_validate(rival_claim_json())
    other_player = Transaction.model_validate(rival_claim_json(adds={"205": 2}))
    free_agent = Transaction.model_validate(rival_claim_json(type="free_agent"))
    also_failed = Transaction.model_validate(rival_claim_json(status="failed"))

    assert winning_claim(failed, {9: [other_player, free_agent, also_failed, rival]}) == rival
    assert winning_claim(failed, {9: [other_player, free_agent, also_failed]}) is None
    assert winning_claim(failed, {9: [failed]}) is None
    assert winning_claim(failed, {}) is None
    assert winning_claim(Transaction.model_validate(claim_json(leg=None)), {3: [rival]}) is None
