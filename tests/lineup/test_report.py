from dataclasses import replace
from datetime import timedelta
from html.parser import HTMLParser

import pytest

from sports_tools.lineup.advice import Change, Move
from sports_tools.lineup.report import (
    MODEL_NOTE,
    NOTES,
    Report,
    TeamAdvice,
    describe_change,
    describe_move,
    html_prose,
    notes_for,
    percent,
    render_html,
    render_text,
)
from sports_tools.projections.baseline import Baseline
from sports_tools.projections.model import UsageModel
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import League
from tests.fakes import league_json, standard_dataset
from tests.lineup.builders import BEFORE, KICKOFF, Starters, player, recommend, team_lineup

LEAGUE = League.model_validate(league_json())

FOOTER = (
    "Confidence is the probability that the starter outscores the best alternative: the "
    "player who would come into the lineup in his place.\n"
    "A call within 5 percentage points of 50% is a coin flip.\n"
    "These figures are estimates. `sports-tools backtest` checks them against past seasons, "
    "on made-up leagues and not your own rosters, counting only players who went on to play, "
    "with each game's betting line as it stood near kickoff.\n"
    "Projections assume the player plays, and do not know about snap counts or the "
    "opposing defence.\n"
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
)


def report(starters: Starters, bench: Starters = (), team_name: str = "Synthetic Squad") -> Report:
    sitting = [item for _, item in bench if item is not None]
    entry = LeagueLineup(LEAGUE, team_lineup(starters, sitting, team_name))
    return Report(2026, 15, BEFORE, [TeamAdvice(entry, recommend(starters, sitting))])


def busy_week() -> Report:
    """A team with a change to make, a coin flip, a locked slot and a slot nobody can fill."""
    starters = [
        ("QB", player("Passer", "QB", 20.0, opponent="DAL", home=True)),
        ("RB", player("Resting", "RB", None, team="SEA", bye=True, kickoff=None)),
        ("WR", player("Close", "WR", 10.4, spread=6.0, team="MIA", opponent="BUF", home=False)),
        (
            "FLEX",
            player(
                "Early",
                "RB",
                7.0,
                team="DET",
                opponent="GB",
                home=True,
                kickoff=KICKOFF - timedelta(days=3),
            ),
        ),
        ("K", None),
    ]
    bench = [
        ("BN", player("Backup", "RB", 6.0, opponent="DAL", home=True)),
        (
            "BN",
            player(
                "Rival",
                "WR",
                10.0,
                spread=5.5,
                team="DAL",
                opponent="KC",
                home=False,
                injury_status="Questionable",
            ),
        ),
        ("BN", player("Sidelined", "TE", 9.0, injury_status="Out", opponent="DAL", home=True)),
    ]
    return report(starters, bench)


@pytest.mark.parametrize(
    ("chance", "expected"),
    [(0.5, "50%"), (0.848, "85%"), (0.994, "99%"), (0.996, ">99%"), (1.0, ">99%"), (0.004, "<1%")],
)
def test_percent(chance: float, expected: str) -> None:
    assert percent(chance) == expected


def test_changes_are_described_by_who_comes_in_and_who_goes_out() -> None:
    backup = player("Backup", "RB", 6.0)
    resting = player("Resting", "RB", None, team="SEA", injury_status="Out")

    assert describe_change(Change("RB", backup, resting, 6.0)) == (
        "Start Backup (RB, KC) at RB in place of Resting (RB, SEA) [Out] (+6.0)"
    )
    assert describe_change(Change("FLEX", backup, None, 6.0)) == (
        "Start Backup (RB, KC) at FLEX, which is empty now (+6.0)"
    )
    # A change whose call is close to 50% is listed all the same, and marked.
    assert describe_change(Change("RB", backup, resting, 0.2, chance=0.52)) == (
        "Start Backup (RB, KC) at RB in place of Resting (RB, SEA) [Out] (+0.2, a coin flip)"
    )
    assert describe_change(Change("RB", backup, resting, 6.0, chance=0.8)) == (
        "Start Backup (RB, KC) at RB in place of Resting (RB, SEA) [Out] (+6.0)"
    )
    assert describe_change(Change("RB", None, resting, 0.0)) == (
        "Take Resting (RB, SEA) [Out] out of RB: nobody available can replace him"
    )
    assert describe_move(Move(backup, "FLEX", "RB")) == (
        "To make room, move Backup from FLEX to RB. He starts either way."
    )
    moves = (Move(resting, "FLEX", "K"),)
    assert describe_change(Change("FLEX", backup, None, 6.0, moves)) == (
        "Start Backup (RB, KC) at FLEX, with nobody going out (+6.0)"
    )


def test_the_text_report_shows_the_changes_then_every_call_with_its_reasons() -> None:
    assert render_text(busy_week()) == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Projected points: 37.4 now, 43.4 with these changes (+6.0).\n"
        "  Changes from your current lineup\n"
        "    Start Backup (RB, KC) at RB in place of Resting (RB, SEA) (+6.0)\n"
        "  Recommended lineup\n"
        "    Slot        Start                                       Opp   Points   +/-"
        "  Confidence\n"
        "    QB          Passer (QB, KC)                             DAL     20.0   5.0\n"
        "                  - Nobody available on the bench can take his place.\n"
        "    RB          Backup (RB, KC)                             DAL      6.0   5.0  NEW\n"
        "                  - Replaces Resting, who is on a bye.\n"
        "                  - Nobody available on the bench can take his place.\n"
        "    WR          Close (WR, MIA)                             @BUF    10.4   6.0"
        "  52% coin flip\n"
        "                  - Projected for 10.4 points, 0.4 more than Rival, who would come "
        "into the lineup in his place.\n"
        "                  - That gap is small next to how far these projections usually miss "
        "(about 6.0 and 5.5 points), so this is close to a coin flip.\n"
        "    FLEX        Early (RB, DET)                             GB       7.0   5.0"
        "  locked\n"
        "                  - His game has started, so this slot is locked.\n"
        "    K           (nobody available)\n"
        "                  - Nobody available can fill this slot.\n"
        "  Bench\n"
        "    BN          Rival (WR, DAL) [Questionable]              @KC     10.0   5.5"
        "  48% to outscore Close, a coin flip\n"
        "                  - Projected for 10.0 points, 0.4 fewer than Close at WR.\n"
        "                  - That gap is small next to how far these projections usually miss "
        "(about 5.5 and 6.0 points), so this is close to a coin flip.\n"
        "    BN          Resting (RB, SEA)                           bye\n"
        "                  - He is on a bye.\n"
        "    BN          Sidelined (TE, KC) [Out]                    DAL      9.0   5.0\n"
        "                  - He is listed Out.\n"
        "\n"
        f"{FOOTER}"
    )


def test_a_lineup_that_needs_no_changes_says_so() -> None:
    text = render_text(report([("QB", player("Passer", "QB", 20.0))]))

    assert text.splitlines()[1] == "  Projected points: 20.0. No changes to make."
    assert "Changes from your current lineup" not in text
    assert "Bench" not in text


def test_a_move_between_slots_is_listed_under_the_change_it_makes_room_for() -> None:
    starters = [("WR", player("First", "WR", 10.0)), ("FLEX", player("Second", "WR", 12.0))]
    week = report(starters, [("BN", player("Tight End", "TE", 15.0))])

    text = render_text(week)
    assert text.splitlines()[2:5] == [
        "  Changes from your current lineup",
        "    Start Tight End (TE, KC) at FLEX in place of First (WR, KC) (+5.0)",
        "      To make room, move Second from FLEX to WR. He starts either way.",
    ]
    page = render_html(week)
    assert (
        "<li>Start Tight End (TE, KC) at FLEX in place of First (WR, KC) (+5.0)"
        '<div class="room">To make room, move Second from FLEX to WR. He starts either way.'
        "</div></li>"
    ) in page


def test_only_a_player_coming_into_the_lineup_is_marked_as_new() -> None:
    starters = [("WR", player("First", "WR", 10.0)), ("FLEX", player("Second", "WR", 12.0))]
    week = report(starters, [("BN", player("Tight End", "TE", 15.0))])

    # Second starts now and still starts, in another slot. Tight End comes off the bench.
    rows = [line for line in render_text(week).splitlines() if line.startswith("    ")]
    second = next(row for row in rows if row.startswith("    WR "))
    tight_end = next(row for row in rows if row.startswith("    FLEX "))
    assert not second.endswith("NEW")
    assert tight_end.endswith("NEW")
    page = render_html(week)
    cards = {
        card.split('<span class="name">')[1].split("<")[0].strip(): card
        for card in page.split('<div class="card')[1:]
    }
    assert cards["Second"].startswith('"><div class="top"><span class="slot">WR</span>')
    assert '<span class="tag new">New</span>' not in cards["Second"]
    assert (
        "<li>Already in your lineup at FLEX. He moves here to make room for Tight End.</li>"
        in (cards["Second"])
    )
    assert cards["Tight End"].startswith(' changed"><div class="top">')
    assert page.count('<span class="tag new">New</span>') == 1


def test_teams_with_nothing_to_recommend() -> None:
    nobody = report([("QB", None), ("RB", None)])
    no_team = Report(2026, 15, BEFORE, [TeamAdvice(LeagueLineup(LEAGUE, None), None)])

    assert render_text(nobody).split("\n\n")[0] == (
        "Synthetic League (2026), week 15: Synthetic Squad\n  This team has no players."
    )
    assert render_text(no_team).split("\n\n")[0] == (
        "Synthetic League (2026), week 15\n  You have no team in this league."
    )
    assert "<p>This team has no players.</p>" in render_html(nobody)
    assert "<p>You have no team in this league.</p>" in render_html(no_team)


class Outline(HTMLParser):
    """Checks that every tag is closed in order, and collects the text."""

    VOID = frozenset({"meta"})

    def __init__(self) -> None:
        super().__init__()
        self.open: list[str] = []
        self.tags: set[str] = set()
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        innermost = self.open.pop()
        assert innermost == tag

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def test_the_html_report_is_one_well_formed_page_that_loads_nothing() -> None:
    page = render_html(busy_week())

    outline = Outline()
    outline.feed(page)
    assert outline.open == []
    assert page.startswith("<!doctype html>\n")
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in page
    # Styles are inline, and there are no scripts, images or links to anything outside.
    assert outline.tags.isdisjoint({"script", "img", "link", "a", "iframe"})
    assert "http" not in page
    text = " ".join(" ".join(outline.text).split())
    assert "Start/sit report: week 15 of 2026" in text
    assert "Generated 2026-12-18 18:00 UTC." in text
    assert (
        "The confidence figures are estimates, which sports-tools backtest checks against "
        "past seasons on made-up leagues, not on your own rosters."
    ) in text
    # The command the header and the notes name is shown as code, without its backticks.
    assert "`" not in text
    assert page.count("<code>sports-tools backtest</code>") == 2
    assert "Projected points: 37.4 now, 43.4 with these changes (+6.0)." in text
    assert "Start Backup (RB, KC) at RB in place of Resting (RB, SEA) (+6.0)" in text
    assert "Player statistics and schedules: nflverse (CC BY 4.0)." in text


def test_the_html_report_marks_changes_coin_flips_and_injuries() -> None:
    page = render_html(busy_week())
    cards = {
        card.split('<span class="name">')[1].split("<")[0].strip(): card
        for card in page.split('<div class="card')[1:]
    }

    assert list(cards) == [
        "Passer",
        "Backup",
        "Close",
        "Early",
        "Nobody available",
        "Rival",
        "Resting",
        "Sidelined",
    ]
    assert "<li>Nobody available can fill this slot.</li>" in cards["Nobody available"]
    assert cards["Passer"].startswith('"><div class="top"><span class="slot">QB</span>')
    assert '<span class="soft">QB · KC · vs DAL</span>' in cards["Passer"]
    assert '20.0 <span class="soft">± 5.0</span></span>' in cards["Passer"]
    assert cards["Backup"].startswith(' changed"><div class="top"><span class="slot">RB</span>')
    assert '<span class="tag new">New</span>' in cards["Backup"]
    assert "<li>Replaces Resting, who is on a bye.</li>" in cards["Backup"]
    assert '<span class="soft">WR · MIA · @BUF</span>' in cards["Close"]
    assert '<span class="tag flip">Coin flip</span>' in cards["Close"]
    assert "· <strong>52%</strong>" in cards["Close"]
    assert "· <strong>locked</strong>" in cards["Early"]
    assert '<span class="tag injury">Questionable</span>' in cards["Rival"]
    assert "<li>48% to outscore Close, a coin flip.</li>" in cards["Rival"]
    assert '<span class="soft">RB · SEA · bye</span>' in cards["Resting"]
    assert '<span class="figures"></span>' in cards["Resting"]


def test_a_command_between_backticks_is_shown_as_code_and_the_rest_escaped() -> None:
    assert html_prose("Run `sports-tools backtest` & `review <week>`.") == (
        "Run <code>sports-tools backtest</code> &amp; <code>review &lt;week&gt;</code>."
    )
    assert html_prose("`smart-bets` and `promos`") == (
        "<code>smart-bets</code> and <code>promos</code>"
    )


def test_a_backtick_with_no_partner_is_shown_as_it_came() -> None:
    assert html_prose("No backticks & no code.") == "No backticks &amp; no code."
    assert html_prose("One ` on its own.") == "One ` on its own."
    assert html_prose("An empty `` pair.") == "An empty `` pair."
    assert html_prose("Run `bets close`, then ` again.") == (
        "Run <code>bets close</code>, then ` again."
    )
    assert html_prose("") == ""


def test_names_are_escaped_in_the_html_report() -> None:
    starters = [("QB", player("<b>Passer</b>", "QB", 20.0, opponent="A&M", home=True))]

    page = render_html(report(starters, team_name="Tom & <script>alert(1)</script>"))

    assert "<script>" not in page
    assert "<b>" not in page
    assert "Tom &amp; &lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "&lt;b&gt;Passer&lt;/b&gt;" in page
    assert "vs A&amp;M" in page


def test_the_notes_say_what_the_source_of_the_projections_does_not_know() -> None:
    dataset = standard_dataset()

    assert notes_for(Baseline(dataset)) == NOTES
    assert notes_for(UsageModel(dataset)) == (*NOTES[:3], MODEL_NOTE)


def test_a_report_shows_the_notes_it_was_given() -> None:
    starters = (("QB", player("1", "QB", 20.0)),)
    shown = replace(report(starters), notes=notes_for(UsageModel(standard_dataset())))

    text = render_text(shown)
    page = render_html(shown)

    assert text.endswith(
        "Projections are from the usage model. They assume the player plays, and do not know "
        "who is injured, so an absent teammate's chances are not handed to anyone.\n"
        "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )
    assert "do not know about snap counts" not in text
    assert f"<p>{MODEL_NOTE.replace(chr(39), '&#x27;')}</p>" in page
    assert "do not know about snap counts" not in page
