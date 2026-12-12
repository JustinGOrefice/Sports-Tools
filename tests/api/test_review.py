"""The review page, run on made-up weeks. Nothing here reads nflverse or a real league."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.review.report import NOTES, TABLE_HEADER
from sports_tools.review.season import NO_TEAM
from tests.api.builders import Recorder, make_client, make_engine, make_settings
from tests.fakes import USER_ID, league_json, standard_dataset
from tests.review.builders import review_dataset, review_sleeper

REVIEW = "/api/review"
SOURCE = "Projections: the baseline, an average of each player's recent games."


def leagues_path(season: int) -> str:
    return f"/user/{USER_ID}/leagues/nfl/{season}"


class Reviewed(Recorder):
    """Hands the engine the made-up season whose weeks the test manager set lineups in."""

    dataset: Dataset | None = None

    def datasets(self, seasons: list[int]) -> Dataset:
        self.seasons.append(seasons)
        return self.dataset or review_dataset()


@pytest.fixture
def recorder() -> Reviewed:
    """The made-up league of the review command's tests, with no leagues before 2026."""
    sleeper = review_sleeper()
    for season in range(2017, 2026):
        sleeper.routes[leagues_path(season)] = []
    return Reviewed(sleeper)


def test_the_review_grades_every_finished_week(client: TestClient) -> None:
    body = client.get(REVIEW).json()

    assert (body["season"], body["seasons"], body["week"]) == (2026, [2026], None)
    assert body["finished"] == list(range(1, 15))
    assert body["title"] == "Review of the lineups you set in weeks 1 to 14 of 2026"
    assert body["source"] == SOURCE
    assert body["message"] is None
    assert body["notes"] == [*NOTES, ATTRIBUTION]
    team, other = body["teams"]
    assert team["league"]["team_name"] == "Synthetic Squad"
    assert team["skipped"] is None
    weeks, best, tool, record = team["summary"]
    assert weeks == {"text": "3 weeks reviewed, from week 5 to week 14.", "items": []}
    assert best["text"].startswith("Your lineups scored 193.58 points.")
    # Where the tool's difference comes from is under the line that leads into it.
    assert tool["text"].endswith("That difference is made of:")
    assert [item["text"][:6] for item in tool["items"]] == ["-3.50 ", "+6.00 "]
    assert record["text"].startswith("Record: 1-1 as played.")
    assert team["table"] == {
        "header": list(TABLE_HEADER),
        "rows": [
            ["5", "59.00", "71.60", "12.60", "67.50", "+8.50", "Lost 59.00 to 60.00"],
            ["13", "67.42", "67.42", "0.00", "67.42", "+0.00", "Won 67.42 to 50.00"],
            ["14", "67.16", "73.16", "6.00", "61.16", "-6.00", ""],
        ],
    }
    five, thirteen, fourteen = team["weeks"]
    assert five == item(
        "Week 5",
        item(
            "The tool would have started",
            item(
                "Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It "
                "stated 55%."
            ),
        ),
        item(
            "The best lineup started",
            item("Hurt Runner (RB, 9.10) at RB in place of Rush Carrier (RB, 5.00): +4.10"),
            item("Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50"),
        ),
    )
    assert thirteen == item(
        "Week 13: you set the best lineup there was, and the tool would have set the same one."
    )
    assert fourteen["text"] == "Week 14"
    assert (other["skipped"], other["summary"], other["weeks"]) == (NO_TEAM, [], [])
    assert other["table"]["rows"] == []


def item(text: str, *items: dict[str, Any]) -> dict[str, Any]:
    return {"text": text, "items": list(items)}


def texts(items: list[dict[str, Any]]) -> list[str]:
    """Every line of an outline, each line before the ones under it."""
    return [line for found in items for line in [found["text"], *texts(found["items"])]]


def test_the_review_says_what_the_command_says(
    recorder: Reviewed, client: TestClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = client.get(REVIEW).json()
    settings = Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cli")
    main(["review"], settings=settings, client=recorder.sleeper.client(), dataset=review_dataset())
    printed = capsys.readouterr().out

    team = body["teams"][0]
    lines = [body["title"], body["source"], *body["notes"]]
    lines += [*texts(team["summary"]), *texts(team["weeks"])]
    for line in lines:
        assert line in printed
    for row in team["table"]["rows"]:
        assert "".join(row[:-1]).replace(" ", "") in printed.replace(" ", "")


def test_one_week_is_reviewed_alone(client: TestClient) -> None:
    body = client.get(REVIEW, params={"week": 13}).json()

    assert body["week"] == 13
    assert body["finished"] == list(range(1, 15))
    assert body["title"] == "Review of the lineups you set in week 13 of 2026"
    assert [week["text"][:7] for week in body["teams"][0]["weeks"]] == ["Week 13"]


def test_a_week_not_finished_has_nothing_to_review(client: TestClient) -> None:
    body = client.get(REVIEW, params={"week": 15}).json()

    assert body["message"] == (
        "Week 15 of 2026 is not finished, or nflverse has not published its results yet."
    )
    assert (body["teams"], body["title"], body["finished"]) == ([], "", list(range(1, 15)))


def test_a_season_with_no_finished_week_has_nothing_to_review(
    recorder: Reviewed, client: TestClient
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)
    recorder.dataset = Dataset(standard.logs, standard.positions, unplayed)

    body = client.get(REVIEW).json()

    assert body["message"] == "No week of 2026 is finished yet, so there is nothing to review."
    assert (body["teams"], body["finished"]) == ([], [])
    assert not [path for path in recorder.sleeper.requests if "/matchups/" in path]


def test_an_earlier_season_can_be_chosen(recorder: Reviewed, client: TestClient) -> None:
    recorder.sleeper.routes[leagues_path(2024)] = [league_json(season="2024")]

    body = client.get(REVIEW, params={"season": 2024}).json()

    assert body["seasons"] == [2026, 2024]
    assert body["season"] == 2024
    # The made-up results are all from 2026, so 2024 has no finished week.
    assert body["message"] == "No week of 2024 is finished yet, so there is nothing to review."
    assert [2023, 2024] in recorder.seasons


def test_a_season_without_leagues_is_not_found(client: TestClient) -> None:
    response = client.get(REVIEW, params={"season": 2019})

    assert response.status_code == 404
    assert response.json() == {"detail": "Test Manager has no NFL leagues in 2019."}


@pytest.mark.parametrize("params", [{"week": 0}, {"week": 19}, {"season": "last"}])
def test_a_week_or_season_that_cannot_be_one_is_refused(
    client: TestClient, params: dict[str, Any]
) -> None:
    assert client.get(REVIEW, params=params).status_code == 422


def test_the_review_needs_a_sleeper_username(recorder: Reviewed, tmp_path: Path) -> None:
    engine = make_engine(recorder, make_settings(tmp_path, username=None))

    response = make_client(engine).get(REVIEW)

    assert response.status_code == 503
    assert response.json()["detail"].startswith("No Sleeper username is set.")


def test_a_season_that_is_over_links_to_its_review(recorder: Reviewed, client: TestClient) -> None:
    # Sleeper's leagues are still last season's while its state has moved on.
    recorder.sleeper.routes["/state/nfl"] |= {"league_season": "2025"}
    recorder.sleeper.routes[leagues_path(2025)] = [league_json(season="2025")]

    response = client.get("/api/overview")

    assert response.status_code == 404
    assert response.json()["review"] == {
        "season": 2025,
        "week": None,
        "text": "Review the lineups you set in 2025",
    }
