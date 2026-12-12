"""The bets commands, run against a stand-in for The Odds API with made-up games and bets."""

from datetime import datetime
from pathlib import Path

import pytest

from sports_tools import cli
from sports_tools.bets.bankroll import HELPLINE
from sports_tools.bets.log import read_log
from sports_tools.cli import main
from sports_tools.config import Settings
from sports_tools.odds.consensus import CONSENSUS_BOOKS
from sports_tools.promos.models import PENNSYLVANIA
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENTS_PATH,
    ODDS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    event_json,
    standard_odds_api,
)

# The Thursday before the fake games, and half an hour before they kick off on Sunday.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)

RULES = "budget = 100\nmax_stake = 15\nloss_limit = 50\n"

# A made-up game a week after the fake ones.
NEXT_EVENT_ID = "00112233445566778899aabbccddeeff"

MONEYLINE = ("--book", "fanduel", "--game", "chiefs", "--market", "h2h", "--pick", "cowboys")
SPREAD = ("--book", "draftkings", "--game", "kansas", "--market", "spreads", "--pick", "chiefs")


class Bets:
    """Runs `sports-tools bets` at a time the test sets, against the fake odds provider."""

    def __init__(self, settings: Settings, odds_api: FakeOddsApi) -> None:
        self.settings = settings
        self.odds_api = odds_api
        self.now = THURSDAY

    def at(self, now: datetime) -> None:
        self.now = now
        self.odds_api.now = now.timestamp()

    def __call__(self, *arguments: str) -> int:
        return main(["bets", *arguments], settings=self.settings, odds=self.odds_api.client())


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
    )


@pytest.fixture
def bets(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Bets:
    runner = Bets(settings, standard_odds_api())
    runner.at(THURSDAY)
    monkeypatch.setattr(cli, "current_time", lambda: runner.now)
    return runner


@pytest.fixture
def two_bets(bets: Bets, capsys: pytest.CaptureFixture[str]) -> Bets:
    """A log with a moneyline at FanDuel and a spread at DraftKings on the first fake game."""
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    assert bets("add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "20") == 0
    capsys.readouterr()
    return bets


def test_a_bet_on_a_game_is_matched_to_the_providers_game_for_free(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Logged bet #1: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "Run `sports-tools bets close` within an hour of kickoff to read its closing price.",
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.selection, bet.placed) == (EVENT_ID, "Dallas Cowboys", THURSDAY)
    assert bet.kickoff == datetime(2026, 12, 13, 13, 0, tzinfo=PENNSYLVANIA)
    # The list of games is free, and no prices were read.
    assert bets.odds_api.used == 0
    assert [request.partition("?")[0] for request in bets.odds_api.requests] == [EVENTS_PATH]


def test_a_bet_in_your_own_words_needs_no_lookup_and_gets_no_closing_price(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--event", "Three-leg parlay", "--kickoff", "2026-12-13T16:25"),
        *("--market", "parlay", "--pick", "Three legs", "--odds", "+595", "--stake", "5"),
        *("--bonus-bet", "--note", "Made up", "--placed", "2026-12-09T20:15"),
    )

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "Logged bet #1: Three legs (parlay) +595 at FanDuel, $5.00 bonus bet",
        "    Three-leg parlay, Sun Dec 13, 4:25 PM EST",
        "It will not get a closing price: that needs --game and a moneyline, spread or total.",
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.bonus_bet, bet.notes) == (None, True, "Made up")
    assert bet.placed == datetime(2026, 12, 9, 20, 15, tzinfo=PENNSYLVANIA)
    assert bets.odds_api.requests == []


def test_a_prop_on_a_looked_up_game_keeps_your_own_words(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds"),
        *("--pick", "Made-up Passer Over 249.5", "--odds", "-115", "--stake", "5"),
    )

    assert code == 0
    assert capsys.readouterr().out.splitlines()[2] == (
        "It will not get a closing price: that needs --game and a moneyline, spread or total."
    )
    (bet,) = read_log(settings.bets_file)
    assert (bet.selection, bet.event_id) == ("Made-up Passer Over 249.5", EVENT_ID)
    assert bet.event == "Dallas Cowboys at Kansas City Chiefs"


def test_a_prop_names_its_player(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "draftkings", "--game", "chiefs", "--market", "player_pass_yds"),
        *("--pick", "Over", "--point", "250.5", "--player", "Made-up Passer"),
        *("--odds", "-115", "--stake", "5"),
    )

    assert code == 0
    assert capsys.readouterr().out.splitlines()[0] == (
        "Logged bet #1: Made-up Passer Over 250.5 (player_pass_yds) -115 at DraftKings, $5.00"
    )
    (bet,) = read_log(settings.bets_file)
    assert (bet.player, bet.selection, bet.point) == ("Made-up Passer", "Over", 250.5)


def test_a_bet_on_a_team_names_no_player(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets("add", *MONEYLINE, "--player", "Made-up Passer", "--odds", "+180", "--stake", "5")

    assert code == 1
    assert "a moneyline, a spread or a total is on a team" in capsys.readouterr().err
    assert not settings.bets_file.exists()


@pytest.mark.parametrize(("market", "pick"), [("spreads", "chiefs"), ("totals", "over")])
def test_a_spread_or_a_total_on_a_game_needs_its_line(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], market: str, pick: str
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", market, "--pick", pick),
        *("--odds", "-110", "--stake", "10"),
    )

    assert code == 1
    assert capsys.readouterr().err.strip() == (
        "error: a spread or a total on a game needs its line. Add --point, such as --point -6.5."
    )
    assert not settings.bets_file.exists()
    assert bets.odds_api.requests == []


def test_a_total_is_logged_as_over_or_under(bets: Bets, settings: Settings) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "lions", "--market", "totals", "--pick", "over"),
        *("--point", "44.5", "--odds", "-110", "--stake", "10"),
    )

    assert code == 0
    (bet,) = read_log(settings.bets_file)
    assert (bet.selection, bet.point, bet.event_id) == ("Over", 44.5, OTHER_EVENT_ID)
    assert bet.event == "Green Bay Packers at Detroit Lions"


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        (
            ("--game", "s", "--pick", "x", "--odds", "150"),
            "error: s fits more than one team: Dallas Cowboys, Detroit Lions, "
            "Green Bay Packers, Kansas City Chiefs. Say which.",
        ),
        (
            ("--game", "eagles", "--pick", "x", "--odds", "150"),
            "error: no listed game has a team called eagles. Check the name, or log the "
            "bet with --event instead.",
        ),
        (
            ("--game", "chiefs", "--pick", "s", "--odds", "150"),
            "error: s does not pick one side of Dallas Cowboys at Kansas City Chiefs. "
            "Name one of the teams.",
        ),
        (
            ("--game", "chiefs", "--pick", "chiefs", "--odds", "50"),
            "error: the bet cannot be saved:\n"
            "  odds: American odds are at least +100 or at most -100, not 50.0",
        ),
        (
            ("--event", "A game", "--kickoff", "soon", "--pick", "chiefs", "--odds", "150"),
            "error: --kickoff: soon is not a date or a time, such as 2026-12-13T13:00",
        ),
    ],
)
def test_a_bet_that_cannot_be_logged_says_why_and_is_not_saved(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    error: str,
) -> None:
    code = bets("add", "--book", "fanduel", "--market", "h2h", "--stake", "10", *arguments)

    assert code == 1
    assert capsys.readouterr().err.strip() == error
    assert not settings.bets_file.exists()


def in_play_then_next_week(bets: Bets) -> None:
    """The provider lists the Chiefs game in play, and their game a week later."""
    bets.odds_api.routes[EVENTS_PATH] = [
        event_json(),
        event_json(
            NEXT_EVENT_ID,
            commence_time="2026-12-20T18:00:00Z",
            home_team="Las Vegas Raiders",
            away_team="Kansas City Chiefs",
        ),
    ]
    bets.at(SUNDAY.replace(hour=13, minute=5))


def test_a_bet_placed_after_kickoff_is_not_matched_to_the_teams_next_game(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    in_play_then_next_week(bets)

    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 1
    assert capsys.readouterr().err.strip() == (
        "error: Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, "
        "so it is not matched to a game. Log it with --event instead. If it was placed "
        "before kickoff, give that time with --placed and the day of the game with --kickoff."
    )
    assert not settings.bets_file.exists()


def test_a_bet_logged_after_kickoff_is_on_the_game_it_was_placed_on(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    in_play_then_next_week(bets)
    late = ("--odds", "+180", "--stake", "10", "--placed", "2026-12-10")

    assert bets("add", *MONEYLINE, *late, "--kickoff", "2026-12-13") == 0

    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "It will not get a closing price: the game has kicked off.",
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.kickoff) == (EVENT_ID, SUNDAY.replace(hour=13, minute=0))


def test_a_bet_logged_late_is_matched_only_when_the_day_of_its_game_is_given(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # On Monday the Chiefs' Sunday game has ended, and only next week's is listed.
    bets.odds_api.routes[EVENTS_PATH] = [
        event_json(
            NEXT_EVENT_ID,
            commence_time="2026-12-20T18:00:00Z",
            home_team="Las Vegas Raiders",
            away_team="Kansas City Chiefs",
        )
    ]
    bets.at(SUNDAY.replace(day=14))
    late = ("--pick", "chiefs", "--odds", "-150", "--stake", "10", "--placed", "2026-12-13T12:00")
    chiefs = ("--book", "fanduel", "--game", "chiefs", "--market", "h2h")

    assert bets("add", *chiefs, *late) == 1
    assert capsys.readouterr().err.strip() == (
        "error: the bet was placed a while ago, and a game that has ended is no longer "
        "listed. If it is on Kansas City Chiefs at Las Vegas Raiders, add --kickoff "
        "2026-12-20 to confirm it. If not, log it with --event instead."
    )

    assert bets("add", *chiefs, *late, "--kickoff", "2026-12-13") == 1
    assert capsys.readouterr().err.strip() == (
        "error: no listed game with a team called chiefs kicks off on 2026-12-13. A game "
        "that has ended is no longer listed: log the bet with --event instead."
    )
    assert not settings.bets_file.exists()

    assert bets("add", *chiefs, *late, "--kickoff", "2026-12-20") == 0
    (bet,) = read_log(settings.bets_file)
    assert bet.event_id == NEXT_EVENT_ID


def test_the_day_of_the_game_picks_it_among_a_teams_listed_games(
    bets: Bets, settings: Settings
) -> None:
    in_play_then_next_week(bets)
    bets.at(THURSDAY)
    chiefs = ("--book", "fanduel", "--game", "chiefs", "--market", "h2h", "--pick", "raiders")

    assert bets("add", *chiefs, "--odds", "+240", "--stake", "5", "--kickoff", "2026-12-20") == 0

    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.selection) == (NEXT_EVENT_ID, "Las Vegas Raiders")
    assert bet.event == "Kansas City Chiefs at Las Vegas Raiders"


def test_a_stake_over_the_bankroll_rules_is_logged_with_a_warning(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "25") == 0
    over = capsys.readouterr().out
    assert bets("add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "15") == 0
    within = capsys.readouterr().out
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "40", "--bonus-bet") == 0
    bonus = capsys.readouterr().out

    assert over.splitlines()[-1] == (
        "This stake is over your bankroll rules: the maximum stake allowed $15.00. "
        "It is logged all the same, because the log holds every bet."
    )
    assert "bankroll rules" not in within
    # A bonus bet's stake is not the owner's money, so the rules do not apply to it.
    assert "bankroll rules" not in bonus
    assert len(read_log(settings.bets_file)) == 3


def test_the_bankroll_command_shows_the_rules_and_the_most_they_allow(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert two_bets("bankroll") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Bankroll rules",
        "  Budget: $100.00",
        "  Maximum stake: $15.00",
        "  Loss limit: $50.00 a month",
        "  Counting every bet in the log",
        "",
        "Where it stands at Thu Dec 10, 4:00 PM EST",
        "  Settled bets: $0.00",
        "  On open bets: $30.00 of your own money",
        "  Bankroll now: $70.00",
        (
            "  Lost this month, since Tue Dec 1, 12:00 AM EST: $0.00, which leaves $20.00 "
            "before the loss limit, with the open bets counted as lost"
        ),
        "  The most the rules allow on a new bet now: $15.00, the maximum stake.",
        "",
        (
            "`smart-bets` never suggests a stake beyond these rules, and `promos` marks a "
            "stake or a hedge that is over them. " + HELPLINE
        ),
    ]


def test_the_bankroll_command_works_before_any_bet_and_needs_its_rules(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("bankroll") == 1
    assert capsys.readouterr().err.strip() == (
        f"error: there are no bankroll rules at {settings.bankroll_file}. Copy "
        "bankroll.example.toml to bankroll.toml and set your own budget, maximum stake "
        "and loss limit."
    )

    other = tmp_path / "other.toml"
    other.write_text(RULES, encoding="utf-8")

    assert bets("bankroll", "--rules", str(other)) == 0
    assert "  Bankroll now: $100.00" in capsys.readouterr().out


def test_the_list_shows_the_log_and_can_leave_out_settled_bets(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("settle", "1", "lost") == 0
    capsys.readouterr()

    assert two_bets("list") == 0
    everything = capsys.readouterr().out
    assert two_bets("list", "--open") == 0
    still_open = capsys.readouterr().out

    assert everything.splitlines() == [
        "#2 open: Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
        "#1 lost -$10.00: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
    ]
    assert still_open.splitlines() == everything.splitlines()[:2]


def test_a_command_that_reads_the_log_says_so_when_there_is_none(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in (["list"], ["report"], ["summary"], ["close"], ["settle", "1", "won"]):
        assert bets(*command) == 1
        assert capsys.readouterr().err.strip() == (
            f"error: there is no bet log at {settings.bets_file} yet. Add a bet with "
            "`sports-tools bets add`, import a file with `sports-tools bets import`, or "
            "pass --file."
        )


def test_settling_a_bet_records_how_it_ended(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))

    assert two_bets("settle", "1", "won") == 0
    won = capsys.readouterr().out
    assert (
        two_bets("settle", "2", "cash_out", "--payout", "12.50", "--on", "12/13/2026 2:45 PM") == 0
    )
    cashed_out = capsys.readouterr().out

    assert won.splitlines() == [
        "Settled bet #1 as won: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    It won $18.00.",
    ]
    assert cashed_out.splitlines()[-1] == "    It lost $7.50."
    first, second = read_log(settings.bets_file)
    assert (first.result, first.settled) == ("won", two_bets.now)
    assert (second.result, second.payout) == ("cash_out", 12.5)
    assert second.settled == datetime(2026, 12, 13, 14, 45, tzinfo=PENNSYLVANIA)


def test_a_push_breaks_even_and_a_wrong_settlement_changes_nothing(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("settle", "2", "push") == 0
    assert capsys.readouterr().out.splitlines()[-1] == "    It broke even."

    assert two_bets("settle", "1", "cash_out") == 1
    assert capsys.readouterr().err.strip() == (
        "error: the bet cannot be saved:\n  a cashed-out bet needs its payout"
    )
    assert two_bets("settle", "9", "won") == 1
    assert capsys.readouterr().err.strip() == "error: the log has no bet 9"
    assert two_bets("settle", "1", "won", "--on", "later") == 1
    assert "--on: later is not a date or a time" in capsys.readouterr().err
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "push"]


def test_closing_prices_are_not_read_until_a_game_is_about_to_kick_off(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("close") == 0

    assert capsys.readouterr().out.splitlines() == [
        "No open bet kicks off in the next 60 minutes, so no price was read.",
        "The next is bet #1, Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST.",
    ]
    # Nothing was asked of the provider beyond the two free lookups that logged the bets.
    assert two_bets.odds_api.used == 0
    assert len(two_bets.odds_api.requests) == 2


def test_close_reads_the_closing_price_of_each_open_bet_at_its_own_book(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)

    assert two_bets("close") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Closing prices at Sun Dec 13, 12:30 PM EST",
        "#1 Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing price: +180, seen 30 min before kickoff. You took the same price, "
            "an edge of -3.8% at the closing fair chance."
        ),
        "#2 Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: -6.5 at -110, seen 30 min before kickoff. Your price pays "
            "2.3% more, an edge of -2.4% at the closing fair chance."
        ),
        "",
        (
            "Prices come from The Odds API, which reported 498 credits left this month at "
            "Sun Dec 13, 12:30 PM EST."
        ),
    ]
    # One call for the two markets the open bets are on, across the consensus books.
    request = two_bets.odds_api.requests[-1]
    assert request.startswith(f"{ODDS_PATH}?markets=h2h%2Cspreads&")
    assert f"bookmakers={'%2C'.join(sorted(CONSENSUS_BOOKS))}" in request
    assert two_bets.odds_api.used == 2
    moneyline, spread = read_log(settings.bets_file)
    assert (moneyline.closing_odds, moneyline.closing_point) == (180, None)
    assert (spread.closing_odds, spread.closing_point, spread.closing_fair) == (-110, -6.5, 0.5)
    assert moneyline.closing_seen == spread.closing_seen == SUNDAY


def test_close_says_which_bets_it_found_no_price_for(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The fake provider has no prices for the second game, and no totals at all.
    total = ("--market", "totals", "--pick", "under", "--point", "44.5", "--odds", "-110")
    assert bets("add", "--book", "fanduel", "--game", "lions", *total, "--stake", "10") == 0
    capsys.readouterr()
    bets.at(SUNDAY)

    assert bets("close", "--within", "45") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[1:3] == [
        "#1 Under 44.5 -110 at FanDuel, $10.00",
        "    No closing price: your book shows no price for this market now.",
    ]
    assert read_log(settings.bets_file)[0].closing_odds is None


def test_close_wants_a_window_and_a_settled_bet_is_left_alone(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    assert two_bets("settle", "1", "void") == 0
    assert two_bets("settle", "2", "void") == 0
    capsys.readouterr()

    assert two_bets("close", "--within", "0") == 1
    assert capsys.readouterr().err.strip() == "error: --within is a number of minutes above zero"
    assert two_bets("close") == 0
    assert capsys.readouterr().out.strip() == (
        "No open bet kicks off in the next 60 minutes, so no price was read."
    )
    assert two_bets.odds_api.used == 0


def test_a_failure_at_the_odds_provider_is_reported_and_the_log_is_kept(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before = settings.bets_file.read_text(encoding="utf-8")
    two_bets.at(SUNDAY)
    del two_bets.odds_api.routes[ODDS_PATH]

    assert two_bets("close") == 1
    assert capsys.readouterr().err.startswith("error: ")
    assert settings.bets_file.read_text(encoding="utf-8") == before


def test_the_report_and_the_summary_cover_the_whole_log(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    assert two_bets("close") == 0
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    assert two_bets("settle", "1", "won") == 0
    assert two_bets("settle", "2", "lost") == 0
    capsys.readouterr()

    assert two_bets("report") == 0
    report = capsys.readouterr().out
    assert two_bets("summary") == 0
    summary = capsys.readouterr().out
    assert two_bets("summary", "--year", "2025") == 0
    last_year = capsys.readouterr().out

    assert report.splitlines()[:13] == [
        "Bet log at Sun Dec 13, 4:20 PM EST: 2 bets, 2 settled and 0 open",
        "",
        "Results",
        "  Record: 1 won, 1 lost",
        "  Staked: $30.00 of your own money. Returned: $28.00.",
        "  Overall: profit -$2.00, a return of -6.7%",
        "  FanDuel: 1 bet, $10.00 staked, profit +$18.00, a return of +180.0%",
        "  DraftKings: 1 bet, $20.00 staked, profit -$20.00, a return of -100.0%",
        "",
        "Closing-line value",
        "  2 bets with a closing price, seen 30 min before kickoff on average.",
        "  Ahead of the close: 1. Level: 1. Behind: 0.",
        (
            "  Where the line did not move (2 bets), your price paid +1.1% against the "
            "closing price on average."
        ),
    ]
    assert report.splitlines()[-1] == HELPLINE
    assert summary.splitlines()[:8] == [
        "Betting record for 2026: bets settled from Jan 1 to Dec 31, Eastern time",
        "The year is not over, so these totals are not final.",
        "",
        "All bets: 2 settled",
        "  Winning bets: 1, winnings of $18.00",
        "  Losing bets: 1, losses of $20.00",
        "  Bets that broke even: 0",
        "  Net: -$2.00",
    ]
    assert "not a tax calculation" in summary
    assert "The log has no bet that settled in 2025." in last_year


def test_a_csv_file_is_imported_once(
    two_bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "from-a-spreadsheet.csv"
    source.write_text(
        "Placed,Book,Event,Market,Selection,Point,Odds,Stake\n"
        "12/9/2026 8:15 PM,FanDuel,Made-up game,totals,Over,44.5,-108,15\n"
        "12/9/2026,draftkings,Made-up game,h2h,Home Team,,+150,5\n",
        encoding="utf-8",
    )

    assert two_bets("import", str(source)) == 0
    first = capsys.readouterr().out.strip()
    assert two_bets("import", str(source)) == 0
    second = capsys.readouterr().out.strip()

    assert first == f"Added 2 bets from {source} to {settings.bets_file}."
    assert second == (
        f"Added 0 bets from {source} to {settings.bets_file}. Left out 2 bets already in the log."
    )
    log = read_log(settings.bets_file)
    assert [bet.id for bet in log] == [1, 2, 3, 4]
    assert log[2].placed == datetime(2026, 12, 9, 20, 15, tzinfo=PENNSYLVANIA)


def test_an_import_with_a_mistake_names_the_line_and_adds_nothing(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "wrong.csv"
    source.write_text(
        "placed,book,event,market,selection,odds,stake\n"
        "2026-12-09,fanduel,Made-up game,h2h,Home Team,+150,5\n"
        "2026-12-09,another book,Made-up game,h2h,Home Team,+150,5\n",
        encoding="utf-8",
    )

    assert bets("import", str(source)) == 1
    error = capsys.readouterr().err
    assert "line 3" in error
    assert "book" in error
    assert bets("import", str(tmp_path / "absent.csv")) == 1
    assert "could not be read" in capsys.readouterr().err
    assert not settings.bets_file.exists()


def test_the_log_can_be_another_file(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "elsewhere" / "log.csv"
    other.parent.mkdir()

    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10", "--file", str(other)) == 0
    assert bets("list", "--file", str(other)) == 0

    assert "#1 open: Dallas Cowboys moneyline +180" in capsys.readouterr().out
    assert not settings.bets_file.exists()


def test_without_a_key_the_commands_that_read_no_prices_still_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: THURSDAY)
    settings = Settings(
        None,
        tmp_path / "cache",
        None,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
    )
    in_words = ("--book", "fanduel", "--event", "A made-up game", "--market", "h2h")

    assert (
        main(
            ["bets", "add", *in_words, "--pick", "Home", "--odds", "-120", "--stake", "12"],
            settings=settings,
        )
        == 0
    )
    assert main(["bets", "report"], settings=settings) == 0
    assert "1 bet, 0 settled and 1 open" in capsys.readouterr().out

    # Looking a game up needs the key, and says so.
    assert (
        main(["bets", "add", *MONEYLINE, "--odds", "+180", "--stake", "10"], settings=settings) == 1
    )
    assert "ODDS_API_KEY" in capsys.readouterr().err
