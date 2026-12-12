"""The smart bets list, as text for the terminal.

It holds a provider's prices and the owner's stakes, so it is printed and never committed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sports_tools.odds.models import Usage
from sports_tools.promos.report import (
    BOOK_NAMES,
    age,
    american,
    game,
    money,
    pick,
    usage_note,
    when,
)
from sports_tools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    DEFAULT_MIN_EDGE,
    SmartBet,
    Stake,
    StakeLimits,
)

NOTES = (
    "The edges are small estimates. Most posted prices lose money on average, and a list "
    "with nothing on it is the usual result.",
    "A fair chance is the average across the books read, with each book's margin removed. "
    "It is an estimate, and prices move: check the price in the app before you bet.",
    "A stake is a fraction of the Kelly amount, because the full amount assumes the fair "
    "chance is exactly right. Bets on one game tend to win or lose together, so they "
    "share one maximum stake.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
)

# Shown with every list, an empty one included.
HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER."

NO_LIMITS_NOTE = (
    "No bankroll was given, so each stake is a share of one. Pass --bankroll for dollars, "
    "or set your bankroll rules in bankroll.toml."
)

RULES_NOTE = (
    "The stakes are held to your bankroll rules as they stand now, with your bet log "
    "counted in, and your open bets on a game count toward its maximum stake. "
    "`sports-tools bets bankroll` shows the rules."
)


@dataclass(frozen=True)
class SmartBetReport:
    # When the list was made, in the time zone its times are shown in.
    generated: datetime
    # Largest edge first, with stakes when there are limits.
    bets: Sequence[SmartBet]
    # How many upcoming games had prices to look through.
    games: int
    min_edge: float = DEFAULT_MIN_EDGE
    kelly_fraction: float = DEFAULT_KELLY_FRACTION
    # The limits the stakes were held to. None when no bankroll was given.
    limits: StakeLimits | None = None
    # The provider's credits, as it last reported them.
    usage: Usage | None = None
    # Why the bankroll rules allow no stake now, such as "your loss limit is reached".
    # None when they allow one, and when there are no rules.
    withheld: str | None = None
    # Whether the limits come from the bankroll rules and the bet log.
    from_rules: bool = False
    # The numbers of the open bets in the log that could be on a game listed here but name
    # no game at the odds provider, so no game's maximum stake counts them.
    uncounted: Sequence[int] = ()


def percent(share: float) -> str:
    """A share as a percentage with no more decimals than it needs: 1%, 2.5%."""
    return f"{round(share * 100.0, 2):g}%"


def _games(count: int) -> str:
    return "1 upcoming game" if count == 1 else f"{count} upcoming games"


def _summary(report: SmartBetReport) -> str:
    floor = f"the fair price by {percent(report.min_edge)} or more"
    if not report.games:
        return "The odds provider shows no upcoming games with prices."
    if not report.bets:
        return (
            f"No price at {' or '.join(BOOK_NAMES.values())} beats {floor}, in "
            f"{_games(report.games)}. That is the usual result: most posted prices lose "
            "money on average."
        )
    books = " and ".join(BOOK_NAMES.values())
    prices = "1 price" if len(report.bets) == 1 else f"{len(report.bets)} prices"
    verb = "beats" if len(report.bets) == 1 else "beat"
    return f"{prices} at {books} {verb} {floor}, in {_games(report.games)}."


def _limits(report: SmartBetReport) -> str | None:
    limits = report.limits
    if not report.bets:
        return None
    if report.withheld is not None:
        return (
            f"Your bankroll rules allow no new stake now, because {report.withheld}. The "
            "prices are listed without stakes."
        )
    if limits is None:
        return None
    total = sum(bet.stake.amount for bet in report.bets if bet.stake)
    in_all = ""
    if limits.loss_room is not None and limits.loss_room < limits.budget:
        in_all = (
            f" and {money(limits.loss_room)} in all, which is what is left before your loss limit"
        )
    return (
        f"Stakes are {percent(report.kelly_fraction)} of the Kelly amount on a "
        f"{_pot(report)} of {money(limits.budget)}, with at most {money(limits.max_stake)} "
        f"on one game{in_all}. Together they come to {money(total)}."
    )


def _uncounted(report: SmartBetReport) -> str | None:
    """The open bets that no game's maximum stake could count, when stakes are set."""
    if report.limits is None or not report.bets or not report.uncounted:
        return None
    numbers = ", ".join(str(number) for number in report.uncounted)
    if len(report.uncounted) == 1:
        return (
            f"1 open bet (number {numbers}) was logged in your own words, with no game at the "
            "odds provider, so it is not counted toward any game's maximum stake. If it is on "
            "a game listed here, the stakes shown for that game do not allow for it. A bet "
            "logged with --game is matched to its game."
        )
    return (
        f"{len(report.uncounted)} open bets (numbers {numbers}) were logged in your own words, "
        "with no game at the odds provider, so they are not counted toward any game's maximum "
        "stake. If one is on a game listed here, the stakes shown for that game do not allow "
        "for it. A bet logged with --game is matched to its game."
    )


def _pot(report: SmartBetReport) -> str:
    """What the stakes are a share of: the bankroll the rules leave now, or a budget given."""
    return "bankroll" if report.from_rules else "budget"


def _stake(bet: SmartBet, stake: Stake, report: SmartBetReport) -> str:
    share = f"{percent(report.kelly_fraction)} of the Kelly amount"
    if stake.held_by is None:
        return f"Stake: {money(stake.amount)}, which is {share}."
    amount = money(stake.amount) if stake.amount > 0.0 else "nothing"
    on_game = report.limits.on_game(bet.leg.event.event_id) if report.limits else 0.0
    already = f", and you have {money(on_game)} on this game in open bets" if on_game else ""
    reason = {
        "max_stake": "held to your maximum stake",
        "game": f"because bets on one game share one maximum stake{already}",
        "budget": f"which is what is left of your {_pot(report)}",
        "loss_limit": "which is what is left before your loss limit",
    }[stake.held_by]
    return f"Stake: {amount}, {reason}. {share} would be {money(stake.wanted)}."


def _share(bet: SmartBet, fraction: float) -> str:
    return (
        f"Stake: {percent(bet.kelly * fraction)} of your bankroll, which is "
        f"{percent(fraction)} of the Kelly share of {percent(bet.kelly)}."
    )


def _bet(number: int, bet: SmartBet, report: SmartBetReport) -> str:
    now = report.generated
    leg, chance = bet.leg, bet.leg.chance
    books = "1 book" if chance.books == 1 else f"{chance.books} books"
    lines = [
        f"{number}. {pick(leg)}",
        f"     {game(leg, now.tzinfo)}",
        (
            f"     Fair chance {chance.probability:.1%} from {books}, which is a fair price "
            f"of {american(bet.fair_price)}. Price seen {age(now - leg.updated)} ago."
        ),
        (
            f"     Estimated edge: {bet.edge:.1%}, or {money(bet.edge * 100.0)} for each "
            "$100 staked."
        ),
    ]
    if bet.suspect:
        lines.append(
            "     Check before betting: an edge this large usually means a price has moved "
            "or the line is different."
        )
    if bet.stake is not None:
        lines.append(f"     {_stake(bet, bet.stake, report)}")
    elif report.withheld is not None:
        lines.append("     Stake: nothing, under your bankroll rules.")
    else:
        lines.append(f"     {_share(bet, report.kelly_fraction)}")
    if bet.other is not None:
        other = bet.other
        lines.append(
            f"     {BOOK_NAMES.get(other.book, other.book)} has the same bet at "
            f"{american(other.price)}."
        )
    return "\n".join(lines)


def title(report: SmartBetReport) -> str:
    now = report.generated
    return f"Smart bets at {when(now, now.tzinfo)}"


def summary(report: SmartBetReport) -> list[str]:
    """What was found, and how the stakes were set when there are any."""
    lines = [_summary(report)]
    if (limits := _limits(report)) is not None:
        lines.append(limits)
    if (uncounted := _uncounted(report)) is not None:
        lines.append(uncounted)
    return lines


def sections(report: SmartBetReport) -> list[str]:
    """Each bet, as the lines the terminal shows for it."""
    return [_bet(number, bet, report) for number, bet in enumerate(report.bets, start=1)]


def footnotes(report: SmartBetReport) -> list[str]:
    """The notes under the list. The helpline is among them whatever the list holds."""
    notes = [*NOTES, HELPLINE] if report.bets else [HELPLINE]
    if report.bets and report.from_rules:
        notes.append(RULES_NOTE)
    elif report.bets and report.limits is None:
        notes.append(NO_LIMITS_NOTE)
    if report.usage is not None:
        notes.append(usage_note(report.usage, report.generated.tzinfo))
    return notes


def render_text(report: SmartBetReport) -> str:
    """The list for the terminal."""
    heading = "\n".join([title(report), *summary(report)])
    return "\n\n".join([heading, *sections(report), "\n".join(footnotes(report))])
