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

from sports_tools.backtest import compare
from sports_tools.backtest.leagues import (
    DEFAULT_LEAGUES,
    DEFAULT_SEED,
    DEFAULT_SLOTS,
    DEFAULT_TEAMS,
    grade,
    playable_slots,
)
from sports_tools.backtest.models import WeekReplay
from sports_tools.backtest.replay import replay
from sports_tools.backtest.report import Setup, build_report, render_html, render_text
from sports_tools.config import Settings
from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import load_dataset
from sports_tools.projections.sources import (
    BASELINE,
    MODEL,
    SOURCES,
    UnknownSourceError,
    source_factory,
)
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
        "--source",
        choices=SOURCES,
        help=f"the projection source to replay (default: SPORTS_TOOLS_PROJECTIONS, or {BASELINE})",
    )
    backtest.add_argument(
        "--compare",
        action="store_true",
        help=f"replay the weeks with the {BASELINE} and with the {MODEL}, and print how the "
        "two did on the same players and the same made-up rosters",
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
        return Rules(
            standard_scoring(ppr), describe_ppr(ppr), DEFAULT_SLOTS, args.teams or DEFAULT_TEAMS
        )
    if args.ppr is not None:
        raise BacktestError("--ppr and --league are two ways to set the scoring. Pass one.")
    found = league_rules(args, client, settings)
    if not playable_slots(found.slots):
        raise BacktestError(
            "That league has no starting slot for a position the projections cover."
        )
    return found


def _checked(args: argparse.Namespace, settings: Settings) -> str:
    """The name of the source to replay, once the options are known to fit together."""
    if args.compare and args.source is not None:
        raise BacktestError(
            f"--compare replays the {BASELINE} and the {MODEL}, so --source has no say. Pass one."
        )
    if args.compare and args.html is not None:
        raise BacktestError("--compare prints to the terminal only. Leave --html out.")
    name: str = args.source or settings.projection_source
    try:
        source_factory(name)
    except UnknownSourceError as error:
        raise BacktestError(str(error)) from None
    return name


def _no_weeks(seasons: Sequence[int]) -> int:
    print(
        "error: nflverse has no finished week to replay in "
        f"{' or '.join(str(season) for season in seasons)}. Pass --seasons to choose others.",
        file=sys.stderr,
    )
    return 1


def run_backtest(
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    dataset: Dataset | None,
    now: datetime,
) -> int:
    """Replay the seasons asked for, and print how the calls and the projections did."""
    try:
        source = _checked(args, settings)
        chosen = rules(args, client, settings)
    except BacktestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    seasons = sorted(set(args.seasons or default_seasons(now.date())))
    if dataset is None:
        dataset = load_dataset(
            seasons_to_load(seasons), settings.cache_dir / "nflverse", FileCache(settings.cache_dir)
        )
    setup = Setup(
        seasons=seasons,
        scoring=chosen.described,
        slots=RosterSlots(playable_slots(chosen.slots), chosen.slots.bench),
        teams=chosen.teams,
        leagues=args.leagues,
        seed=args.seed,
        first_week=args.first_week,
        min_points=args.min_points,
        source=source,
    )

    def replayed(name: str) -> list[WeekReplay]:
        return replay(
            dataset,
            seasons,
            chosen.scoring,
            first_week=args.first_week,
            source=source_factory(name),
        )

    if args.compare:
        first, second = replayed(BASELINE), replayed(MODEL)
        if not first or not second:
            return _no_weeks(seasons)
        print(
            compare.render_text(
                compare.build_comparison(first, second, setup, now, (BASELINE, MODEL))
            )
        )
        return 0
    weeks = replayed(source)
    if not weeks:
        return _no_weeks(seasons)
    calls = grade(weeks, chosen.slots, teams=chosen.teams, leagues=args.leagues, seed=args.seed)
    report = build_report(weeks, calls, setup, now)
    print(render_text(report))
    if args.html is not None:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(render_html(report), encoding="utf-8")
        print(f"\nWrote the results to {args.html}")
    return 0
