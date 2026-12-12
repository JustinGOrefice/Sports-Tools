"""The `sports-tools bets` commands.

Each one returns the text to print, so the command line stays a thin layer: it prints
the text, or the error. Only `add --game` and `close` read from the odds provider, and
only `close` costs credits.
"""

import argparse
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from datetime import date, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from sports_tools.bets.bankroll import BankrollError, load_rules, standing
from sports_tools.bets.closing import CLOSING_WINDOW, capturable, capture, due, next_due
from sports_tools.bets.log import (
    BetLogError,
    find,
    merge,
    next_id,
    read_import,
    read_log,
    replace,
    write_log,
)
from sports_tools.bets.models import RESULTS, Bet, BetsError, parse_moment
from sports_tools.bets.report import (
    count,
    pick,
    render_bankroll,
    render_capture,
    render_list,
    render_report,
)
from sports_tools.bets.summary import render_summary, summarize
from sports_tools.config import Settings
from sports_tools.odds.consensus import CONSENSUS_BOOKS
from sports_tools.odds.models import (
    MONEYLINE,
    OWNER_BOOKS,
    SPREADS,
    TOTALS,
    Event,
    OddsSource,
)
from sports_tools.odds.the_odds_api import NFL
from sports_tools.promos.models import PENNSYLVANIA
from sports_tools.promos.report import money, when

# Opens the odds provider. It is called only by the commands that read from it.
OpenOdds = Callable[[], AbstractContextManager[OddsSource]]

_TOTAL_SIDES = {"over": "Over", "under": "Under"}

# No game is over this soon after its kickoff. A bet logged within it of being placed
# cannot be on a game that has ended and left the provider's list.
LOGGED_LATE = timedelta(minutes=90)
_SETTLED = tuple(result for result in RESULTS if result != "open")


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Add `bets` and its own commands to the command line's parser."""
    bets = commands.add_parser(
        "bets", help="log your bets, and see their return and closing-line value"
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--file",
        type=Path,
        metavar="FILE",
        help="the bet log (default: SPORTS_TOOLS_BETS_FILE, or bets.csv)",
    )
    actions = bets.add_subparsers(dest="action", required=True, metavar="action")

    add = actions.add_parser("add", parents=[shared], help="log a bet you have placed")
    add.add_argument("--book", required=True, choices=OWNER_BOOKS)
    game = add.add_mutually_exclusive_group(required=True)
    game.add_argument(
        "--game",
        metavar="TEAM",
        help="part of a team's name. The game is looked up at the odds provider, which is "
        "free, so the bet can be given a closing price later",
    )
    game.add_argument(
        "--event",
        metavar="TEXT",
        help='the game in your own words, such as "Cowboys at Chiefs", without a lookup',
    )
    add.add_argument(
        "--kickoff",
        metavar="WHEN",
        help="with --event: when the game starts, 2026-12-13T13:00, Eastern. With --game: "
        "the day of the game, 2026-12-13, which a bet logged after it was placed needs",
    )
    add.add_argument(
        "--market",
        required=True,
        help="h2h (moneyline), spreads, totals, or any other name, such as parlay",
    )
    add.add_argument("--pick", required=True, help="the side: a team, over or under")
    add.add_argument(
        "--player",
        metavar="NAME",
        help='for a player prop: the player\'s full name, such as "Patrick Mahomes"',
    )
    add.add_argument("--point", type=float, help="the line: -6.5 for a spread, 44.5 for a total")
    add.add_argument("--odds", required=True, type=float, help="American odds: -110 or +150")
    add.add_argument("--stake", required=True, type=float, help="the stake in dollars")
    add.add_argument("--bonus-bet", action="store_true", help="the stake was a bonus bet")
    add.add_argument("--placed", metavar="WHEN", help="when it was placed (default: now)")
    add.add_argument("--sport", default=NFL, help="the odds provider's name for the sport")
    add.add_argument("--note", default="", help="anything to remember about the bet")

    imported = actions.add_parser(
        "import", parents=[shared], help="add the bets in a CSV file to the log"
    )
    imported.add_argument("csv", type=Path, metavar="CSV", help="laid out like bets.example.csv")

    listing = actions.add_parser("list", parents=[shared], help="list the bets in the log")
    listing.add_argument("--open", action="store_true", help="only the bets still open")

    settle = actions.add_parser("settle", parents=[shared], help="record how a bet ended")
    settle.add_argument("id", type=int, help="the bet's number, from `bets list`")
    settle.add_argument("result", choices=_SETTLED)
    settle.add_argument(
        "--payout",
        type=float,
        metavar="DOLLARS",
        help="what the book paid back, stake included. A cash-out needs it; otherwise it "
        "is worked out from the odds",
    )
    settle.add_argument("--on", metavar="WHEN", help="when it settled (default: now)")

    close = actions.add_parser(
        "close",
        parents=[shared],
        help="read the closing prices of open bets about to kick off, which costs credits",
    )
    close.add_argument(
        "--within",
        type=int,
        default=int(CLOSING_WINDOW.total_seconds() // 60),
        metavar="MINUTES",
        help="how soon a game must kick off for its price to be read (default: %(default)s)",
    )
    close.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again instead of reusing ones up to ten minutes old",
    )

    actions.add_parser(
        "report", parents=[shared], help="the return on your bets and their closing-line value"
    )
    summary = actions.add_parser(
        "summary",
        parents=[shared],
        help="a year's winnings and losses, for tax records. It does not calculate tax",
    )
    summary.add_argument("--year", type=int, help="the year (default: the current one)")
    bankroll = actions.add_parser(
        "bankroll", parents=[shared], help="your bankroll rules, and the most they allow now"
    )
    bankroll.add_argument(
        "--rules",
        type=Path,
        metavar="FILE",
        help="the rules file (default: SPORTS_TOOLS_BANKROLL_FILE, or bankroll.toml)",
    )


def run(args: argparse.Namespace, settings: Settings, now: datetime, odds: OpenOdds) -> str:
    """Run one `bets` command and return what it has to say."""
    path: Path = args.file or settings.bets_file
    changes: dict[str, Callable[[], str]] = {
        "add": lambda: _add(args, path, settings, now, odds),
        "import": lambda: _import(args.csv, path),
        "settle": lambda: _settle(args, path, now),
        "close": lambda: _close(args, path, now, odds),
    }
    if args.action in changes:
        return changes[args.action]()
    return _show(args, path, settings, now)


def _show(args: argparse.Namespace, path: Path, settings: Settings, now: datetime) -> str:
    """The commands that only read the log: list, report, summary and bankroll."""
    if args.action == "bankroll":
        rules = load_rules(args.rules or settings.bankroll_file)
        return render_bankroll(standing(rules, read_log(path, missing_ok=True), now), now)
    bets = read_log(path)
    if args.action == "list":
        return render_list([bet for bet in bets if bet.is_open or not args.open], now)
    if args.action == "summary":
        return render_summary(summarize(bets, args.year or now.year), now)
    return render_report(bets, now)


def _games_of(events: Sequence[Event], team: str) -> list[Event]:
    """The listed games of the one team whose name holds `team`."""
    wanted = team.casefold()
    matches = [
        event
        for event in events
        if any(wanted in (name or "").casefold() for name in (event.home_team, event.away_team))
    ]
    if not matches:
        raise BetLogError(
            f"no listed game has a team called {team}. Check the name, or log the bet "
            "with --event instead."
        )
    teams = sorted(
        {
            name
            for event in matches
            for name in (event.home_team, event.away_team)
            if name and wanted in name.casefold()
        }
    )
    if len(teams) > 1:
        raise BetLogError(f"{team} fits more than one team: {', '.join(teams)}. Say which.")
    return matches


def _day(moment: datetime) -> date:
    """The day of a kickoff as the owner sees it, in Eastern time."""
    return moment.astimezone(PENNSYLVANIA).date()


def find_game(
    events: Sequence[Event], team: str, placed: datetime, now: datetime, day: date | None = None
) -> Event:
    """The game a bet placed at `placed` on a team is on.

    The provider lists upcoming games and games in play, and drops a game once it ends.
    The team's first listed game is the one a bet placed just now is on. `day` picks the
    team's game on that day instead. A bet logged a while after it was placed may be on
    a game that has ended and is no longer listed, so it is matched only when `day`
    confirms the game. A bet placed after kickoff has no closing price to read, and is
    not matched at all.
    """
    games = _games_of(events, team)
    if day is not None:
        games = [event for event in games if _day(event.kickoff) == day]
        if not games:
            raise BetLogError(
                f"no listed game with a team called {team} kicks off on {day.isoformat()}. "
                "A game that has ended is no longer listed: log the bet with --event instead."
            )
    game = min(games, key=lambda event: event.kickoff)
    if game.started(placed):
        raise BetLogError(
            f"{_game_text(game)} had kicked off when the bet was placed, so it is not "
            "matched to a game. Log it with --event instead. If it was placed before "
            "kickoff, give that time with --placed and the day of the game with --kickoff."
        )
    if day is None and now - placed > LOGGED_LATE:
        raise BetLogError(
            "the bet was placed a while ago, and a game that has ended is no longer "
            f"listed. If it is on {_game_text(game)}, add --kickoff "
            f"{_day(game.kickoff).isoformat()} to confirm it. If not, log it with --event "
            "instead."
        )
    return game


def _game_text(event: Event) -> str:
    return f"{event.away_team or 'Away team'} at {event.home_team or 'home team'}"


def _side(market: str, typed: str, event: Event | None) -> str:
    """The side as the odds provider names it, so a closing price can be matched to it.

    Only a moneyline and a spread have a team as the side. A prop, a parlay or any other
    market keeps the owner's own words, with a game looked up or without.
    """
    if market == TOTALS and typed.casefold() in _TOTAL_SIDES:
        return _TOTAL_SIDES[typed.casefold()]
    if event is None or market not in (MONEYLINE, SPREADS):
        return typed
    teams = [name for name in (event.home_team, event.away_team) if name]
    matches = [name for name in teams if typed.casefold() in name.casefold()]
    if len(matches) != 1:
        raise BetLogError(
            f"{typed} does not pick one side of {_game_text(event)}. Name one of the teams."
        )
    return matches[0]


def _moment(text: str, what: str) -> datetime:
    value = parse_moment(text)
    if not isinstance(value, datetime):
        raise BetLogError(f"{what}: {text} is not a date or a time, such as 2026-12-13T13:00")
    return value


def _new_bet(values: dict[str, object]) -> Bet:
    try:
        return Bet.model_validate(values)
    except ValidationError as error:
        problems = []
        for issue in error.errors():
            field = ".".join(str(part) for part in issue["loc"])
            message = issue["msg"].removeprefix("Value error, ")
            problems.append(f"{field}: {message}" if field else message)
        raise BetLogError("the bet cannot be saved:\n  " + "\n  ".join(problems)) from None


def _over_the_rules(bet: Bet, bets: Sequence[Bet], settings: Settings, now: datetime) -> str:
    """A line to add when a logged stake is more than the bankroll rules allowed."""
    if bet.bonus_bet:
        return ""
    try:
        rules = load_rules(settings.bankroll_file)
    except BankrollError:
        # Without rules there is nothing to hold the stake against.
        return ""
    cap = standing(rules, bets, now).cap(bet.stake)
    if cap.limited_by is None:
        return ""
    return (
        f"\nThis stake is over your bankroll rules: {cap.limited_by} allowed "
        f"{money(cap.amount)}. It is logged all the same, because the log holds every bet."
    )


def _add(
    args: argparse.Namespace, path: Path, settings: Settings, now: datetime, odds: OpenOdds
) -> str:
    bets = read_log(path, missing_ok=True)
    event: Event | None = None
    kickoff = _moment(args.kickoff, "--kickoff") if args.kickoff else None
    placed = _moment(args.placed, "--placed") if args.placed else now.replace(microsecond=0)
    if args.game:
        if args.market in (SPREADS, TOTALS) and args.point is None:
            # Without the line, the closing price could be for another line altogether.
            raise BetLogError(
                "a spread or a total on a game needs its line. Add --point, such as --point -6.5."
            )
        day = _day(kickoff) if kickoff else None
        with odds() as source:
            event = find_game(source.events(args.sport), args.game, placed, now, day)
    bet = _new_bet(
        {
            "id": next_id(bets),
            "placed": placed,
            "book": args.book,
            "sport": args.sport,
            "event": _game_text(event) if event else args.event,
            "kickoff": event.kickoff if event else kickoff,
            "market": args.market,
            "selection": _side(args.market, args.pick, event),
            "player": args.player,
            "point": args.point,
            "odds": args.odds,
            "stake": args.stake,
            "bonus_bet": args.bonus_bet,
            "event_id": event.event_id if event else None,
            "notes": args.note,
        }
    )
    warning = _over_the_rules(bet, bets, settings, now)
    write_log(path, [*bets, bet])
    game = bet.event if bet.kickoff is None else f"{bet.event}, {when(bet.kickoff, now.tzinfo)}"
    if event is not None and event.started(now):
        closing = "It will not get a closing price: the game has kicked off."
    elif capturable(bet):
        closing = (
            "Run `sports-tools bets close` within an hour of kickoff to read its closing price."
        )
    else:
        closing = (
            "It will not get a closing price: that needs --game and a moneyline, spread or total."
        )
    return f"Logged bet #{bet.id}: {pick(bet)}\n    {game}\n{closing}{warning}"


def _import(source: Path, path: Path) -> str:
    result = merge(read_log(path, missing_ok=True), read_import(source))
    if result.added:
        write_log(path, result.bets)
    text = f"Added {count(len(result.added), 'bet')} from {source} to {path}."
    if result.duplicates:
        text += f" Left out {count(result.duplicates, 'bet')} already in the log."
    return text


def _settle(args: argparse.Namespace, path: Path, now: datetime) -> str:
    bets = read_log(path)
    bet = find(bets, args.id)
    settled = _moment(args.on, "--on") if args.on else now.replace(microsecond=0)
    values = bet.model_dump() | {
        "result": args.result,
        "payout": args.payout,
        "settled": settled,
    }
    changed = _new_bet(values)
    write_log(path, replace(bets, changed))
    profit = changed.profit or 0.0
    words = "broke even" if profit == 0 else ("won" if profit > 0 else "lost")
    amount = "" if profit == 0 else f" {money(abs(profit))}"
    return f"Settled bet #{changed.id} as {args.result}: {pick(changed)}\n    It {words}{amount}."


def _close(args: argparse.Namespace, path: Path, now: datetime, odds: OpenOdds) -> str:
    if args.within <= 0:
        raise BetLogError("--within is a number of minutes above zero")
    bets = read_log(path)
    window = timedelta(minutes=args.within)
    wanted = due(bets, now, window)
    if not wanted:
        text = f"No open bet kicks off in the next {args.within} minutes, so no price was read."
        upcoming = next_due(bets, now)
        if upcoming is not None and upcoming.kickoff is not None:
            text += (
                f"\nThe next is bet #{upcoming.id}, {upcoming.event}, "
                f"{when(upcoming.kickoff, now.tzinfo)}."
            )
        return text
    events: list[Event] = []
    with odds() as source:
        for sport in sorted({bet.sport for bet in wanted}):
            # Each market costs a credit, so only the ones an open bet is on are read.
            markets = sorted({bet.market for bet in wanted if bet.sport == sport})
            events += source.odds(sport, markets, CONSENSUS_BOOKS)
        usage = source.usage()
    result = capture(bets, wanted, events, now)
    if result.captured:
        write_log(path, result.bets)
    return render_capture(result, now, usage)


__all__ = ["BetsError", "add_parser", "run"]
