import math
from datetime import timedelta
from itertools import combinations, product

import pytest

from sports_tools.odds.consensus import fair_chances, selection
from sports_tools.odds.maths import fair_probabilities
from sports_tools.odds.models import Event, Market, Outcome
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos import optimizer, valuation
from sports_tools.promos.models import AnyPromotion
from sports_tools.promos.optimizer import PARLAY_POOL, Leg, Recommendation, position, recommend
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    book,
    event,
    moneyline,
    points,
    price,
    promotion,
    spread,
    total,
)


def slate() -> list[Event]:
    """Three games. FanDuel and DraftKings price them all, and a third book the first."""
    return [
        event(
            book("fanduel", moneyline(-250, 205), spread(-110, -110), total(-105, -115)),
            book("draftkings", moneyline(-245, 200), spread(-112, -108), total(-110, -110)),
            book("pinnacle", moneyline(-240, 215)),
        ),
        event(
            book("fanduel", moneyline(130, -155)),
            book("draftkings", moneyline(135, -160)),
            event_id="game-2",
            kickoff=KICKOFF + timedelta(hours=3),
        ),
        event(
            book("fanduel", moneyline(-400, 310)),
            book("draftkings", moneyline(-380, 300)),
            event_id="game-3",
        ),
    ]


def one(entry: AnyPromotion, games: list[Event] | None = None) -> Recommendation:
    (recommendation,) = recommend([entry], {NFL: slate() if games is None else games}, NOW)
    return recommendation


def only_leg(recommendation: Recommendation) -> Leg:
    assert recommendation.unhedged is not None
    (leg,) = recommendation.unhedged.legs
    return leg


def fair(prices: list[tuple[float, float]], side: int) -> float:
    """The consensus chance of one side, from each book's two American prices."""
    chances = [
        fair_probabilities([price(first), price(second)], "power")[side] for first, second in prices
    ]
    return sum(chances) / len(chances)


def test_a_bonus_bet_goes_on_the_longest_price() -> None:
    recommendation = one(promotion("bonus_bet", amount=25))

    leg = only_leg(recommendation)
    assert (leg.event.event_id, leg.market, leg.outcome.name) == ("game-3", "h2h", "Away Team")
    assert leg.book == "fanduel"
    assert leg.price == price(310)
    assert leg.updated == UPDATED
    assert leg.chance.books == 2
    assert leg.probability == pytest.approx(fair([(-400, 310), (-380, 300)], 1))
    assert leg.fair_return == pytest.approx(leg.probability * leg.price)
    unhedged = recommendation.unhedged
    assert unhedged is not None
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(25.0 * 3.1 * leg.probability)
    assert unhedged.hedge is None
    assert unhedged.hedge_leg is None
    assert recommendation.worth_using


def test_a_bonus_bet_is_hedged_at_the_other_book() -> None:
    hedged = one(promotion("bonus_bet", amount=25)).hedged

    assert hedged is not None
    assert hedged.hedge is not None
    assert hedged.hedge_leg is not None
    (leg,) = hedged.legs
    assert (leg.event.event_id, leg.outcome.name) == ("game-3", "Away Team")
    assert hedged.stake == 25.0
    # The other side of the same game, at the book the promotion is not at.
    assert hedged.hedge_leg.book == "draftkings"
    assert hedged.hedge_leg.outcome.name == "Home Team"
    assert hedged.hedge_leg.price == price(-380)
    assert hedged.hedge_leg.probability == pytest.approx(1.0 - leg.probability)
    assert hedged.hedge == valuation.bonus_bet(25.0, price(310)).hedge(price(-380))
    assert hedged.hedge.stake == 61.35
    assert hedged.hedge.guaranteed == pytest.approx(16.14, abs=0.005)
    assert hedged.expected_value == pytest.approx(hedged.hedge.guaranteed, abs=0.01)


def test_a_promotion_at_draftkings_is_hedged_at_fanduel() -> None:
    hedged = one(promotion("bonus_bet", amount=25, book="draftkings")).hedged

    assert hedged is not None
    assert hedged.hedge_leg is not None
    assert hedged.legs[0].book == "draftkings"
    assert hedged.legs[0].price == price(300)
    assert hedged.hedge_leg.book == "fanduel"
    assert hedged.hedge_leg.price == price(-400)


def test_odds_limits_are_kept() -> None:
    capped = only_leg(one(promotion("bonus_bet", amount=25, max_odds=250)))
    floored = only_leg(one(promotion("deposit_match", amount=50, wagering=500, min_odds=250)))

    assert (capped.event.event_id, capped.outcome.name) == ("game-1", "Away Team")
    assert capped.price == price(205)
    assert (floored.event.event_id, floored.outcome.name) == ("game-3", "Away Team")


def test_markets_are_kept() -> None:
    leg = only_leg(one(promotion("bonus_bet", amount=25, markets=["spreads", "totals"])))

    # Only the first game has spreads and totals, and the over is its longest price there.
    assert (leg.event.event_id, leg.market) == ("game-1", "totals")
    assert (leg.outcome.name, leg.outcome.point) == ("Over", 44.5)


def test_only_games_inside_the_kickoff_window_count() -> None:
    # The second game kicks off three hours after the others.
    early = promotion("bonus_bet", amount=25, kickoff_to=KICKOFF + timedelta(hours=1))
    late = promotion("bonus_bet", amount=25, kickoff_from=KICKOFF + timedelta(hours=1))
    never = promotion("bonus_bet", amount=25, kickoff_to=KICKOFF - timedelta(days=1))

    assert only_leg(one(early)).event.event_id == "game-3"
    assert only_leg(one(late)).event.event_id == "game-2"
    assert one(never).unhedged is None


def test_a_parlay_takes_no_leg_from_a_game_outside_the_window() -> None:
    boost = promotion("parlay_boost", boost=30, legs=2, max_stake=10)
    windowed = promotion(
        "parlay_boost", boost=30, legs=2, max_stake=10, kickoff_to=KICKOFF + timedelta(hours=1)
    )

    anywhere = one(boost).unhedged
    inside = one(windowed).unhedged
    assert anywhere is not None
    assert inside is not None
    assert {leg.event.event_id for leg in inside.legs} == {"game-1", "game-3"}
    # With only one game left in the window there is no parlay of two to make.
    alone = promotion(
        "parlay_boost", boost=30, legs=2, max_stake=10, kickoff_from=KICKOFF + timedelta(hours=1)
    )
    assert one(alone).unhedged is None


def test_a_promotion_for_two_sports_takes_its_legs_from_both() -> None:
    fights = [
        event(
            book("fanduel", moneyline(-150, 125)),
            book("draftkings", moneyline(-145, 120)),
            event_id="fight-1",
            sport="mma_mixed_martial_arts",
        )
    ]
    bouts = [
        event(
            book("fanduel", moneyline(-120, 100)),
            book("draftkings", moneyline(-118, 102)),
            event_id="bout-1",
            sport="boxing_boxing",
        )
    ]
    both = promotion(
        "parlay_boost",
        boost=30,
        legs=2,
        max_stake=10,
        sport=["mma_mixed_martial_arts", "boxing_boxing"],
    )
    events = {"mma_mixed_martial_arts": fights, "boxing_boxing": bouts, NFL: slate()}

    (recommendation,) = recommend([both], events, NOW)

    assert recommendation.unhedged is not None
    assert {leg.event.event_id for leg in recommendation.unhedged.legs} == {"fight-1", "bout-1"}


def test_games_are_kept() -> None:
    games = slate()
    games[1] = event(
        book("fanduel", moneyline(130, -155)),
        book("draftkings", moneyline(135, -160)),
        event_id="game-2",
        home_team="Other Side",
        away_team=None,
    )

    leg = only_leg(one(promotion("bonus_bet", amount=25, games=["other"]), games))

    assert leg.event.event_id == "game-2"
    assert leg.outcome.name == "Home Team"


def test_a_game_that_has_kicked_off_is_left_out() -> None:
    games = slate()
    games[2] = event(
        book("fanduel", moneyline(-400, 310)),
        book("draftkings", moneyline(-380, 300)),
        event_id="game-3",
        kickoff=NOW - timedelta(minutes=5),
    )

    leg = only_leg(one(promotion("bonus_bet", amount=25), games))

    assert (leg.event.event_id, leg.outcome.name) == ("game-1", "Away Team")


def test_an_expired_promotion_gets_no_recommendation() -> None:
    lapsed = promotion("bonus_bet", amount=25, expires=NOW - timedelta(hours=1))
    current = promotion("bonus_bet", amount=10, expires=NOW + timedelta(hours=1))

    recommendations = recommend([lapsed, current], {NFL: slate()}, NOW)

    assert [recommendation.promotion for recommendation in recommendations] == [current]


def test_nothing_fits() -> None:
    no_prices = one(promotion("bonus_bet", amount=25), [])
    no_sport = recommend([promotion("bonus_bet", amount=25, sport="icehockey_nhl")], {}, NOW)
    too_long = one(promotion("bonus_bet", amount=25, min_odds=5000))
    not_at_book = one(promotion("bonus_bet", amount=25), [event(book("draftkings"))])

    for recommendation in (no_prices, *no_sport, too_long, not_at_book):
        assert recommendation.unhedged is None
        assert recommendation.hedged is None
        assert not recommendation.worth_using


def test_a_price_with_no_fair_chance_is_never_recommended() -> None:
    # Only one side is shown, so the book's margin can't be taken out of it.
    one_sided = Market("h2h", UPDATED, (Outcome("Home Team", price(900)),))

    recommendation = one(promotion("bonus_bet", amount=25), [event(book("fanduel", one_sided))])

    assert recommendation.unhedged is None


def test_no_hedge_when_the_other_book_has_no_matching_line() -> None:
    games = [
        event(
            book("fanduel", moneyline(-250, 205), spread(-110, -110, -3.5)),
            # DraftKings has no moneyline, and its spread is on another line.
            book("draftkings", spread(-110, -110, -4.0)),
        )
    ]

    recommendation = one(promotion("bonus_bet", amount=25), games)

    assert recommendation.unhedged is not None
    assert recommendation.hedged is None


def test_no_hedge_when_the_other_book_is_missing_or_the_line_has_three_sides() -> None:
    alone = one(promotion("bonus_bet", amount=25), [event(book("fanduel", moneyline(-250, 205)))])

    def three_way(home: float, away: float, draw: float) -> Market:
        return Market(
            "h2h",
            UPDATED,
            (Outcome("Home Team", home), Outcome("Away Team", away), Outcome("Draw", draw)),
        )

    drawn = one(
        promotion("bonus_bet", amount=25),
        [
            event(
                book("fanduel", three_way(2.1, 3.6, 3.3)),
                book("draftkings", three_way(2.0, 3.8, 3.4)),
            )
        ],
    )

    assert alone.unhedged is not None
    assert alone.hedged is None
    assert only_leg(drawn).outcome.name == "Away Team"
    assert drawn.hedged is None


def test_the_best_hedged_bet_can_differ_from_the_best_unhedged_one() -> None:
    games = [
        # The longest price, but the other book does not price this game.
        event(book("fanduel", moneyline(-400, 320))),
        event(
            book("fanduel", moneyline(-300, 250)),
            book("draftkings", moneyline(-290, 240)),
            event_id="game-2",
        ),
    ]

    recommendation = one(promotion("bonus_bet", amount=100), games)

    assert only_leg(recommendation).event.event_id == "game-1"
    assert recommendation.hedged is not None
    assert recommendation.hedged.legs[0].event.event_id == "game-2"
    assert recommendation.hedged.hedge == valuation.bonus_bet(100.0, price(250)).hedge(price(-290))


def test_a_profit_boost_is_staked_up_to_where_the_cap_is_reached() -> None:
    entry = promotion("profit_boost", boost=50, max_stake=50, max_extra=20)
    games = [event(book("fanduel", moneyline(-400, 310)), book("draftkings", moneyline(-380, 300)))]

    long_shot = one(entry.model_copy(update={"min_odds": 100}), games)
    anything = one(entry, games)

    leg = only_leg(long_shot)
    assert leg.outcome.name == "Away Team"
    unhedged = long_shot.unhedged
    assert unhedged is not None
    # At +310 the boost adds 1.55 for each dollar, so 20 extra is reached at 12.90.
    assert unhedged.stake == 12.9
    assert unhedged.expected_value == pytest.approx(
        leg.probability * (12.9 * 3.1 + 12.9 * 1.55) - (1 - leg.probability) * 12.9
    )
    # A capped boost is worth more on the favourite, where the extra is won more often.
    favourite = only_leg(anything)
    assert favourite.outcome.name == "Home Team"
    assert anything.unhedged is not None
    assert anything.unhedged.stake == 50.0
    assert anything.unhedged.expected_value > unhedged.expected_value


def test_a_profit_boost_without_a_cap_uses_the_whole_stake() -> None:
    entry = promotion("profit_boost", boost=30, max_stake=50, book="draftkings")

    recommendation = one(entry)

    leg = only_leg(recommendation)
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.stake == 50.0
    assert recommendation.unhedged.expected_value == pytest.approx(
        50.0 * (leg.probability * valuation.boosted_price(leg.price, 0.3) - 1.0)
    )
    assert recommendation.hedged is not None
    assert recommendation.hedged.hedge_leg is not None
    assert recommendation.hedged.hedge_leg.book == "fanduel"


def test_a_no_sweat_bet_goes_long_because_the_refund_covers_a_loss() -> None:
    recommendation = one(promotion("no_sweat", max_stake=100))

    leg = only_leg(recommendation)
    assert (leg.event.event_id, leg.outcome.name) == ("game-3", "Away Team")
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.stake == 100.0
    assert recommendation.unhedged.expected_value == pytest.approx(
        leg.probability * 310.0 - (1 - leg.probability) * 30.0
    )
    assert recommendation.hedged is not None
    assert recommendation.hedged.hedge is not None
    # A loss still leaves 70 of value, so less has to be hedged than the full payout.
    assert recommendation.hedged.hedge.stake == round((310.0 + 30.0) / price(-380), 2)


def test_a_deposit_match_is_wagered_where_the_margin_is_smallest() -> None:
    recommendation = one(promotion("deposit_match", amount=100, playthrough=10))

    leg = only_leg(recommendation)
    unhedged = recommendation.unhedged
    assert unhedged is not None
    assert unhedged.stake == 1000.0
    assert unhedged.expected_value == pytest.approx(100.0 - 1000.0 * (1.0 - leg.fair_return))
    # No other bet at the book gives less away.
    best = max(
        chance * decimal
        for chance, decimal in [
            (fair([(-250, 205), (-245, 200), (-240, 215)], 0), price(-250)),
            (fair([(-250, 205), (-245, 200), (-240, 215)], 1), price(205)),
            (fair([(130, -155), (135, -160)], 0), price(130)),
            (fair([(130, -155), (135, -160)], 1), price(-155)),
            (fair([(-400, 310), (-380, 300)], 0), price(-400)),
            (fair([(-400, 310), (-380, 300)], 1), price(310)),
            (fair([(-110, -110), (-112, -108)], 0), price(-110)),
            (fair([(-110, -110), (-112, -108)], 1), price(-110)),
            (fair([(-105, -115), (-110, -110)], 0), price(-105)),
            (fair([(-105, -115), (-110, -110)], 1), price(-115)),
        ]
    )
    assert leg.fair_return == pytest.approx(best)


def test_a_bet_and_get_that_needs_a_win_goes_on_a_favourite() -> None:
    either = one(promotion("bet_and_get", stake=5, bonus=150))
    must_win = one(promotion("bet_and_get", stake=5, bonus=150, requires_win=True))

    leg = only_leg(must_win)
    assert (leg.event.event_id, leg.outcome.name) == ("game-3", "Home Team")
    assert must_win.unhedged is not None
    assert either.unhedged is not None
    assert must_win.unhedged.stake == either.unhedged.stake == 5.0
    assert must_win.unhedged.expected_value == pytest.approx(
        leg.probability * (5.0 * (leg.price - 1.0) + 105.0) - (1 - leg.probability) * 5.0
    )
    # Paid either way, the bonus is worth its whole value less a few cents of margin.
    assert either.unhedged.expected_value == pytest.approx(105.0, abs=0.25)
    assert either.unhedged.expected_value > must_win.unhedged.expected_value


def test_position_matches_each_kind_to_its_valuation() -> None:
    bonus = promotion("bonus_bet", amount=25)
    boost = promotion("profit_boost", boost=30, max_stake=50, max_extra=9)
    no_sweat = promotion("no_sweat", max_stake=100, refund_as="cash")
    match = promotion("deposit_match", amount=100, wagering=400)
    get = promotion("bet_and_get", stake=5, bonus=100, bonus_bet_value=60, requires_win=True)

    assert position(bonus, 2.5) == valuation.bonus_bet(25.0, 2.5)  # type: ignore[arg-type]
    assert position(boost, 2.5) == valuation.profit_boost(20.0, 2.5, 0.3, 9.0)  # type: ignore[arg-type]
    assert position(no_sweat, 2.5) == valuation.no_sweat(100.0, 2.5, 1.0)  # type: ignore[arg-type]
    assert position(match, 2.5) == valuation.deposit_match(100.0, 400.0, 2.5)  # type: ignore[arg-type]
    assert position(get, 2.5) == valuation.bet_and_get(5.0, 2.5, 60.0, requires_win=True)  # type: ignore[arg-type]


def every_parlay(games: list[Event], book_key: str, legs: int) -> list[tuple[Leg, ...]]:
    """Every parlay of `legs` legs at a book with one leg from each game, by brute force."""
    chances = fair_chances(games)
    by_game = []
    for game in games:
        offered = game.book(book_key)
        assert offered is not None
        by_game.append(
            [
                Leg(
                    game,
                    book_key,
                    market.key,
                    outcome,
                    market.updated,
                    chances[selection(game, market, outcome)],
                )
                for market in offered.markets
                for outcome in market.outcomes
            ]
        )
    return [parlay for chosen in combinations(by_game, legs) for parlay in product(*chosen)]


def best_boost_by_brute_force(games: list[Event], book_key: str, legs: int, boost: float) -> float:
    return max(
        valuation.parlay_boost(
            25.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], boost
        )
        for parlay in every_parlay(games, book_key, legs)
    )


def test_a_small_parlay_boost_takes_the_legs_that_give_least_away() -> None:
    entry = promotion("parlay_boost", boost=5, legs=3, max_stake=25, book="draftkings")

    recommendation = one(entry)

    unhedged = recommendation.unhedged
    assert unhedged is not None
    # One leg from each game, in the order the games kick off.
    assert [leg.event.event_id for leg in unhedged.legs] == ["game-1", "game-3", "game-2"]
    assert all(leg.book == "draftkings" for leg in unhedged.legs)
    prices = [leg.price for leg in unhedged.legs]
    chances = [leg.probability for leg in unhedged.legs]
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(
        valuation.parlay_boost(25.0, prices, chances, 0.05)
    )
    assert unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "draftkings", 3, 0.05)
    )
    # A parlay is never hedged.
    assert recommendation.hedged is None


def test_a_large_parlay_boost_moves_to_longer_legs() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25)

    unhedged = one(entry).unhedged

    assert unhedged is not None
    # The legs that give least away are not the best here: a boost multiplies the
    # profit, and there is more profit to multiply on the long shots.
    assert [(leg.event.event_id, leg.outcome.name) for leg in unhedged.legs] == [
        ("game-1", "Away Team"),
        ("game-2", "Away Team"),
    ]
    assert unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 2, 0.5)
    )


def test_parlay_insurance_is_tried_on_every_parlay() -> None:
    unhedged = one(promotion("parlay_insurance", legs=2, max_stake=25)).unhedged

    assert unhedged is not None
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(
        max(
            valuation.parlay_insurance(
                25.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], 0.7
            )
            for parlay in every_parlay(slate(), "fanduel", 2)
        )
    )


def test_with_too_many_parlays_to_try_a_search_swaps_legs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    small = promotion("parlay_boost", boost=5, legs=3, max_stake=25, book="draftkings")
    large = promotion("parlay_boost", boost=50, legs=2, max_stake=25)

    least_away = one(small).unhedged
    longer = one(large).unhedged

    # The search starts from the legs that give least away, which is where a small boost
    # belongs, and reaches the longer legs a large boost belongs on one swap at a time.
    assert least_away is not None
    assert least_away.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "draftkings", 3, 0.05)
    )
    assert longer is not None
    assert [(leg.event.event_id, leg.outcome.name) for leg in longer.legs] == [
        ("game-1", "Away Team"),
        ("game-2", "Away Team"),
    ]
    assert longer.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 2, 0.5)
    )


def test_a_search_keeps_the_parlay_s_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)

    possible = one(promotion("parlay_boost", boost=50, legs=2, max_stake=25, max_odds=150))
    impossible = one(promotion("parlay_boost", boost=50, legs=2, max_stake=25, max_odds=-150))

    assert possible.unhedged is not None
    assert valuation.parlay_price([leg.price for leg in possible.unhedged.legs]) <= price(150)
    assert impossible.unhedged is None


def test_a_search_moves_off_a_start_that_is_shorter_than_the_limits_allow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Every game's best start is the favourite, and two favourites together are about
    # -178, far short of the +300 the promotion asks for.
    games = [
        event(book("fanduel", moneyline(-400, 300)), event_id=f"game-{index}") for index in range(4)
    ]
    entry = promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_odds=300)
    every = one(entry, games).unhedged
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)

    searched = one(entry, games).unhedged

    assert every is not None
    assert searched is not None
    assert valuation.parlay_price([leg.price for leg in searched.legs]) >= price(300)
    assert searched.expected_value == pytest.approx(every.expected_value)


def test_a_search_trades_a_longer_leg_for_a_shorter_one_at_the_edge_of_the_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [(-250, 200), (-300, 240), (-500, 375), (-150, 125)]
    games = [
        event(book("fanduel", moneyline(home, away)), event_id=f"game-{index}")
        for index, (home, away) in enumerate(lines)
    ]
    entry = promotion("parlay_insurance", legs=3, max_stake=25, min_odds=400, max_odds=1500)
    every = one(entry, games).unhedged
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)

    searched = one(entry, games).unhedged
    monkeypatch.setattr(optimizer, "_better_by_two_swaps", lambda *_: None)
    one_leg_at_a_time = one(entry, games).unhedged

    assert every is not None
    assert searched is not None
    assert one_leg_at_a_time is not None
    assert searched.legs == every.legs
    assert [(leg.event.event_id, leg.outcome.name) for leg in searched.legs] == [
        ("game-0", "Home Team"),
        ("game-1", "Away Team"),
        ("game-2", "Home Team"),
    ]
    # No single swap gets there: the longer leg fits only once another leg is shorter.
    assert one_leg_at_a_time.expected_value < searched.expected_value - 0.5


def test_a_search_returns_nothing_when_no_swap_reaches_the_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    games = [
        event(book("fanduel", moneyline(-400, 300)), event_id=f"game-{index}") for index in range(4)
    ]

    too_long = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_odds=5000), games)
    too_short = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, max_odds=-300), games)

    assert too_long.unhedged is None
    assert too_short.unhedged is None


def test_a_search_handles_more_legs_than_its_pool_of_games(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    monkeypatch.setattr(optimizer, "PARLAY_POOL", 1)

    unhedged = one(promotion("parlay_boost", boost=50, legs=3, max_stake=25)).unhedged

    assert unhedged is not None
    assert len({leg.event.event_id for leg in unhedged.legs}) == 3
    assert unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 3, 0.5)
    )


def test_parlay_limits_are_kept() -> None:
    short_legs = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_leg_odds=250))
    combined = one(
        promotion("parlay_boost", boost=25, legs=2, max_stake=25, max_extra=5, max_odds=250)
    )
    impossible = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, max_odds=-150))

    # Only one game has a leg at +250 or longer, and a parlay needs two.
    assert short_legs.unhedged is None
    assert combined.unhedged is not None
    price_together = valuation.parlay_price([leg.price for leg in combined.unhedged.legs])
    assert price_together <= price(250)
    assert combined.unhedged.stake == round(5 / (0.25 * (price_together - 1.0)), 2)
    assert impossible.unhedged is None


def test_a_parlay_needs_enough_games() -> None:
    recommendation = one(promotion("parlay_insurance", legs=4, max_stake=25))

    assert recommendation.unhedged is None
    assert recommendation.hedged is None


def test_a_search_starts_from_a_bounded_pool_of_games(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    games = [
        event(book("fanduel", moneyline(-110 - index, -110)), event_id=f"game-{index:02}")
        for index in range(PARLAY_POOL + 3)
    ]

    unhedged = one(promotion("parlay_boost", boost=1, legs=2, max_stake=10), games).unhedged

    assert unhedged is not None
    assert len({leg.event.event_id for leg in unhedged.legs}) == 2
    best = max(
        valuation.parlay_boost(
            10.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], 0.01
        )
        for parlay in every_parlay(games, "fanduel", 2)
    )
    assert unhedged.expected_value == pytest.approx(best)


def boosted(**settings: object) -> AnyPromotion:
    values: dict[str, object] = {
        "book": "draftkings",
        "odds": 130,
        "max_stake": 20,
        "games": ["Home"],
        "market": "player_points",
        "player": "Scorer",
        "pick": "Over",
        "point": 29.5,
        "expires": NOW + timedelta(days=30),
    }
    # A setting given as None is left out of the file, as a bet on a team has no player.
    entered = {key: value for key, value in (values | settings).items() if value is not None}
    return promotion("boosted_price", **entered)


def test_a_boosted_price_is_valued_at_its_own_price_against_the_books_fair_chance() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("betmgm", points("Star Scorer", 29.5, -125, -105)),
        book("fanduel", points("Star Scorer", 30.5, -104, -128)),
    )

    found = one(boosted(), [game])

    chance = fair([(-120, -106), (-125, -105)], 0)
    leg = only_leg(found)
    assert (leg.book, leg.market, leg.price) == ("draftkings", "player_points", price(130))
    assert (leg.outcome.name, leg.outcome.point) == ("Over", 29.5)
    assert leg.outcome.description == "Star Scorer"
    assert (leg.probability, leg.chance.books) == (pytest.approx(chance), 2)
    assert found.unhedged is not None
    assert found.unhedged.stake == 20
    assert found.unhedged.expected_value == pytest.approx(20 * (chance * 1.3 - (1 - chance)))
    # FanDuel shows another line, so it neither prices the bet nor hedges it.
    assert found.hedged is None
    assert found.remarks == (
        "Without the boost, the books read pay: Draftkings -120, Betmgm -125.",
    )


def test_a_boosted_price_is_hedged_with_the_other_side_at_the_other_book() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = one(boosted(), [game])

    assert found.hedged is not None
    assert found.hedged.hedge is not None
    assert found.hedged.hedge_leg is not None
    hedge_leg, hedge = found.hedged.hedge_leg, found.hedged.hedge
    assert (hedge_leg.book, hedge_leg.outcome.name, hedge_leg.price) == (
        "fanduel",
        "Under",
        price(-108),
    )
    # $20 at +130 wins $26 or loses $20. The hedge at -108 leaves the same either way.
    assert hedge.stake == pytest.approx(46 / price(-108), abs=0.01)
    assert hedge.profit_if_bet_wins == pytest.approx(hedge.profit_if_hedge_wins, abs=0.02)
    assert hedge.guaranteed > 0


def estimate(alternate: float, main: tuple[float, float]) -> float:
    """What a book's one price is worth once its margin on its full line is taken out."""
    over, _ = main
    fair_main = fair_probabilities([price(over), price(main[1])], "power")[0]
    exponent = math.log(fair_main) / math.log(1 / price(over))
    return float((1 / price(alternate)) ** exponent)


def test_a_line_with_one_side_is_valued_by_the_margin_on_the_book_s_full_line() -> None:
    # 24.5 has the over alone. FanDuel prices the same player on both sides at 25.5.
    # DraftKings prices nothing of his in full, so it has no margin to take out.
    game = event(
        book("draftkings", points("Star Scorer", 24.5, -125)),
        book("fanduel", points("Star Scorer", 24.5, -156), points("Star Scorer", 25.5, -130, -102)),
    )

    found = one(boosted(point=24.5), [game])

    leg = only_leg(found)
    expected = estimate(-156, (-130, -102))
    assert (leg.chance.books, leg.chance.estimated) == (1, 1)
    assert leg.probability == pytest.approx(expected)
    # The margin came out: the estimate is below what -156 implies, which is 60.9%.
    assert 0.55 < expected < 1 / price(-156)
    assert found.unhedged is not None
    assert found.unhedged.expected_value == pytest.approx(20 * (expected * 1.3 - (1 - expected)))
    assert found.hedged is None
    assert found.remarks == (
        "Without the boost, the books read pay: Draftkings -125, Fanduel -156.",
    )


def test_a_book_s_full_line_counts_before_its_estimate_and_each_book_counts_once() -> None:
    alternate = "player_points_alternate"
    game = event(
        # A full line at the number itself, and the same over again among the alternates.
        book(
            "draftkings",
            points("Star Scorer", 29.5, -120, None, alternate),
            points("Star Scorer", 29.5, -120, -106),
        ),
        # The over alone at the number, and a full line a point away.
        book(
            "fanduel",
            points("Star Scorer", 29.5, -128, None, alternate),
            points("Star Scorer", 30.5, -104, -128),
        ),
        # A full line among the alternates.
        book("pinnacle", points("Star Scorer", 29.5, -115, -105, alternate)),
        # The over alone and nothing in full: it is left out.
        book("betmgm", points("Star Scorer", 29.5, -125, None, alternate)),
    )

    leg = only_leg(one(boosted(market=["player_points", alternate]), [game]))

    chances = [
        fair([(-120, -106)], 0),
        estimate(-128, (-104, -128)),
        fair([(-115, -105)], 0),
    ]
    assert (leg.chance.books, leg.chance.estimated) == (3, 1)
    assert leg.probability == pytest.approx(sum(chances) / 3)
    # The bet is shown in the market of the first book that prices it in full.
    assert leg.market == "player_points"


def test_a_boosted_price_that_one_book_shows_implies_one_chance() -> None:
    game = event(book("fanduel", points("Star Scorer", 24.5, -150)))

    found = one(boosted(point=24.5), [game])

    assert found.remarks[1:] == (
        "Without the boost, the books read pay: Fanduel -150.",
        "The boosted price breaks even at a 43.5% chance. The prices without it imply 60.0%, "
        "with each book's margin still in them.",
    )


@pytest.mark.parametrize(
    "settings",
    [
        {"player": "Nobody"},
        {"point": 31.5},
        {"pick": "Under", "point": 24.5},
        {"market": "player_rebounds"},
    ],
)
def test_a_boosted_price_the_books_do_not_show_says_what_to_check(
    settings: dict[str, object],
) -> None:
    game = event(
        book(
            "draftkings", points("Star Scorer", 29.5, -120, -106), points("Star Scorer", 24.5, -300)
        )
    )

    found = one(boosted(**settings), [game])

    assert (found.unhedged, found.hedged) == (None, None)
    assert found.remarks == (optimizer.NOT_FOUND,)


def test_a_boosted_price_is_valued_on_one_game_when_its_team_has_several_to_come() -> None:
    # The same team plays again two days on, where the other book prices another line.
    tonight = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("betmgm", points("Star Scorer", 29.5, -125, -105)),
    )
    next_game = event(
        book("draftkings", points("Star Scorer", 29.5, -160, 130)),
        book("fanduel", points("Star Scorer", 29.5, -150, 120)),
        event_id="game-2",
        kickoff=KICKOFF + timedelta(days=2),
    )

    found = one(boosted(), [next_game, tonight])

    leg = only_leg(found)
    assert leg.event.event_id == "game-1"
    assert leg.probability == pytest.approx(fair([(-120, -106), (-125, -105)], 0))
    # FanDuel prices the other side in the later game only, which is no hedge for this one.
    assert found.hedged is None
    assert found.remarks == (
        "Without the boost, the books read pay: Draftkings -120, Betmgm -125.",
    )
    # A kickoff window chooses the later game, and its prices and its hedge with it.
    later = one(boosted(kickoff_from=KICKOFF + timedelta(days=1)), [next_game, tonight])
    assert only_leg(later).event.event_id == "game-2"
    assert later.hedged is not None
    assert later.hedged.hedge_leg is not None
    assert later.hedged.hedge_leg.event.event_id == "game-2"
    assert later.remarks == (
        "Without the boost, the books read pay: Draftkings -160, Fanduel -150.",
    )


def test_a_boosted_price_does_not_pass_to_the_next_game_once_its_own_has_kicked_off() -> None:
    tonight = event(book("draftkings", points("Star Scorer", 29.5, -120, -106)))
    next_week = event(
        book("draftkings", points("Star Scorer", 29.5, -160, 130)),
        event_id="game-2",
        kickoff=KICKOFF + timedelta(days=7),
    )
    in_play = KICKOFF + timedelta(hours=1)

    (found,) = recommend([boosted()], {NFL: [next_week, tonight]}, in_play)

    # The same player and the same line are priced for next week, and are not this bet.
    assert (found.unhedged, found.hedged) == (None, None)
    assert found.remarks == (optimizer.KICKED_OFF,)


def test_part_of_a_name_that_fits_two_players_is_not_valued() -> None:
    game = event(
        book(
            "draftkings",
            points("Jay Brown", 29.5, -120, -106),
            points("Kay Brown", 29.5, 150, -190),
        ),
        book("fanduel", points("Kay Brown", 29.5, 145, -180)),
    )

    both = one(boosted(player="Brown"), [game])
    one_of_them = one(boosted(player="jay brown"), [game])

    assert (both.unhedged, both.hedged) == (None, None)
    assert both.remarks == (
        "More than one bet fits what was entered: Jay Brown: Over, Kay Brown: Over. "
        "Give enough of the name to tell them apart.",
    )
    leg = only_leg(one_of_them)
    assert leg.outcome.description == "Jay Brown"
    assert one_of_them.remarks == ("Without the boost, the books read pay: Draftkings -120.",)
    # The other player's under at the other book is no hedge for this one.
    assert one_of_them.hedged is None


def test_part_of_a_name_that_fits_both_teams_is_not_valued() -> None:
    game = event(book("fanduel", moneyline(-150, 125)), book("draftkings", moneyline(-145, 120)))

    found = one(boosted(market="h2h", pick="team", point=None, player=None), [game])

    assert found.unhedged is None
    assert found.remarks == (
        "More than one bet fits what was entered: Away Team, Home Team. "
        "Give enough of the name to tell them apart.",
    )


def test_a_boosted_price_with_no_game_still_to_come_says_so() -> None:
    game = event(book("draftkings", points("Star Scorer", 29.5, -120, -106)))

    elsewhere = one(boosted(games=["Elsewhere"]), [game])
    too_late = one(boosted(kickoff_to=KICKOFF - timedelta(days=1)), [game])

    assert elsewhere.remarks == (optimizer.NO_GAME,)
    assert too_late.remarks == (optimizer.NO_GAME,)
    assert (elsewhere.unhedged, elsewhere.hedged) == (None, None)


def test_a_hedge_is_in_the_market_the_other_book_prices_it_in() -> None:
    alternate = "player_points_alternate"
    game = event(
        # The first full line read is among the alternates, so the bet is shown there.
        book("pinnacle", points("Star Scorer", 29.5, -115, -105, alternate)),
        # The owner's other book prices the same line in full in the main market.
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = one(boosted(market=["player_points", alternate]), [game])

    assert only_leg(found).market == alternate
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    hedge_leg = found.hedged.hedge_leg
    assert (hedge_leg.book, hedge_leg.market) == ("fanduel", "player_points")
    assert (hedge_leg.outcome.name, hedge_leg.price) == ("Under", price(-108))


def test_a_hedge_carries_how_much_of_the_bet_s_fair_chance_is_an_estimate() -> None:
    alternate = "player_points_alternate"
    game = event(
        # The over alone at the number, and a full line a point away: an estimate.
        book(
            "betmgm",
            points("Star Scorer", 29.5, -128, None, alternate),
            points("Star Scorer", 30.5, -104, -128),
        ),
        # The owner's other book prices the line in full, so it can hedge the bet.
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = one(boosted(market=["player_points", alternate]), [game])

    leg = only_leg(found)
    assert (leg.chance.books, leg.chance.estimated) == (2, 1)
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    # The hedge's chance is the rest of the bet's, so it is as rough as the bet's is.
    hedge_chance = found.hedged.hedge_leg.chance
    assert hedge_chance.probability == pytest.approx(1 - leg.probability)
    assert (hedge_chance.books, hedge_chance.estimated) == (2, 1)


def test_a_boosted_price_can_be_on_a_team() -> None:
    game = event(
        book("fanduel", moneyline(-150, 125)),
        book("draftkings", moneyline(-145, 120)),
    )

    found = one(boosted(market="h2h", pick="away", point=None, player=None, odds=160), [game])

    leg = only_leg(found)
    assert (leg.outcome.name, leg.price) == ("Away Team", price(160))
    assert leg.probability == pytest.approx(fair([(-150, 125), (-145, 120)], 1))
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    assert found.hedged.hedge_leg.outcome.name == "Home Team"


def test_a_side_is_spelled_out_where_a_team_is_named_by_part_of_its_name() -> None:
    # "Over" must not be found inside a team called the Rovers.
    sides = (Outcome("Rovers", price(-150)), Outcome("Wanderers", price(125)))
    rovers = event(
        book("draftkings", Market("h2h", UPDATED, sides)),
        home_team="Rovers",
        away_team="Wanderers",
    )

    over = boosted(market="h2h", pick="over", point=None, player=None, games=["Rovers"])
    team = boosted(market="h2h", pick="rover", point=None, player=None, games=["Rovers"])

    assert one(over, [rovers]).remarks == (optimizer.NOT_FOUND,)
    assert one(team, [rovers]).remarks != (optimizer.NOT_FOUND,)
