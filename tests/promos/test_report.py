from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sports_tools.bets.bankroll import BankrollRules, standing
from sports_tools.odds.models import BookOdds, Event, Market, Outcome, Usage
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos.models import AnyPromotion
from sports_tools.promos.optimizer import Leg, recommend
from sports_tools.promos.report import (
    NOTES,
    PromoReport,
    age,
    american,
    describe,
    game,
    limits,
    money,
    pick,
    render_list,
    render_text,
    when,
)
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    book,
    event,
    moneyline,
    points,
    promotion,
    total,
)

EASTERN = ZoneInfo("America/New_York")
LOCAL_NOW = NOW.astimezone(EASTERN)


def games() -> list[Event]:
    return [
        event(book("fanduel", moneyline(-400, 310)), book("draftkings", moneyline(-380, 300))),
        event(
            book("fanduel", moneyline(-150, 125)),
            book("draftkings", moneyline(-145, 120)),
            event_id="game-2",
            home_team="Third Team",
            away_team="Fourth Team",
            kickoff=KICKOFF + timedelta(hours=3, minutes=25),
        ),
    ]


def report(
    *promotions: AnyPromotion,
    slate: list[Event] | None = None,
    rules: BankrollRules | None = None,
) -> str:
    """The report for the promotions. With `rules`, an empty bet log stands behind them."""
    events = {NFL: games() if slate is None else slate}
    where = standing(rules, [], LOCAL_NOW) if rules else None
    found = recommend(promotions, events, LOCAL_NOW)
    return render_text(PromoReport(LOCAL_NOW, found, standing=where))


def test_money() -> None:
    assert money(17.598) == "$17.60"
    assert money(1234.5) == "$1,234.50"
    assert money(-1.2) == "-$1.20"
    assert money(0.0) == "$0.00"


def test_american() -> None:
    assert american(4.1) == "+310"
    assert american(1.25) == "-400"
    assert american(2.0) == "+100"


def test_when_shows_a_time_in_the_zone_asked_for() -> None:
    moment = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)

    assert when(moment, EASTERN) == "Sun Dec 13, 1:00 PM EST"
    assert when(moment, UTC) == "Sun Dec 13, 6:00 PM UTC"
    assert when(datetime(2026, 12, 14, 5, 5, tzinfo=UTC), EASTERN) == "Mon Dec 14, 12:05 AM EST"
    assert when(datetime(2026, 7, 4, 16, 30, tzinfo=UTC), EASTERN) == "Sat Jul 4, 12:30 PM EDT"


def test_a_time_in_another_year_than_now_carries_its_year() -> None:
    far_off = datetime(2030, 1, 7, 4, 59, tzinfo=UTC)

    assert when(far_off, EASTERN) == "Sun Jan 6, 11:59 PM EST"
    assert when(far_off, EASTERN, LOCAL_NOW) == "Sun Jan 6 2030, 11:59 PM EST"
    assert when(KICKOFF, EASTERN, LOCAL_NOW) == when(KICKOFF, EASTERN)
    # The year is judged in the zone shown: 03:00 UTC on New Year's Day is still 2026 there.
    assert when(datetime(2027, 1, 1, 3, tzinfo=UTC), EASTERN, LOCAL_NOW) == (
        "Thu Dec 31, 10:00 PM EST"
    )


@pytest.mark.parametrize(
    ("elapsed", "text"),
    [
        (timedelta(seconds=40), "under a minute"),
        (timedelta(seconds=-5), "under a minute"),
        (timedelta(minutes=12, seconds=59), "12 min"),
        (timedelta(hours=3, minutes=5), "3 h 5 min"),
        (timedelta(days=2, hours=4, minutes=30), "2 d 4 h"),
    ],
)
def test_age(elapsed: timedelta, text: str) -> None:
    assert age(elapsed) == text


def leg(market: str, outcome: Outcome, book_key: str = "fanduel") -> Leg:
    (recommendation,) = recommend(
        [promotion("bonus_bet", amount=5, book=book_key)],
        {NFL: [event(book(book_key, Market(market, UPDATED, (outcome, Outcome("Other", 2.0)))))]},
        NOW,
    )
    assert recommendation.unhedged is not None
    return recommendation.unhedged.legs[0]


def test_pick_reads_a_bet_out() -> None:
    assert pick(leg("h2h", Outcome("Home Team", 4.1))) == "Home Team moneyline +310 at FanDuel"
    assert pick(leg("h2h", Outcome("Home Team", 4.1), "draftkings")).endswith("at DraftKings")


def test_pick_shows_a_line() -> None:
    (spread_bet, total_bet) = (
        Leg(event(), "fanduel", "spreads", Outcome("Home Team", 1.91, 3.5), UPDATED, chance)
        for chance in [leg("h2h", Outcome("Home Team", 4.1)).chance] * 2
    )
    total_bet = Leg(
        event(), "fanduel", "totals", Outcome("Over", 1.91, 44.5), UPDATED, total_bet.chance
    )
    prop = Leg(
        event(),
        "betmgm",
        "player_pass_yds",
        Outcome("Over", 1.87, 251.5, "Quinn Backer"),
        UPDATED,
        total_bet.chance,
    )
    yes = Leg(event(), "fanduel", "player_anytime_td", Outcome("Yes", 2.5), UPDATED, prop.chance)

    assert pick(spread_bet) == "Home Team +3.5 -110 at FanDuel"
    assert pick(total_bet) == "Over 44.5 -110 at FanDuel"
    assert pick(prop) == "Quinn Backer: Over 251.5 -115 at betmgm"
    assert pick(yes) == "Yes +150 at FanDuel"


def test_game_names_the_teams_and_the_kickoff() -> None:
    known = leg("h2h", Outcome("Home Team", 4.1))
    unknown = Leg(
        event(home_team=None, away_team=None),
        "fanduel",
        "h2h",
        known.outcome,
        UPDATED,
        known.chance,
    )

    assert game(known, EASTERN) == "Away Team at Home Team, Sun Dec 13, 1:00 PM EST"
    assert game(unknown, EASTERN) == "Away team at home team, Sun Dec 13, 1:00 PM EST"


@pytest.mark.parametrize(
    ("entry", "text"),
    [
        (promotion("bonus_bet", amount=25), "FanDuel bonus bet of $25.00"),
        (
            promotion("profit_boost", boost=30, max_stake=50, book="draftkings"),
            "DraftKings 30% profit boost, stake up to $50.00",
        ),
        (
            promotion("profit_boost", boost=33.5, max_stake=50, max_extra=100),
            "FanDuel 33.5% profit boost, stake up to $50.00, extra winnings up to $100.00",
        ),
        (
            promotion("no_sweat", max_stake=100),
            "FanDuel no-sweat bet up to $100.00, 100% back in bonus bets (counted at 70% of "
            "face value) if it loses",
        ),
        (
            promotion("no_sweat", max_stake=100, refund=50, refund_as="cash"),
            "FanDuel no-sweat bet up to $100.00, 50% back in cash if it loses",
        ),
        (
            promotion("deposit_match", amount=100, playthrough=10),
            "FanDuel deposit match: $100.00 bonus once $1,000.00 has been wagered",
        ),
        (
            promotion("bet_and_get", stake=5, bonus=150, bonus_bet_value=65),
            "FanDuel bet $5.00, get $150.00 in bonus bets (counted at 65% of face value)",
        ),
        (
            promotion("bet_and_get", stake=5, bonus=150, requires_win=True),
            "FanDuel bet $5.00, get $150.00 in bonus bets (counted at 70% of face value), only "
            "if the bet wins",
        ),
        (
            promotion("parlay_boost", boost=25, legs=3, max_stake=25, max_extra=50),
            "FanDuel 25% boost on a parlay of 3 legs, stake up to $25.00, extra winnings up "
            "to $50.00",
        ),
        (
            promotion("parlay_insurance", legs=4, max_stake=25),
            "FanDuel insurance on a parlay of 4 legs, stake up to $25.00, 100% back in bonus "
            "bets (counted at 70% of face value) if exactly one leg loses",
        ),
    ],
)
def test_describe(entry: AnyPromotion, text: str) -> None:
    assert describe(entry) == text


def test_limits_list_a_kickoff_window_and_more_than_one_sport() -> None:
    first, last = date(2026, 12, 11), date(2026, 12, 12)
    days = promotion("bonus_bet", amount=5, kickoff_from=first, kickoff_to=last)
    until = promotion("bonus_bet", amount=5, kickoff_to=datetime(2026, 12, 13, 3, tzinfo=EASTERN))
    after = promotion("bonus_bet", amount=5, kickoff_from=date(2026, 12, 19))
    combat = promotion("bonus_bet", amount=5, sport=["mma_mixed_martial_arts", "boxing_boxing"])
    hockey = promotion("bonus_bet", amount=5, sport="icehockey_nhl")

    assert limits(days) == ["games that kick off from Fri Dec 11 to Sat Dec 12"]
    one_day = promotion("bonus_bet", amount=5, kickoff_from=last, kickoff_to=last)
    assert limits(one_day) == ["games that kick off on Sat Dec 12"]
    assert limits(until) == ["games that kick off by Sun Dec 13, 3:00 AM EST"]
    assert limits(after) == ["games that kick off from Sat Dec 19"]
    assert limits(combat) == ["sports: mma_mixed_martial_arts, boxing_boxing"]
    assert limits(hockey) == []


def test_limits_lists_only_what_was_entered() -> None:
    plain = promotion("bonus_bet", amount=25)
    limited = promotion(
        "parlay_boost",
        boost=25,
        legs=3,
        max_stake=25,
        min_odds=-200,
        max_odds=400,
        min_leg_odds=-300,
        markets=["h2h"],
        games=["Home", "Third"],
    )

    assert limits(plain) == []
    assert limits(limited) == [
        "odds of -200 or longer",
        "odds of +400 or shorter",
        "each leg -300 or longer",
        "markets: h2h",
        "games with: Home, Third",
    ]


def test_the_report_for_a_bonus_bet() -> None:
    entry = promotion(
        "bonus_bet",
        name="Sunday bonus bet",
        amount=25,
        expires=datetime(2026, 12, 20, 23, 59, 59, tzinfo=EASTERN),
        terms="One bet. It cannot be split.",
        max_odds=400,
    )

    assert report(entry).splitlines() == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 20, 11:59 PM EST",
        "  Limits: odds of +400 or shorter",
        "  Terms: One bet. It cannot be split.",
        "  Best play:",
        "    Away Team moneyline +310 at FanDuel",
        "      Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 21.9% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Stake: the whole $25.00 bonus bet",
        "    Expected value: $17.00, which is 68% of its face value",
        "  With a hedge, on the same bet:",
        "    Hedge: $61.35 on Home Team moneyline -380 at DraftKings. Price seen 12 min ago.",
        "    Locks in $16.14: $16.15 if the first bet wins, $16.14 if the hedge wins.",
        "",
        *NOTES,
    ]


def test_a_hedge_on_a_different_bet_shows_that_bet() -> None:
    slate = games()
    # DraftKings prices only the second game, so only a bet there can be hedged.
    slate[0] = event(book("fanduel", moneyline(-400, 310)))

    lines = report(promotion("bonus_bet", amount=25), slate=slate).splitlines()

    start = lines.index("  With a hedge, on a different bet:")
    assert lines[start + 1 : start + 8] == [
        "    Away Team moneyline +125 at FanDuel",
        "      Fourth Team at Third Team, Sun Dec 13, 4:25 PM EST",
        "      Fair chance 42.5% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Stake: the whole $25.00 bonus bet",
        "    Hedge: $18.49 on Home Team moneyline -145 at DraftKings. Price seen 12 min ago.",
        "    Locks in $12.75: $12.76 if the first bet wins, $12.75 if the hedge wins.",
    ]


def test_no_hedge_and_one_book() -> None:
    slate = [event(book("fanduel", moneyline(-400, 310)))]

    text = report(promotion("bonus_bet", amount=25), slate=slate)

    assert "      Fair chance 21.6% from 1 book. Price seen 12 min ago." in text
    assert (
        "      Only 1 book prices this line, so its fair chance is a rough estimate, and so "
        "is the value worked out from it."
    ) in text
    assert "  No hedge: DraftKings does not price the other side of a bet that fits." in text


def test_nothing_fits() -> None:
    text = report(promotion("bonus_bet", amount=25, min_odds=1000))

    assert "  No current market fits this promotion's limits." in text
    assert "Best play" not in text


def test_a_deposit_match_and_a_plain_stake() -> None:
    text = report(
        promotion("deposit_match", amount=100, wagering=500),
        promotion("no_sweat", max_stake=100),
    )

    assert "    Stake: the $500.00 of wagering, on bets priced like this one" in text
    assert "    Stake: $100.00" in text


def test_a_parlay_lists_its_legs_and_has_no_hedge() -> None:
    lines = report(promotion("parlay_boost", boost=50, legs=2, max_stake=25)).splitlines()

    start = lines.index("  Best parlay, one leg from each game:")
    assert lines[start + 1 : start + 13] == [
        "    Away Team moneyline +310 at FanDuel",
        "      Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 21.9% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Away Team moneyline +125 at FanDuel",
        "      Fourth Team at Third Team, Sun Dec 13, 4:25 PM EST",
        "      Fair chance 42.5% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Together +822 before the promotion, fair chance 9.3%",
        "    Stake: $25.00",
        "    Expected value: $6.10",
        "  No hedge is worked out for a parlay.",
    ]


def test_a_line_that_four_books_price_carries_no_warning() -> None:
    prices = moneyline(-400, 310)
    books = [book(key, prices) for key in ("fanduel", "draftkings", "betmgm", "pinnacle")]

    text = report(promotion("bonus_bet", amount=25), slate=[event(*books)])

    assert "from 4 books. Price seen 12 min ago." in text
    assert "rough estimate" not in text


TIGHT = BankrollRules(budget=500, max_stake=10, loss_limit=500)


def test_a_stake_and_a_hedge_over_the_bankroll_rules_are_marked_and_not_cut_down() -> None:
    lines = report(promotion("no_sweat", max_stake=100), rules=TIGHT).splitlines()

    stake = lines.index("    Stake: $100.00")
    assert lines[stake + 1] == (
        "    This stake is over your bankroll rules: the maximum stake allows $10.00."
    )
    hedge = next(index for index, line in enumerate(lines) if line.startswith("    Hedge: "))
    assert lines[hedge + 1] == (
        "    This hedge is over your bankroll rules: with the first bet placed, the maximum "
        "stake allows $10.00."
    )
    assert lines[hedge + 2].startswith("    Locks in ")


def test_a_hedge_is_held_to_the_rules_with_the_first_bet_already_placed() -> None:
    # The stake is $60.00 and the hedge $161.50. Each fits a budget of $200 alone, and
    # the two together do not: with the first placed, $140 is left.
    together = BankrollRules(budget=200, max_stake=200, loss_limit=200)

    lines = report(promotion("no_sweat", max_stake=60), rules=together).splitlines()

    assert "    Stake: $60.00" in lines
    assert not any(line.startswith("    This stake is over") for line in lines)
    hedge = next(index for index, line in enumerate(lines) if line.startswith("    Hedge: $161.50"))
    assert lines[hedge + 1] == (
        "    This hedge is over your bankroll rules: with the first bet placed, the budget "
        "allows $140.00."
    )


def test_a_hedge_that_fits_with_the_first_bet_placed_carries_no_warning() -> None:
    enough = BankrollRules(budget=250, max_stake=200, loss_limit=250)

    text = report(promotion("no_sweat", max_stake=60), rules=enough)

    assert "over your bankroll rules" not in text


def test_a_bonus_bet_is_not_your_money_but_its_hedge_is() -> None:
    text = report(promotion("bonus_bet", amount=25), rules=TIGHT)

    assert "This stake is over" not in text
    assert "    This hedge is over your bankroll rules: the maximum stake allows $10.00." in text


def test_a_bonus_bet_takes_nothing_from_the_budget_before_its_hedge() -> None:
    # The hedge is $61.35. A budget of $70 covers it, because the $25 bonus bet is not the
    # owner's money. Were it counted as at risk, only $45 would be left and the hedge
    # would be marked.
    small = BankrollRules(budget=70, max_stake=70, loss_limit=70)

    text = report(promotion("bonus_bet", amount=25), rules=small)

    assert "    Hedge: $61.35 on Home Team moneyline -380 at DraftKings." in text
    assert "over your bankroll rules" not in text


def test_a_deposit_match_is_spread_over_many_bets_so_it_is_not_held_to_one_stake() -> None:
    text = report(promotion("deposit_match", amount=100, wagering=500), rules=TIGHT)

    assert "    Stake: the $500.00 of wagering, on bets priced like this one" in text
    assert "over your bankroll rules" not in text


def test_a_stake_inside_the_rules_or_with_no_rules_carries_no_warning() -> None:
    roomy = BankrollRules(budget=5000, max_stake=2000, loss_limit=5000)
    offer = promotion("no_sweat", max_stake=100)

    assert "over your bankroll rules" not in report(offer, rules=roomy)
    assert "over your bankroll rules" not in report(offer)


def test_the_rule_that_binds_is_named() -> None:
    careful = BankrollRules(budget=500, max_stake=200, loss_limit=50)

    text = report(promotion("no_sweat", max_stake=100), rules=careful)

    assert "    This stake is over your bankroll rules: the loss limit allows $50.00." in text


def boosted_report(*books: BookOdds) -> list[str]:
    offer = promotion(
        "boosted_price",
        book="draftkings",
        odds=130,
        max_stake=10,
        games=["Home"],
        market=["player_points", "player_points_alternate"],
        player="Scorer",
        pick="Over",
        point=24.5,
        kickoff_to=KICKOFF,
    )
    return report(offer, slate=[event(*books)]).splitlines()


def one_sided(key: str) -> BookOdds:
    """A book with the over alone at 24.5, and both sides of the same player's 25.5."""
    alternates = points("Star Scorer", 24.5, -150, None, "player_points_alternate")
    return book(key, alternates, points("Star Scorer", 25.5, -130, -102))


ESTIMATE = (
    "so the margin on the nearest line that book prices in full was taken out of its one "
    "price. Where that could be checked it was about 2.8 points out on average, and a "
    "little high."
)


def test_a_fair_chance_that_rests_on_lines_with_one_side_says_so() -> None:
    full = book("pinnacle", points("Star Scorer", 24.5, -140, 110))

    alone = boosted_report(one_sided("fanduel"))
    several = boosted_report(*(one_sided(key) for key in ("fanduel", "betmgm", "betrivers")))
    one_of_four = boosted_report(
        full, book("betmgm", points("Star Scorer", 24.5, -138, 112)), full, one_sided("fanduel")
    )
    two_of_five = boosted_report(
        full,
        book("betmgm", points("Star Scorer", 24.5, -138, 112)),
        book("lowvig", points("Star Scorer", 24.5, -135, 115)),
        one_sided("fanduel"),
        one_sided("betrivers"),
    )
    none = boosted_report(full, book("betmgm", points("Star Scorer", 24.5, -138, 112)))

    assert f"      It prices one side, {ESTIMATE}" in alone
    # One book is few, and its one side is an estimate: both are said.
    assert any(line.startswith("      Only 1 book prices this line") for line in alone)
    assert f"      None of them prices both sides of it, {ESTIMATE}" in several
    assert any(line.startswith("      Fair chance") and "from 3 books" in line for line in several)
    assert f"      1 of them prices one side of it, {ESTIMATE}" in one_of_four
    assert f"      2 of them price one side of it, {ESTIMATE}" in two_of_five
    assert not any("one side" in line for line in none)


def test_a_promotion_not_worth_using_says_so() -> None:
    slate = [
        event(book("fanduel", moneyline(-110, -110), total(-110, -110))),
        event(book("fanduel", moneyline(-110, -110)), event_id="game-2"),
    ]

    text = report(promotion("parlay_boost", boost=5, legs=2, max_stake=25), slate=slate)

    assert "    Expected value: -$1.39" in text
    assert "    Not worth using at these prices: even the best bet loses money on average." in text


def test_expired_promotions_and_credits_are_reported() -> None:
    entry = promotion("bonus_bet", amount=25)
    lapsed = [
        promotion("bonus_bet", name="Last week's bet", amount=10),
        promotion("no_sweat", name="Old no-sweat", max_stake=50),
    ]
    usage = Usage(remaining=1497, used=3, last_cost=3, as_of=NOW)
    recommendations = recommend([entry], {NFL: games()}, LOCAL_NOW)

    lines = render_text(PromoReport(LOCAL_NOW, recommendations, lapsed, usage)).splitlines()

    assert "Expired and left out: Last week's bet, Old no-sweat" in lines
    assert lines[-1] == (
        "Prices come from The Odds API, which reported 1,497 credits left this month at "
        "Thu Dec 10, 4:00 PM EST."
    )
    unknown = Usage(remaining=None, used=3, last_cost=None, as_of=NOW)
    text = render_text(PromoReport(LOCAL_NOW, recommendations, (), unknown))
    assert "reported an unknown number of credits left" in text


def test_a_report_with_nothing_active() -> None:
    lapsed = [promotion("bonus_bet", name="Last week's bet", amount=10)]

    assert render_text(PromoReport(LOCAL_NOW, [], lapsed)).splitlines() == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "No promotion in the file is active.",
        "",
        "Expired and left out: Last week's bet",
    ]


def test_render_list_shows_the_file_as_it_was_read() -> None:
    entries = [
        promotion("bonus_bet", name="Current", amount=25, terms="One bet."),
        promotion("bonus_bet", name="Lapsed", amount=10, expires=NOW - timedelta(days=1)),
    ]

    assert render_list(entries, LOCAL_NOW).splitlines() == [
        "Current: FanDuel bonus bet of $25.00",
        "  No expiry",
        "  Terms: One bet.",
        "",
        "Lapsed: FanDuel bonus bet of $10.00",
        "  Expires Wed Dec 9, 4:00 PM EST",
        "  Expired: it is left out of the recommendations.",
    ]
    assert render_list([], LOCAL_NOW) == "The promotions file has no promotions."


def test_an_expiry_in_another_year_shows_the_year() -> None:
    far_off = promotion("bonus_bet", name="Later", amount=25, expires=NOW.replace(year=2030))

    assert render_list([far_off], LOCAL_NOW).splitlines()[1] == (
        "  Expires Tue Dec 10 2030, 4:00 PM EST"
    )
