"""The `sports-tools backtest` command.

It needs no Sleeper account and no API key. It reads nflverse's public results, the same
data the projections use, for the seasons replayed and the season before the first of
them. With `--league` it also reads one of the owner's Sleeper leagues, for its scoring
rules and its lineup shape only.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sports_tools.backtest.leagues import (
    DEFAULT_LEAGUES,
    DEFAULT_SEED,
    DEFAULT_SLOTS,
    DEFAULT_TEAMS,
    grade,
    playable_slots,
)
from sports_tools.backtest.page import FROM_COMMAND_LINE, run_page, save_run
from sports_tools.backtest.replay import replay
from sports_tools.backtest.report import (
    BacktestReport,
    Setup,
    build_report,
    render_html,
    render_text,
)
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import load_dataset
from sports_tools.sleeper.cache import FileCache
from sports_tools.sleeper.client import SleeperClient
from sports_tools.sleeper.lineup import fetch_leagues, select_leagues
from sports_tools.sleeper.models import RosterSlots, ScoringSettings

DEFAULT_PPR = 0.5

# The smallest projection counted in the accuracy table, in fantasy points.
DEFAULT_MIN_POINTS = 5.0

# The month the NFL season starts in. Before it, the latest season is last year's.
SEASON_START_MONTH = 9

# Sleeper's default scoring, without the points for a reception.
STANDARD_WEIGHTS = {
    "pass_yd": 0.04,
    "pass_td": 4.0,
    "pass_int": -1.0,
    "pass_2pt": 2.0,
    "rush_yd": 0.1,
    "rush_td": 6.0,
    "rush_2pt": 2.0,
    "rec_yd": 0.1,
    "rec_td": 6.0,
    "rec_2pt": 2.0,
    "fum_lost": -2.0,
    "st_td": 6.0,
    "xpm": 1.0,
    "xpmiss": -1.0,
    "fgm_0_19": 3.0,
    "fgm_20_29": 3.0,
    "fgm_30_39": 3.0,
    "fgm_40_49": 4.0,
    "fgm_50p": 5.0,
    "fgmiss": -1.0,
}


class BacktestError(Exception):
    """The command was asked for something it cannot do."""


@dataclass(frozen=True)
class Rules:
    """The scoring and the lineup shape a backtest runs under."""

    scoring: ScoringSettings
    # The scoring, as the end of "Scoring: ...".
    described: str
    slots: RosterSlots
    teams: int


def standard_scoring(ppr: float) -> ScoringSettings:
    """Sleeper's default scoring with `ppr` points for each reception."""
    return ScoringSettings({**STANDARD_WEIGHTS, "rec": ppr})


def describe_ppr(ppr: float) -> str:
    if ppr == 0:
        return "standard, with no points for a reception"
    return f"standard, with {ppr:g} point{'' if ppr == 1 else 's'} for each reception"


def default_seasons(today: date) -> tuple[int, int]:
    """The latest season to have started, and the one before it."""
    latest = today.year if today.month >= SEASON_START_MONTH else today.year - 1
    return (latest - 1, latest)


def seasons_to_load(seasons: Sequence[int]) -> list[int]:
    """Each season replayed and the one before it, which its projections rest on."""
    return sorted({year for season in seasons for year in (season - 1, season)})


def _whole(description: str, minimum: int) -> Callable[[str], int]:
    """A reader for a whole number on the command line, of `minimum` or more."""

    def read(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            value = minimum - 1
        if value < minimum:
            raise argparse.ArgumentTypeError(f"{text!r} is not {description}")
        return value

    return read


def _points(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = -1.0
    # A value that is not a number fails this comparison too.
    if not 0.0 <= value < float("inf"):
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of points, zero or more")
    return value


def add_backtest_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    backtest = commands.add_parser(
        "backtest",
        help="replay past seasons to check the projections and the start/sit confidence",
    )
    backtest.add_argument(
        "--seasons",
        nargs="+",
        type=_whole("a season, such as 2025", 1999),
        metavar="SEASON",
        help="the seasons to replay (default: the latest season and the one before)",
    )
    backtest.add_argument(
        "--first-week",
        type=_whole("a week, 1 or later", 1),
        default=1,
        metavar="WEEK",
        help="the first week of each season to replay (default: %(default)s)",
    )
    backtest.add_argument(
        "--ppr",
        type=_points,
        metavar="POINTS",
        help=f"points for each reception, under standard scoring (default: {DEFAULT_PPR:g})",
    )
    backtest.add_argument(
        "--league",
        help="use the scoring and the lineup shape of your Sleeper league with this id, or "
        "with this in its name, in place of standard scoring",
    )
    backtest.add_argument(
        "--username", help="Sleeper username, for --league (default: SLEEPER_USERNAME)"
    )
    backtest.add_argument(
        "--teams",
        type=_whole("a number of teams, 2 or more", 2),
        metavar="TEAMS",
        help=f"teams in each made-up league (default: the league's, or {DEFAULT_TEAMS})",
    )
    backtest.add_argument(
        "--leagues",
        type=_whole("a number of leagues, 1 or more", 1),
        default=DEFAULT_LEAGUES,
        metavar="LEAGUES",
        help="made-up leagues to deal each week (default: %(default)s)",
    )
    backtest.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="the seed for dealing the made-up leagues (default: %(default)s)",
    )
    backtest.add_argument(
        "--min-points",
        type=_points,
        default=DEFAULT_MIN_POINTS,
        metavar="POINTS",
        help="the smallest projection counted in the accuracy table (default: %(default)g)",
    )
    backtest.add_argument(
        "--html",
        type=Path,
        metavar="FILE",
        help="also write the results as one HTML page with a calibration chart. With "
        "--league it names your league, so keep it outside the repository or under "
        "reports/, which git ignores",
    )


def league_rules(args: argparse.Namespace, client: SleeperClient, settings: Settings) -> Rules:
    """The scoring and the lineup shape of the one league `--league` names."""
    username = args.username or settings.sleeper_username
    if not username:
        raise BacktestError(
            "--league needs a Sleeper username. Pass --username or set SLEEPER_USERNAME in .env."
        )
    _, _, leagues = fetch_leagues(client, username)
    matches = select_leagues(leagues, args.league)
    if len(matches) > 1:
        names = ", ".join(league.name for league in matches)
        raise BacktestError(f"--league {args.league!r} matches more than one league: {names}.")
    league = matches[0]
    return Rules(
        scoring=league.scoring,
        described=f"the rules of {league.name}",
        slots=league.roster_slots,
        teams=args.teams or league.total_rosters or DEFAULT_TEAMS,
    )


def rules(args: argparse.Namespace, client: SleeperClient, settings: Settings) -> Rules:
    """The scoring and the lineup shape asked for on the command line."""
    if args.league is None:
        ppr = DEFAULT_PPR if args.ppr is None else args.ppr
        return standard_rules(ppr, args.teams or DEFAULT_TEAMS)
    if args.ppr is not None:
        raise BacktestError("--ppr and --league are two ways to set the scoring. Pass one.")
    found = league_rules(args, client, settings)
    if not playable_slots(found.slots):
        raise BacktestError(
            "That league has no starting slot for a position the projections cover."
        )
    return found


@dataclass(frozen=True)
class Choices:
    """What a backtest replays, and how."""

    # The seasons to replay. None is the latest season and the one before it.
    seasons: Sequence[int] | None = None
    first_week: int = 1
    leagues: int = DEFAULT_LEAGUES
    seed: int = DEFAULT_SEED
    min_points: float = DEFAULT_MIN_POINTS


def standard_rules(ppr: float = DEFAULT_PPR, teams: int = DEFAULT_TEAMS) -> Rules:
    """Standard scoring and the default lineup shape, which need no league."""
    return Rules(standard_scoring(ppr), describe_ppr(ppr), DEFAULT_SLOTS, teams)


def backtest(
    chosen: Rules,
    choices: Choices,
    settings: Settings,
    dataset: Dataset | None,
    now: datetime,
) -> BacktestReport:
    """Replay the seasons chosen and score the calls and the projections.

    The command line and the web service both run this, so they report the same figures.
    """
    seasons = sorted(set(choices.seasons or default_seasons(now.date())))
    if dataset is None:
        dataset = load_dataset(
            seasons_to_load(seasons), settings.cache_dir / "nflverse", FileCache(settings.cache_dir)
        )
    weeks = replay(dataset, seasons, chosen.scoring, first_week=choices.first_week)
    if not weeks:
        raise BacktestError(
            "nflverse has no finished week to replay in "
            f"{' or '.join(str(season) for season in seasons)}."
        )
    calls = grade(
        weeks, chosen.slots, teams=chosen.teams, leagues=choices.leagues, seed=choices.seed
    )
    setup = Setup(
        seasons=seasons,
        scoring=chosen.described,
        slots=RosterSlots(playable_slots(chosen.slots), chosen.slots.bench),
        teams=chosen.teams,
        leagues=choices.leagues,
        seed=choices.seed,
        first_week=choices.first_week,
        min_points=choices.min_points,
    )
    return build_report(weeks, calls, setup, now)


def run_backtest(
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    dataset: Dataset | None,
    now: datetime,
) -> int:
    """Replay the seasons asked for, and print how the calls and the projections did."""
    try:
        chosen = rules(args, client, settings)
    except BacktestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    choices = Choices(args.seasons, args.first_week, args.leagues, args.seed, args.min_points)
    try:
        report = backtest(chosen, choices, settings, dataset, now)
    except BacktestError as error:
        print(f"error: {error} Pass --seasons to choose others.", file=sys.stderr)
        return 1
    print(render_text(report))
    if args.html is not None:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(render_html(report), encoding="utf-8")
        print(f"\nWrote the results to {args.html}")
    # Kept for the web app, which shows the last run. It holds what was just printed.
    if save_run(settings, run_page(report, FROM_COMMAND_LINE)):
        print("\nKept for the web app's Backtest page.")
    return 0
