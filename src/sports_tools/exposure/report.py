"""What rides on each game this week, as text for the terminal.

The web service takes its words from here too, so the app says what the terminal says.

Everything shown comes from the owner's leagues, opponents included, and from his bet log,
so the output is real league and betting data and belongs outside the repository.
"""

from collections.abc import Sequence
from datetime import tzinfo

from sports_tools.bets.bankroll import HELPLINE
from sports_tools.bets.report import bet_lines, count, open_line, pick
from sports_tools.exposure.tally import Exposure, GameStakes, PlayerStakes, Stake
from sports_tools.lineup.matchup import Basis
from sports_tools.lineup.report import describe
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.promos.report import money, when

GAMES = "Games still to finish"
PLAYERS = "Players in more than one lineup or bet"
OTHER_BETS = "Open bets on no game above"
LEFT_OUT = "Leagues left out"

NO_GAMES = (
    "Nothing rides on a game still to finish: no starter of yours or your opponents' has "
    "points to come, and no open bet is on one."
)
NO_BETS = "No bets are open."

NOTES = (
    "Your lineups and your opponents' count as they are set now. `start-sit` may change yours.",
    "Each starter counts for the points he still has to score under that league's scoring: "
    "his projection, or in a game that is on, the share of it for the time left, as "
    "`matchups` counts it. A starter on a bye, ruled out or without an NFL team is left out, "
    "and so is a game that is over.",
    "A league is left out for the reason `matchups` gives.",
    "A bet counts on a game that kicks off on the bet's day when every team its game names "
    "plays in it. One on a game that is over, on another week or sport or on more than one "
    "game, or logged without a kickoff, is listed apart. To win is the profit a bet pays, "
    "without the stake back.",
    "A prop logged with `--player` counts on him too when he starts in one of the week's "
    "lineups in the bet's game, matched by his full name. A prop on anyone else counts on "
    "its game alone.",
)


def heading(exposure: Exposure) -> str:
    return (
        f"Exposure in week {exposure.week} of {exposure.season}: what rides on each game, "
        "as the lineups are set and the bets stand"
    )


def _listing(items: Sequence[str]) -> str:
    """Items as a sentence lists them: "A", "A and B", "A, B and C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _points(stake: Stake) -> str:
    """What a starter still has to score in one league."""
    if stake.basis is Basis.UNPROJECTED:
        return "no projection"
    if stake.basis is Basis.LIVE:
        return f"{stake.so_far:.1f} scored and {stake.to_come:.1f} to come"
    return f"{stake.to_come:.1f}"


def _by_player(held: Sequence[Stake]) -> list[str]:
    """Each player on one side of a game, with what he has to score in each league."""
    grouped: dict[str, list[Stake]] = {}
    for stake in held:
        grouped.setdefault(stake.player.player_id, []).append(stake)
    return [
        f"{describe(group[0].player)}: "
        + _listing([f"{_points(stake)} in {stake.league}" for stake in group])
        for group in grouped.values()
    ]


def game_title(stakes: GameStakes, zone: tzinfo | None) -> str:
    game = stakes.game
    teams = f"{game.away} at {game.home}"
    if stakes.on:
        return f"{teams}, on now"
    return teams if game.kickoff is None else f"{teams}, {when(game.kickoff, zone)}"


def game_lines(stakes: GameStakes, zone: tzinfo | None) -> list[str]:
    """One game: the starters for and against the owner, and his bets on it."""
    lines = [game_title(stakes, zone)]
    if stakes.mine:
        lines.append(f"  For you: {stakes.mine_to_come:.1f} points to come")
        lines += [f"    {line}" for line in _by_player(stakes.mine)]
    if stakes.theirs:
        lines.append(f"  Against you: {stakes.theirs_to_come:.1f} points to come")
        lines += [f"    {line}" for line in _by_player(stakes.theirs)]
    if stakes.bets:
        lines.append(
            f"  Open bets: {money(stakes.staked)} of your own money, to win {money(stakes.to_win)}"
        )
        lines += [f"    #{bet.id} {pick(bet)}" for bet in stakes.bets]
    return lines


def _leagues(held: Sequence[Stake]) -> str:
    return _listing([f"{stake.league} ({_points(stake)})" for stake in held])


def player_line(stakes: PlayerStakes) -> str:
    """A player in more than one place: where he starts for the owner and against him, and
    the props on him."""
    sides = []
    if stakes.mine:
        sides.append(f"for you in {_leagues(stakes.mine)}")
    if stakes.theirs:
        sides.append(f"against you in {_leagues(stakes.theirs)}")
    if stakes.bets:
        ids = _listing([f"#{bet.id}" for bet in stakes.bets])
        sides.append(
            f"{count(len(stakes.bets), 'open bet')} on him ({ids}): {money(stakes.staked)} of "
            f"your own money, to win {money(stakes.to_win)}"
        )
    return f"{describe(stakes.player)}: {'; '.join(sides)}"


def sections(exposure: Exposure) -> list[tuple[str, list[str]]]:
    """Each section with something in it: its title, and its lines, indented as an outline."""
    now = exposure.generated
    zone = now.tzinfo
    found = []
    if exposure.games:
        found.append((GAMES, [line for game in exposure.games for line in game_lines(game, zone)]))
    if exposure.players:
        found.append((PLAYERS, [player_line(player) for player in exposure.players]))
    if other := exposure.other_bets:
        found.append((OTHER_BETS, [line for bet in other for line in bet_lines(bet, now)]))
    if exposure.left_out:
        found.append((LEFT_OUT, [f"{item.league}: {item.reason}" for item in exposure.left_out]))
    return found


def remarks(exposure: Exposure) -> list[str]:
    """What to say about the week as a whole, under the heading."""
    lines = []
    if not exposure.games:
        lines.append(NO_GAMES)
    if exposure.open_bets is not None:
        lines.append(open_line(exposure.open_bets) or NO_BETS)
    return lines


def notes(exposure: Exposure) -> list[str]:
    lines = list(NOTES)
    if exposure.source_note:
        lines.append(exposure.source_note)
    lines.append(ATTRIBUTION)
    if exposure.open_bets:
        lines.append(HELPLINE)
    return lines


def render_text(exposure: Exposure) -> str:
    parts = [heading(exposure)]
    if said := remarks(exposure):
        parts.append("\n".join(said))
    parts += [
        "\n".join([title, *(f"  {line}" for line in lines)]) for title, lines in sections(exposure)
    ]
    return "\n\n".join(parts) + "\n\n" + "\n".join(notes(exposure))
