"""A league's draft, read from a stand-in for Sleeper and graded on made-up results."""

from datetime import UTC, datetime
from typing import Any

import pytest

from sports_tools.backtest.replay import finished_weeks
from sports_tools.projections.models import Dataset
from sports_tools.review.draft import Alternative, Outcome
from sports_tools.review.draft_review import (
    AUCTION,
    NO_DRAFT,
    NO_PICKS,
    NO_WEEKS_SINCE,
    UNFINISHED,
    DraftsReview,
    Results,
    board_pick,
    carries_rosters_over,
    drafter_of,
    review_drafts,
    season_outcomes,
    weeks_since,
)
from sports_tools.review.season import NO_TEAM
from sports_tools.sleeper.lineup import fetch_leagues, fetch_lineups
from sports_tools.sleeper.models import Draft, DraftPick, League, Player, ScoringSettings
from tests.backtest.builders import season_dataset
from tests.fakes import LEAGUE_ID, RIVAL_ID, USER_ID, FakeSleeper, league_json
from tests.review.builders import (
    DRAFT_ID,
    draft_json,
    draft_picks_json,
    draft_sleeper,
    pick_json,
    set_draft,
    traded_picks_json,
)
from tests.waivers.builders import waiver_dataset

DRAFTS = f"/league/{LEAGUE_ID}/drafts"
PICKS = f"/draft/{DRAFT_ID}/picks"


@pytest.fixture
def sleeper() -> FakeSleeper:
    return draft_sleeper()


def review(
    sleeper: FakeSleeper, dataset: Dataset | None = None, rookie_years: int = 0
) -> DraftsReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    dataset = dataset or waiver_dataset()
    weeks = finished_weeks(dataset.schedule, 2026)
    return review_drafts(client, user, lineups, Results(dataset, 2026, weeks, rookie_years))


def set_league(sleeper: FakeSleeper, **overrides: Any) -> None:
    """Change the league the test manager has a team in."""
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league_json(**overrides)


def test_the_owner_s_picks_are_graded_on_the_finished_weeks(sleeper: FakeSleeper) -> None:
    report = review(sleeper)

    assert report.season == 2026
    assert list(report.weeks) == list(range(1, 15))
    team, other = report.teams
    assert other.skipped == NO_TEAM
    assert other.drafts == ()
    (draft,) = team.drafts
    assert draft.skipped is None
    assert not draft.carried_over
    assert [(pick.pick.round, pick.pick.slot, pick.pick.name) for pick in draft.picks] == [
        (1, 1, "Wade Receiver"),
        (2, 2, "Flex Option"),
        (3, 1, "Rush Carrier"),
        (4, 2, "Sam Signal"),
        (5, 1, "Last Man"),
    ]
    # Fourteen games each, under the league's own scoring.
    assert [pick.pick.outcome.points for pick in draft.picks if pick.pick.outcome] == [
        245.0,
        147.0,
        70.0,
        207.2,
        28.0,
    ]
    assert {pick.pick.outcome.games for pick in draft.picks if pick.pick.outcome} == {14}
    # Five receivers were picked, and only two running backs and two quarterbacks.
    assert [pick.going_rate for pick in draft.picks] == [249.67, 218.75, None, None, 249.67]


def test_the_owner_s_draft_is_added_up_and_placed(sleeper: FakeSleeper) -> None:
    summary = review(sleeper).teams[0].drafts[0].summary

    assert summary is not None
    assert (summary.picks, summary.rated, summary.graded) == (5, 3, 5)
    assert (summary.points, summary.going_rate, summary.against_rate) == (420.0, 718.09, -298.09)
    assert (summary.ahead, summary.behind) == (0, 3)
    assert (summary.rank, summary.drafters) == (2, 2)
    assert summary.unbeaten == 2


def test_the_best_still_on_the_board_is_another_team_s_later_pick(sleeper: FakeSleeper) -> None:
    first, _, back, passer, _ = review(sleeper).teams[0].drafts[0].picks

    assert first.outscored_by == 2
    assert first.best_available == Alternative(
        Outcome("204", "Sore Catcher", "WR", 336.0, 14), round=1, slot=2
    )
    assert back.best_available == Alternative(
        Outcome("202", "Spare Back", "RB", 126.0, 14), round=4, slot=1
    )
    assert passer.best_available is None


def test_a_player_nobody_drafted_was_on_the_board(sleeper: FakeSleeper) -> None:
    sleeper.routes[PICKS] = [pick for pick in draft_picks_json() if pick["player_id"] != "201"]

    last = review(sleeper).teams[0].drafts[0].picks[-1]

    assert last.pick.name == "Last Man"
    assert last.best_available == Alternative(Outcome("201", "Wire Wonder", "WR", 266.0, 14))


def test_a_league_whose_rosters_carry_over_only_has_rookies_left_undrafted(
    sleeper: FakeSleeper,
) -> None:
    set_league(sleeper, settings={"type": 2}, previous_league_id="800000000000000009")
    sleeper.routes[PICKS] = [pick for pick in draft_picks_json() if pick["player_id"] != "201"]

    draft = review(sleeper).teams[0].drafts[0]

    # Wire Wonder is no rookie, so he was on somebody's roster and not there to pick.
    assert draft.carried_over
    assert draft.picks[-1].best_available is None

    sleeper.routes["/players/nfl"]["201"]["years_exp"] = 0
    assert review(sleeper).teams[0].drafts[0].picks[-1].best_available is not None
    # A draft of an earlier season is asked about the players who were rookies then.
    assert review(sleeper, rookie_years=1).teams[0].drafts[0].picks[-1].best_available is None


@pytest.mark.parametrize(
    ("league", "expected"),
    [
        ({"settings": {"type": 2}, "previous_league_id": "8"}, True),
        # A dynasty league in its first season drafts every player.
        ({"settings": {"type": 2}, "previous_league_id": None}, False),
        # A keeper league enters its keepers as picks, and a redraft league starts empty.
        ({"settings": {"type": 1}, "previous_league_id": "8"}, False),
        ({"settings": {"type": 0}, "previous_league_id": "8"}, False),
        ({"settings": {}, "previous_league_id": "8"}, False),
    ],
)
def test_which_leagues_carry_their_rosters_over(league: dict[str, Any], expected: bool) -> None:
    assert carries_rosters_over(League.model_validate(league_json(**league))) is expected


def test_a_league_without_a_draft(sleeper: FakeSleeper) -> None:
    sleeper.routes[DRAFTS] = []

    team = review(sleeper).teams[0]

    assert team.drafts == ()
    assert team.skipped == NO_DRAFT
    assert PICKS not in sleeper.requests


def test_a_draft_that_has_not_finished_or_was_an_auction_is_not_graded(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[DRAFTS] = [
        draft_json(draft_id="1", status="drafting"),
        draft_json(draft_id="2", type="auction"),
    ]
    sleeper.routes["/draft/2/picks"] = []

    unfinished, auction = review(sleeper).teams[0].drafts

    assert (unfinished.skipped, unfinished.picks, unfinished.summary) == (UNFINISHED, (), None)
    assert (auction.skipped, auction.picks, auction.summary) == (AUCTION, (), None)
    # The auction's picks are read, to know who it took. The unfinished draft's are not.
    assert [path for path in sleeper.requests if path.endswith("/picks")] == ["/draft/2/picks"]


def milliseconds(*when: int) -> int:
    """A moment in UTC, as Sleeper gives a draft's times."""
    return int(datetime(*when, tzinfo=UTC).timestamp() * 1000)  # type: ignore[misc]


# Every week of the made-up season kicks off on a Sunday at 18:00 UTC, the first on 13
# September. So this is after week 3 has kicked off and before week 4 has.
AFTER_WEEK_3 = milliseconds(2026, 9, 28, 12)


def test_a_draft_held_before_the_season_is_graded_on_every_finished_week(
    sleeper: FakeSleeper,
) -> None:
    set_draft(sleeper, last_picked=milliseconds(2026, 9, 1, 12))

    draft = review(sleeper).teams[0].drafts[0]

    assert draft.late_weeks == ()
    assert draft.picks[0].pick.outcome == Outcome("103", "Wade Receiver", "WR", 245.0, 14)


def test_a_draft_held_during_the_season_is_graded_on_the_weeks_after_it(
    sleeper: FakeSleeper,
) -> None:
    set_draft(sleeper, last_picked=AFTER_WEEK_3)

    draft = review(sleeper).teams[0].drafts[0]

    assert draft.late_weeks == tuple(range(4, 15))
    # What he scored in weeks 1 to 3 was before he was picked.
    assert draft.picks[0].pick.outcome == Outcome("103", "Wade Receiver", "WR", 195.8, 11)


def test_a_draft_no_week_has_finished_since_is_not_graded(sleeper: FakeSleeper) -> None:
    set_draft(sleeper, start_time=milliseconds(2026, 12, 20, 12))

    draft = review(sleeper).teams[0].drafts[0]

    assert (draft.skipped, draft.picks, draft.summary) == (NO_WEEKS_SINCE, (), None)
    # Its picks are read, to know who it took, but its board is not asked for.
    assert f"/draft/{DRAFT_ID}" not in sleeper.requests


def test_the_weeks_since_a_draft() -> None:
    results = Results(waiver_dataset(), 2026, list(range(1, 15)))

    def since(**times: int) -> list[int]:
        return weeks_since(Draft.model_validate(draft_json(**times)), results)

    assert since(last_picked=AFTER_WEEK_3) == list(range(4, 15))
    # The moment a week kicks off, it is no longer after the draft.
    assert since(last_picked=milliseconds(2026, 9, 13, 18)) == list(range(2, 15))
    assert since(last_picked=milliseconds(2026, 9, 13, 17)) == list(range(1, 15))
    # Without a last pick, the draft's start stands in. Without either, every week counts.
    assert since(start_time=AFTER_WEEK_3) == list(range(4, 15))
    assert since() == list(range(1, 15))


def test_a_week_without_kickoff_times_counts() -> None:
    results = Results(season_dataset((2026,)), 2026, [1, 2, 3])
    draft = Draft.model_validate(draft_json(last_picked=milliseconds(2026, 12, 20, 12)))

    assert weeks_since(draft, results) == [1, 2, 3]


def test_every_finished_draft_of_a_league_is_reviewed(sleeper: FakeSleeper) -> None:
    rookies = draft_json(draft_id="2", type="linear")
    sleeper.routes[DRAFTS] = [rookies, draft_json()]
    sleeper.routes["/draft/2"] = rookies
    sleeper.routes["/draft/2/picks"] = [pick_json(1, "106", "TE"), pick_json(2, "203", "TE")]

    latest, first = review(sleeper).teams[0].drafts

    # Sleeper gives the latest draft first.
    assert latest.draft.type == "linear"
    assert [pick.pick.name for pick in latest.picks] == ["Tad Ender"]
    assert len(first.picks) == 5


def two_drafts(sleeper: FakeSleeper, **second: Any) -> None:
    """Give the league a second finished draft, listed first, beside the synthetic one.

    Wire Wonder (201) is left out of the synthetic draft and Tad Ender (106) is picked
    last in it. In the second draft the test manager takes Deep Reserve (203), a tight
    end, and the rival takes Wire Wonder.
    """
    other = draft_json(**({"draft_id": "2", "type": "linear"} | second))
    sleeper.routes[DRAFTS] = [other, draft_json()]
    sleeper.routes["/draft/2"] = other
    first = [pick for pick in draft_picks_json() if pick["player_id"] != "201"]
    first[-1] = pick_json(10, "106", "TE")
    sleeper.routes[PICKS] = first
    sleeper.routes["/draft/2/picks"] = [pick_json(1, "203", "TE"), pick_json(2, "201", "WR")]


def test_a_player_another_of_the_league_s_drafts_took_was_not_on_the_board(
    sleeper: FakeSleeper,
) -> None:
    two_drafts(sleeper)

    second, first = review(sleeper).teams[0].drafts

    # Wire Wonder outscored Last Man, but the other draft took him.
    assert first.picks[-1].pick.name == "Last Man"
    assert first.picks[-1].best_available is None
    # And Tad Ender, who outscored Deep Reserve, went in the first draft.
    (reserve,) = second.picks
    assert reserve.pick.name == "Deep Reserve"
    assert (reserve.outscored_by, reserve.best_available) == (0, None)


def test_an_auction_s_players_were_not_on_another_draft_s_board(sleeper: FakeSleeper) -> None:
    two_drafts(sleeper, type="auction")

    auction, first = review(sleeper).teams[0].drafts

    assert auction.skipped == AUCTION
    assert first.picks[-1].best_available is None


def test_a_draft_that_has_not_finished_takes_nobody_off_the_board(sleeper: FakeSleeper) -> None:
    two_drafts(sleeper, status="drafting")

    unfinished, first = review(sleeper).teams[0].drafts

    assert unfinished.skipped == UNFINISHED
    assert first.picks[-1].best_available == Alternative(
        Outcome("201", "Wire Wonder", "WR", 266.0, 14)
    )


def test_a_draft_the_owner_s_team_had_no_part_in(sleeper: FakeSleeper) -> None:
    # Another roster made every pick, and the board began without the owner's team.
    set_draft(sleeper, slot_to_roster_id={"1": 7, "2": 2})
    sleeper.routes[PICKS] = [
        pick | {"picked_by": "900000000000000007", "roster_id": 7} for pick in draft_picks_json()
    ]

    draft = review(sleeper).teams[0].drafts[0]

    assert (draft.skipped, draft.picks, draft.summary) == (NO_PICKS, (), None)


def test_a_pick_counts_for_the_team_whoever_entered_it(sleeper: FakeSleeper) -> None:
    # The test manager co-owns the team, and its owner made every pick.
    primary = "900000000000000003"
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[0] = rosters[0] | {"owner_id": primary, "co_owners": [USER_ID]}
    sleeper.routes[PICKS] = [
        pick | {"picked_by": primary} if pick["roster_id"] == 1 else pick
        for pick in draft_picks_json()
    ]

    draft = review(sleeper).teams[0].drafts[0]

    assert draft.skipped is None
    assert [pick.pick.name for pick in draft.picks] == [
        "Wade Receiver",
        "Flex Option",
        "Rush Carrier",
        "Sam Signal",
        "Last Man",
    ]
    assert draft.summary is not None
    assert (draft.summary.picks, draft.summary.rank, draft.summary.drafters) == (5, 2, 2)


def test_a_team_s_picks_are_one_drafter_s_however_many_users_entered_them(
    sleeper: FakeSleeper,
) -> None:
    # The commissioner entered one of the team's picks, and nobody is named for another.
    picks = draft_picks_json()
    picks[0] = picks[0] | {"picked_by": RIVAL_ID}
    picks[3] = picks[3] | {"picked_by": ""}
    sleeper.routes[PICKS] = picks

    draft = review(sleeper).teams[0].drafts[0]

    assert {pick.pick.drafter for pick in draft.picks} == {"roster 1"}
    assert draft.summary is not None
    assert (draft.summary.picks, draft.summary.drafters) == (5, 2)


def test_picks_that_name_no_roster_go_by_the_user(sleeper: FakeSleeper) -> None:
    sleeper.routes[PICKS] = [pick | {"roster_id": None} for pick in draft_picks_json()]

    draft = review(sleeper).teams[0].drafts[0]

    assert [pick.pick.name for pick in draft.picks][:2] == ["Wade Receiver", "Flex Option"]
    assert {pick.pick.drafter for pick in draft.picks} == {USER_ID}
    assert draft.summary is not None
    assert draft.summary.rank == 2


def test_a_pick_made_with_a_traded_pick_counts_for_the_team_that_made_it(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[PICKS] = traded_picks_json()

    draft = review(sleeper).teams[0].drafts[0]

    # The team traded its fifth-round pick away and made the rival's third-round pick.
    assert [(pick.pick.round, pick.pick.slot, pick.pick.name) for pick in draft.picks] == [
        (1, 1, "Wade Receiver"),
        (2, 2, "Flex Option"),
        (3, 1, "Rush Carrier"),
        (3, 2, "Wire Wonder"),
        (4, 2, "Sam Signal"),
    ]
    assert [pick.pick.traded_from for pick in draft.picks] == [None, None, None, "roster 2", None]
    assert {pick.pick.drafter for pick in draft.picks} == {"roster 1"}
    # Wire Wonder's 266 points count for the team that picked him, which puts it first.
    assert draft.summary is not None
    assert (draft.summary.picks, draft.summary.rated) == (5, 3)
    assert (draft.summary.points, draft.summary.going_rate) == (658.0, 657.42)
    assert (draft.summary.rank, draft.summary.drafters) == (1, 2)


def test_the_picks_a_team_traded_away_are_listed_with_what_was_taken(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[PICKS] = traded_picks_json()

    (away,) = review(sleeper).teams[0].drafts[0].traded_away

    assert (away.pick.round, away.pick.slot, away.pick.name) == (5, 1, "Last Man")
    assert (away.pick.drafter, away.pick.traded_from) == ("roster 2", "roster 1")
    # He is graded like any pick, for the team that made it.
    assert (away.going_rate, away.against_rate) == (249.67, -221.67)


def test_a_draft_without_trades_has_nothing_traded(sleeper: FakeSleeper) -> None:
    draft = review(sleeper).teams[0].drafts[0]

    assert draft.traded_away == ()
    assert {pick.pick.traded_from for pick in draft.picks} == {None}


def test_a_board_that_does_not_say_who_began_where_shows_no_trade(sleeper: FakeSleeper) -> None:
    sleeper.routes[PICKS] = traded_picks_json()
    set_draft(sleeper, slot_to_roster_id=None)

    draft = review(sleeper).teams[0].drafts[0]

    # The picks still count for the teams that made them.
    assert [pick.pick.name for pick in draft.picks][3] == "Wire Wonder"
    assert {pick.pick.traded_from for pick in draft.picks} == {None}
    assert draft.traded_away == ()


def test_a_team_that_traded_every_pick_away_still_has_them_listed(sleeper: FakeSleeper) -> None:
    sleeper.routes[PICKS] = [
        pick | {"roster_id": 2, "picked_by": RIVAL_ID} for pick in draft_picks_json()
    ]

    draft = review(sleeper).teams[0].drafts[0]

    assert draft.skipped is None
    assert draft.picks == ()
    assert [pick.pick.name for pick in draft.traded_away] == [
        "Wade Receiver",
        "Flex Option",
        "Rush Carrier",
        "Sam Signal",
        "Last Man",
    ]
    assert draft.summary is not None
    assert (draft.summary.picks, draft.summary.rank) == (0, None)


def test_a_pick_is_traded_when_its_column_began_with_another_roster() -> None:
    def traded_from(first_owner: int | None, **fields: Any) -> str | None:
        pick = DraftPick.model_validate(pick_json(2, "204", "WR", **fields))
        return board_pick(pick, 2, {}, {}, first_owner).traded_from

    # The pick is the rival's, roster 2.
    assert traded_from(2) is None
    assert traded_from(1) == "roster 1"
    # Without a first owner, or a roster on the pick, nothing says it was traded.
    assert traded_from(None) is None
    assert traded_from(1, roster_id=None) is None


def test_the_team_a_pick_was_made_for() -> None:
    def drafter(**fields: Any) -> str:
        return drafter_of(DraftPick.model_validate(pick_json(2, "204", "WR", **fields)))

    # The roster the pick went to, whoever entered it.
    assert drafter() == "roster 2"
    assert drafter(picked_by=USER_ID) == "roster 2"
    assert drafter(picked_by="") == "roster 2"
    # The user only stands in when the pick names no roster.
    assert drafter(roster_id=None) == RIVAL_ID
    assert drafter(roster_id=None, picked_by="") == "nobody"
    assert drafter(roster_id=None, picked_by=None) == "nobody"


def test_a_keeper_is_shown_and_not_graded(sleeper: FakeSleeper) -> None:
    sleeper.routes[PICKS] = [
        pick | {"is_keeper": pick["player_id"] == "103"} for pick in draft_picks_json()
    ]

    draft = review(sleeper).teams[0].drafts[0]

    kept = draft.picks[0]
    assert kept.pick.keeper
    assert not kept.pick.graded
    assert kept.going_rate is None
    assert draft.summary is not None
    assert (draft.summary.picks, draft.summary.rated, draft.summary.graded) == (5, 2, 4)


def test_the_pick_within_a_round_comes_from_the_size_of_the_draft(sleeper: FakeSleeper) -> None:
    def slots() -> list[int]:
        return [pick.pick.slot for pick in review(sleeper).teams[0].drafts[0].picks]

    assert slots() == [1, 2, 1, 2, 1]
    # Without the draft's own count of teams, the league's is used.
    set_draft(sleeper, settings={})
    assert slots() == [1, 2, 1, 2, 1]
    # Without either, the rosters that picked are counted.
    set_league(sleeper, total_rosters=None)
    assert slots() == [1, 2, 1, 2, 1]


def players(**fields: Any) -> dict[str, Player]:
    return {"103": Player(player_id="103", full_name="Wade Receiver", position="WR", **fields)}


def test_a_pick_keeps_the_position_he_was_drafted_at() -> None:
    scored = {"103": Outcome("103", "Wade Receiver", "WR", 245.0, 14)}
    drafted_as_te = DraftPick.model_validate(pick_json(4, "103", "TE"))

    pick = board_pick(drafted_as_te, 2, players(), scored)

    assert (pick.pick_no, pick.round, pick.slot, pick.drafter) == (4, 2, 2, "roster 1")
    assert pick.position == "TE"
    assert pick.outcome == Outcome("103", "Wade Receiver", "TE", 245.0, 14)


def test_a_pick_without_a_recorded_position_takes_the_player_list_s() -> None:
    bare = DraftPick.model_validate(pick_json(1, "103", "WR", metadata=None))

    pick = board_pick(bare, 2, players(), {})

    assert pick.position == "WR"
    # The statistics follow receivers and have nothing for him, so he did not play.
    assert pick.outcome == Outcome("103", "Wade Receiver", "WR", 0.0, 0)


def test_a_pick_sleeper_no_longer_lists_is_named_from_the_pick() -> None:
    named = pick_json(1, "777", "RB", metadata={"first_name": "Gone", "last_name": "Away"})
    unnamed = pick_json(1, "777", "RB", metadata={})

    with_name = board_pick(DraftPick.model_validate(named), 2, {}, {})
    without = board_pick(DraftPick.model_validate(unnamed), 2, {}, {})

    assert (with_name.name, with_name.position, with_name.outcome) == ("Gone Away", None, None)
    assert without.name == "Unknown player 777"


def test_a_position_the_statistics_do_not_follow_has_no_outcome() -> None:
    defence = DraftPick.model_validate(pick_json(10, "DET", "DEF"))

    pick = board_pick(defence, 2, {}, {})

    assert pick.outcome is None
    assert not pick.graded


def test_what_each_player_scored_in_the_weeks_graded() -> None:
    dataset = waiver_dataset()
    scoring = ScoringSettings({"rec": 1.0, "rec_yd": 0.1, "rec_td": 6.0})
    listed = {
        "103": Player(player_id="103", full_name="Wade Receiver", position="WR"),
        # Sleeper lists him at a position the statistics do not follow.
        "108": Player(player_id="108", full_name="Flex Option", position="DB"),
    }

    outcomes = season_outcomes(Results(dataset, 2026, [1, 2]), scoring, listed)

    # Two weeks of 6 catches, 72 and 74 yards and half a touchdown.
    assert outcomes["103"] == Outcome("103", "Wade Receiver", "WR", 32.6, 2)
    # nflverse's position stands in for Sleeper's.
    assert outcomes["108"] == Outcome("108", "Flex Option", "WR", 21.0, 2)
    # A player Sleeper does not list is still there to be compared.
    assert outcomes["204"] == Outcome("204", "Unknown player 204", "WR", 48.0, 2)
    # Nobody has statistics in another season, or in a week that is not counted.
    assert season_outcomes(Results(dataset, 2025, [1, 2]), scoring, listed) == {}
    assert season_outcomes(Results(dataset, 2026, [16]), scoring, listed) == {}


def test_no_finished_week_reviews_no_draft(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)

    report = review_drafts(client, user, lineups, Results(waiver_dataset(), 2026, []))

    assert (report.season, list(report.weeks), list(report.teams)) == (2026, [], [])
    assert DRAFTS not in sleeper.requests
