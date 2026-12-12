"""The smart-bets command, run against a stand-in for The Odds API with made-up prices."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from sports_tools import cli
from sports_tools.bets.log import write_log
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.odds.consensus import CONSENSUS_BOOKS
from tests.bets.builders import bet, settled
from tests.odds.fakes import (
    API_KEY,
    ODDS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    book_json,
    error_json,
    event_json,
    moneyline_json,
    spreads_json,
    standard_odds_api,
)

EASTERN = ZoneInfo("America/New_York")
# Three days before the fake games kick off, and six hours after their prices were seen.
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)

OTHER_BOOKS = ("betmgm", "betrivers", "pinnacle", "lowvig")

# Made-up bankroll rules, and the Sunday before, when a made-up bet was settled.
RULES = "budget = 2000\nmax_stake = 40\nloss_limit = 500\n"
LAST_SUNDAY = datetime(2026, 12, 6, 16, 0, tzinfo=EASTERN)


def game_json(*owner_books: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """A game four books price at 1.5 and 2.7, with the owner's books as given."""
    others = [
        book_json(key, key.title(), [moneyline_json(), spreads_json()]) for key in OTHER_BOOKS
    ]
    return event_json(bookmakers=[*others, *owner_books], **overrides)


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    """One game where FanDuel pays more than the market on the underdog, and one without prices."""
    fake = standard_odds_api()
    fake.now = NOW.timestamp()
    fake.routes[ODDS_PATH] = [
        game_json(
            book_json("fanduel", "FanDuel", [moneyline_json(1.45, 2.95), spreads_json()]),
            book_json("draftkings", "DraftKings", [moneyline_json(1.48, 2.8)]),
        ),
        event_json(
            OTHER_EVENT_ID,
            home_team="Detroit Lions",
            away_team="Green Bay Packers",
            bookmakers=[],
        ),
    ]
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The bet log and the bankroll rules are looked for in the test's own folder, never
    # in the repository, where the owner's real ones are.
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
    )


def lost(stake: float) -> Any:
    """A made-up bet that lost last Sunday."""
    return settled(
        "lost", stake=stake, placed=LAST_SUNDAY, kickoff=LAST_SUNDAY, settled=LAST_SUNDAY
    )


def query(request: str) -> dict[str, str]:
    _, _, text = request.partition("?")
    return dict(part.split("=", 1) for part in text.split("&"))


def test_smart_bets_lists_the_price_that_beats_the_fair_price(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[:9] == [
        "Smart bets at Thu Dec 10, 4:00 PM EST",
        "1 price at FanDuel and DraftKings beats the fair price by 1% or more, in 1 upcoming game.",
        "",
        "1. Dallas Cowboys moneyline +195 at FanDuel",
        "     Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        (
            "     Fair chance 34.3% from 6 books, which is a fair price of +192. "
            "Price seen 6 h 0 min ago."
        ),
        "     Estimated edge: 1.1%, or $1.14 for each $100 staked.",
        "     Stake: 0.15% of your bankroll, which is 25% of the Kelly share of 0.59%.",
        "     DraftKings has the same bet at +180.",
    ]
    assert "No bankroll was given, so each stake is a share of one." in lines[-2]
    assert lines[-1] == (
        "Prices come from The Odds API, which reported 497 credits left this month at "
        "Thu Dec 10, 4:00 PM EST."
    )


def test_smart_bets_asks_for_the_featured_markets_at_the_consensus_books(
    odds_api: FakeOddsApi, settings: Settings
) -> None:
    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert request.startswith(f"{ODDS_PATH}?")
    assert query(request)["markets"] == "h2h%2Cspreads%2Ctotals"
    assert query(request)["bookmakers"] == "%2C".join(sorted(CONSENSUS_BOOKS))
    # Ten books cost the same as one, so this was one credit for each market.
    assert odds_api.used == 3


def test_smart_bets_reads_only_the_markets_named(odds_api: FakeOddsApi, settings: Settings) -> None:
    arguments = ["smart-bets", "--markets", "spreads", "h2h", "spreads"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert query(request)["markets"] == "h2h%2Cspreads"
    assert odds_api.used == 2


def test_smart_bets_reads_another_sport(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    odds_api.routes["/sports/icehockey_nhl/odds"] = []
    arguments = ["smart-bets", "--sport", "icehockey_nhl"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        "/sports/icehockey_nhl/odds"
    ]
    assert "The odds provider shows no upcoming games with prices." in capsys.readouterr().out


def test_smart_bets_stakes_in_dollars_with_a_bankroll(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--bankroll", "2000"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Stakes are 25% of the Kelly amount on a budget of $2,000.00, with at most $40.00 on "
        "one game. Together they come to $2.93."
    ) in out
    assert "     Stake: $2.93, which is 25% of the Kelly amount." in out
    assert "No bankroll was given" not in out


def test_smart_bets_holds_a_stake_to_the_maximum_and_the_fraction_given(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--bankroll", "2000", "--max-stake", "4", "--kelly", "0.5"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert "50% of the Kelly amount on a budget of $2,000.00, with at most $4.00" in out
    assert (
        "     Stake: $4.00, held to your maximum stake. 50% of the Kelly amount would be $5.86."
    ) in out


def test_smart_bets_lists_nothing_below_the_smallest_edge(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--min-edge", "1.2", "--bankroll", "500"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1].startswith(
        "No price at FanDuel or DraftKings beats the fair price by 1.2% or more, in 1 upcoming "
    )
    assert not any(line.startswith("1. ") for line in lines)


def test_smart_bets_leaves_out_a_game_that_has_kicked_off(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    odds_api.routes[ODDS_PATH] = [
        game_json(
            book_json("fanduel", "FanDuel", [moneyline_json(1.45, 2.95)]),
            commence_time="2026-12-10T18:00:00Z",
        )
    ]

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    assert "The odds provider shows no upcoming games with prices." in capsys.readouterr().out


def test_smart_bets_needs_a_bankroll_for_a_maximum_stake(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["smart-bets", "--max-stake", "10"], settings=settings, odds=odds_api.client()) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: --max-stake needs --bankroll, which a stake is a share of, or your bankroll "
        "rules in bankroll.toml.\n"
    )
    assert odds_api.requests == []


def test_smart_bets_takes_its_stakes_from_the_bankroll_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Stakes are 25% of the Kelly amount on a bankroll of $2,000.00, with at most $40.00 "
        "on one game and $500.00 in all, which is what is left before your loss limit. "
        "Together they come to $2.93."
    ) in out
    assert "     Stake: $2.93, which is 25% of the Kelly amount." in out
    assert "The stakes are held to your bankroll rules as they stand now" in out
    assert "No bankroll was given" not in out


def test_smart_bets_counts_the_bet_log_into_the_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    # $480 lost this month and $18 on an open bet leave $2 before the loss limit.
    write_log(settings.bets_file, [lost(480), bet(id=2, stake=18)])

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "on a bankroll of $1,502.00, with at most $40.00 on one game and $2.00 in all, "
        "which is what is left before your loss limit. Together they come to $2.00."
    ) in out
    assert (
        "     Stake: $2.00, which is what is left before your loss limit. "
        "25% of the Kelly amount would be $2.20."
    ) in out


def test_smart_bets_counts_an_open_bet_toward_its_games_maximum_stake(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    words = {"event": "Cowboys at Chiefs", "event_id": None}
    write_log(
        settings.bets_file,
        [
            # $39 of the $40 maximum is already on the game the list finds a price in.
            bet(id=1, stake=39),
            # A bonus bet on it puts none of the owner's money there.
            bet(id=2, stake=40, bonus_bet=True),
            # Logged in the owner's words, so it could be on any game still to come.
            bet(id=3, stake=5, **words),
            # Another sport's, and one whose game has started: neither can be on the list.
            bet(id=4, stake=5, sport="basketball_nba", **words),
            bet(id=5, stake=5, **words, kickoff=NOW.replace(hour=13)),
        ],
    )

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "     Stake: $1.00, because bets on one game share one maximum stake, and you have "
        "$39.00 on this game in open bets. 25% of the Kelly amount would be $2.85."
    ) in out
    assert (
        "1 open bet (number 3) was logged in your own words, with no game at the odds "
        "provider, so it is not counted toward any game's maximum stake."
    ) in out


def test_smart_bets_figures_for_one_run_can_only_lower_the_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    lower = ["smart-bets", "--bankroll", "1000", "--max-stake", "1"]
    higher = ["smart-bets", "--bankroll", "9000", "--max-stake", "900"]

    assert main(lower, settings=settings, odds=odds_api.client()) == 0
    assert "on a bankroll of $1,000.00, with at most $1.00 on one game" in capsys.readouterr().out

    assert main(higher, settings=settings, odds=odds_api.client()) == 0
    assert "on a bankroll of $2,000.00, with at most $40.00 on one game" in capsys.readouterr().out


def test_smart_bets_with_rules_takes_a_maximum_stake_without_a_bankroll(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert main(["smart-bets", "--max-stake", "2"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert "     Stake: $2.00, held to your maximum stake." in out


def test_smart_bets_sets_no_stake_once_the_loss_limit_is_reached(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    write_log(settings.bets_file, [lost(500)])

    assert main(["smart-bets", "--bankroll", "900"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Your bankroll rules allow no new stake now, because your loss limit is reached. "
        "The prices are listed without stakes."
    ) in out
    assert "     Stake: nothing, under your bankroll rules." in out
    assert "$" not in "".join(line for line in out.splitlines() if "Stake" in line)


@pytest.mark.parametrize(("rules", "log"), [("budget = 2000\n", None), (RULES, "not,a,bet,log\n")])
def test_smart_bets_stops_at_rules_or_a_log_it_cannot_read(
    odds_api: FakeOddsApi, settings: Settings, rules: str, log: str | None
) -> None:
    settings.bankroll_file.write_text(rules, encoding="utf-8")
    if log is not None:
        settings.bets_file.write_text(log, encoding="utf-8")

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1
    assert odds_api.requests == []


def test_smart_bets_says_what_is_wrong_with_the_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text("budget = 2000\n", encoding="utf-8")

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: the bankroll file has problems:\n  max_stake: ")


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--bankroll", "0"], "argument --bankroll: '0' is not an amount above zero"),
        (["--bankroll", "lots"], "argument --bankroll: 'lots' is not an amount above zero"),
        (["--bankroll", "inf"], "argument --bankroll: 'inf' is not an amount above zero"),
        (["--max-stake", "-5"], "argument --max-stake: '-5' is not an amount above zero"),
        (["--kelly", "0"], "argument --kelly: '0' is not a fraction above 0 and at most 1"),
        (["--kelly", "1.5"], "argument --kelly: '1.5' is not a fraction above 0 and at most 1"),
        (["--min-edge", "-1"], "argument --min-edge: '-1' is not a percentage of zero or more"),
        (["--min-edge", "nan"], "argument --min-edge: 'nan' is not a percentage of zero or more"),
        (["--markets", "player_pass_yds"], "argument --markets: invalid choice"),
    ],
)
def test_smart_bets_rejects_a_figure_that_makes_no_sense(
    arguments: list[str], message: str, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["smart-bets", *arguments], settings=settings)

    assert stopped.value.code == 2
    assert message in capsys.readouterr().err


def test_smart_bets_without_a_key_says_how_to_set_one(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    keyless = replace(settings, odds_api_key=None)

    assert main(["smart-bets"], settings=keyless) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: no API key for The Odds API. Set ODDS_API_KEY in .env.\n"


def test_smart_bets_reports_a_used_up_quota(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    odds_api.failures.append(httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS")))

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: The Odds API quota for this month is used up\n"


def test_smart_bets_builds_its_own_client_with_the_key_and_the_cache(
    odds_api: FakeOddsApi,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    built: list[tuple[Any, dict[str, Any]]] = []

    def build(api_key: str | None, **kwargs: Any) -> Any:
        built.append((api_key, kwargs))
        return odds_api.client()

    monkeypatch.setattr(cli, "TheOddsApiClient", build)

    assert main(["smart-bets", "--refresh"], settings=settings) == 0

    ((api_key, kwargs),) = built
    assert api_key == API_KEY
    assert kwargs["refresh"] is True
    assert kwargs["cache"]._directory == settings.cache_dir
    assert "Dallas Cowboys moneyline +195 at FanDuel" in capsys.readouterr().out


def test_smart_bets_shows_eastern_time_whatever_zone_the_computer_is_in(
    odds_api: FakeOddsApi,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(UTC))

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    assert capsys.readouterr().out.splitlines()[0] == "Smart bets at Thu Dec 10, 4:00 PM EST"
