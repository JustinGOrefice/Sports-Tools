"""The `sports-tools review` command.

It reads the owner's Sleeper leagues through the documented API, as the weekly commands do,
and nflverse's public results. It changes nothing and needs no key.
"""

import argparse
import sys
from collections.abc import Sequence

from sports_tools.projections.sources import DEFAULT_SOURCE, SOURCES
from sports_tools.review.report import render_text
from sports_tools.review.season import Past, review_season
from sports_tools.sleeper import SleeperClient
from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import User


def add_review_command(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    parents: Sequence[argparse.ArgumentParser],
) -> None:
    review = commands.add_parser(
        "review",
        parents=list(parents),
        help="grade the lineups you set in past weeks against the best there was and the "
        "tool's own",
    )
    review.add_argument(
        "--week", type=int, help="review one week only (default: every finished week)"
    )
    review.add_argument(
        "--source",
        choices=SOURCES,
        help="the projections the tool's lineups are picked with (default: "
        f"SPORTS_TOOLS_PROJECTIONS from the environment, or {DEFAULT_SOURCE})",
    )


def run_review(
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    past: Past,
) -> int:
    """Print the review of the lineups set in each league. 1 when no week can be reviewed."""
    report = review_season(client, user, lineups, past)
    if not report.weeks:
        if args.week is None:
            reason = f"no week of {past.season} is finished yet, so there is nothing to review."
        else:
            reason = (
                f"week {args.week} of {past.season} is not finished, or nflverse has not "
                "published its results yet. Pass --week to choose another."
            )
        print(f"error: {reason}", file=sys.stderr)
        return 1
    print(render_text(report))
    return 0
