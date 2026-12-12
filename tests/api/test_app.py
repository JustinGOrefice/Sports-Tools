from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from sports_tools import __version__
from sports_tools.api.app import create_app
from sports_tools.api.engine import Engine
from sports_tools.api.reports import BETS_OFF
from sports_tools.bets.bankroll import HELPLINE
from sports_tools.bets.log import write_log
from sports_tools.config import Settings
from sports_tools.exposure import report as exposure_report
from sports_tools.lineup import alerts, matchup_report, playoffs_report
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import ATTRIBUTION, NflverseError
from sports_tools.sleeper.models import RESEEDED, TWO_WEEK_FINAL
from sports_tools.waivers import report as waiver_report
from tests.api.builders import NOW, Recorder, make_client, make_engine, make_settings
from tests.bets.builders import bet
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, USER_ID, league_json

# The repository, where the README is.
ROOT = Path(__file__).parents[2]

LINEUP = f"/api/leagues/{LEAGUE_ID}/lineup"
WAIVERS = f"/api/leagues/{LEAGUE_ID}/waivers"
MATCHUP = f"/api/leagues/{LEAGUE_ID}/matchup"
PLAYOFFS = f"/api/leagues/{LEAGUE_ID}/playoffs"
EXPOSURE = "/api/exposure"
ALERTS = "/api/alerts"

# An open bet on the made-up week 15's game of KC and DAL, which kicks off at 18:00 UTC.
ON_KC = bet(id=1, kickoff="2026-12-20T18:00:00+00:00", point=-3.5)

# The rival's lineup in week 15, from players nobody in the made-up league has: nobody at
# QB, two players with a past and a kicker without one.
RIVAL_STARTERS = ["0", "202", "201", "203", "206"]


def names(players: list[dict[str, Any]]) -> list[str]:
    return [item["player"]["name"] for item in players]


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_settings_say_whether_a_key_is_set_and_never_send_it(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path, odds_api_key="made-up-key"
    )

    response = make_client(make_engine(recorder, settings)).get("/api/settings")

    assert response.json() == {
        "version": __version__,
        "sleeper_username": "test_manager",
        "odds_api_key_set": True,
        "credits": [
            "Leagues, rosters and trending adds: Sleeper.",
            "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
        ],
    }
    assert "made-up-key" not in response.text


def test_overview_lists_every_league(client: TestClient) -> None:
    body = client.get("/api/overview").json()

    assert body["user"] == "Test Manager"
    assert (body["season"], body["week"]) == (2026, 15)
    assert body["generated"] == "2026-12-17T12:00:00Z"
    team, no_team = body["teams"]
    assert team["league"] == {
        "league_id": LEAGUE_ID,
        "name": "Synthetic League",
        "season": "2026",
        "team_name": "Synthetic Squad",
        "record": "8-5-1",
    }
    assert team["summary"] == "Projected points: 66.6. No changes to make."
    assert team["recommended_points"] == pytest.approx(66.55, abs=0.01)
    assert (team["changes"], team["coin_flips"]) == (0, 0)
    # The starter at FLEX is listed questionable.
    assert team["alerts"] == 1
    assert no_team == {
        "league": {
            "league_id": OTHER_LEAGUE_ID,
            "name": "Commissioner Only",
            "season": "2026",
            "team_name": None,
            "record": None,
        },
        "summary": None,
        "recommended_points": None,
        "changes": 0,
        "coin_flips": 0,
        "alerts": 0,
    }


def test_overview_counts_the_changes_to_make(recorder: Recorder, client: TestClient) -> None:
    # The flex slot is left empty, with a receiver on the bench who can fill it.
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]
    roster["settings"]["ties"] = 0

    team = client.get("/api/overview").json()["teams"][0]

    assert team["changes"] == 1
    assert team["league"]["record"] == "8-5"
    assert team["summary"].startswith("Projected points: ")
    assert "with these changes" in team["summary"]


def test_a_starter_who_only_changes_slot_is_not_counted_as_a_change(
    recorder: Recorder, client: TestClient
) -> None:
    # The quarterback slot is empty and the only passer starts at superflex. The receiver
    # on the bench fits the superflex and not the empty slot, so the passer moves up.
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["0", "102", "103", "106", "105"]
    roster["players"] = ["102", "103", "105", "106", "108"]

    lineup = client.get(LINEUP).json()["lineup"]
    team = client.get("/api/overview").json()["teams"][0]

    (change,) = lineup["changes"]
    assert change["text"].startswith(
        "Start Flex Option (WR, GB) [Questionable] at SUPER_FLEX, with nobody going out"
    )
    assert change["room"] == [
        "To make room, move Sam Signal from SUPER_FLEX to QB. He starts either way."
    ]
    passer, newcomer = lineup["calls"][0], lineup["calls"][4]
    assert (passer["player"]["name"], passer["changed"]) == ("Sam Signal", False)
    assert passer["reasons"][0] == (
        "Already in your lineup at SUPER_FLEX. He moves here to make room for Flex Option."
    )
    assert (newcomer["player"]["name"], newcomer["changed"]) == ("Flex Option", True)
    assert team["changes"] == 1


def test_the_service_uses_the_projection_source_in_the_settings(
    recorder: Recorder, tmp_path: Path, client: TestClient
) -> None:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path, projection_source="model"
    )

    body = make_client(make_engine(recorder, settings)).get(LINEUP).json()

    assert body["notes"][-2].startswith("Projections are from the usage model.")
    assert body["lineup"] != client.get(LINEUP).json()["lineup"]


def test_lineup_gives_each_call_with_its_confidence(client: TestClient) -> None:
    body = client.get(LINEUP).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["season"], body["week"]) == (2026, 15)
    lineup = body["lineup"]
    assert [call["slot"] for call in lineup["calls"]] == ["QB", "RB", "WR", "FLEX", "SUPER_FLEX"]
    quarterback = lineup["calls"][0]
    assert quarterback["player"]["name"] == "Quinn Backer"
    assert quarterback["player"]["game"] == "DAL"
    assert quarterback["player"]["kickoff"] == "2026-12-20T18:00:00Z"
    assert quarterback["alternative"]["name"] == "Tad Ender"
    assert quarterback["confidence"] > 0.99
    assert quarterback["confidence_text"] == ">99%"
    assert not quarterback["changed"]
    assert not quarterback["locked"]
    assert quarterback["reasons"][0].startswith("Projected for 18.2 points")
    assert lineup["calls"][1]["player"]["game"] == "@KC"
    assert lineup["calls"][1]["confidence"] is None
    assert lineup["calls"][1]["confidence_text"] == ""
    assert "Tad Ender" in names(lineup["bench"])
    assert body["notes"][0].startswith("Confidence is the probability")
    assert body["notes"][-2].startswith("Projections assume the player plays, and do not know")
    assert body["notes"][-1].startswith("Player statistics and schedules: nflverse")


def test_lineup_lists_the_changes_in_words(recorder: Recorder, client: TestClient) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]

    lineup = client.get(LINEUP).json()["lineup"]

    (change,) = lineup["changes"]
    assert change["text"].startswith("Start Flex Option (WR, GB) [Questionable] at FLEX")
    assert change["room"] == []
    flex = lineup["calls"][3]
    assert flex["changed"]
    assert flex["was"] is None
    assert lineup["gain"] == pytest.approx(lineup["recommended_points"] - lineup["current_points"])
    bench = {item["player"]["name"]: item for item in lineup["bench"]}
    assert bench["Tad Ender"]["instead_of"] is not None
    assert "to outscore" in bench["Tad Ender"]["verdict"]


def test_a_player_whose_game_has_started_is_locked(recorder: Recorder, client: TestClient) -> None:
    recorder.now = recorder.now.replace(day=20, hour=19)

    calls = client.get(LINEUP).json()["lineup"]["calls"]

    assert all(call["locked"] for call in calls)


def test_lineup_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/lineup").json()

    assert body["league"]["team_name"] is None
    assert body["lineup"] is None


def test_lineup_for_a_team_without_players(recorder: Recorder, client: TestClient) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)
    recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(roster_positions=[])
    ]

    body = client.get(LINEUP).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert body["lineup"] is None


def test_waivers_rank_the_targets_with_a_drop_and_a_bid(client: TestClient) -> None:
    body = client.get(WAIVERS).json()

    waivers = body["waivers"]
    assert waivers["heading"] == "Waiver targets for weeks 15 to 17"
    assert waivers["no_move"] is None
    assert waivers["keeper_note"] is None
    first, second = waivers["targets"][:2]
    assert first["player"]["name"] == "Wire Wonder"
    assert first["drop"]["name"] == "Tad Ender"
    assert first["gain"] > second["gain"] > 0
    assert first["chance_text"] == ">99%"
    assert not first["trending"]
    assert first["reasons"][0] == "Suggested bid: $25 of the $63 you have left."
    assert second["player"]["name"] == "Spare Back"
    assert second["trending"]
    watched = {item["player"]["name"]: item["note"] for item in waivers["watched"]}
    assert watched["Sore Catcher"].startswith("900 adds in the last 24 hours.")
    # Sleeper asks for the credit wherever its trending data is shown.
    assert "Trending adds: Sleeper." in body["notes"]
    # The command line's notes, word for word, then the credit for the statistics.
    assert body["notes"] == [*waiver_report.FOOTNOTES, ATTRIBUTION]


def test_waivers_with_no_move_worth_making(recorder: Recorder, client: TestClient) -> None:
    routes = recorder.sleeper.routes
    routes["/players/nfl"] = {
        player_id: player
        for player_id, player in routes["/players/nfl"].items()
        if not player_id.startswith("20")
    }

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"] == []
    assert waivers["no_move"] == "No move this week: nobody available clearly beats your bench."


def test_waivers_for_a_team_without_players_say_why_there_are_none(
    recorder: Recorder, client: TestClient
) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"] == []
    assert waivers["watched"] == []
    assert waivers["no_move"].startswith("This team has no players, so no pickup is suggested.")


def test_waivers_warn_about_drops_in_a_keeper_league(
    recorder: Recorder, client: TestClient
) -> None:
    keeper = league_json(settings={"type": 2, "waiver_type": 2, "waiver_budget": 100})
    recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [keeper]

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"]
    assert waivers["keeper_note"].startswith("This is a keeper or dynasty league.")


def test_waivers_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/waivers").json()

    assert body["waivers"] is None
    assert "Trending adds: Sleeper." in body["notes"]


def with_rival(recorder: Recorder) -> None:
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS[1:],
        "players_points": {},
    }


def test_matchup_gives_the_chance_to_win_and_both_lineups(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)

    body = client.get(MATCHUP).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["season"], body["week"]) == (2026, 15)
    assert body["skipped"] is None
    matchup = body["matchup"]
    assert matchup["opponent"] == "Rival Manager"
    assert (
        matchup["headline"][0]
        == f"Chance to win: {matchup['chance_text']} with your lineup as set."
    )
    # The made-up players' results barely vary, so their spreads are small and a lead is safe.
    assert 0.5 < matchup["chance"] <= 1
    assert (matchup["recommended_chance"], matchup["recommended_chance_text"]) == (None, "")
    assert matchup["changes"] == []
    assert matchup["risk"] == [matchup_report.BEST_ALREADY]
    mine, theirs = matchup["mine"], matchup["theirs"]
    assert (mine["title"], theirs["title"]) == (
        "Your starters as set",
        "Starters for Rival Manager",
    )
    assert [starter["slot"] for starter in mine["starters"]] == [
        "QB",
        "RB",
        "WR",
        "FLEX",
        "SUPER_FLEX",
    ]
    assert mine["points"] == pytest.approx(sum(starter["points"] for starter in mine["starters"]))
    quarterback = mine["starters"][0]
    assert quarterback["player"]["name"] == "Quinn Backer"
    assert quarterback["spread"] > 0
    assert quarterback["label"] == ""
    empty, *_, kicker = theirs["starters"]
    assert empty == {"slot": "QB", "player": None, "points": 0.0, "spread": None, "label": ""}
    assert kicker["player"]["name"] == "Kick Booter"
    assert (kicker["points"], kicker["spread"], kicker["label"]) == (0.0, None, "no projection")
    assert matchup["cautions"] == [
        (
            "Rival Manager starts 1 slot that will not score as it stands, so they may still "
            "change their lineup."
        ),
        "No projection, so each counts as 0: Kick Booter (K, KC).",
    ]
    # The command line's notes, word for word.
    assert body["notes"][: len(matchup_report.NOTES)] == list(matchup_report.NOTES)
    assert body["notes"][-2].startswith("Projections assume the player plays")
    assert body["notes"][-1] == ATTRIBUTION


def test_matchup_with_the_start_sit_changes(recorder: Recorder, client: TestClient) -> None:
    with_rival(recorder)
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]

    matchup = client.get(MATCHUP).json()["matchup"]

    (change,) = matchup["changes"]
    assert change["text"].startswith("Start Flex Option (WR, GB) [Questionable] at FLEX")
    # Both round to certain here: the made-up players' spreads are small.
    assert matchup["recommended_chance"] >= matchup["chance"]
    assert matchup["recommended_chance_text"].endswith("%")
    assert matchup["headline"][0].endswith(
        f"{matchup['recommended_chance_text']} with the start/sit changes."
    )
    assert matchup["mine"]["starters"][3] == {
        "slot": "FLEX",
        "player": None,
        "points": 0.0,
        "spread": None,
        "label": "",
    }


def in_a_two_week_final(recorder: Recorder, week_16: list[dict[str, Any]]) -> None:
    """The made-up league in a final over weeks 15 and 16, with Sleeper's games for week 16."""
    routes = recorder.sleeper.routes
    final = league_json(settings={"playoff_week_start": 15, "playoff_round_type": TWO_WEEK_FINAL})
    routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [final]
    routes[f"/league/{LEAGUE_ID}"] = final
    routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "p": 1}]
    routes[f"/league/{LEAGUE_ID}/matchups/16"] = week_16


def test_matchup_in_a_two_week_round_is_for_the_round(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"])

    matchup = client.get(MATCHUP).json()["matchup"]

    assert matchup["headline"][0] == (
        f"Chance to win the round of weeks 15 and 16: {matchup['chance_text']} with your lineup "
        "as set."
    )
    assert matchup["headline"][1].startswith("Projected score in week 15: ")
    assert matchup["headline"][2].startswith(
        "Projected score in week 16, with the lineup the start/sit engine would set"
    )
    assert matchup_report.ROUND in matchup["cautions"]


def test_matchup_in_a_round_sleeper_does_not_pair_says_so(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, [])

    matchup = client.get(MATCHUP).json()["matchup"]

    assert matchup["headline"][0].startswith("Chance to win: ")
    assert matchup["cautions"][-1] == (
        "This playoff round lasts two weeks, but Sleeper does not pair the same two teams in "
        "week 16, so the chance is for this week alone."
    )


def test_matchup_says_why_there_is_no_chance_to_win(client: TestClient) -> None:
    # The made-up rival has no players at all.
    body = client.get(MATCHUP).json()

    assert body["matchup"] is None
    assert body["skipped"] == matchup_report.NO_STARTERS
    assert body["notes"][-1] == ATTRIBUTION


def test_matchup_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/matchup").json()

    assert body["league"]["team_name"] is None
    assert (body["matchup"], body["skipped"]) == (None, matchup_report.NO_TEAM)


def with_final(recorder: Recorder) -> None:
    """The made-up league's two teams in its final, this week."""
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [
        {"r": 1, "m": 1, "t1": 1, "t2": 2, "w": None, "l": None}
    ]


def test_playoffs_gives_the_chance_to_win_the_title(recorder: Recorder, client: TestClient) -> None:
    with_rival(recorder)
    with_final(recorder)

    body = client.get(PLAYOFFS).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["season"], body["week"]) == (2026, 15)
    assert body["skipped"] is None
    playoffs = body["playoffs"]
    # The final is this week's matchup, so the chance to win the title is the chance to win it.
    chance = client.get(MATCHUP).json()["matchup"]["chance_text"]
    assert playoffs["headline"] == [
        f"Chance to win the title: {chance}. {playoffs_report.IN_FINAL}",
        f"Next: the final, in week 15, against Rival Manager. Chance to win it: {chance}.",
    ]
    assert playoffs["table_lead"] == playoffs_report.TABLE_LEAD
    assert playoffs["table"]["header"] == ["Team", "Final", "Title"]
    mine, theirs = playoffs["table"]["rows"]
    assert mine == ["Synthetic Squad (you)", "100%", chance]
    assert theirs[:2] == ["Rival Manager", "100%"]
    assert playoffs["cautions"] == []
    # The command line's notes, word for word.
    assert body["notes"][: len(playoffs_report.NOTES)] == list(playoffs_report.NOTES)
    assert body["notes"][-1] == ATTRIBUTION


def before_the_playoffs(recorder: Recorder, **settings: int) -> None:
    """This week is the made-up league's last of the regular season."""
    for league in recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]:
        league["settings"] = league["settings"] | {"playoff_week_start": 16} | settings


def test_playoffs_before_they_start_give_the_chance_to_make_them(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    with_final(recorder)
    # Both made-up teams make the two places, whatever happens this week.
    before_the_playoffs(recorder, playoff_teams=2)

    body = client.get(PLAYOFFS).json()

    race = body["race"]
    assert race["headline"] == [
        "Chance to make the playoffs: 100%.",
        "2 of 2 teams make it, after the games of week 15.",
    ]
    assert race["table_lead"] == playoffs_report.RACE_LEAD
    assert race["table"]["header"] == ["Team", "Record", "Points", "Playoffs"]
    assert race["table"]["rows"] == [
        ["Synthetic Squad (you)", "8-5-1", "1450.62", "100%"],
        ["Rival Manager", "8-5-1", "1450.62", "100%"],
    ]
    assert body["race_skipped"] is None
    assert body["playoffs"]["cautions"][0].startswith("The playoffs start in week 16.")
    assert body["notes"][: len(playoffs_report.NOTES)] == list(playoffs_report.NOTES)


def test_playoffs_say_why_there_is_no_chance_to_make_them(
    recorder: Recorder, client: TestClient
) -> None:
    with_final(recorder)
    before_the_playoffs(recorder)

    body = client.get(PLAYOFFS).json()

    assert (body["race"], body["race_skipped"]) == (None, playoffs_report.RACE_NO_SPOTS)
    assert body["playoffs"] is not None


def test_playoffs_say_why_there_is_no_chance_to_give(
    recorder: Recorder, client: TestClient
) -> None:
    # Sleeper answers null for a league without a bracket yet.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = None

    body = client.get(PLAYOFFS).json()

    assert (body["playoffs"], body["skipped"]) == (None, playoffs_report.NO_BRACKET)
    assert body["notes"][-1] == ATTRIBUTION


def test_playoffs_say_why_a_re_seeded_bracket_has_no_chance_to_give(
    recorder: Recorder, client: TestClient
) -> None:
    for league in recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]:
        league["settings"] = league["settings"] | {"playoff_seed_type": RESEEDED}
    # Six teams over three rounds, with byes for the first two seeds.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6},
        {"r": 1, "m": 2, "t1": 4, "t2": 5},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
        {"r": 3, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
    ]

    body = client.get(PLAYOFFS).json()

    assert (body["playoffs"], body["skipped"]) == (None, playoffs_report.RESEEDS)


def test_playoffs_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/playoffs").json()

    assert body["league"]["team_name"] is None
    assert (body["playoffs"], body["skipped"]) == (None, playoffs_report.NO_TEAM)


def test_playoffs_are_always_from_this_week(recorder: Recorder, client: TestClient) -> None:
    with_final(recorder)

    response = client.get(f"{PLAYOFFS}?refresh=true&week=14")

    assert response.status_code == 200
    assert response.json()["week"] == 15
    assert recorder.refreshes == [True]


def test_alerts_list_what_needs_fixing_in_every_league(client: TestClient) -> None:
    body = client.get(ALERTS).json()

    assert (body["season"], body["week"], body["current_week"]) == (2026, 15, 15)
    assert body["generated"] == "2026-12-17T12:00:00Z"
    assert body["heading"] == "Lineup alerts for week 15 of 2026: 1 to look at"
    team, no_team = body["teams"]
    assert team["league"]["team_name"] == "Synthetic Squad"
    assert team["remark"] is None
    assert team["alerts"] == [
        {
            "slot": "FLEX",
            "certain": False,
            "message": (
                "Flex Option is listed Questionable: check that he is active before kickoff. "
                "His game kicks off Sun Dec 20, 6:00 PM UTC."
            ),
            "remedy": "If he sits, you could start: Tad Ender (TE, DET), Last Man (WR, DAL).",
        }
    ]
    assert no_team["league"]["league_id"] == OTHER_LEAGUE_ID
    assert (no_team["alerts"], no_team["remark"]) == ([], alerts.NO_TEAM)
    # The command line's notes, word for word after the age of the injury statuses.
    first, *rest = body["notes"]
    assert first.startswith("Injury statuses come from Sleeper's player list")
    assert rest == [
        "A starter whose game has kicked off is locked, so he is not checked.",
        alerts.WHICH_ONE,
        ATTRIBUTION,
    ]


def test_an_empty_slot_names_the_bench_players_who_could_fill_it(
    recorder: Recorder, client: TestClient
) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]

    (alert,) = client.get(ALERTS).json()["teams"][0]["alerts"]

    assert alert == {
        "slot": "FLEX",
        "certain": True,
        "message": "Nobody starts here.",
        "remedy": (
            "You could start: Tad Ender (TE, DET), Flex Option (WR, GB) [Questionable], "
            "Last Man (WR, DAL)."
        ),
    }


def test_alerts_say_when_nothing_needs_fixing(recorder: Recorder, client: TestClient) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "109", "105"]

    body = client.get(ALERTS).json()
    team = body["teams"][0]

    assert body["heading"] == "Lineup alerts for week 15 of 2026: none"
    assert (team["alerts"], team["remark"]) == ([], alerts.NOTHING_TO_FIX)
    assert alerts.WHICH_ONE not in body["notes"]
    assert client.get("/api/overview").json()["teams"][0]["alerts"] == 0


def test_alerts_once_every_game_has_kicked_off(recorder: Recorder, client: TestClient) -> None:
    recorder.now = NOW + timedelta(days=5)

    body = client.get(ALERTS).json()

    assert body["teams"][0]["remark"] == alerts.LOCKED
    assert client.get("/api/overview").json()["teams"][0]["alerts"] == 0


def test_alerts_for_another_week_and_afresh(recorder: Recorder, client: TestClient) -> None:
    without_games(recorder, 16)

    body = client.get(ALERTS, params={"week": 16, "refresh": "true"}).json()

    assert body["week"] == 16
    assert body["heading"].startswith("Lineup alerts for week 16 of 2026: ")
    assert recorder.refreshes[-1] is True
    assert client.get(ALERTS, params={"week": 19}).status_code == 422


def item(text: str, *children: dict[str, Any]) -> dict[str, Any]:
    return {"text": text, "items": list(children)}


def test_exposure_lists_each_game_with_the_starters_and_bets_on_it(
    recorder: Recorder, client: TestClient, tmp_path: Path
) -> None:
    with_rival(recorder)
    write_log(make_settings(tmp_path).bets_file, [ON_KC])

    body = client.get(EXPOSURE).json()

    assert (body["season"], body["week"], body["current_week"]) == (2026, 15, 15)
    assert body["heading"].startswith("Exposure in week 15 of 2026: what rides on each game")
    assert body["remarks"] == ["Open bets: 1, with $20.00 of your own money on them."]
    games, left_out = body["sections"]
    assert games["title"] == exposure_report.GAMES
    first, *_ = games["items"]
    # The made-up rival starts a kicker, who has no projection.
    assert first == item(
        "DAL at KC, Sun Dec 20, 6:00 PM UTC",
        item(
            "For you: 23.1 points to come",
            item("Quinn Backer (QB, KC): 18.2 in Synthetic League"),
            item("Rush Carrier (RB, DAL): 5.0 in Synthetic League"),
        ),
        item(
            "Against you: 0.0 points to come",
            item("Kick Booter (K, KC): no projection in Synthetic League"),
        ),
        item(
            "Open bets: $20.00 of your own money, to win $18.18",
            item("#1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00"),
        ),
    )
    assert left_out == {
        "title": exposure_report.LEFT_OUT,
        "items": [item("Commissioner Only: You have no team in this league.")],
    }
    assert body["notes"][: len(exposure_report.NOTES)] == list(exposure_report.NOTES)
    assert body["notes"][-1] == HELPLINE


def test_exposure_leaves_the_bets_out_when_the_betting_pages_are_off(
    recorder: Recorder, tmp_path: Path
) -> None:
    with_rival(recorder)
    settings = make_settings(tmp_path)
    write_log(settings.bets_file, [ON_KC])
    client = make_client(make_engine(recorder, settings), betting=False)

    body = client.get(EXPOSURE).json()

    assert body["remarks"] == [BETS_OFF]
    assert "Open bets" not in str(body["sections"])
    assert HELPLINE not in body["notes"]


def test_exposure_without_a_bet_log_says_no_bet_is_open(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)

    body = client.get(EXPOSURE).json()

    assert body["remarks"] == [exposure_report.NO_BETS]


def test_exposure_refuses_a_bet_log_it_cannot_read(recorder: Recorder, tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n")
    client = make_client(make_engine(recorder, settings))

    response = client.get(EXPOSURE)

    assert response.status_code >= 400
    assert "bet log" in response.json()["detail"]


def test_an_unknown_league_is_not_found(client: TestClient) -> None:
    response = client.get("/api/leagues/123/lineup")

    assert response.status_code == 404
    assert response.json() == {"detail": "Test Manager has no league with that id in 2026."}


def test_a_week_without_games_is_not_found(client: TestClient) -> None:
    response = client.get("/api/overview", params={"week": 18})

    assert response.status_code == 404
    assert response.json() == {
        "detail": "The schedule has no regular-season games in week 18 of 2026."
    }


@pytest.mark.parametrize("path", ["/api/overview", ALERTS, LINEUP, WAIVERS, MATCHUP, EXPOSURE])
def test_a_week_that_is_over_is_not_found(client: TestClient, path: str) -> None:
    """Each lineup is read as it is set now, so a week before this one is not shown."""
    response = client.get(path, params={"week": 14})

    assert response.status_code == 404
    assert response.json() == {
        "detail": (
            "Week 14 of 2026 is over. Each lineup is read as it is set now, so only week 15 "
            "and later can be looked at. `sports-tools review --week 14` grades the lineup "
            "you set in week 14."
        ),
        # The page links to the week's review, in the engine's words.
        "review": {"season": 2026, "week": 14, "text": "Review the lineup you set in week 14"},
    }


@pytest.mark.parametrize("week", ["0", "19", "next"])
def test_a_week_that_cannot_be_one_is_refused(client: TestClient, week: str) -> None:
    assert client.get("/api/overview", params={"week": week}).status_code == 422


def without_games(recorder: Recorder, week: int) -> None:
    """A week Sleeper lists no matchups for yet, as it answers for one far ahead."""
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = []


def test_the_week_can_be_chosen(recorder: Recorder, client: TestClient) -> None:
    without_games(recorder, 17)

    assert client.get("/api/overview", params={"week": 17}).json()["week"] == 17


@pytest.mark.parametrize("path", ["/api/overview", ALERTS, LINEUP, WAIVERS, MATCHUP, EXPOSURE])
def test_every_weekly_page_lists_the_weeks_to_pick_from(
    recorder: Recorder, client: TestClient, path: str
) -> None:
    """The week picker offers this week and the later ones with games, and marks this one."""
    # Sleeper answers an empty list for a week whose matchups are not set yet.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []

    body = client.get(path, params={"week": 16}).json()

    assert body["week"] == 16
    assert body["current_week"] == 15
    # The made-up schedule has games in weeks 1 to 17 and none in week 18. The weeks
    # before week 15 are over.
    assert body["weeks"] == [15, 16, 17]


def test_refresh_reads_sleeper_again(recorder: Recorder, client: TestClient) -> None:
    client.get("/api/overview")
    client.get("/api/overview", params={"refresh": "true"})

    assert recorder.refreshes == [False, True]


def test_no_username_says_how_to_set_one(recorder: Recorder, tmp_path: Path) -> None:
    client = make_client(make_engine(recorder, make_settings(tmp_path, username=None)))

    response = client.get("/api/overview")

    assert response.status_code == 503
    assert response.json()["detail"].startswith("No Sleeper username is set.")
    assert recorder.refreshes == []


def test_a_failure_at_sleeper_is_a_bad_gateway(recorder: Recorder, client: TestClient) -> None:
    recorder.sleeper.failures = [httpx.Response(400, text="Bad Request")]

    response = client.get("/api/overview")

    assert response.status_code == 502
    assert response.json() == {"detail": "Sleeper answered HTTP 400 for /user/test_manager"}


def test_a_failure_to_load_the_results_is_a_bad_gateway(recorder: Recorder, tmp_path: Path) -> None:
    def fail(seasons: list[int]) -> Dataset:
        raise NflverseError("Could not load the nflverse data: offline")

    engine = Engine(make_settings(tmp_path), clients=recorder.clients, datasets=fail)

    response = make_client(engine).get("/api/overview")

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not load the nflverse data: offline"}


@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_an_unknown_address_under_api_answers_in_json(client: TestClient, method: str) -> None:
    response = client.request(method, "/api/no-such-report")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}


def test_answers_are_never_stored_and_load_nothing_from_elsewhere(client: TestClient) -> None:
    headers = client.get("/api/overview").headers

    assert headers["cache-control"] == "no-store"
    assert headers["content-security-policy"].startswith("default-src 'self'")
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"


def test_a_request_for_another_host_is_refused(engine: Engine) -> None:
    """A page elsewhere cannot point a name of its own at the service and read it."""
    elsewhere = TestClient(create_app(engine), base_url="http://leagues.example")

    response = elsewhere.get("/api/overview")

    assert response.status_code == 400


def test_every_host_can_be_allowed(engine: Engine) -> None:
    app = create_app(engine, allowed_hosts=["*"])

    assert TestClient(app, base_url="http://192.0.2.10:8000").get("/api/health").is_success


def test_the_notice_says_whose_project_this_is_and_where_to_get_help(client: TestClient) -> None:
    lines = client.get("/api/notice").json()["lines"]

    text = " ".join(lines)
    assert "personal project" in text
    for name in ("Sleeper", "FanDuel", "DraftKings", "the NFL", "nflverse"):
        assert name in text
    assert "not affiliated" in text
    assert "nothing in it is betting advice" in text
    assert "aged 21 and over" in text
    assert "1-800-GAMBLER" in text


def test_the_notice_is_the_one_at_the_top_of_the_readme(client: TestClient) -> None:
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())

    for line in client.get("/api/notice").json()["lines"]:
        assert line in readme


def test_the_notice_is_served_when_the_betting_pages_are_off(
    recorder: Recorder, tmp_path: Path
) -> None:
    client = make_client(make_engine(recorder, make_settings(tmp_path)), betting=False)

    assert client.get("/api/notice").status_code == 200


def test_the_openapi_description_lists_the_reports(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]

    assert set(paths) == {
        "/api/health",
        "/api/settings",
        "/api/notice",
        "/api/overview",
        "/api/alerts",
        "/api/review",
        "/api/review/draft",
        "/api/review/trades",
        "/api/review/waivers",
        "/api/leagues/{league_id}/lineup",
        "/api/leagues/{league_id}/waivers",
        "/api/leagues/{league_id}/matchup",
        "/api/leagues/{league_id}/playoffs",
        "/api/exposure",
        "/api/promos",
        "/api/promos/prices",
        "/api/smart-bets",
        "/api/smart-bets/prices",
        "/api/bets",
        "/api/bets/bankroll",
        "/api/bets/summary",
        "/api/backtest",
        "/api/backtest/run",
    }
    assert client.get("/docs").status_code == 404


def test_without_a_built_web_app_the_front_page_says_how_to_build_it(
    engine: Engine, tmp_path: Path
) -> None:
    for web_dir in (None, tmp_path / "missing"):
        response = make_client(engine, web_dir).get("/")

        assert response.status_code == 200
        assert "npm --prefix web run build" in response.text
        assert "cache-control" not in response.headers


def test_the_built_web_app_is_served(engine: Engine, tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Made-up app</title>")
    (tmp_path / "assets" / "app.js").write_text("export {};")
    client = make_client(engine, tmp_path)

    front = client.get("/")

    assert "Made-up app" in front.text
    assert front.headers["content-security-policy"].startswith("default-src 'self'")
    assert client.get("/assets/app.js").text == "export {};"
    assert client.get("/missing.js").status_code == 404
    # The reports still answer beside the files.
    assert client.get("/api/health").json()["status"] == "ok"
