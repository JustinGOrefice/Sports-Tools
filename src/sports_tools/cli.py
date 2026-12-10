"""Command-line entry point."""

import argparse
import sys
from collections.abc import Sequence

from sports_tools import __version__
from sports_tools.config import Settings, load_settings
from sports_tools.sleeper import SleeperClient, SleeperError
from sports_tools.sleeper.cache import FileCache
from sports_tools.sleeper.lineup import (
    LeagueLineup,
    LineupPlayer,
    fetch_leagues,
    fetch_lineups,
    select_leagues,
)
from sports_tools.sleeper.models import League

SLOT_WIDTH = 12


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

    commands.add_parser("leagues", parents=[shared], help="list your Sleeper leagues")
    lineup = commands.add_parser(
        "lineup", parents=[shared], help="show your current lineup and bench in each league"
    )
    lineup.add_argument("--league", help="only the league with this id, or with this in its name")
    return parser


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


def run(args: argparse.Namespace, client: SleeperClient, settings: Settings) -> int:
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
        print(f"{user.name}'s NFL leagues in {season}:\n")
        print("\n\n".join(format_league(league) for league in leagues))
        return 0
    state = client.state()
    print(f"Week {state.display_week or state.week} of the {state.season} season\n")
    lineups = fetch_lineups(client, user, select_leagues(leagues, args.league))
    print("\n\n".join(format_lineup(entry) for entry in lineups))
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    client: SleeperClient | None = None,
) -> int:
    """Run the command line. `settings` and `client` are for tests."""
    args = build_parser().parse_args(argv)
    settings = settings or load_settings()
    owns_client = client is None
    if client is None:
        client = SleeperClient(cache=FileCache(settings.cache_dir), refresh=args.refresh)
    try:
        return run(args, client, settings)
    except SleeperError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    finally:
        if owns_client:
            client.close()
