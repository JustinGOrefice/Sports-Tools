"""The `sports-tools review` command.

It reads the owner's Sleeper leagues through the documented API, as the weekly commands do,
and nflverse's public results. It changes nothing and needs no key.
"""

import argparse
import sys
from collections.abc import Sequence

from sports_tools.projections.sources import DEFAULT_SOURCE, SOURCES
from sports_tools.review import draft_report
from sports_tools.review.draft_review import Results, review_drafts
from sports_tools.review.report import render_text
from sports_tools.review.season import Past, review_season
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import User

# What there is to review.
LINEUPS = "lineups"
DRAFT = "draft"


def add_review_command(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    parents: Sequence[argparse.ArgumentParser],
) -> None:
    review = commands.add_parser(
        "review",
        parents=list(parents),
        help="look back at your own decisions: the lineups you set, or the picks you drafted",
    )
    review.add_argument(
        "kind",
        nargs="?",
        choices=(LINEUPS, DRAFT),
        default=LINEUPS,
        help=f"what to review: {LINEUPS}, the lineup you set each week against the best there "
        f"was and the tool's own, or {DRAFT}, each pick your team made against the going rate and "
        "what was still on the board (default: %(default)s)",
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


def run_draft_review(
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    past: Past,
) -> int:
    """Print the review of the picks made in each league's drafts."""
    if args.week is not None or args.source is not None:
        print(
            f"error: --week and --source belong to `review {LINEUPS}`. A draft is graded on "
            "every finished week, and the tool made no pick of its own.",
            file=sys.stderr,
        )
        return 2
    if not past.finished:
        return _nothing_finished(past.season)
    # Sleeper counts a player's seasons from the one he was a rookie in.
    rookie_years = max(int(client.state().season) - past.season, 0)
    results = Results(past.dataset, past.season, past.finished, rookie_years)
    print(draft_report.render_text(review_drafts(client, user, lineups, results)))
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
