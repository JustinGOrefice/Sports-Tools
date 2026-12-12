"""The reviews as HTML pages, run on made-up seasons. Nothing here is a real league."""

from html.parser import HTMLParser
from pathlib import Path

import pytest

from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.review import draft_report
from tests.fakes import USER_ID, FakeSleeper, league_json, standard_dataset
from tests.review.builders import (
    DRAFT_ID,
    draft_sleeper,
    review_dataset,
    review_sleeper,
    traded_picks_json,
)
from tests.review.trade_builders import trade_sleeper
from tests.review.waiver_builders import waiver_moves_dataset, waiver_moves_sleeper
from tests.waivers.builders import waiver_dataset

# The elements whose text is one line of the report.
BLOCKS = {"title", "h1", "h2", "h3", "h4", "p", "li", "th", "td"}


class Page(HTMLParser):
    """The text of each line of a page, and of each row of its tables."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.lines: list[str] = []
        self.rows: list[list[str]] = []
        # The text of each element still open, innermost last. A list inside a line of a
        # list is the lines under it, so its text is not the line's own.
        self.open: list[list[str]] = []
        self.row: list[str] | None = None
        self.classes: list[str] = []
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.classes += [value or "" for name, value in attrs if name == "class"]
        if tag == "tr":
            self.row = []
        elif tag in BLOCKS:
            self.open.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag in BLOCKS and self.open:
            text = "".join(self.open.pop()).strip()
            self.lines.append(text)
            if tag in {"th", "td"} and self.row is not None:
                self.row.append(text)

    def handle_data(self, data: str) -> None:
        if self.open:
            self.open[-1].append(data)


def squeezed(text: str) -> str:
    return "".join(text.split())


def says_what_the_command_says(page: Page, out: str) -> None:
    """Each line the command printed is a line of the page, and each table row a row.

    A league's line is its name, over the team's; a command between backticks is code.
    """
    lines = set(page.lines)
    rows = {squeezed("".join(row)) for row in page.rows}
    for line in out.splitlines():
        text = line.strip().replace("`", "")
        if not text or text.startswith("Wrote the review to"):
            continue
        league = text.split(" (", 1)[0]
        assert text in lines or squeezed(text) in rows or league in lines, text


def write(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    kind: list[str],
    sleeper: FakeSleeper,
    dataset: Dataset,
) -> tuple[str, str]:
    """Run the review with `--html`, and give what it printed and the page it wrote."""
    settings = Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")
    path = tmp_path / "reports" / "review.html"
    code = main(
        ["review", *kind, "--html", str(path)],
        settings=settings,
        client=sleeper.client(),
        dataset=dataset,
    )
    assert code == 0
    out = capsys.readouterr().out
    assert out.endswith(f"\nWrote the review to {path}\n")
    return out, path.read_text(encoding="utf-8")


def test_the_lineups_page_says_what_the_command_says(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, html = write(tmp_path, capsys, [], review_sleeper(), review_dataset())

    page = Page(html)
    assert html.startswith("<!doctype html>\n")
    assert "<h1>Review of the lineups you set in weeks 1 to 14 of 2026</h1>" in html
    assert "<h2>Synthetic League</h2>" in html
    assert '<p class="soft">Synthetic Squad · 2026</p>' in html
    assert ["5", "59.00", "71.60", "12.60", "67.50", "+8.50", "Lost 59.00 to 60.00"] in page.rows
    # A week with changes is a card, and one without is a line.
    assert '<div class="card"><h3>Week 5</h3><ul><li>The tool would have started<ul>' in html
    assert "<p>Week 13: you set the best lineup there was" in html
    assert "<code>sports-tools backtest</code>" in html
    assert "Commissioner Only</h2><p>You have no team in this league.</p>" in html
    says_what_the_command_says(page, out)


def test_the_draft_page_says_what_the_command_says(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    sleeper.routes[f"/draft/{DRAFT_ID}/picks"] = traded_picks_json()

    out, html = write(tmp_path, capsys, ["draft"], sleeper, waiver_dataset())

    page = Page(html)
    assert "picks" in page.classes
    assert "<h3>A snake draft of 5 rounds and 2 teams.</h3>" in html
    assert page.rows[4][:6] == ["3.02*", "Wire Wonder (WR)", "266.00", "14", "189.00", "+77.00"]
    assert f'<p class="soft">{draft_report.TRADED_FOR_NOTE}</p>' in html
    assert f"<h4>{draft_report.TRADED_AWAY_TITLE}</h4>" in html
    says_what_the_command_says(page, out)


def test_a_keeper_league_s_draft_ends_with_its_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    dynasty = league_json(settings={"type": 2}, previous_league_id="800000000000000009")
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [dynasty]

    _, html = write(tmp_path, capsys, ["draft"], sleeper, waiver_dataset())

    assert f'<p class="soft">{draft_report.KEEPER_NOTE}</p></section>' in html


def test_the_trades_page_says_what_the_command_says(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, html = write(tmp_path, capsys, ["trades"], trade_sleeper(), waiver_dataset())

    page = Page(html)
    assert "<h4>You got</h4>" in html
    assert "<h4>You gave up</h4>" in html
    assert ["Wire Wonder (WR)", "24.00", "2 of 14", "266.00"] in page.rows
    # What a page shows is escaped.
    assert "Rival Manager&#x27;s 2027 round 2 pick" in html
    says_what_the_command_says(page, out)


def test_the_waivers_page_says_what_the_command_says(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out, html = write(tmp_path, capsys, ["waivers"], waiver_moves_sleeper(), waiver_moves_dataset())

    page = Page(html)
    assert "pickups" in page.classes
    assert ["Spare Back (RB)", "72.00", "8 of 9", "81.00", "Hot Hand 126.00"] in page.rows
    assert "<p>Sore Catcher (WR) scored 144.00 since.</p>" in html
    says_what_the_command_says(page, out)


def test_no_page_is_written_when_no_week_is_finished(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)
    path = tmp_path / "review.html"

    code = main(
        ["review", "trades", "--html", str(path)],
        settings=Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache"),
        client=trade_sleeper().client(),
        dataset=Dataset(standard.logs, standard.positions, unplayed),
    )

    assert code == 1
    assert not path.exists()
    assert "Wrote" not in capsys.readouterr().out
