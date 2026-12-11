"""The promos command, run against a stand-in for The Odds API with made-up prices."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sports_tools import cli
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.odds.consensus import CONSENSUS_BOOKS
from sports_tools.odds.maths import fair_probabilities
from tests.odds.fakes import (
    API_KEY,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    FakeOddsApi,
    book_json,
    event_json,
    market_json,
    moneyline_json,
    spreads_json,
    standard_odds_api,
)

EASTERN = ZoneInfo("America/New_York")
# Three days before the fake games kick off, and six hours after their prices were seen.
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)

BONUS_BET = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
terms = "One bet."
"""

EXPIRED = """
[[promotion]]
name = "Last week's boost"
book = "draftkings"
kind = "profit_boost"
boost = 30
max_stake = 50
expires = 2026-12-06
"""


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = standard_odds_api()
    fake.now = NOW.timestamp()
    return fake


@pytest.fixture
def promos(tmp_path: Path) -> Path:
    path = tmp_path / "promos.toml"
    path.write_text(BONUS_BET + EXPIRED, encoding="utf-8")
    return path


@pytest.fixture
def settings(tmp_path: Path, promos: Path) -> Settings:
    # The bet log and the bankroll rules are looked for in the test's own folder, never in
    # the working directory, where a clone of the repository has the owner's real ones.
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        promos_file=promos,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
    )


def query(request: str) -> dict[str, str]:
    _, _, text = request.partition("?")
    return dict(part.split("=", 1) for part in text.split("&"))


def test_promos_recommends_a_play_for_each_active_promotion(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert out.splitlines()[:16] == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 20, 11:59 PM EST",
        "  Terms: One bet.",
        "  Best play:",
        "    Dallas Cowboys moneyline +180 at FanDuel",
        "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 34.4% from 2 books. Price seen 6 h 0 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Stake: the whole $25.00 bonus bet",
        "    Expected value: $15.47, which is 62% of its face value",
        "  With a hedge, on the same bet:",
        (
            "    Hedge: $30.00 on Kansas City Chiefs moneyline -200 at DraftKings. "
            "Price seen 6 h 0 min ago."
        ),
        "    Locks in $15.00: $15.00 if the first bet wins, $15.00 if the hedge wins.",
        "",
    ]
    assert "Expired and left out: Last week's boost" in out
    assert out.splitlines()[-1] == (
        "Prices come from The Odds API, which reported 497 credits left this month at "
        "Thu Dec 10, 4:00 PM EST."
    )


def test_promos_mark_a_hedge_over_the_bankroll_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 10\nloss_limit = 100\n", encoding="utf-8"
    )

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    hedge = next(index for index, line in enumerate(lines) if line.startswith("    Hedge: $30.00"))
    assert lines[hedge + 1] == (
        "    This hedge is over your bankroll rules: the maximum stake allows $10.00."
    )
    # The bonus bet is not the owner's money, so its stake is held against no rule.
    assert "This stake is over" not in "\n".join(lines)


def test_promos_stop_at_bankroll_rules_that_cannot_be_read(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text("budget = -1\n", encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: the bankroll file has problems:")
    assert odds_api.requests == []


BOOSTED = """
[[promotion]]
name = "Passing boost"
book = "draftkings"
kind = "boosted_price"
odds = 120
max_stake = 20
games = ["Chiefs"]
market = "player_pass_yds"
player = "backer"
pick = "over"
point = 251.5
expires = 2026-12-27
"""


def test_promos_value_a_boosted_price_from_its_one_game(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BOOSTED, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The games are listed, which is free, and the one game is read for its one market.
    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    assert query(odds_api.requests[1])["markets"] == "player_pass_yds"
    over, _ = fair_probabilities([1.87, 1.95], "power")
    out = capsys.readouterr().out.splitlines()
    assert out[2:13] == [
        (
            "Passing boost: DraftKings boosted price: backer: over 251.5 (player_pass_yds) at "
            "+120, stake up to $20.00"
        ),
        "  Expires Sun Dec 27, 11:59 PM EST",
        "  Limits: games with: Chiefs",
        "  The bet, at its boosted price:",
        "    Quinn Backer: Over 251.5 +120 at DraftKings",
        "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        f"      Fair chance {over:.1%} from 1 book. Price seen 6 h 0 min ago.",
        (
            "      Only 1 book prices this line, so its fair chance is a rough estimate, and so "
            "is the value worked out from it."
        ),
        "    Stake: $20.00",
        f"    Expected value: ${20 * (over * 1.2 - (1 - over)):.2f}",
        "    Without the boost, the books read pay: FanDuel -115.",
    ]
    # $20 at +120 wins $24 or loses $20, and FanDuel prices the under at -105.
    assert out[13:16] == [
        "  With a hedge, on the same bet:",
        (
            "    Hedge: $22.56 on Quinn Backer: Under 251.5 -105 at FanDuel. "
            "Price seen 6 h 0 min ago."
        ),
        "    Locks in $1.43: $1.44 if the first bet wins, $1.43 if the hedge wins.",
    ]
    assert out[-1].startswith("Prices come from The Odds API, which reported 499 credits left")


BOOSTED_MONEYLINE = """
[[promotion]]
name = "Underdog boost"
book = "fanduel"
kind = "boosted_price"
odds = 220
max_stake = 20
games = ["Chiefs"]
market = "h2h"
pick = "Cowboys"
kickoff_to = 2026-12-13
"""


def test_a_boosted_price_on_a_market_already_read_makes_no_read_of_its_own(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The bonus bet has the whole sport read, moneylines among its markets.
    promos.write_text(BONUS_BET + BOOSTED_MONEYLINE, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    out = capsys.readouterr().out
    boost = out[out.index("Underdog boost:") :].splitlines()
    assert boost[1:6] == [
        "  No expiry",
        "  Limits: games with: Chiefs; games that kick off by Sun Dec 13",
        "  The bet, at its boosted price:",
        "    Dallas Cowboys moneyline +220 at FanDuel",
        "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
    ]
    # Two books price the game, and each is counted once: for the boosted price and for
    # the bonus bet alike. A second copy of the game would have made it four.
    assert out.count("Fair chance 34.4% from 2 books.") == 2
    assert "from 4 books" not in out
    assert out.count("Only 2 books price this line") == 2
    assert "credits left this month" in out
    assert "497 credits" in out


def test_a_boosted_price_reads_only_the_markets_the_sport_wide_read_lacks(
    odds_api: FakeOddsApi, settings: Settings, promos: Path
) -> None:
    both = BOOSTED.replace('market = "player_pass_yds"', 'market = ["h2h", "player_pass_yds"]')
    promos.write_text(BONUS_BET + both, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        ODDS_PATH,
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    assert query(odds_api.requests[2])["markets"] == "player_pass_yds"


def test_a_boosted_price_reads_one_game_however_many_its_team_has_to_come(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The same team is listed again a week on. Reading that game would cost a credit more,
    # and the stand-in has no prices for it, so a read of it would fail.
    again = event_json(
        "0000000000000000000000000000000c",
        commence_time="2026-12-20T18:00:00Z",
        away_team="Green Bay Packers",
    )
    odds_api.routes[EVENTS_PATH] = [again, *odds_api.routes[EVENTS_PATH]]
    promos.write_text(BOOSTED, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    out = capsys.readouterr().out
    assert "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST" in out
    assert out.splitlines()[-1].startswith(
        "Prices come from The Odds API, which reported 499 credits left"
    )


def test_a_boosted_price_stays_with_its_game_once_it_has_kicked_off(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The team plays again a week on, and the token has not expired. The game in play is
    # still listed. Reading next week's game would cost a credit and price the wrong game.
    again = event_json(
        "0000000000000000000000000000000c",
        commence_time="2026-12-20T18:00:00Z",
        away_team="Green Bay Packers",
    )
    odds_api.routes[EVENTS_PATH] = [again, *odds_api.routes[EVENTS_PATH]]
    promos.write_text(BOOSTED, encoding="utf-8")
    monkeypatch.setattr(cli, "current_time", lambda: NOW + timedelta(days=3))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    out = capsys.readouterr().out
    assert "  The bet, at its boosted price:" not in out
    assert "  No game that is still to kick off matches this promotion." in out


def test_a_boosted_price_whose_game_is_in_play_says_so(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The bonus bet has the sport read, and the game in play is in that read.
    promos.write_text(BONUS_BET + BOOSTED_MONEYLINE, encoding="utf-8")
    monkeypatch.setattr(cli, "current_time", lambda: NOW + timedelta(days=3))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    out = capsys.readouterr().out
    boost = out[out.index("Underdog boost:") :].splitlines()
    assert boost[3] == "  Its game has kicked off, so the boosted price can no longer be taken."


def test_two_boosted_prices_on_one_game_read_it_once(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = BOOSTED.replace("Passing boost", "Rushing boost").replace(
        'market = "player_pass_yds"', 'market = ["player_rush_yds", "player_pass_yds"]'
    )
    promos.write_text(BOOSTED + other, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    reads = [request for request in odds_api.requests if request.startswith(EVENT_ODDS_PATH)]
    assert len(reads) == 1
    assert query(reads[0])["markets"] == "player_pass_yds%2Cplayer_rush_yds"
    out = capsys.readouterr().out
    assert out.count("  The bet, at its boosted price:") == 2


def test_a_boosted_price_whose_game_has_kicked_off_reads_nothing(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    promos.write_text(BOOSTED, encoding="utf-8")
    monkeypatch.setattr(cli, "current_time", lambda: NOW + timedelta(days=3))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The games are listed, which is free, and no game is read.
    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    assert "  No game that is still to kick off matches this promotion." in (
        capsys.readouterr().out
    )


def test_promos_shows_times_across_a_clock_change_in_eastern_time(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The local time carries a fixed offset, as the real clock's does. The clocks go back
    # on Sunday 1 November 2026, between this Saturday and the game.
    saturday = datetime(2026, 10, 31, 16, 0, tzinfo=timezone(timedelta(hours=-4), "EDT"))
    monkeypatch.setattr(cli, "current_time", lambda: saturday)
    odds_api.now = saturday.timestamp()
    prices = [
        {"name": "Kansas City Chiefs", "price": 1.5},
        {"name": "Dallas Cowboys", "price": 2.7},
    ]
    seen = "2026-10-31T19:00:00Z"
    odds_api.routes[ODDS_PATH] = [
        event_json(
            commence_time="2026-11-01T18:00:00Z",
            bookmakers=[
                book_json("fanduel", "FanDuel", [market_json("h2h", prices, last_update=seen)]),
                book_json(
                    "draftkings", "DraftKings", [market_json("h2h", prices, last_update=seen)]
                ),
            ],
        )
    ]
    promos.write_text(BONUS_BET.replace("2026-12-20", "2026-11-08"), encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Promotions at Sat Oct 31, 4:00 PM EDT"
    assert lines[3] == "  Expires Sun Nov 8, 11:59 PM EST"
    assert lines[7] == "      Dallas Cowboys at Kansas City Chiefs, Sun Nov 1, 1:00 PM EST"

    assert main(["promos", "--list"], settings=settings) == 0

    assert capsys.readouterr().out.splitlines()[1] == "  Expires Sun Nov 8, 11:59 PM EST"


def test_promos_shows_eastern_time_whatever_zone_the_computer_is_in(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(UTC))

    assert main(["promos", "--list"], settings=settings) == 0

    assert capsys.readouterr().out.splitlines()[1] == "  Expires Sun Dec 20, 11:59 PM EST"


def test_promos_asks_only_for_the_markets_and_books_it_needs(
    odds_api: FakeOddsApi, settings: Settings, promos: Path
) -> None:
    promos.write_text(
        BONUS_BET + 'markets = ["h2h"]\n' + BONUS_BET + 'markets = ["spreads", "h2h"]\n',
        encoding="utf-8",
    )

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert request.startswith(f"{ODDS_PATH}?")
    assert query(request)["markets"] == "h2h%2Cspreads"
    assert query(request)["bookmakers"] == "%2C".join(sorted(CONSENSUS_BOOKS))
    # Ten books cost the same as one, so this was one credit for each market.
    assert odds_api.used == 2


def test_promos_reads_each_sport_once(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hockey = BONUS_BET.replace("Sunday bonus bet", "Hockey bet") + 'sport = "icehockey_nhl"\n'
    promos.write_text(BONUS_BET + hockey + BONUS_BET, encoding="utf-8")
    odds_api.routes["/sports/icehockey_nhl/odds"] = []

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        ODDS_PATH,
        "/sports/icehockey_nhl/odds",
    ]
    out = capsys.readouterr().out
    assert "Hockey bet: FanDuel bonus bet of $25.00" in out
    assert "  No current market fits this promotion's limits." in out


def test_promos_read_every_sport_a_promotion_covers(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    combat = BONUS_BET.replace("Sunday bonus bet", "Fight night") + (
        'sport = ["mma_mixed_martial_arts", "boxing_boxing"]\nmarkets = ["h2h"]\n'
    )
    promos.write_text(combat, encoding="utf-8")
    odds_api.routes["/sports/mma_mixed_martial_arts/odds"] = []
    odds_api.routes["/sports/boxing_boxing/odds"] = []

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # Each sport is read once, for the one market the promotion can use.
    assert [request.partition("?")[0] for request in odds_api.requests] == [
        "/sports/boxing_boxing/odds",
        "/sports/mma_mixed_martial_arts/odds",
    ]
    assert all(query(request)["markets"] == "h2h" for request in odds_api.requests)
    out = capsys.readouterr().out
    assert "  Limits: markets: h2h; sports: mma_mixed_martial_arts, boxing_boxing" in out


def test_promos_file_can_be_named(
    odds_api: FakeOddsApi, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "other.toml"
    other.write_text(BONUS_BET.replace("Sunday bonus bet", "Another bet"), encoding="utf-8")

    assert main(["promos", "--file", str(other)], settings=settings, odds=odds_api.client()) == 0

    assert "Another bet: FanDuel bonus bet of $25.00" in capsys.readouterr().out


def test_promos_list_reads_no_prices_and_needs_no_key(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    keyless = Settings(None, settings.cache_dir, promos_file=settings.promos_file)

    assert main(["promos", "--list"], settings=keyless) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 20, 11:59 PM EST",
        "  Terms: One bet.",
        "",
        "Last week's boost: DraftKings 30% profit boost, stake up to $50.00",
        "  Expires Sun Dec 6, 11:59 PM EST",
        "  Expired: it is left out of the recommendations.",
    ]
    assert odds_api.requests == []


def test_promos_with_nothing_active_reads_no_prices_and_needs_no_key(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(EXPIRED, encoding="utf-8")
    keyless = Settings(None, settings.cache_dir, promos_file=promos)

    assert main(["promos"], settings=keyless) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "No promotion in the file is active.",
        "",
        "Expired and left out: Last week's boost",
    ]


def test_promos_without_a_key_says_how_to_set_one(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    keyless = Settings(None, settings.cache_dir, promos_file=settings.promos_file)

    assert main(["promos"], settings=keyless) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: no API key for The Odds API. Set ODDS_API_KEY in .env.\n"


def test_promos_without_a_file_says_how_to_make_one(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.unlink()

    assert main(["promos"], settings=settings) == 1

    err = capsys.readouterr().err
    assert err.startswith(f"error: there is no promotions file at {promos}. Copy promos.example")


def test_promos_reports_a_problem_in_the_file(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BONUS_BET + "stake = 5\n", encoding="utf-8")

    assert main(["promos", "--list"], settings=settings) == 1

    assert capsys.readouterr().err == (
        "error: the promotions file has problems:\n"
        "  promotion 1 (Sunday bonus bet): stake: Extra inputs are not permitted\n"
    )


def test_promos_reports_a_used_up_quota(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    import httpx

    from tests.odds.fakes import error_json

    odds_api.failures.append(httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS")))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: The Odds API quota for this month is used up\n"


def test_promos_builds_its_own_client_with_the_key_and_the_cache(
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

    assert main(["promos", "--refresh"], settings=settings) == 0

    ((api_key, kwargs),) = built
    assert api_key == API_KEY
    assert kwargs["refresh"] is True
    assert kwargs["cache"]._directory == settings.cache_dir
    assert "Sunday bonus bet" in capsys.readouterr().out


def test_promos_leaves_out_a_game_that_has_kicked_off(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    started = event_json(
        commence_time="2026-12-10T18:00:00Z",
        bookmakers=[
            book_json("fanduel", "FanDuel", [moneyline_json(1.2, 9.0), spreads_json()]),
            book_json("draftkings", "DraftKings", [moneyline_json(1.2, 9.0)]),
        ],
    )
    odds_api.routes[ODDS_PATH] = [started]

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert "  No current market fits this promotion's limits." in capsys.readouterr().out
