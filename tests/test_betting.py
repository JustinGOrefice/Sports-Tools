"""What the command line and the web service share for the promotions' prices."""

from sports_tools.betting import with_game
from sports_tools.odds.consensus import fair_chances
from sports_tools.odds.models import Market, Outcome
from tests.promos.builders import UPDATED, book, event, moneyline, price


def points(player: str, line: float, over: float, under: float) -> Market:
    sides = (
        Outcome("Over", price(over), line, player),
        Outcome("Under", price(under), line, player),
    )
    return Market("player_points", UPDATED, sides)


def test_one_game_s_further_markets_are_added_to_the_game_and_not_beside_it() -> None:
    sport_wide = [
        event(book("fanduel", moneyline(-150, 125)), book("draftkings", moneyline(-145, 120))),
        event(book("fanduel", moneyline(130, -155)), event_id="game-2"),
    ]
    props = points("Star Scorer", 29.5, -120, -106)
    one_game = event(
        # A market the game already has from this book is not taken a second time.
        book("fanduel", moneyline(-150, 125), props),
        book("betmgm", props),
    )

    merged = with_game(sport_wide, one_game)

    assert [game.event_id for game in merged] == ["game-1", "game-2"]
    first = merged[0]
    assert [found.book for found in first.books] == ["fanduel", "draftkings", "betmgm"]
    assert [market.key for market in first.books[0].markets] == ["h2h", "player_points"]
    assert [market.key for market in first.books[1].markets] == ["h2h"]
    assert merged[1] is sport_wide[1]
    # Each book's line counts once, whichever read brought it.
    chances = fair_chances(merged)
    assert {chance.books for key, chance in chances.items() if key.market == "h2h"} == {1, 2}
    assert {chance.books for key, chance in chances.items() if key.market != "h2h"} == {2}


def test_a_game_the_sport_wide_read_did_not_bring_is_added() -> None:
    sport_wide = [event(book("fanduel", moneyline(-150, 125)))]
    other = event(book("fanduel", points("Star Scorer", 29.5, -120, -106)), event_id="game-9")

    assert with_game(sport_wide, other) == [*sport_wide, other]
    assert with_game([], other) == [other]
