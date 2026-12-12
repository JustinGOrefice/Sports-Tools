"""The betting pages, over made-up promotions, bets and prices.

No test here reads a real file or calls The Odds API: every file is in the test's own
folder, and the prices come from a stand-in that counts each request it gets. The pages
are checked against the command line's own output, line for line, because the web app
must say what the terminal says.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from sports_tools import cli
from sports_tools.api.app import BETTING_OFF, NOT_FROM_APP
from sports_tools.api.engine import Engine
from sports_tools.api.reports import NO_KEY, NOT_READ, NOTHING_TO_READ, REUSED
from sports_tools.bets.bankroll import HELPLINE as BANKROLL_HELPLINE
from sports_tools.bets.log import read_log, write_log
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.sleeper.cache import MemoryCache
from sports_tools.smart_bets.report import HELPLINE
from tests.api.builders import FROM_APP, Recorder, make_client, make_engine, make_settings
from tests.bets.builders import bet, settled
from tests.odds.fakes import (
    API_KEY,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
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
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)

OTHER_BOOKS = ("betmgm", "betrivers", "pinnacle", "lowvig")

PROMOS = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
terms = "One bet."

[[promotion]]
name = "Last week's boost"
book = "draftkings"
kind = "profit_boost"
boost = 30
max_stake = 50
expires = 2026-12-06
"""

EXPIRED_ONLY = PROMOS.split("[[promotion]]")[2]

# Made-up bankroll rules.
RULES = "budget = 2000\nmax_stake = 40\nloss_limit = 500\n"

GETS = ("/api/promos", "/api/smart-bets", "/api/bets", "/api/bets/bankroll", "/api/bets/summary")
POSTS = ("/api/promos/prices", "/api/smart-bets/prices")


@pytest.fixture
def odds_api() -> FakeOddsApi:
    """One game where FanDuel pays more than the market on the underdog, and one without prices."""
    fake = standard_odds_api()
    fake.now = NOW.timestamp()
    others = [
        book_json(key, key.title(), [moneyline_json(), spreads_json()]) for key in OTHER_BOOKS
    ]
    fake.routes[ODDS_PATH] = [
        event_json(
            bookmakers=[
                *others,
                book_json("fanduel", "FanDuel", [moneyline_json(1.45, 2.95), spreads_json()]),
                book_json("draftkings", "DraftKings", [moneyline_json(1.48, 2.8)]),
            ]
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
def prices(odds_api: FakeOddsApi) -> MemoryCache:
    """Where the stand-in's answers are kept. The engine and the command line share it."""
    return MemoryCache(clock=odds_api.clock)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, odds_api_key=API_KEY)


@pytest.fixture
def engine(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi, prices: MemoryCache
) -> Engine:
    recorder.now = NOW
    return make_engine(
        recorder, settings, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
    )


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)


@pytest.fixture
def command_line(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    odds_api: FakeOddsApi,
    prices: MemoryCache,
    capsys: pytest.CaptureFixture[str],
) -> Iterator[Any]:
    """Runs the command line at the same moment, on the same files and the same prices."""
    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(EASTERN))

    def run(*argv: str) -> list[str]:
        capsys.readouterr()
        assert main(list(argv), settings=settings, odds=odds_api.client(cache=prices)) == 0
        return said(capsys.readouterr().out.splitlines())

    return run


def said(lines: list[str]) -> list[str]:
    """Lines as they are compared: without their indent, and without the blank ones."""
    return [line.strip() for line in lines if line.strip()]


def flat(items: list[dict[str, Any]]) -> list[str]:
    """Every line of an outline, top to bottom."""
    return [line for item in items for line in (item["text"], *flat(item["items"]))]


def advance(recorder: Recorder, odds_api: FakeOddsApi, by: timedelta) -> None:
    recorder.now += by
    odds_api.now += by.total_seconds()


def write_promos(settings: Settings, text: str = PROMOS) -> None:
    settings.promos_file.write_text(text, encoding="utf-8")


def made_up_log(settings: Settings) -> None:
    """Three made-up bets: a winner and a loser from last Sunday, and one still open."""
    sunday = datetime(2026, 12, 6, 13, 0, tzinfo=EASTERN)
    ended = sunday.replace(hour=16)
    write_log(
        settings.bets_file,
        [
            settled("won", id=1, placed=sunday, kickoff=sunday, settled=ended, payout=38.18),
            settled("lost", id=2, placed=sunday, kickoff=sunday, settled=ended, book="draftkings"),
            bet(id=3, stake=15),
        ],
    )


# Promotions


def test_opening_the_promotions_page_reads_no_prices(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings)

    for _ in range(3):
        response = client.get("/api/promos")

    assert response.status_code == 200
    assert odds_api.requests == []
    page = response.json()
    assert page["heading"] == "Promotions at Thu Dec 10, 4:00 PM EST"
    # The promotion as it was entered, with nothing recommended yet.
    assert flat(page["promotions"]) == [
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "Expires Sun Dec 20, 11:59 PM EST",
        "Terms: One bet.",
    ]
    assert page["remarks"] == ["Expired and left out: Last week's boost"]
    assert page["notes"] == []
    assert page["prices"] == {
        "read": False,
        "lines": [NOT_READ, "A new read costs 3 credits of The Odds API."],
        "can_read": True,
        "credits": 3,
    }


def test_reading_prices_is_refused_unless_the_web_app_asks(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    """A form on another website can post here, but it cannot add the header."""
    write_promos(settings)

    for path in POSTS:
        response = client.post(path)

        assert response.status_code == 403
        assert response.json() == {"detail": NOT_FROM_APP}
        assert client.post(path, headers={"X-Sports-Tools": "yes"}).status_code == 403
    assert odds_api.requests == []


def test_the_button_reads_prices_and_the_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    write_promos(settings)

    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 200
    assert len(odds_api.requests) == 1
    page = response.json()
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert lines == command_line("promos")
    # The command line reused the prices the page read: no second request was made.
    assert len(odds_api.requests) == 1
    assert "Expected value: $" in "\n".join(lines)
    assert "Price seen 6 h 0 min ago." in "\n".join(lines)
    prices = page["prices"]
    assert prices["read"] is True
    assert prices["credits"] == 0
    assert prices["lines"] == [
        "Prices read under a minute ago, at Thu Dec 10, 4:00 PM EST. Each price below says "
        "how long ago it was seen at its book.",
        REUSED,
    ]


def test_the_page_keeps_showing_the_prices_read_and_says_how_old_they_are(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    write_promos(settings)
    read = client.post("/api/promos/prices", headers=FROM_APP).json()

    advance(recorder, odds_api, timedelta(minutes=5))
    again = client.post("/api/promos/prices", headers=FROM_APP).json()
    advance(recorder, odds_api, timedelta(hours=2))
    later = client.get("/api/promos").json()

    # Reading again within ten minutes reuses the answer, and opening the page reads nothing.
    assert len(odds_api.requests) == 1
    assert again["prices"]["credits"] == 0
    assert flat(later["promotions"])[:4] == flat(read["promotions"])[:4]
    assert later["prices"]["read"] is True
    assert later["prices"]["credits"] == 3
    assert later["prices"]["lines"][0].startswith("Prices read 2 h 5 min ago, at Thu Dec 10, 4:00")
    assert "Price seen 8 h 5 min ago." in "\n".join(flat(later["promotions"]))

    advance(recorder, odds_api, timedelta(hours=22))
    stale = client.get("/api/promos").json()

    # A day on, the prices are too old to show, and the page says they are not read.
    assert stale["prices"]["read"] is False
    assert stale["prices"]["lines"][0] == NOT_READ
    assert "credits left this month" in stale["prices"]["lines"][-1]
    assert len(odds_api.requests) == 1


def test_the_promotions_page_marks_a_hedge_over_the_bankroll_rules_as_the_command_line_does(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    write_promos(settings)
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 10\nloss_limit = 100\n", encoding="utf-8"
    )

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert "This hedge is over your bankroll rules: the maximum stake allows $10.00." in lines
    assert lines == command_line("promos")


BOOSTED = """
[[promotion]]
name = "Passing boost"
book = "draftkings"
kind = "boosted_price"
odds = 120
max_stake = 20
games = ["Chiefs"]
market = ["player_pass_yds", "player_pass_yds_alternate"]
player = "backer"
pick = "over"
point = 251.5
kickoff_to = 2026-12-13
"""


def test_a_boosted_price_is_read_for_its_one_game_and_the_page_says_what_that_costs(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    recorder: Recorder,
    command_line: Any,
) -> None:
    write_promos(settings, BOOSTED)

    unread = client.get("/api/promos").json()

    # Opening the page reads nothing, not even the free list of games. Until that list is
    # kept, the boosted price counts as one game: a credit for each of its two markets.
    assert odds_api.requests == []
    assert unread["prices"]["credits"] == 2
    assert unread["prices"]["lines"] == [NOT_READ, "A new read costs 2 credits of The Odds API."]

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert lines == command_line("promos")
    assert "The bet, at its boosted price:" in lines
    assert page["prices"]["credits"] == 0
    # The list of games holds no price, so the page gives the age of the prices alone.
    assert page["prices"]["lines"][0].startswith("Prices read under a minute ago")

    advance(recorder, odds_api, timedelta(minutes=30))
    later = client.get("/api/promos").json()

    # Half an hour on the prices are still shown, and reading the one game again costs 2.
    assert len(odds_api.requests) == 2
    assert later["prices"]["read"] is True
    assert later["prices"]["credits"] == 2
    assert later["prices"]["lines"][0].startswith("Prices read 30 min ago")


def test_a_boosted_price_on_a_market_the_sport_is_read_for_adds_nothing_to_the_cost(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    moneyline = BOOSTED.replace(
        'market = ["player_pass_yds", "player_pass_yds_alternate"]', 'market = "h2h"'
    ).replace('player = "backer"\npick = "over"\npoint = 251.5', 'pick = "Cowboys"')
    assert "player" not in moneyline
    write_promos(settings, PROMOS + moneyline)

    unread = client.get("/api/promos").json()

    # The bonus bet has the sport read for its three markets, the moneyline among them.
    assert unread["prices"]["credits"] == 3
    page = client.post("/api/promos/prices", headers=FROM_APP).json()
    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert lines == command_line("promos")
    assert "Dallas Cowboys moneyline +120 at DraftKings" in lines
    assert page["prices"]["credits"] == 0


def test_with_no_active_promotion_there_is_nothing_to_read(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings, "[[promotion]]" + EXPIRED_ONLY)

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert odds_api.requests == []
    assert page["promotions"] == []
    assert page["remarks"] == [
        "No promotion in the file is active.",
        "Expired and left out: Last week's boost",
    ]
    assert page["prices"] == {
        "read": False,
        "lines": [NOTHING_TO_READ],
        "can_read": False,
        "credits": 0,
    }


def test_without_a_promotions_file_the_page_says_how_to_make_one(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    how = (
        f"There is no promotions file at {settings.promos_file}. Copy promos.example.toml to "
        "promos.toml and enter your own, or pass --file."
    )

    for response in (
        client.get("/api/promos"),
        client.post("/api/promos/prices", headers=FROM_APP),
    ):
        assert response.status_code == 200
        page = response.json()
        assert (page["promotions"], page["remarks"], page["notes"]) == ([], [how], [])
        assert page["prices"] == {
            "read": False,
            "lines": [NOTHING_TO_READ],
            "can_read": False,
            "credits": 0,
        }
    assert odds_api.requests == []


def test_a_promotions_file_that_cannot_be_understood_is_an_error(
    client: TestClient, settings: Settings
) -> None:
    write_promos(settings, "[[promotion]]\nname = ")

    response = client.get("/api/promos")

    assert response.status_code == 409
    assert response.json()["detail"].startswith("The promotions file is not valid TOML")


def test_without_a_key_the_page_says_so_and_the_button_cannot_read(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = make_settings(tmp_path)
    write_promos(settings)
    recorder.now = NOW
    # The engine's own way of opening the provider, which stops at the missing key.
    client = make_client(make_engine(recorder, settings, prices=MemoryCache()))

    page = client.get("/api/promos").json()
    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert page["prices"]["can_read"] is False
    assert page["prices"]["lines"] == [NOT_READ, NO_KEY]
    assert response.status_code == 503
    assert response.json() == {"detail": "No API key for The Odds API. Set ODDS_API_KEY in .env."}


# Smart bets


def test_opening_the_smart_bets_page_reads_no_prices_and_shows_the_helpline(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    response = client.get("/api/smart-bets")

    assert response.status_code == 200
    assert odds_api.requests == []
    assert response.json() == {
        "heading": "Smart bets at Thu Dec 10, 4:00 PM EST",
        "summary": [],
        "bets": [],
        "notes": [HELPLINE],
        "prices": {
            "read": False,
            "lines": [NOT_READ, "A new read costs 3 credits of The Odds API."],
            "can_read": True,
            "credits": 3,
        },
    }


def test_the_smart_bets_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    made_up_log(settings)

    response = client.post("/api/smart-bets/prices", headers=FROM_APP)

    assert response.status_code == 200
    page = response.json()
    lines = [page["heading"], *page["summary"], *flat(page["bets"]), *page["notes"]]
    assert lines == command_line("smart-bets")
    assert len(odds_api.requests) == 1
    assert page["summary"][0] == (
        "1 price at FanDuel and DraftKings beats the fair price by 1% or more, in 1 upcoming game."
    )
    # The stakes come from the made-up bankroll rules, with the made-up log counted in.
    assert "on a bankroll of $" in page["summary"][1]
    assert page["bets"][0]["text"] == "1. Dallas Cowboys moneyline +195 at FanDuel"
    assert HELPLINE in page["notes"]
    assert page["prices"]["read"] is True

    # Opening the page afterwards shows the same list from the prices kept.
    assert client.get("/api/smart-bets").json() == page
    assert len(odds_api.requests) == 1


def test_the_smart_bets_page_counts_open_bets_as_the_command_line_does(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    words = {"event": "Cowboys at Chiefs", "event_id": None}
    write_log(settings.bets_file, [bet(id=1, stake=39), bet(id=2, stake=5, **words)])

    page = client.post("/api/smart-bets/prices", headers=FROM_APP).json()

    lines = [page["heading"], *page["summary"], *flat(page["bets"]), *page["notes"]]
    assert lines == command_line("smart-bets")
    assert page["summary"][2].startswith("1 open bet (number 2) was logged in your own words")
    assert (
        "Stake: $1.00, because bets on one game share one maximum stake, and you have $39.00 "
        "on this game in open bets."
    ) in flat(page["bets"])[4]


def test_a_list_with_nothing_on_it_still_shows_the_helpline(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.routes[ODDS_PATH] = []

    page = client.post("/api/smart-bets/prices", headers=FROM_APP).json()

    assert page["summary"] == ["The odds provider shows no upcoming games with prices."]
    assert page["bets"] == []
    assert page["notes"][0] == HELPLINE
    assert page["prices"]["read"] is True


def test_a_used_up_quota_is_reported_and_nothing_is_kept(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.failures.append(httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS")))

    response = client.post("/api/smart-bets/prices", headers=FROM_APP)

    assert response.status_code == 429
    assert response.json() == {"detail": "The Odds API quota for this month is used up"}
    assert client.get("/api/smart-bets").json()["prices"]["read"] is False


def test_a_provider_that_does_not_answer_is_a_bad_gateway(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.failures += [httpx.ConnectError("made-up failure")] * 4

    response = client.post("/api/smart-bets/prices", headers=FROM_APP)

    assert response.status_code == 502
    assert "did not answer" in response.json()["detail"]


# The bet log


def test_before_any_bet_the_log_page_says_how_to_start_one(
    client: TestClient, settings: Settings
) -> None:
    page = client.get("/api/bets").json()

    assert page["heading"] == "Bet log"
    assert page["notice"] == (
        f"There is no bet log at {settings.bets_file} yet. Add a bet with `sports-tools bets "
        "add`, import a file with `sports-tools bets import`, or pass --file."
    )
    assert (page["sections"], page["bets"], page["open"]) == ([], [], None)
    assert page["notes"][-1] == BANKROLL_HELPLINE


def test_the_log_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    made_up_log(settings)

    page = client.get("/api/bets").json()

    report = [page["heading"], *flat(page["sections"]), page["open"], *page["notes"]]
    assert report == command_line("bets", "report")
    assert page["heading"] == "Bet log at Thu Dec 10, 4:00 PM EST: 3 bets, 2 settled and 1 open"
    assert page["notice"] is None
    assert flat([entry["item"] for entry in page["bets"]]) == command_line("bets", "list")
    # Newest first, each with its number and whether it is still open.
    assert [(entry["id"], entry["open"]) for entry in page["bets"]] == [
        (3, True),
        (2, False),
        (1, False),
    ]
    assert page["notes"][-1] == BANKROLL_HELPLINE


def test_a_log_that_cannot_be_read_is_an_error_in_the_engines_words(
    client: TestClient, settings: Settings
) -> None:
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")

    response = client.get("/api/bets")

    assert response.status_code == 409
    assert response.json()["detail"].startswith("The bet log at ")


def test_the_bankroll_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    made_up_log(settings)

    page = client.get("/api/bets/bankroll").json()

    assert [*flat(page["sections"]), *page["notes"]] == command_line("bets", "bankroll")
    assert [section["text"] for section in page["sections"]] == [
        "Bankroll rules",
        "Where it stands at Thu Dec 10, 4:00 PM EST",
    ]
    assert page["sections"][0]["items"][0] == {"text": "Budget: $2,000.00", "items": []}
    assert BANKROLL_HELPLINE in page["notes"][0]


def test_without_bankroll_rules_the_page_says_how_to_set_them(
    client: TestClient, settings: Settings
) -> None:
    page = client.get("/api/bets/bankroll").json()

    assert page["sections"] == []
    assert page["notice"].startswith(f"There are no bankroll rules at {settings.bankroll_file}.")
    assert BANKROLL_HELPLINE in page["notes"][0]

    settings.bankroll_file.write_text("budget = -1\n", encoding="utf-8")
    assert client.get("/api/bets/bankroll").status_code == 409


def test_the_year_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    made_up_log(settings)
    last_year = datetime(2025, 11, 2, 16, 0, tzinfo=EASTERN)
    old = settled("won", id=4, placed=last_year, kickoff=last_year, settled=last_year, payout=40)
    write_log(settings.bets_file, [*read_log(settings.bets_file), old])

    page = client.get("/api/bets/summary").json()
    earlier = client.get("/api/bets/summary", params={"year": 2025}).json()

    assert (page["year"], page["years"]) == (2026, [2025, 2026])
    lines = [*page["title"], *flat(page["sections"]), *page["remarks"], *page["notes"]]
    assert lines == command_line("bets", "summary")
    assert page["title"][1] == "The year is not over, so these totals are not final."
    assert earlier["year"] == 2025
    assert [
        *earlier["title"],
        *flat(earlier["sections"]),
        *earlier["remarks"],
        *earlier["notes"],
    ] == command_line("bets", "summary", "--year", "2025")


def test_a_year_without_a_log_is_empty_and_a_year_that_cannot_be_one_is_refused(
    client: TestClient,
) -> None:
    page = client.get("/api/bets/summary").json()

    assert page["years"] == [2026]
    assert flat(page["sections"]) == ["The log has no bet that settled in 2026."]
    assert client.get("/api/bets/summary", params={"year": "soon"}).status_code == 422
    assert client.get("/api/bets/summary", params={"year": 12}).status_code == 422


# Switched off beyond this machine


def test_the_betting_pages_can_be_switched_off(
    engine: Engine, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings)
    made_up_log(settings)
    client = make_client(engine, betting=False)

    for path in GETS:
        response = client.get(path)
        assert (response.status_code, response.json()) == (403, {"detail": BETTING_OFF})
    for path in POSTS:
        response = client.post(path, headers=FROM_APP)
        assert (response.status_code, response.json()) == (403, {"detail": BETTING_OFF})

    assert odds_api.requests == []
    # The league pages and the backtest hold no money records, so they still answer.
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/backtest").status_code == 200


def test_the_betting_pages_are_never_kept_by_a_browser(client: TestClient) -> None:
    for path in GETS[1:]:
        assert client.get(path).headers["cache-control"] == "no-store"
