"""The `sports-tools review` command.

It reads the owner's Sleeper leagues through the documented API, as the weekly commands do,
and nflverse's public results. It changes nothing and needs no key.
"""

import argparse
import sys
from collections.abc import Sequence

from sports_tools.projections.sources import DEFAULT_SOURCE, SOURCES
from sports_tools.review import draft_report, trade_report, waiver_report
from sports_tools.review.draft_review import Results, review_drafts
from sports_tools.review.report import render_text
from sports_tools.review.season import Past, review_season
from sports_tools.review.trade_review import review_trades
from sports_tools.review.waiver_review import review_waivers
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import User

# What there is to review.
LINEUPS = "lineups"
DRAFT = "draft"
TRADES = "trades"
WAIVERS = "waivers"


def add_review_command(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    parents: Sequence[argparse.ArgumentParser],
) -> None:
    review = commands.add_parser(
        "review",
        parents=list(parents),
        help="look back at your own decisions: the lineups you set, the picks you drafted, "
        "the trades you made or the players you picked up and dropped",
    )
    review.add_argument(
        "kind",
        nargs="?",
        choices=(LINEUPS, DRAFT, TRADES, WAIVERS),
        default=LINEUPS,
        help=f"what to review: {LINEUPS}, the lineup you set each week against the best there "
        f"was and the tool's own, or {DRAFT}, each pick your team made against the going rate and "
        f"what was still on the board, {TRADES}, what each side of your trades got afterwards, or "
        f"{WAIVERS}, what the players you picked up and dropped did next (default: %(default)s)",
    )
    review.add_argument(
        "--week",
        type=int,
        help=f"with {LINEUPS}, review one week only (default: every finished week)",
    )
    review.add_argument(
        "--source",
        choices=SOURCES,
        help=f"with {LINEUPS}, the projections the tool's lineups are picked with (default: "
        f"SPORTS_TOOLS_PROJECTIONS from the environment, or {DEFAULT_SOURCE})",
    )


def _nothing_finished(season: int) -> int:
    print(
        f"error: no week of {season} is finished yet, so there is nothing to review.",
        file=sys.stderr,
    )
    return 1


def _lineups_only(args: argparse.Namespace, why: str) -> bool:
    """Whether options that belong to the review of the lineups were passed, said if so."""
    if args.week is None and args.source is None:
        return False
    print(f"error: --week and --source belong to `review {LINEUPS}`. {why}", file=sys.stderr)
    return True


def run_draft_review(
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    past: Past,
) -> int:
    """Print the review of the picks made in each league's drafts."""
    why = "A draft is graded on every finished week, and the tool made no pick of its own."
    if _lineups_only(args, why):
        return 2
    if not past.finished:
        return _nothing_finished(past.season)
    # Sleeper counts a player's seasons from the one he was a rookie in.
    rookie_years = max(int(client.state().season) - past.season, 0)
    results = Results(past.dataset, past.season, past.finished, rookie_years)
    print(draft_report.render_text(review_drafts(client, user, lineups, results)))
    return 0


def run_trade_review(
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    past: Past,
) -> int:
    """Print the review of the trades the owner's team made in each league."""
    why = "A trade is graded on every finished week after it, and the tool made no trade."
    if _lineups_only(args, why):
        return 2
    if not past.finished:
        return _nothing_finished(past.season)
    results = Results(past.dataset, past.season, past.finished)
    print(trade_report.render_text(review_trades(client, user, lineups, results)))
    return 0


def run_waiver_review(
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    past: Past,
) -> int:
    """Print the review of the players the owner's team picked up and dropped."""
    why = "A move is graded on every finished week after it."
    if _lineups_only(args, why):
        return 2
    if not past.finished:
        return _nothing_finished(past.season)
    results = Results(past.dataset, past.season, past.finished)
    print(waiver_report.render_text(review_waivers(client, user, lineups, results)))
    return 0


def run_review(
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    past: Past,
) -> int:
    """Print the review asked for. 1 when no week can be reviewed."""
    if args.kind == DRAFT:
        return run_draft_review(args, client, user, lineups, past)
    if args.kind == TRADES:
        return run_trade_review(args, client, user, lineups, past)
    if args.kind == WAIVERS:
        return run_waiver_review(args, client, user, lineups, past)
    report = review_season(client, user, lineups, past)
    if not report.weeks:
        if args.week is None:
            return _nothing_finished(past.season)
        print(
            f"error: week {args.week} of {past.season} is not finished, or nflverse has not "
            "published its results yet. Pass --week to choose another.",
            file=sys.stderr,
        )
        return 1
    print(render_text(report))
    return 0
