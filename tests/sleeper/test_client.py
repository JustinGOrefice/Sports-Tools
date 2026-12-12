import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from sports_tools.sleeper.cache import FileCache, MemoryCache
from sports_tools.sleeper.client import (
    MAX_RETRY_AFTER,
    SleeperClient,
    SleeperError,
    SleeperNotFoundError,
)
from sports_tools.sleeper.models import RESEEDED
from tests.fakes import LEAGUE_ID, SEASON, USER_ID, FakeSleeper


def test_user(sleeper: FakeSleeper) -> None:
    user = sleeper.client().user("test_manager")

    assert user.user_id == USER_ID
    assert user.name == "Test Manager"


def test_an_unknown_user_is_not_found(sleeper: FakeSleeper) -> None:
    # Sleeper answers 200 with a null body for a username it does not know.
    sleeper.routes["/user/nobody"] = None

    with pytest.raises(SleeperNotFoundError, match="nobody"):
        sleeper.client().user("nobody")


def test_a_username_is_escaped_in_the_path(sleeper: FakeSleeper) -> None:
    with pytest.raises(SleeperNotFoundError):
        sleeper.client().user("odd/name?x")

    assert sleeper.requests == ["/user/odd%2Fname%3Fx"]


def test_leagues(sleeper: FakeSleeper) -> None:
    leagues = sleeper.client().leagues(USER_ID, SEASON)

    assert [league.name for league in leagues] == ["Synthetic League", "Commissioner Only"]
    assert leagues[0].roster_slots.starting == ("QB", "RB", "WR", "FLEX", "SUPER_FLEX")
    assert leagues[0].scoring.points_per_reception == 1


def test_a_user_with_no_leagues(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2019"] = None

    assert sleeper.client().leagues(USER_ID, "2019") == []


def test_league(sleeper: FakeSleeper) -> None:
    assert sleeper.client().league(LEAGUE_ID).name == "Synthetic League"


def test_an_unknown_league_is_not_found(sleeper: FakeSleeper) -> None:
    sleeper.routes["/league/1"] = None

    with pytest.raises(SleeperNotFoundError, match="league"):
        sleeper.client().league("1")


def test_rosters(sleeper: FakeSleeper) -> None:
    mine, rival = sleeper.client().rosters(LEAGUE_ID)

    assert mine.is_managed_by(USER_ID)
    assert mine.bench == ["106", "108", "999"]
    assert mine.settings.waiver_budget_used == 37
    assert rival.players == []


def test_league_users(sleeper: FakeSleeper) -> None:
    mine, rival = sleeper.client().league_users(LEAGUE_ID)

    assert mine.team_name == "Synthetic Squad"
    assert rival.team_name is None


def test_matchups(sleeper: FakeSleeper) -> None:
    mine, rival = sleeper.client().matchups(LEAGUE_ID, 15)

    assert mine.points == 101.5
    assert mine.players_points["105"] == 36
    assert rival.points is None
    assert mine.matchup_id == rival.matchup_id


def test_winners_bracket(sleeper: FakeSleeper) -> None:
    # The shape of Sleeper's documented example: a bye for the top two seeds, and the games
    # for fifth and third place, whose teams come from losers.
    sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": None, "l": None, "t1_from": None},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 1}},
        {"r": 2, "m": 5, "t1": None, "t2": None, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "p": 5},
        {"r": 3, "m": 6, "t1": 1, "t2": 4, "w": 4, "l": 1, "p": 1},
    ]

    first, bye, fifth, final = sleeper.client().winners_bracket(LEAGUE_ID)

    assert (first.round_number, first.number, first.teams) == (1, 1, (3, 6))
    assert first.team1_from is None
    assert bye.team2_from is not None
    assert (bye.team2_from.winner, bye.team2_from.loser) == (1, None)
    assert fifth.team1_from is not None
    assert fifth.team1_from.loser == 1
    assert fifth.teams == ()
    assert (final.winner, final.loser) == (4, 1)


def test_a_league_without_playoffs_has_no_bracket(sleeper: FakeSleeper) -> None:
    # Sleeper answers null for a league without playoffs.
    sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = None

    assert sleeper.client().winners_bracket(LEAGUE_ID) == []


def test_how_long_a_playoff_round_lasts_is_read(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}"]["settings"]["playoff_round_type"] = 2

    assert sleeper.client().league(LEAGUE_ID).settings.playoff_round_type == 2


def test_whether_the_bracket_is_re_seeded_is_read(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}"]["settings"]["playoff_seed_type"] = 1

    assert sleeper.client().league(LEAGUE_ID).settings.playoff_seed_type == RESEEDED


def test_transactions(sleeper: FakeSleeper) -> None:
    # The two examples of Sleeper's documentation, with made-up ids.
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/1"] = [
        {
            "type": "trade",
            "transaction_id": "600000000000000001",
            "status_updated": 1789000000000,
            "status": "complete",
            "settings": None,
            "roster_ids": [2, 1],
            "metadata": None,
            "leg": 1,
            "drops": None,
            "draft_picks": [
                {
                    "season": "2027",
                    "round": 5,
                    "roster_id": 1,
                    "previous_owner_id": 1,
                    "owner_id": 2,
                }
            ],
            "creator": USER_ID,
            "created": 1788999990000,
            "consenter_ids": [2, 1],
            "adds": None,
            "waiver_budget": [{"sender": 2, "receiver": 1, "amount": 55}],
        },
        {
            "type": "free_agent",
            "transaction_id": "600000000000000002",
            "status": "complete",
            "settings": {"waiver_bid": 44},
            "roster_ids": [1],
            "leg": 1,
            "drops": {"102": 1},
            "adds": {"110": 1},
            "draft_picks": [],
            "waiver_budget": [],
        },
    ]

    trade, move = sleeper.client().transactions(LEAGUE_ID, 1)

    assert trade.is_completed_trade
    assert (trade.adds, trade.drops, trade.roster_ids) == ({}, {}, [2, 1])
    (pick,) = trade.draft_picks
    assert (pick.season, pick.round, pick.roster_id, pick.previous_owner_id, pick.owner_id) == (
        "2027",
        5,
        1,
        1,
        2,
    )
    (budget,) = trade.waiver_budget
    assert (budget.sender, budget.receiver, budget.amount) == (2, 1, 55)
    assert trade.made is not None
    assert trade.made.timestamp() == 1789000000
    assert not move.is_completed_trade
    assert move.is_completed_move
    assert not move.is_failed_claim
    assert (move.adds, move.drops) == ({"110": 1}, {"102": 1})
    assert move.bid == 44
    assert move.notes is None
    assert move.made is None
    assert not trade.is_completed_move
    assert trade.bid is None


def test_a_failed_waiver_claim(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/4"] = [
        {
            "type": "waiver",
            "transaction_id": "1",
            "status": "failed",
            "settings": {"waiver_bid": True, "seq": 2},
            "metadata": {"notes": "Another team bid more."},
            "adds": {"110": 1},
        },
        {"type": "waiver", "transaction_id": "2", "status": "failed", "metadata": {"notes": ""}},
    ]

    claim, bare = sleeper.client().transactions(LEAGUE_ID, 4)

    assert claim.is_failed_claim
    assert not claim.is_completed_move
    # A bid is a number, so a flag in its place is no bid.
    assert claim.bid is None
    assert claim.notes == "Another team bid more."
    assert bare.notes is None


def test_a_trade_is_dated_by_its_proposal_without_a_status_change(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/2"] = [
        {"type": "trade", "transaction_id": "1", "status": "failed", "created": 1789000000000}
    ]

    (trade,) = sleeper.client().transactions(LEAGUE_ID, 2)

    assert not trade.is_completed_trade
    assert trade.made is not None
    assert trade.made.timestamp() == 1789000000


def test_a_week_without_transactions(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/3"] = None

    assert sleeper.client().transactions(LEAGUE_ID, 3) == []


def test_drafts(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = [
        {
            "draft_id": "700000000000000002",
            "league_id": LEAGUE_ID,
            "season": SEASON,
            "type": "linear",
            "status": "pre_draft",
            "settings": {"rounds": 4, "teams": 2},
            "draft_order": None,
        },
        {"draft_id": "700000000000000001", "type": "snake", "status": "complete"},
    ]

    latest, first = sleeper.client().drafts(LEAGUE_ID)

    assert (latest.draft_id, latest.type, latest.season) == ("700000000000000002", "linear", SEASON)
    assert (latest.settings.rounds, latest.settings.teams) == (4, 2)
    assert not latest.is_complete
    assert first.is_complete
    assert not first.is_auction
    assert first.settings.rounds is None


def test_one_draft_says_which_roster_each_column_began_with(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/700000000000000001"] = {
        "draft_id": "700000000000000001",
        "type": "snake",
        "status": "complete",
        "draft_order": {USER_ID: 1},
        "slot_to_roster_id": {"1": 1, "2": 2, "3": None},
    }

    draft = sleeper.client().draft("700000000000000001")

    assert draft.is_complete
    assert (draft.first_owner(1), draft.first_owner(2)) == (1, 2)
    # A column without a roster, one the board does not have, and a pick without a column.
    assert (draft.first_owner(3), draft.first_owner(9), draft.first_owner(None)) == (
        None,
        None,
        None,
    )


def test_an_unknown_draft_is_not_found(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/1"] = None

    with pytest.raises(SleeperNotFoundError, match="draft"):
        sleeper.client().draft("1")


def test_a_league_without_drafts(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = None

    assert sleeper.client().drafts(LEAGUE_ID) == []


def test_draft_picks(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/700000000000000001/picks"] = [
        {
            "player_id": "103",
            "picked_by": USER_ID,
            # Sleeper's documentation shows the roster as text, and its answers as a number.
            "roster_id": "1",
            "round": 1,
            "draft_slot": 1,
            "pick_no": 1,
            "is_keeper": None,
            "draft_id": "700000000000000001",
            "metadata": {
                "first_name": "Wade",
                "last_name": "Receiver",
                "position": "WR",
                "team": "MIA",
                "years_exp": "4",
            },
        },
        {"player_id": "DET", "picked_by": "", "roster_id": 2, "round": 1, "pick_no": 2},
    ]

    first, second = sleeper.client().draft_picks("700000000000000001")

    assert (first.player_id, first.pick_no, first.round, first.roster_id) == ("103", 1, 1, 1)
    assert (first.picked_by, first.is_keeper) == (USER_ID, None)
    assert (first.metadata.name, first.metadata.position) == ("Wade Receiver", "WR")
    assert (second.roster_id, second.picked_by, second.draft_slot) == (2, "", None)
    assert (second.metadata.name, second.metadata.position) == (None, None)


def test_a_draft_without_picks_and_an_escaped_id(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/odd/id/picks"] = None

    assert sleeper.client().draft_picks("odd/id") == []
    assert sleeper.requests == ["/draft/odd%2Fid/picks"]


def test_state(sleeper: FakeSleeper) -> None:
    state = sleeper.client().state()

    assert (state.season, state.week, state.season_type) == (SEASON, 15, "regular")


def test_players(sleeper: FakeSleeper) -> None:
    players = sleeper.client().players()

    assert players["101"].name == "Quinn Backer"
    assert players["DET"].name == "Detroit Lions"
    assert players["110"].team is None


def test_players_skips_a_row_it_cannot_read(
    sleeper: FakeSleeper, caplog: pytest.LogCaptureFixture
) -> None:
    sleeper.routes["/players/nfl"]["bad"] = {"first_name": "No", "last_name": "Id"}

    with caplog.at_level(logging.WARNING):
        players = sleeper.client().players()

    assert "bad" not in players
    assert "101" in players
    assert "Skipped 1 players" in caplog.text


def test_players_must_be_an_object(sleeper: FakeSleeper) -> None:
    sleeper.routes["/players/nfl"] = ["not", "an", "object"]

    with pytest.raises(SleeperError, match="player list"):
        sleeper.client().players()


def test_trending_sends_its_window_and_limit(sleeper: FakeSleeper) -> None:
    trending = sleeper.client().trending("add", lookback_hours=48, limit=10)

    assert [(player.player_id, player.count) for player in trending] == [
        ("110", 4200),
        ("106", 1300),
    ]
    assert sleeper.requests == ["/players/nfl/trending/add?lookback_hours=48&limit=10"]


def test_a_response_is_reused_until_it_is_too_old(sleeper: FakeSleeper) -> None:
    now = [0.0]
    client = sleeper.client(cache=MemoryCache(clock=lambda: now[0]))

    client.rosters(LEAGUE_ID)
    client.rosters(LEAGUE_ID)
    assert len(sleeper.requests) == 1

    now[0] = 6 * 60
    client.rosters(LEAGUE_ID)
    assert len(sleeper.requests) == 2


def test_refresh_fetches_again_but_keeps_the_player_list(sleeper: FakeSleeper) -> None:
    cache = MemoryCache()
    first = sleeper.client(cache=cache)
    first.state()
    first.players()

    refreshing = sleeper.client(cache=cache, refresh=True)
    refreshing.state()
    refreshing.players()

    assert sleeper.requests == ["/state/nfl", "/players/nfl", "/state/nfl"]


def test_the_player_list_is_fetched_again_after_a_day(sleeper: FakeSleeper) -> None:
    now = [0.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache).players()

    now[0] = 23 * 60 * 60
    sleeper.client(cache=cache).players()
    assert sleeper.requests == ["/players/nfl"]

    now[0] = 24 * 60 * 60
    sleeper.client(cache=cache).players()
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


def test_the_player_list_is_parsed_once_for_each_client(sleeper: FakeSleeper) -> None:
    client = sleeper.client()

    assert client.players() is client.players()


def test_retries_a_server_error_with_a_growing_wait(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(503), httpx.Response(500)]

    assert sleeper.client().state().week == 15
    assert sleeper.requests == ["/state/nfl"] * 3
    assert sleeper.sleeps == [0.5, 1.0]


def test_retries_a_connection_failure(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.ConnectError("no route")]

    assert sleeper.client().state().week == 15
    assert sleeper.sleeps == [0.5]


def test_waits_as_long_as_retry_after_asks(sleeper: FakeSleeper) -> None:
    sleeper.failures = [
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(429, headers={"Retry-After": "9999"}),
        httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}),
    ]

    assert sleeper.client().state().week == 15
    assert sleeper.sleeps == [7, MAX_RETRY_AFTER, 2.0]


def test_gives_up_after_the_last_retry(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(503)] * 3

    with pytest.raises(SleeperError, match=r"after 3 attempts \(HTTP 503\)"):
        sleeper.client(max_retries=2).state()

    assert sleeper.sleeps == [0.5, 1.0]


def test_does_not_retry_a_request_sleeper_rejects(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(400)]

    with pytest.raises(SleeperError, match="HTTP 400"):
        sleeper.client().state()

    assert sleeper.requests == ["/state/nfl"]


def test_a_missing_path_is_not_found(sleeper: FakeSleeper) -> None:
    with pytest.raises(SleeperNotFoundError):
        sleeper.client().rosters("no-such-league")


def test_an_answer_that_is_not_json(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(200, text="<html>maintenance</html>")]

    with pytest.raises(SleeperError, match="not JSON"):
        sleeper.client().state()


def test_an_unexpected_format_names_the_fields_and_not_the_values(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"] = [{"owner_id": "private-owner-id"}]

    with pytest.raises(SleeperError) as caught:
        sleeper.client().rosters(LEAGUE_ID)

    assert "0.roster_id" in str(caught.value)
    assert "private-owner-id" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_a_failed_response_is_not_cached(sleeper: FakeSleeper) -> None:
    client = sleeper.client(max_retries=0)
    sleeper.failures = [httpx.Response(503)]

    with pytest.raises(SleeperError):
        client.state()

    assert client.state().week == 15


def test_a_cache_that_cannot_be_written_does_not_fail_the_call(
    sleeper: FakeSleeper, tmp_path: Path
) -> None:
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")
    client = sleeper.client(cache=FileCache(blocked))

    assert client.state().week == 15
    assert client.state().week == 15
    assert sleeper.requests == ["/state/nfl", "/state/nfl"]


def test_every_attempt_goes_through_the_rate_limiter(sleeper: FakeSleeper) -> None:
    class CountingLimiter:
        calls = 0

        def acquire(self) -> None:
            self.calls += 1

    limiter = CountingLimiter()
    sleeper.failures = [httpx.Response(503)]
    client = sleeper.client(limiter=limiter)

    client.state()
    client.state()

    assert limiter.calls == 2


def test_rejects_a_negative_retry_count() -> None:
    with pytest.raises(ValueError, match="max_retries"):
        SleeperClient(max_retries=-1)


def test_closes_its_connection_when_the_block_ends(sleeper: FakeSleeper) -> None:
    with sleeper.client() as client:
        client.state()

    with pytest.raises(RuntimeError, match="closed"):
        client.league(LEAGUE_ID)


def test_the_default_client_points_at_sleeper_and_names_itself() -> None:
    with SleeperClient() as client:
        http = client._http

    assert str(http.base_url) == "https://api.sleeper.app/v1/"
    assert http.headers["User-Agent"].startswith("sports-tools/")


def test_the_player_list_says_when_it_was_fetched(sleeper: FakeSleeper) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    first = sleeper.client(cache=cache, clock=lambda: now[0])
    assert first.players_as_of is None

    first.players()
    assert first.players_as_of == datetime(1970, 1, 2, tzinfo=UTC)

    # A later client that finds the list in the cache gives the time it was fetched.
    now[0] += 3_600.0
    later = sleeper.client(cache=cache, clock=lambda: now[0])
    later.players()
    assert later.players_as_of == datetime(1970, 1, 2, tzinfo=UTC)
    assert sleeper.requests == ["/players/nfl"]
