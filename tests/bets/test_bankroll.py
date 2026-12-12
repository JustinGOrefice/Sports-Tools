from datetime import datetime
from pathlib import Path

import pytest

from sports_tools.bets.bankroll import (
    BUDGET,
    HELPLINE,
    LOSS_LIMIT,
    MAX_STAKE,
    BankrollError,
    BankrollRules,
    StakeCap,
    find_rules,
    load_rules,
    parse_rules,
    period_start,
    standing,
)
from sports_tools.promos.models import PENNSYLVANIA
from tests.bets.builders import KICKOFF, NOW, bet, settled

EXAMPLE = Path(__file__).parents[2] / "bankroll.example.toml"

RULES = BankrollRules(budget=500, max_stake=25, loss_limit=100)


def eastern(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=PENNSYLVANIA)


def test_the_example_file_sets_every_rule() -> None:
    rules = load_rules(EXAMPLE)

    assert rules == BankrollRules(budget=500, max_stake=25, loss_limit=100, loss_period="month")
    assert "# since = " in EXAMPLE.read_text(encoding="utf-8")


def test_the_rules_are_read_from_toml() -> None:
    rules = parse_rules(
        'budget = 300\nmax_stake = 10.5\nloss_limit = 60\nloss_period = "week"\nsince = 2027-01-01'
    )

    assert rules.budget == 300
    assert rules.max_stake == 10.5
    assert rules.loss_period == "week"
    assert rules.since == eastern(2027, 1, 1)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("budget = ", "the bankroll file is not valid TOML"),
        ("budget = 500\nmax_stake = 25", "loss_limit: Field required"),
        ("budget = 0\nmax_stake = 25\nloss_limit = 100", "budget: Input should be greater than 0"),
        ("budget = 20\nmax_stake = 25\nloss_limit = 10", "max_stake is more than the budget"),
        ("budget = 50\nmax_stake = 25\nloss_limit = 100", "loss_limit is more than the budget"),
        (
            'budget = 500\nmax_stake = 25\nloss_limit = 100\nloss_period = "day"',
            "loss_period: Input should be 'week', 'month' or 'year'",
        ),
        ("budget = 500\nmax_stake = 25\nloss_limit = 100\nkelly = 0.25", "kelly: Extra inputs"),
    ],
)
def test_rules_that_cannot_be_used_are_reported(text: str, problem: str) -> None:
    with pytest.raises(BankrollError, match=problem):
        parse_rules(text)


def test_missing_rules_say_how_to_set_them(tmp_path: Path) -> None:
    with pytest.raises(BankrollError, match=r"Copy bankroll\.example\.toml to bankroll\.toml"):
        load_rules(tmp_path / "bankroll.toml")


def test_rules_are_looked_for_without_an_error_when_there_are_none(tmp_path: Path) -> None:
    path = tmp_path / "bankroll.toml"

    assert find_rules(path) is None

    path.write_text("budget = 500\nmax_stake = 25\nloss_limit = 100\n", encoding="utf-8")
    assert find_rules(path) == RULES

    path.write_text("budget = 500\n", encoding="utf-8")
    with pytest.raises(BankrollError, match="loss_limit: Field required"):
        find_rules(path)


def test_rules_that_cannot_be_read_are_reported(tmp_path: Path) -> None:
    (tmp_path / "bankroll.toml").write_bytes(b"\xff\xfe\x00")

    with pytest.raises(BankrollError, match=r"could not be read \(UnicodeDecodeError\)"):
        load_rules(tmp_path / "bankroll.toml")


@pytest.mark.parametrize(
    ("period", "start"),
    [
        # Sunday 13 December 2026 is in the week that began on Tuesday the 8th.
        ("week", eastern(2026, 12, 8)),
        ("month", eastern(2026, 12, 1)),
        ("year", eastern(2026, 1, 1)),
    ],
)
def test_a_loss_period_starts_at_midnight_eastern(period: str, start: datetime) -> None:
    assert period_start(NOW, period) == start


def test_a_week_starts_on_tuesday_so_monday_night_belongs_to_the_week_before() -> None:
    monday_night = eastern(2026, 12, 14, 23, 0)
    tuesday = eastern(2026, 12, 15, 0, 30)

    assert period_start(monday_night, "week") == eastern(2026, 12, 8)
    assert period_start(tuesday, "week") == eastern(2026, 12, 15)


def test_with_no_bets_the_bankroll_is_the_budget() -> None:
    now = standing(RULES, [], NOW)

    assert (now.available, now.at_risk, now.period_loss, now.loss_room) == (500, 0, 0, 100)
    assert now.max_stake == 25
    assert now.period_start == eastern(2026, 12, 1)


def test_results_move_the_bankroll_and_open_bets_are_held_back() -> None:
    bets = [
        settled("won", odds=150, stake=20),  # +30
        settled("lost", id=2, stake=25),  # -25
        bet(id=3, stake=15),  # open
        bet(id=4, stake=50, bonus_bet=True),  # open, but not the owner's money
    ]

    now = standing(RULES, bets, NOW.replace(hour=20))

    assert now.settled_profit == 5
    assert now.at_risk == 15
    assert now.available == 490
    # The period is in profit, so only the open stake counts against the limit.
    assert now.period_loss == 0
    assert now.loss_room == 85
    # The bonus bet is open too, though none of the owner's money is on it.
    assert [item.id for item in now.open_bets] == [3, 4]


def test_losses_in_the_period_use_up_the_loss_limit() -> None:
    last_month = settled("lost", stake=25, settled=eastern(2026, 11, 29, 16), kickoff=None)
    bets = [last_month, settled("lost", id=2, stake=25), settled("lost", id=3, stake=25)]

    now = standing(RULES, bets, NOW.replace(hour=20))

    assert now.settled_profit == -75
    assert now.period_loss == 50
    assert now.loss_room == 50
    assert now.available == 425


def test_a_stake_is_cut_to_the_tightest_rule() -> None:
    lost = [settled("lost", id=number, stake=25) for number in range(1, 4)]

    assert standing(RULES, [], NOW).cap(10) == StakeCap(10)
    assert standing(RULES, [], NOW).cap(25) == StakeCap(25)
    assert standing(RULES, [], NOW).cap(40) == StakeCap(25, MAX_STAKE)
    assert standing(RULES, [], NOW).cap(-5) == StakeCap(0)
    # $75 lost and $15 open leave $10 before the limit.
    assert standing(RULES, [*lost, bet(id=4, stake=15)], NOW).cap(20) == StakeCap(10, LOSS_LIMIT)
    assert standing(RULES, [*lost, settled("lost", id=4, stake=25)], NOW).max_stake == 0


def test_a_spent_budget_stops_every_stake() -> None:
    rules = BankrollRules(budget=40, max_stake=25, loss_limit=40, loss_period="week")
    old_losses = [
        settled("lost", id=number, stake=15, settled=eastern(2026, 11, 1), kickoff=None)
        for number in (1, 2)
    ]

    now = standing(rules, old_losses, NOW)

    assert now.available == 10
    assert now.cap(25) == StakeCap(10, BUDGET)
    assert standing(rules, [*old_losses, bet(id=3, stake=10)], NOW).max_stake == 0


def test_bets_from_before_the_budget_was_set_are_left_out() -> None:
    rules = BankrollRules(budget=500, max_stake=25, loss_limit=100, since="2026-12-11")
    before = settled("lost", stake=25)  # placed on the 10th
    after = settled("lost", id=2, stake=10, placed=KICKOFF.replace(hour=9))

    now = standing(rules, [before, after, bet(id=3)], NOW.replace(hour=20))

    assert (now.settled_profit, now.at_risk, now.period_loss) == (-10, 0, 10)
    assert now.open_bets == ()


def test_the_helpline_names_the_number_and_pennsylvania_s_page() -> None:
    assert "1-800-GAMBLER (1-800-426-2537)" in HELPLINE
    assert HELPLINE.split()[-1] == "https://responsibleplay.pa.gov/get-gambling-addiction-help/"
