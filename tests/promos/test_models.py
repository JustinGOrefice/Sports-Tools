from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sports_tools.odds.models import Event
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos.models import (
    BetAndGet,
    BonusBet,
    BoostedPrice,
    DepositMatch,
    NoSweat,
    ParlayBoost,
    ParlayInsurance,
    ProfitBoost,
    PromoFileError,
    load_promotions,
    parse_promotions,
)
from tests.promos.builders import promotion

EASTERN = ZoneInfo("America/New_York")
EXAMPLE = Path(__file__).parents[2] / "promos.example.toml"


def test_the_example_file_shows_every_kind() -> None:
    promotions = load_promotions(EXAMPLE)

    assert [type(entry) for entry in promotions] == [
        BonusBet,
        ProfitBoost,
        NoSweat,
        DepositMatch,
        BetAndGet,
        ParlayBoost,
        BoostedPrice,
        ParlayInsurance,
    ]
    # The examples are made up, and none of them lapses while the file is being read.
    assert all(entry.name.startswith("Example") for entry in promotions)
    assert all(entry.active(datetime.now(UTC)) for entry in promotions)


def test_a_promotion_with_only_what_it_needs() -> None:
    entry = promotion("bonus_bet", amount=25)

    assert isinstance(entry, BonusBet)
    assert entry.amount == 25.0
    assert entry.book == "fanduel"
    assert entry.other_book == "draftkings"
    assert entry.expires is None
    assert entry.active(datetime.now(UTC))
    assert entry.sport == NFL
    assert entry.markets == ("h2h", "spreads", "totals")
    assert entry.terms == ""
    assert entry.min_price is None
    assert entry.max_price is None
    assert entry.accepts(1.01)
    assert entry.accepts(50.0)
    assert promotion("bonus_bet", amount=25, book="draftkings").other_book == "fanduel"


def test_a_date_expires_at_the_end_of_that_day_in_eastern_time() -> None:
    (entry,) = parse_promotions(
        '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        "expires = 2026-12-20\n"
    )

    end = datetime(2026, 12, 20, 23, 59, 59, tzinfo=EASTERN)
    assert entry.expires == end
    assert entry.active(end)
    assert not entry.active(end + timedelta(seconds=1))


def test_a_time_without_a_zone_is_eastern_time() -> None:
    (entry,) = parse_promotions(
        '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        "expires = 2026-12-20T19:00:00\n"
    )

    assert entry.expires == datetime(2026, 12, 20, 19, 0, tzinfo=EASTERN)


def test_a_time_with_a_zone_is_kept() -> None:
    (entry,) = parse_promotions(
        '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        "expires = 2026-12-20T19:00:00-08:00\n"
    )

    assert entry.expires == datetime(2026, 12, 21, 3, 0, tzinfo=UTC)


BONUS = '[[promotion]]\nname = "A"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'


def test_a_kickoff_window_given_in_days_runs_from_the_first_to_the_end_of_the_last() -> None:
    (entry,) = parse_promotions(BONUS + "kickoff_from = 2026-12-11\nkickoff_to = 2026-12-12\n")

    first = datetime(2026, 12, 11, tzinfo=EASTERN)
    last = datetime(2026, 12, 12, 23, 59, 59, tzinfo=EASTERN)
    assert (entry.kickoff_from, entry.kickoff_to) == (first, last)
    assert entry.covers(first)
    assert entry.covers(last)
    assert not entry.covers(first - timedelta(seconds=1))
    assert not entry.covers(last + timedelta(seconds=1))


def test_a_kickoff_window_takes_a_time_and_either_end_alone() -> None:
    (late,) = parse_promotions(BONUS + "kickoff_to = 2026-12-13T03:00:00\n")
    (early,) = parse_promotions(BONUS + "kickoff_from = 2026-12-19T12:00:00-08:00\n")
    (anything,) = parse_promotions(BONUS)

    assert late.kickoff_to == datetime(2026, 12, 13, 3, 0, tzinfo=EASTERN)
    assert late.covers(datetime(2026, 12, 13, 2, 30, tzinfo=EASTERN))
    assert not late.covers(datetime(2026, 12, 13, 3, 30, tzinfo=EASTERN))
    assert early.kickoff_from == datetime(2026, 12, 19, 20, 0, tzinfo=UTC)
    assert not early.covers(datetime(2026, 12, 19, 19, 0, tzinfo=UTC))
    assert anything.covers(datetime(2030, 1, 1, tzinfo=UTC))


def test_a_kickoff_window_that_ends_before_it_starts_is_a_problem() -> None:
    with pytest.raises(PromoFileError, match="kickoff_from is after kickoff_to"):
        parse_promotions(BONUS + "kickoff_from = 2026-12-13\nkickoff_to = 2026-12-12\n")


def test_a_kickoff_that_is_not_a_day_or_a_time_is_a_problem() -> None:
    with pytest.raises(PromoFileError, match="kickoff_from"):
        parse_promotions(BONUS + 'kickoff_from = "this weekend"\n')


BOOSTED = (
    '[[promotion]]\nname = "A"\nbook = "draftkings"\nkind = "boosted_price"\nodds = 130\n'
    'max_stake = 25\ngames = ["Home"]\nmarket = "player_points"\npick = "Over"\n'
    "expires = 2026-12-20\n"
)


def test_a_boosted_price_names_its_bet() -> None:
    (plain,) = parse_promotions(BOOSTED + 'point = 29.5\nplayer = "Made-up Player"\n')
    (two,) = parse_promotions(
        BOOSTED.replace('market = "player_points"', 'market = ["player_points", "alternate"]')
    )

    assert isinstance(plain, BoostedPrice)
    assert plain.price == pytest.approx(2.3)
    assert (plain.pick, plain.point, plain.player) == ("Over", 29.5, "Made-up Player")
    assert plain.market_keys == ("player_points",)
    assert two.market_keys == ("player_points", "alternate")
    assert (two.point, two.player) == (None, None)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('games = ["Home"]\n', ""), "a boosted price needs its game"),
        (('market = "player_points"', "market = []"), "a market needs a name"),
        (('market = "player_points"', 'market = ["a", "a"]'), "a market is named twice"),
        (("odds = 130", "odds = 50"), "odds"),
        (("odds = 130", 'odds = 130\nsport = ["a", "b"]'), "so it names one sport"),
        (("expires = 2026-12-20\n", ""), "needs the day of its game or its expiry"),
        (('pick = "Over"', 'pick = ""'), "pick"),
    ],
)
def test_a_boosted_price_that_does_not_say_enough_is_a_problem(
    change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(PromoFileError, match=problem):
        parse_promotions(BOOSTED.replace(*change))


def test_a_boosted_price_is_on_the_first_of_its_team_s_games() -> None:
    (entry,) = parse_promotions(BOOSTED)
    (later,) = parse_promotions(BOOSTED + "kickoff_from = 2026-12-14\n")
    assert isinstance(entry, BoostedPrice)
    assert isinstance(later, BoostedPrice)
    friday = datetime(2026, 12, 11, 20, 0, tzinfo=EASTERN)

    def game(event_id: str, days: int, home: str = "Home Team") -> Event:
        kickoff = friday + timedelta(days=days)
        return Event(event_id, "basketball_nba", kickoff, home, "Away Team", friday)

    listed = [game("third", 4), game("first", 0), game("other", 0, "Elsewhere"), game("second", 2)]

    first = entry.its_game(listed)
    assert first == listed[1]
    # A game in play is still the bet's game: the bet does not pass to the next one.
    assert first is not None
    assert first.started(friday + timedelta(hours=1))
    assert later.its_game(listed) == listed[0]
    assert entry.its_game([listed[2]]) is None
    assert entry.its_game([]) is None


def test_the_day_of_its_game_is_enough_without_an_expiry() -> None:
    (entry,) = parse_promotions(BOOSTED.replace("expires = 2026-12-20", "kickoff_to = 2026-12-13"))

    assert isinstance(entry, BoostedPrice)
    assert entry.expires is None


def test_a_promotion_says_which_games_are_its_own() -> None:
    (entry,) = parse_promotions(BONUS + 'games = ["home"]\nkickoff_to = 2026-12-13\n')
    (any_game,) = parse_promotions(BONUS)
    sunday = datetime(2026, 12, 13, 13, 0, tzinfo=EASTERN)

    def game(home: str | None, kickoff: datetime = sunday) -> Event:
        return Event("game", "americanfootball_nfl", kickoff, home, "Away Team", sunday)

    assert entry.names(game("Home Team"))
    assert not entry.names(game("Other Team"))
    assert not entry.names(game("Home Team", sunday + timedelta(days=1)))
    assert any_game.names(game(None))


def test_a_promotion_can_cover_more_than_one_sport() -> None:
    (one,) = parse_promotions(BONUS)
    (named,) = parse_promotions(BONUS + 'sport = "icehockey_nhl"\n')
    (both,) = parse_promotions(BONUS + 'sport = ["mma_mixed_martial_arts", "boxing_boxing"]\n')

    assert one.sports == ("americanfootball_nfl",)
    assert named.sports == ("icehockey_nhl",)
    assert both.sports == ("mma_mixed_martial_arts", "boxing_boxing")


@pytest.mark.parametrize(
    ("setting", "problem"),
    [
        ("sport = []", "a sport needs a name"),
        ('sport = ["boxing_boxing", " "]', "a sport needs a name"),
        ('sport = ""', "a sport needs a name"),
        ('sport = ["boxing_boxing", "boxing_boxing"]', "a sport is named twice"),
    ],
)
def test_a_sport_needs_a_name_and_is_named_once(setting: str, problem: str) -> None:
    with pytest.raises(PromoFileError, match=problem):
        parse_promotions(BONUS + setting + "\n")


def test_odds_limits_are_american_odds() -> None:
    entry = promotion("bonus_bet", amount=25, min_odds=-200, max_odds=400)

    assert entry.min_price == 1.5
    assert entry.max_price == 5.0
    assert not entry.accepts(1.49)
    assert entry.accepts(1.5)
    assert entry.accepts(5.0)
    assert not entry.accepts(5.01)


def test_markets_are_put_in_order() -> None:
    entry = promotion("bonus_bet", amount=25, markets=["totals", "h2h", "totals"])

    assert entry.markets == ("h2h", "totals")


def test_a_no_sweat_refund_in_bonus_bets_is_discounted() -> None:
    bonus = promotion("no_sweat", max_stake=100)
    cash = promotion("no_sweat", max_stake=100, refund_as="cash", refund=50)
    own = promotion("no_sweat", max_stake=100, bonus_bet_value=60, refund=50)

    assert isinstance(bonus, NoSweat)
    assert isinstance(cash, NoSweat)
    assert isinstance(own, NoSweat)
    assert bonus.refund_value == pytest.approx(0.7)
    assert cash.refund_value == pytest.approx(0.5)
    assert own.refund_value == pytest.approx(0.3)


def test_a_deposit_match_gives_its_wagering_either_way() -> None:
    multiple = promotion("deposit_match", amount=100, playthrough=10)
    dollars = promotion("deposit_match", amount=100, wagering=750)

    assert isinstance(multiple, DepositMatch)
    assert isinstance(dollars, DepositMatch)
    assert multiple.required_wagering == 1000.0
    assert dollars.required_wagering == 750.0


def test_a_bet_and_get_counts_its_bonus_bets_at_a_discount() -> None:
    entry = promotion("bet_and_get", stake=5, bonus=150)

    assert isinstance(entry, BetAndGet)
    assert entry.bonus_value == pytest.approx(105.0)
    assert not entry.requires_win


def test_parlays() -> None:
    boost = promotion("parlay_boost", boost=25, legs=3, max_stake=25, min_leg_odds=-300)
    insurance = promotion("parlay_insurance", legs=4, max_stake=25)

    assert isinstance(boost, ParlayBoost)
    assert isinstance(insurance, ParlayInsurance)
    assert boost.min_leg_price == pytest.approx(4 / 3)
    assert insurance.min_leg_price is None
    assert insurance.refund_value == pytest.approx(0.7)


def test_a_profit_boost() -> None:
    entry = promotion("profit_boost", boost=30, max_stake=50)

    assert isinstance(entry, ProfitBoost)
    assert entry.boost == 30.0
    assert entry.max_extra is None


def test_an_empty_file_has_no_promotions() -> None:
    assert parse_promotions("") == []
    assert parse_promotions("# Nothing yet\n") == []


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        ({"kind": "bonus_bet"}, "promotion 1 (Test promotion): amount: Field required"),
        ({"kind": "bonus_bet", "amount": 0}, "amount: Input should be greater than 0"),
        ({"kind": "bonus_bet", "amount": 5, "stake": 5}, "stake: Extra inputs are not permitted"),
        ({"kind": "free_money", "amount": 5}, "promotion 1 (Test promotion): "),
        ({"kind": "bonus_bet", "amount": 5, "book": "betmgm"}, "book: Input should be"),
        ({"kind": "bonus_bet", "amount": 5, "min_odds": -50}, "min_odds: American odds"),
        ({"kind": "bonus_bet", "amount": 5, "max_odds": 99}, "max_odds: American odds"),
        (
            {"kind": "bonus_bet", "amount": 5, "min_odds": 300, "max_odds": 100},
            "min_odds is longer than max_odds",
        ),
        (
            {"kind": "bonus_bet", "amount": 5, "markets": ["player_pass_yds"]},
            "markets: only these markets are priced so far: h2h, spreads, totals",
        ),
        ({"kind": "bonus_bet", "amount": 5, "markets": []}, "markets: only these markets"),
        ({"kind": "bonus_bet", "amount": 5, "expires": "soon"}, "expires: "),
        ({"kind": "no_sweat", "max_stake": 50, "refund": 120}, "refund: Input should be less"),
        ({"kind": "no_sweat", "max_stake": 50, "refund_as": "points"}, "refund_as: "),
        ({"kind": "deposit_match", "amount": 100}, "give either wagering or playthrough"),
        (
            {"kind": "deposit_match", "amount": 100, "wagering": 500, "playthrough": 5},
            "give either wagering or playthrough",
        ),
        ({"kind": "parlay_boost", "boost": 25, "legs": 1, "max_stake": 5}, "legs: Input should"),
        (
            {"kind": "parlay_insurance", "legs": 3, "max_stake": 5, "min_leg_odds": 10},
            "min_leg_odds: American odds",
        ),
    ],
)
def test_a_problem_names_the_promotion_and_the_setting(
    settings: dict[str, object], problem: str
) -> None:
    kind = settings.pop("kind")

    with pytest.raises(PromoFileError) as error:
        promotion(str(kind), **settings)

    assert str(error.value).startswith("the promotions file has problems:\n  ")
    assert problem in str(error.value)


def test_every_problem_is_listed() -> None:
    text = (
        '[[promotion]]\nname = "First"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 5\n'
        '[[promotion]]\nbook = "fanduel"\nkind = "bonus_bet"\namount = -5\n'
    )

    with pytest.raises(PromoFileError) as error:
        parse_promotions(text)

    assert str(error.value).splitlines() == [
        "the promotions file has problems:",
        "  promotion 2: name: Field required",
        "  promotion 2: amount: Input should be greater than 0",
    ]


def test_a_setting_outside_any_promotion_is_a_problem() -> None:
    with pytest.raises(PromoFileError) as error:
        parse_promotions('promotions = "none"\n')

    assert "the promotions file: promotions: Extra inputs are not permitted" in str(error.value)


def test_a_file_that_is_not_toml() -> None:
    with pytest.raises(PromoFileError, match="not valid TOML"):
        parse_promotions("[[promotion]\n")


def test_a_missing_file_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(PromoFileError, match=r"no promotions file at .*promos\.toml\. Copy"):
        load_promotions(tmp_path / "promos.toml")


def test_a_file_that_cannot_be_read(tmp_path: Path) -> None:
    with pytest.raises(PromoFileError, match="could not be read"):
        load_promotions(tmp_path)

    binary = tmp_path / "promos.toml"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(PromoFileError, match=r"could not be read \(UnicodeDecodeError\)"):
        load_promotions(binary)


def test_load_promotions_reads_a_file(tmp_path: Path) -> None:
    path = tmp_path / "promos.toml"
    path.write_text(
        '[[promotion]]\nname = "A"\nbook = "draftkings"\nkind = "bonus_bet"\namount = 10\n',
        encoding="utf-8",
    )

    (entry,) = load_promotions(path)

    assert isinstance(entry, BonusBet)
    assert entry.book == "draftkings"
