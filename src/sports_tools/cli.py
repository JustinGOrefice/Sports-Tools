"""Command-line entry point."""

import argparse
import math
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sports_tools import __version__
from sports_tools.api.command import add_serve_command, run_serve
from sports_tools.backtest.command import add_backtest_command, run_backtest
from sports_tools.bets import commands as bets
from sports_tools.bets.log import read_log
from sports_tools.bets.models import BetsError
from sports_tools.betting import (
    SmartBetChoices,
    promo_report,
    rules_standing,
    smart_bet_report,
    split_promotions,
    stake_plan,
)
from sports_tools.config import Settings, load_settings
from sports_tools.exposure.report import render_text as render_exposure
from sports_tools.lineup import alerts
from sports_tools.lineup.alerts import GameWeek
from sports_tools.lineup.matchup_report import render_text as render_matchups
from sports_tools.lineup.playoffs_report import render_text as render_playoffs
from sports_tools.lineup.report import Report, render_html, render_text
from sports_tools.odds import OddsError, OddsSource, TheOddsApiClient
from sports_tools.odds.models import FEATURED_MARKETS
from sports_tools.odds.the_odds_api import NFL
from sports_tools.projections.models import Dataset, Schedule
from sports_tools.projections.nflverse import ATTRIBUTION, NflverseError, load_dataset
from sports_tools.projections.outlook import PlayerOutlook, Projector
from sports_tools.projections.sources import (
    DEFAULT_SOURCE,
    SOURCES,
    UnknownSourceError,
    build_source,
    source_factory,
)
from sports_tools.promos.models import PENNSYLVANIA, PromoFileError, load_promotions
from sports_tools.promos.report import PromoReport, render_list
from sports_tools.promos.report import render_text as render_promos
from sports_tools.review.command import add_review_command, run_review
from sports_tools.review.season import past_weeks
from sports_tools.sleeper import SleeperClient, SleeperError
from sports_tools.sleeper.cache import FileCache
from sports_tools.sleeper.lineup import (
    LeagueLineup,
    LineupPlayer,
    fetch_leagues,
    fetch_lineups,
    select_leagues,
)
from sports_tools.sleeper.models import League, User
from sports_tools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    DEFAULT_MAX_STAKE_SHARE,
    DEFAULT_MIN_EDGE,
)
from sports_tools.smart_bets.report import render_text as render_smart_bets
from sports_tools.waivers import report as waiver_report
from sports_tools.waivers.report import WaiverReport
from sports_tools.weekly import (
    Week,
    exposure,
    lineup_alerts,
    matchup_chances,
    places,
    roster_outlooks,
    start_sit,
    title_chances,
    waiver_targets,
    week_over,
)

SLOT_WIDTH = 12
NAME_WIDTH = 44

PROJECTION_NOTES = (
    "Points are the expected score under each league's own rules, if the player plays.\n"
    "+/- is how far projections of that size have typically missed (one standard deviation).\n"
    "Both are estimates. `sports-tools backtest` checks them against past seasons, counting "
    "only players who went on to play, with each game's betting line as it stood near kickoff."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sports-tools",
        description="A personal fantasy football and sports betting assistant.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--username", help="Sleeper username (default: SLEEPER_USERNAME from the environment)"
    )
    shared.add_argument("--season", help="season, such as 2026 (default: the current one)")
    shared.add_argument(
        "--refresh",
        action="store_true",
        help="fetch again from Sleeper, except the player list, which is kept for a day",
    )

    one_league = argparse.ArgumentParser(add_help=False)
    one_league.add_argument(
        "--league", help="only the league with this id, or with this in its name"
    )

    commands.add_parser("leagues", parents=[shared], help="list your Sleeper leagues")
    commands.add_parser(
        "lineup",
        parents=[shared, one_league],
        help="show your current lineup and bench in each league",
    )
    projections = commands.add_parser(
        "projections",
        parents=[shared, one_league],
        help="show projected points for your players under each league's scoring",
    )
    start_sit = commands.add_parser(
        "start-sit",
        parents=[shared, one_league],
        help="recommend who to start in each league, with a confidence for each call",
    )
    waivers = commands.add_parser(
        "waivers",
        parents=[shared, one_league],
        help="rank the free agents worth picking up in each league, with a drop for each",
    )
    alerts_command = commands.add_parser(
        "alerts",
        parents=[shared, one_league],
        help="flag starters on a bye, ruled out or questionable, and empty slots, before kickoff",
    )
    alerts_command.add_argument(
        "--week", type=int, help="week to check, this one or a later one (default: this one)"
    )
    matchups = commands.add_parser(
        "matchups",
        parents=[shared, one_league],
        help="the chance to win this week's matchup in each league, or the playoff round's "
        "when it lasts two weeks, as set and with the start/sit changes",
    )
    playoffs = commands.add_parser(
        "playoffs",
        parents=[shared, one_league],
        help="the chance to win the championship in each league, through its playoff bracket",
    )
    # It looks ahead from the week it is now: the weeks before are over.
    playoffs.set_defaults(week=None)
    exposure_command = commands.add_parser(
        "exposure",
        parents=[shared, one_league],
        help="what rides on each NFL game this week, across your lineups, your opponents' "
        "and your open bets",
    )
    for weekly in (projections, start_sit, waivers, matchups, exposure_command):
        weekly.add_argument(
            "--week", type=int, help="week to project, this one or a later one (default: this one)"
        )
    for weekly in (projections, start_sit, waivers, matchups, playoffs, exposure_command):
        weekly.add_argument(
            "--source",
            choices=SOURCES,
            help="the projections to use for this run (default: SPORTS_TOOLS_PROJECTIONS "
            f"from the environment, or {DEFAULT_SOURCE})",
        )
    for reporting in (start_sit, waivers):
        reporting.add_argument(
            "--html",
            type=Path,
            metavar="FILE",
            help="also write the start/sit calls and the waiver targets as one HTML page. It "
            "holds real league data, so keep it outside the repository or under reports/, "
            "which git ignores",
        )
    promos = commands.add_parser(
        "promos", help="recommend the best use of each sportsbook promotion you have entered"
    )
    promos.add_argument(
        "--file",
        type=Path,
        metavar="FILE",
        help="the promotions file (default: SPORTS_TOOLS_PROMOS_FILE, or promos.toml)",
    )
    promos.add_argument(
        "--list",
        action="store_true",
        help="list the promotions in the file and stop, without reading any prices",
    )
    promos.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again, which costs credits, instead of reusing recent ones",
    )
    add_review_command(commands, [shared, one_league])
    add_smart_bets_command(commands)
    bets.add_parser(commands)
    add_backtest_command(commands)
    add_serve_command(commands)
    return parser


def current_time() -> datetime:
    """The time now, in the local time zone."""
    return datetime.now(UTC).astimezone()


def format_league(league: League) -> str:
    slots = league.roster_slots
    teams = f"{league.total_rosters} teams" if league.total_rosters else "teams unknown"
    return (
        f"{league.name} ({league.league_id}): {teams}, {league.status or 'status unknown'}\n"
        f"  Starting slots: {', '.join(slots.starting) or 'none'}; bench {slots.bench}\n"
        f"  Points per reception: {league.scoring.points_per_reception:g}"
    )


def format_player(player: LineupPlayer | None) -> str:
    if player is None:
        return "(empty)"
    details = ", ".join(part for part in (player.position, player.team) if part)
    text = f"{player.name} ({details})" if details else player.name
    return f"{text} [{player.injury_status}]" if player.injury_status else text


def format_lineup(entry: LeagueLineup) -> str:
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return f"{league.name} ({league.season})\n  You have no team in this league."
    record = f"{lineup.wins}-{lineup.losses}"
    if lineup.ties:
        record += f"-{lineup.ties}"
    lines = [f"{league.name} ({league.season}): {lineup.team_name}, {record}"]
    lines += [
        f"  {item.slot:<{SLOT_WIDTH}}{format_player(item.player)}" for item in lineup.starters
    ]
    for title, group in (
        ("Bench", lineup.bench),
        ("Reserve", lineup.reserve),
        ("Taxi", lineup.taxi),
    ):
        if group or title == "Bench":
            lines.append(f"  {title}")
            lines += [f"  {'':<{SLOT_WIDTH}}{format_player(player)}" for player in group]
    return "\n".join(lines)


def format_outlook(place: str, outlook: PlayerOutlook) -> str:
    player = LineupPlayer(
        outlook.player_id, outlook.name, outlook.position, outlook.team, outlook.injury_status
    )
    start = f"  {place:<{SLOT_WIDTH}}{format_player(player):<{NAME_WIDTH}}"
    if outlook.points is None or outlook.spread is None:
        return start + ("bye" if outlook.bye else "no projection")
    opponent = f"{'' if outlook.home else '@'}{outlook.opponent}"
    return f"{start}{opponent:<6}{outlook.points:>6.1f}{outlook.spread:>6.1f}{outlook.games:>7}"


def format_outlooks(entry: LeagueLineup, outlooks: Sequence[PlayerOutlook], week: int) -> str:
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return f"{league.name} ({league.season})\n  You have no team in this league."
    title = f"{league.name} ({league.season}), week {week}: {lineup.team_name}"
    if not outlooks:
        return f"{title}\n  This team has no players."
    spots = places(entry)
    # Highest projection first, then the players without one.
    ranked = sorted(
        outlooks, key=lambda outlook: (outlook.points is None, -(outlook.points or 0.0))
    )
    header = (
        f"  {'Now':<{SLOT_WIDTH}}{'Player':<{NAME_WIDTH}}"
        f"{'Opp':<6}{'Points':>6}{'+/-':>6}{'Games':>7}"
    )
    lines = [title, header]
    lines += [format_outlook(spots[outlook.player_id], outlook) for outlook in ranked]
    return "\n".join(lines)


def show_projections(
    lineups: Sequence[LeagueLineup], outlooks: Sequence[Sequence[PlayerOutlook]], week: int
) -> int:
    sections = [
        format_outlooks(entry, team, week) for entry, team in zip(lineups, outlooks, strict=True)
    ]
    print("\n\n".join(sections))
    print(f"\n{PROJECTION_NOTES}\n{ATTRIBUTION}")
    return 0


def weekly_page(report: Report, waivers: WaiverReport) -> str:
    """One HTML page with each team's start/sit calls and, under them, its waiver targets."""
    teams = [
        replace(team, extra_html=waiver_report.html_section(team.entry.league, found.advice))
        if found.advice
        else team
        for team, found in zip(report.teams, waivers.teams, strict=True)
    ]
    page = replace(
        report,
        teams=teams,
        title="Start/sit and waiver report",
        extra_notes=waiver_report.FOOTNOTES,
    )
    return render_html(page)


def write_page(path: Path, report: Report, waivers: WaiverReport) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(weekly_page(report, waivers), encoding="utf-8")
    print(f"\nWrote the report to {path}")


def show_week(
    command: str, context: Week, lineups: Sequence[LeagueLineup], html: Path | None
) -> int:
    """Print the start/sit calls or the waiver targets, and write the HTML page if asked."""
    if command == "waivers":
        waivers = waiver_targets(context, lineups)
        print(waiver_report.render_text(waivers))
        if html is not None:
            write_page(html, start_sit(context, lineups), waivers)
        return 0
    report = start_sit(context, lineups)
    print(render_text(report))
    if html is not None:
        write_page(html, report, waiver_targets(context, lineups))
    return 0


def chosen_week(args: argparse.Namespace, client: SleeperClient, season: int) -> int | None:
    """The week asked for, or this one. None, with an error printed, for a week that is over."""
    state = client.state()
    week: int = args.week or state.week
    reason = week_over(state, season, week)
    if reason is not None:
        print(f"error: {reason}", file=sys.stderr)
        return None
    return week


def week_context(
    args: argparse.Namespace, client: SleeperClient, user: User, projector: Projector, season: int
) -> Week | None:
    """What the weekly commands share, or None with an error printed.

    None is for a week that is over, or one without games.
    """
    week = chosen_week(args, client, season)
    if week is None:
        return None
    if not projector.dataset.schedule.has_games(season, week):
        # The playoffs command has no --week: it looks ahead from the week it is now.
        hint = "" if args.command == "playoffs" else " Pass --week to choose another."
        print(
            f"error: the schedule has no regular-season games in week {week} of {season}.{hint}",
            file=sys.stderr,
        )
        return None
    return Week(client, user, projector, client.players(), season, week, current_time())


def show_alerts(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    schedule: Schedule,
    season: int,
) -> int:
    """The alerts on each lineup as it is set. They need the schedule and no projections."""
    week = chosen_week(args, client, season)
    if week is None:
        return 1
    if not schedule.has_games(season, week):
        print(
            f"error: the schedule has no regular-season games in week {week} of {season}. "
            "Pass --week to choose another.",
            file=sys.stderr,
        )
        return 1
    context = GameWeek(schedule, season, week, current_time())
    report = lineup_alerts(client, user, context, lineups)
    print(alerts.render_text(report))
    return 0


def show_exposure(context: Week, lineups: Sequence[LeagueLineup], settings: Settings) -> int:
    """What rides on each game, with the open bets in the log when there is one."""
    try:
        log = read_log(settings.bets_file, missing_ok=True)
    except BetsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(render_exposure(exposure(context, lineups, log)))
    return 0


def run_week(
    args: argparse.Namespace, context: Week, lineups: Sequence[LeagueLineup], settings: Settings
) -> int:
    """The commands that look at one week, from projections to exposure."""
    if args.command == "projections":
        outlooks = [roster_outlooks(context, entry) for entry in lineups]
        return show_projections(lineups, outlooks, context.week)
    if args.command == "matchups":
        print(render_matchups(matchup_chances(context, lineups)))
        return 0
    if args.command == "playoffs":
        print(render_playoffs(title_chances(context, lineups)))
        return 0
    if args.command == "exposure":
        return show_exposure(context, lineups, settings)
    return show_week(args.command, context, lineups, args.html)


def show_leagues(user: User, season: str, leagues: Sequence[League]) -> int:
    print(f"{user.name}'s NFL leagues in {season}:\n")
    print("\n\n".join(format_league(league) for league in leagues))
    return 0


def run_with_dataset(  # noqa: PLR0913, PLR0917 - what `run` has gathered, passed on whole
    args: argparse.Namespace,
    client: SleeperClient,
    settings: Settings,
    user: User,
    lineups: Sequence[LeagueLineup],
    dataset: Dataset,
    season: int,
) -> int:
    """The commands that need nflverse's schedule or statistics."""
    if args.command == "alerts":
        return show_alerts(args, client, user, lineups, dataset.schedule, season)
    chosen = args.source or settings.projection_source
    if args.command == "review":
        past = past_weeks(dataset, season, chosen, args.week)
        return run_review(args, client, user, lineups, past)
    source = build_source(chosen, dataset)
    context = week_context(args, client, user, Projector(dataset, source=source), season)
    return 1 if context is None else run_week(args, context, lineups, settings)


def run(
    args: argparse.Namespace, client: SleeperClient, settings: Settings, dataset: Dataset | None
) -> int:
    username = args.username or settings.sleeper_username
    if not username:
        print(
            "error: no Sleeper username. Pass --username or set SLEEPER_USERNAME in .env.",
            file=sys.stderr,
        )
        return 2
    user, season, leagues = fetch_leagues(client, username, args.season)
    if not leagues:
        print(f"{user.name} has no NFL leagues in {season}.")
        return 0
    if args.command == "leagues":
        return show_leagues(user, season, leagues)
    lineups = fetch_lineups(client, user, select_leagues(leagues, args.league))
    if args.command != "lineup":
        year = int(season)
        if dataset is None:
            dataset = load_dataset(
                [year - 1, year], settings.cache_dir / "nflverse", FileCache(settings.cache_dir)
            )
        return run_with_dataset(args, client, settings, user, lineups, dataset, year)
    state = client.state()
    print(f"Week {state.display_week or state.week} of the {state.season} season\n")
    print("\n\n".join(format_lineup(entry) for entry in lineups))
    return 0


def run_promos(args: argparse.Namespace, settings: Settings, odds: OddsSource | None) -> int:
    """The promos command. It needs no Sleeper account, and no API key until prices are read."""
    # Times are shown in Eastern time, which the owner's books use. The local time comes
    # with a fixed offset, which would put a kickoff after a clock change an hour out.
    now = current_time().astimezone(PENNSYLVANIA)
    try:
        promotions = load_promotions(args.file or settings.promos_file)
        if args.list:
            print(render_list(promotions, now))
            return 0
        active, expired = split_promotions(promotions, now)
        if not active:
            print(render_promos(PromoReport(now, [], expired)))
            return 0
        rules = rules_standing(settings, now)
        with odds_source(settings, odds, args.refresh) as source:
            print(render_promos(promo_report(active, expired, source, now, rules)))
            return 0
    except (PromoFileError, BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def amount(description: str, valid: Callable[[float], bool]) -> Callable[[str], float]:
    """A reader for a number on the command line, which rejects one that is not `valid`."""

    def read(text: str) -> float:
        try:
            value = float(text)
        except ValueError:
            value = math.nan
        if not math.isfinite(value) or not valid(value):
            raise argparse.ArgumentTypeError(f"{text!r} is not {description}")
        return value

    return read


def add_smart_bets_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    smart_bets = commands.add_parser(
        "smart-bets",
        help="list the FanDuel and DraftKings prices that beat the fair price, with stakes",
    )
    smart_bets.add_argument(
        "--bankroll",
        type=amount("an amount above zero", lambda value: value > 0.0),
        metavar="DOLLARS",
        help="the money you have set aside for betting. With it, stakes are shown in "
        "dollars. With bankroll rules in bankroll.toml the stakes come from them, and "
        "this can only lower the budget",
    )
    smart_bets.add_argument(
        "--max-stake",
        type=amount("an amount above zero", lambda value: value > 0.0),
        metavar="DOLLARS",
        help="the most to stake on one game "
        f"(default: {DEFAULT_MAX_STAKE_SHARE * 100:g}%% of the bankroll, or the maximum "
        "stake of your bankroll rules, which this can only lower)",
    )
    smart_bets.add_argument(
        "--kelly",
        type=amount("a fraction above 0 and at most 1", lambda value: 0.0 < value <= 1.0),
        default=DEFAULT_KELLY_FRACTION,
        metavar="FRACTION",
        help="the fraction of the Kelly amount to stake (default: %(default)s)",
    )
    smart_bets.add_argument(
        "--min-edge",
        type=amount("a percentage of zero or more", lambda value: value >= 0.0),
        default=DEFAULT_MIN_EDGE * 100.0,
        metavar="PERCENT",
        help="the smallest edge to list, as a percentage of the stake (default: %(default)g)",
    )
    smart_bets.add_argument(
        "--sport",
        default=NFL,
        help="the sport to read, by its key at The Odds API (default: %(default)s)",
    )
    smart_bets.add_argument(
        "--markets",
        nargs="+",
        choices=sorted(FEATURED_MARKETS),
        default=sorted(FEATURED_MARKETS),
        metavar="MARKET",
        help="the markets to read, each of which costs a credit: %(choices)s (default: all)",
    )
    smart_bets.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again, which costs credits, instead of reusing recent ones",
    )


def run_smart_bets(args: argparse.Namespace, settings: Settings, odds: OddsSource | None) -> int:
    """The smart-bets command. It needs an API key for The Odds API and no Sleeper account."""
    # Eastern time, as the promos command shows, and for the same reason.
    now = current_time().astimezone(PENNSYLVANIA)
    if args.max_stake is not None and args.bankroll is None and not settings.bankroll_file.exists():
        print(
            "error: --max-stake needs --bankroll, which a stake is a share of, or your "
            "bankroll rules in bankroll.toml.",
            file=sys.stderr,
        )
        return 2
    choices = SmartBetChoices(args.sport, args.markets, args.kelly, args.min_edge / 100.0)
    try:
        plan = stake_plan(settings, now, args.bankroll, args.max_stake)
        with odds_source(settings, odds, args.refresh) as source:
            print(render_smart_bets(smart_bet_report(choices, plan, source, now)))
            return 0
    except (BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


@contextmanager
def odds_source(
    settings: Settings, odds: OddsSource | None, refresh: bool = False
) -> Iterator[OddsSource]:
    """The odds provider: the one given, which tests pass in, or The Odds API."""
    if odds is not None:
        yield odds
        return
    with TheOddsApiClient(
        settings.odds_api_key, cache=FileCache(settings.cache_dir), refresh=refresh
    ) as source:
        yield source


def run_bets(args: argparse.Namespace, settings: Settings, odds: OddsSource | None) -> int:
    """The bets commands. They need no Sleeper account, and a key only to read prices."""
    now = current_time().astimezone(PENNSYLVANIA)
    refresh = getattr(args, "refresh", False)
    try:
        print(bets.run(args, settings, now, lambda: odds_source(settings, odds, refresh)))
    except (bets.BetsError, OddsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    client: SleeperClient | None = None,
    dataset: Dataset | None = None,
    odds: OddsSource | None = None,
) -> int:
    """Run the command line. `settings`, `client`, `dataset` and `odds` are for tests."""
    args = build_parser().parse_args(argv)
    settings = settings or load_settings()
    try:
        source_factory(settings.projection_source)
    except UnknownSourceError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if args.command == "serve":
        return run_serve(args, settings)
    betting = {"promos": run_promos, "smart-bets": run_smart_bets, "bets": run_bets}
    if args.command in betting:
        return betting[args.command](args, settings, odds)
    owns_client = client is None
    if client is None:
        # The backtest command has no --refresh: it reads a league's rules at most.
        refresh = getattr(args, "refresh", False)
        client = SleeperClient(cache=FileCache(settings.cache_dir), refresh=refresh)
    try:
        if args.command == "backtest":
            return run_backtest(args, client, settings, dataset, current_time())
        return run(args, client, settings, dataset)
    except (SleeperError, NflverseError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    finally:
        if owns_client:
            client.close()
