"""The reviews of the draft, the trades and the waiver moves, run on made-up seasons.

Nothing here reads nflverse or a real league.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.review import draft_report, trade_report, waiver_report
from sports_tools.review.draft_review import UNFINISHED
from sports_tools.review.season import NO_TEAM
from tests.api.builders import (
    Recorder,
    ReviewRecorder,
    leagues_from,
    leagues_path,
    make_client,
    make_engine,
    make_settings,
)
from tests.fakes import FakeSleeper, league_json, standard_dataset
from tests.review.builders import DRAFT_ID, draft_sleeper, set_draft, traded_picks_json
from tests.review.trade_builders import trade_sleeper, transactions_path
from tests.review.waiver_builders import claim_json, waiver_moves_dataset, waiver_moves_sleeper
from tests.waivers.builders import waiver_dataset

DRAFT = "/api/review/draft"
TRADES = "/api/review/trades"
WAIVERS = "/api/review/waivers"
NOTHING_FINISHED = "No week of 2026 is finished yet, so there is nothing to review."


def serve(recorder: Recorder, tmp_path: Path, **settings: Any) -> TestClient:
    return make_client(make_engine(recorder, make_settings(tmp_path, **settings)))


def printed(
    kind: str,
    sleeper: FakeSleeper,
    dataset: Dataset,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> str:
    """What `sports-tools review <kind>` prints for the same leagues and results."""
    settings = Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cli")
    main(["review", kind], settings=settings, client=sleeper.client(), dataset=dataset)
    return capsys.readouterr().out


def says_what_the_command_says(body: dict[str, Any], out: str) -> None:
    """Every line of the page is a line the command printed, and every row one of its rows."""
    lines = [body["title"], body["graded"], *body["notes"]]
    rows: list[list[str]] = []
    for team in body["teams"]:
        assert f"{team['league']['name']} (" in out
        lines += [*team["summary"], *team["closing"]]
        lines += [team["skipped"]] if team["skipped"] else []
        for section in team["sections"]:
            lines += [section["heading"], *section["lines"], *section["after"]]
            for table in section["tables"]:
                lines += [words for words in (table["title"], table["note"]) if words]
                rows += [table["header"], *table["rows"]]
    for line in lines:
        assert f"{line}\n" in out
    squeezed = out.replace(" ", "")
    for row in rows:
        assert "".join(row).replace(" ", "") in squeezed


def test_the_draft_review_grades_each_pick(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(draft_sleeper())
    sleeper.routes[f"/draft/{DRAFT_ID}/picks"] = traded_picks_json()

    body = serve(Recorder(sleeper), tmp_path).get(DRAFT).json()

    assert (body["season"], body["seasons"], body["message"]) == (2026, [2026], None)
    assert body["title"] == "Review of your teams' picks in the 2026 drafts"
    assert body["graded"] == "Graded on weeks 1 to 14."
    assert body["notes"] == [*draft_report.NOTES, ATTRIBUTION]
    team, other = body["teams"]
    assert team["league"]["team_name"] == "Synthetic Squad"
    assert (team["skipped"], team["summary"], team["closing"]) == (None, [], [])
    [draft] = team["sections"]
    assert draft["heading"] == "A snake draft of 5 rounds and 2 teams."
    assert draft["lines"][0].startswith("Your team made 5 picks.")
    assert draft["after"] == []
    picks, away = draft["tables"]
    assert picks["title"] is None
    assert picks["header"] == list(draft_report.PICK_COLUMNS)
    assert picks["rows"][2:4] == [
        ["3.01", "Rush Carrier (RB)", "70.00", "14", "", "", "Spare Back 126.00, picked 4.01"],
        ["3.02*", "Wire Wonder (WR)", "266.00", "14", "189.00", "+77.00", "nobody scored more"],
    ]
    assert picks["note"] == draft_report.TRADED_FOR_NOTE
    assert away == {
        "title": draft_report.TRADED_AWAY_TITLE,
        "header": list(draft_report.PICK_COLUMNS),
        "rows": [
            ["5.01", "Last Man (WR)", "28.00", "14", "249.67", "-221.67", "nobody scored more"]
        ],
        "note": None,
    }
    assert other["skipped"] == NO_TEAM
    assert other["sections"] == []
    says_what_the_command_says(body, printed("draft", sleeper, waiver_dataset(), tmp_path, capsys))


def test_a_keeper_league_s_draft_says_what_it_leaves_out(tmp_path: Path) -> None:
    sleeper = leagues_from(draft_sleeper())
    dynasty = league_json(settings={"type": 2}, previous_league_id="800000000000000009")
    sleeper.routes[leagues_path(2026)] = [dynasty]

    body = serve(Recorder(sleeper), tmp_path).get(DRAFT).json()

    [team] = body["teams"]
    assert draft_report.CARRIED_OVER_NOTE in team["sections"][0]["lines"]
    assert team["closing"] == [draft_report.KEEPER_NOTE]


def test_a_draft_that_is_not_reviewed_says_why(tmp_path: Path) -> None:
    sleeper = leagues_from(draft_sleeper())
    set_draft(sleeper, status="drafting")

    body = serve(Recorder(sleeper), tmp_path).get(DRAFT).json()

    [draft] = body["teams"][0]["sections"]
    assert draft == {
        "heading": "A snake draft of 5 rounds and 2 teams.",
        "lines": [UNFINISHED],
        "tables": [],
        "after": [],
    }


def test_the_trades_review_grades_each_trade(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(trade_sleeper())

    body = serve(Recorder(sleeper), tmp_path).get(TRADES).json()

    assert body["title"] == "Review of your teams' trades in 2026"
    assert body["notes"] == [*trade_report.NOTES, ATTRIBUTION]
    team, other = body["teams"]
    [summary] = team["summary"]
    assert summary.startswith("Your team made 2 trades.")
    first, second = team["sections"]
    assert first["heading"] == "Week 1 trade with Rival Manager, graded on weeks 1 to 14."
    assert first["lines"][0].startswith("You got 24.00 points in your lineup from it")
    header = list(trade_report.PLAYER_COLUMNS)
    assert first["tables"] == [
        {
            "title": "You got",
            "header": header,
            "rows": [["Wire Wonder (WR)", "24.00", "2 of 14", "266.00"]],
            "note": None,
        },
        {
            "title": "You gave up",
            "header": header,
            "rows": [["Last Man (WR)", "28.00", "14 of 14", "28.00"]],
            "note": None,
        },
    ]
    assert first["after"] == [
        (
            "Wire Wonder was taken with Rival Manager's 2026 round 3 pick, and Last Man with your "
            "2026 round 5 pick."
        )
    ]
    assert second["after"] == [
        "To make room you released Hurt Runner (RB), who scored 0.00 since.",
        "You also got Rival Manager's 2027 round 2 pick, not valued here.",
        "You sent $10 of waiver budget to Rival Manager.",
    ]
    assert team["closing"] == []
    assert (other["skipped"], other["summary"], other["sections"]) == (NO_TEAM, [], [])
    says_what_the_command_says(body, printed("trades", sleeper, waiver_dataset(), tmp_path, capsys))


def test_the_waivers_review_grades_each_move(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(waiver_moves_sleeper())

    body = serve(ReviewRecorder(sleeper, waiver_moves_dataset()), tmp_path).get(WAIVERS).json()

    title = "Review of your teams' waiver claims and free-agent moves in 2026"
    assert body["title"] == title
    assert body["notes"] == [*waiver_report.NOTES, ATTRIBUTION]
    team, other = body["teams"]
    assert len(team["summary"]) == 3
    claim, move, failed = team["sections"]
    assert claim["heading"] == "Week 3 waiver claim for $15, graded on weeks 3 to 14."
    assert claim["tables"] == [
        {
            "title": None,
            "header": list(waiver_report.PICKUP_COLUMNS),
            "rows": [["Deep Reserve (TE)", "14.00", "4 of 12", "42.00", "nobody scored more"]],
            "note": None,
        }
    ]
    assert claim["after"] == ["You dropped Hurt Runner (RB), who scored 0.00 since."]
    assert move["tables"][0]["rows"] == [
        ["Spare Back (RB)", "72.00", "8 of 9", "81.00", "Hot Hand 126.00"]
    ]
    assert move["after"] == []
    assert failed["heading"].startswith("Week 9 waiver claim for $30 that failed.")
    assert failed["lines"] == [
        "Sore Catcher (WR) scored 144.00 since.",
        "You would have dropped Flex Option (WR), who scored 63.00 since.",
    ]
    assert (failed["tables"], failed["after"]) == ([], [])
    assert other["skipped"] == NO_TEAM
    out = printed("waivers", sleeper, waiver_moves_dataset(), tmp_path, capsys)
    says_what_the_command_says(body, out)


def test_a_move_that_only_drops_a_player_has_no_table(tmp_path: Path) -> None:
    sleeper = leagues_from(waiver_moves_sleeper())
    sleeper.routes[transactions_path(3)] = [claim_json(adds=None)]
    sleeper.routes[transactions_path(6)] = []
    sleeper.routes[transactions_path(9)] = []

    body = serve(ReviewRecorder(sleeper, waiver_moves_dataset()), tmp_path).get(WAIVERS).json()

    [drop] = body["teams"][0]["sections"]
    assert drop["tables"] == []
    assert drop["after"] == ["You dropped Hurt Runner (RB), who scored 0.00 since."]


@pytest.mark.parametrize("path", [DRAFT, TRADES, WAIVERS])
def test_a_review_says_when_no_week_is_finished(path: str, tmp_path: Path) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)
    recorder = ReviewRecorder(
        leagues_from(trade_sleeper()), Dataset(standard.logs, standard.positions, unplayed)
    )

    body = serve(recorder, tmp_path).get(path).json()

    assert body["message"] == NOTHING_FINISHED
    assert (body["title"], body["graded"], body["teams"]) == ("", "", [])
    assert body["seasons"] == [2026]


@pytest.mark.parametrize("path", [DRAFT, TRADES, WAIVERS])
def test_a_review_takes_another_season(path: str, tmp_path: Path) -> None:
    sleeper = leagues_from(trade_sleeper(), 2025)
    sleeper.routes[leagues_path(2025)] = [league_json(season="2025")]
    recorder = Recorder(sleeper)
    client = serve(recorder, tmp_path)

    body = client.get(path, params={"season": 2025, "refresh": True}).json()

    assert (body["season"], body["seasons"]) == (2025, [2026, 2025])
    assert recorder.seasons == [[2024, 2025]]
    assert recorder.refreshes == [True]
    missing = client.get(path, params={"season": 2019})
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Test Manager has no NFL leagues in 2019."}


@pytest.mark.parametrize("path", [DRAFT, TRADES, WAIVERS])
def test_a_review_needs_a_sleeper_username(path: str, tmp_path: Path) -> None:
    client = serve(Recorder(leagues_from(trade_sleeper())), tmp_path, username=None)

    response = client.get(path)

    assert response.status_code == 503
    assert response.json()["detail"].startswith("No Sleeper username is set.")


@pytest.mark.parametrize("season", ["1899", "2201", "next"])
def test_a_review_refuses_a_season_it_cannot_read(season: str, tmp_path: Path) -> None:
    client = serve(Recorder(leagues_from(trade_sleeper())), tmp_path)

    assert client.get(TRADES, params={"season": season}).status_code == 422
