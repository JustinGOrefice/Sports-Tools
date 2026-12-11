"""Past results from nflverse (https://github.com/nflverse), read through `nflreadpy`.

nflverse data is published under CC BY 4.0, which asks for attribution. The table that
links nflverse player ids to Sleeper ids comes from DynastyProcess. Nothing read here is
committed or passed on: it is cached in the user's cache directory, outside the repository.
"""

import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from types import ModuleType
from zoneinfo import ZoneInfo

from sports_tools.projections.models import POSITIONS, Dataset, Game, GameLog, Schedule
from sports_tools.sleeper.cache import Cache

logger = logging.getLogger(__name__)

ATTRIBUTION = "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."

# nflverse publishes new results overnight, so the built dataset is reused for this long.
DATASET_MAX_AGE = 6 * 60 * 60

# nflverse gives kickoff times in US Eastern time.
EASTERN = ZoneInfo("America/New_York")

# nflverse's team abbreviations that differ from Sleeper's.
TEAM_NAMES: Mapping[str, str] = {"LA": "LAR"}

# nflverse's position names that differ from the ones the projections use.
POSITION_NAMES: Mapping[str, str] = {"FB": "RB"}

# The nflverse column for each Sleeper stat name.
STAT_COLUMNS: Mapping[str, str] = {
    "pass_att": "attempts",
    "pass_cmp": "completions",
    "pass_yd": "passing_yards",
    "pass_td": "passing_tds",
    "pass_int": "passing_interceptions",
    "pass_sack": "sacks_suffered",
    "pass_2pt": "passing_2pt_conversions",
    "pass_fd": "passing_first_downs",
    "rush_att": "carries",
    "rush_yd": "rushing_yards",
    "rush_td": "rushing_tds",
    "rush_2pt": "rushing_2pt_conversions",
    "rush_fd": "rushing_first_downs",
    "rec": "receptions",
    "rec_tgt": "targets",
    "rec_yd": "receiving_yards",
    "rec_td": "receiving_tds",
    "rec_2pt": "receiving_2pt_conversions",
    "rec_fd": "receiving_first_downs",
    "st_td": "special_teams_tds",
    "fgm": "fg_made",
    "fga": "fg_att",
    "fgmiss": "fg_missed",
    "fgm_0_19": "fg_made_0_19",
    "fgm_20_29": "fg_made_20_29",
    "fgm_30_39": "fg_made_30_39",
    "fgm_40_49": "fg_made_40_49",
    "fgm_50_59": "fg_made_50_59",
    "fgm_60p": "fg_made_60_",
    "fgm_yds": "fg_made_distance",
    "xpm": "pat_made",
    "xpa": "pat_att",
    "xpmiss": "pat_missed",
}

# Sleeper stats that are sums of several nflverse columns.
SUMMED_COLUMNS: Mapping[str, tuple[str, ...]] = {
    "fum": ("sack_fumbles", "rushing_fumbles", "receiving_fumbles"),
    "fum_lost": ("sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost"),
    # A league scores long field goals either as one range or as two.
    "fgm_50p": ("fg_made_50_59", "fg_made_60_"),
}

ID_COLUMNS = ("player_id", "position", "season", "week", "season_type", "team", "opponent_team")
STAT_FRAME_COLUMNS = tuple(
    dict.fromkeys(
        (
            *ID_COLUMNS,
            *STAT_COLUMNS.values(),
            *(c for cols in SUMMED_COLUMNS.values() for c in cols),
        )
    )
)
SCHEDULE_COLUMNS = (
    "season",
    "week",
    "game_type",
    "gameday",
    "gametime",
    "home_team",
    "away_team",
    "home_score",
    "spread_line",
    "total_line",
)

PLAYER_COLUMNS = ("gsis_id", "pfr_id")
SNAP_COLUMNS = ("season", "week", "game_type", "pfr_player_id", "offense_pct")

# The first season nflverse has snap counts for.
SNAP_FIRST_SEASON = 2012

Row = Mapping[str, object]

# A player in one game: his nflverse (GSIS) id, the season and the week.
SnapKey = tuple[str, int, int]


class NflverseError(Exception):
    """The nflverse data could not be downloaded or read."""


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _team(value: object) -> str:
    name = str(value)
    return TEAM_NAMES.get(name, name)


def stat_line(row: Row, position: str) -> dict[str, float]:
    """One nflverse row as a stat line in Sleeper's stat names, leaving out the zeros."""
    stats = {name: _number(row.get(column)) for name, column in STAT_COLUMNS.items()}
    for name, columns in SUMMED_COLUMNS.items():
        stats[name] = sum(_number(row.get(column)) for column in columns)
    stats["pass_inc"] = stats["pass_att"] - stats["pass_cmp"]
    # Some leagues pay a bonus for each reception by one position.
    stats[f"bonus_rec_{position.lower()}"] = stats["rec"]
    return {name: amount for name, amount in stats.items() if amount}


def player_ids(rows: Iterable[Row]) -> dict[str, str]:
    """Sleeper ids by nflverse (GSIS) id, from the DynastyProcess id table."""
    ids = {}
    for row in rows:
        gsis_id, sleeper_id = row.get("gsis_id"), row.get("sleeper_id")
        if isinstance(gsis_id, str) and gsis_id.strip() and isinstance(sleeper_id, int | float):
            ids[gsis_id.strip()] = str(int(sleeper_id))
    return ids


def snap_shares(snap_rows: Iterable[Row], player_rows: Iterable[Row]) -> dict[SnapKey, float]:
    """Each player's share of his team's offensive snaps in each regular-season game.

    nflverse's snap counts name players by their Pro Football Reference id, which its
    player table links to the id its statistics use. A player it cannot link is left out.
    """
    ids = {}
    for row in player_rows:
        pfr_id, gsis_id = row.get("pfr_id"), row.get("gsis_id")
        if isinstance(pfr_id, str) and pfr_id.strip() and isinstance(gsis_id, str):
            ids[pfr_id.strip()] = gsis_id.strip()
    shares = {}
    for row in snap_rows:
        gsis_id = ids.get(str(row.get("pfr_player_id")))
        share = row.get("offense_pct")
        if gsis_id is None or row.get("game_type") != "REG":
            continue
        if isinstance(share, int | float) and 0.0 <= share <= 1.0:
            when = (int(_number(row.get("season"))), int(_number(row.get("week"))))
            shares[(gsis_id, *when)] = float(share)
    return shares


def kickoff(row: Row) -> datetime | None:
    try:
        moment = datetime.fromisoformat(f"{row.get('gameday')}T{row.get('gametime')}")
    except ValueError:
        return None
    return moment.replace(tzinfo=EASTERN)


def game(row: Row) -> Game:
    spread, total = row.get("spread_line"), row.get("total_line")
    home_implied = away_implied = None
    if isinstance(spread, int | float) and isinstance(total, int | float):
        # A positive spread line means the home team is favoured by that many points.
        home_implied, away_implied = (total + spread) / 2, (total - spread) / 2
    return Game(
        season=int(_number(row.get("season"))),
        week=int(_number(row.get("week"))),
        home=_team(row.get("home_team")),
        away=_team(row.get("away_team")),
        kickoff=kickoff(row),
        home_implied=home_implied,
        away_implied=away_implied,
        played=row.get("home_score") is not None,
    )


def build_dataset(
    stat_rows: Iterable[Row],
    schedule_rows: Iterable[Row],
    id_rows: Iterable[Row],
    snaps: Mapping[SnapKey, float] | None = None,
) -> Dataset:
    """Turn nflverse rows into game logs by Sleeper id. Only the regular season is kept.

    `snaps` is what `snap_shares` gives. Without it no game log has a snap share.
    """
    ids = player_ids(id_rows)
    snaps = snaps or {}
    logs: dict[str, list[GameLog]] = defaultdict(list)
    positions: dict[str, str] = {}
    unmatched: set[str] = set()
    for row in stat_rows:
        position = POSITION_NAMES.get(str(row.get("position")), str(row.get("position")))
        if row.get("season_type") != "REG" or position not in POSITIONS:
            continue
        nflverse_id = str(row.get("player_id"))
        sleeper_id = ids.get(nflverse_id)
        if sleeper_id is None:
            unmatched.add(nflverse_id)
            continue
        positions[sleeper_id] = position
        season, week = int(_number(row.get("season"))), int(_number(row.get("week")))
        logs[sleeper_id].append(
            GameLog(
                season=season,
                week=week,
                team=_team(row.get("team")),
                opponent=_team(row.get("opponent_team")),
                stats=stat_line(row, position),
                snap_share=snaps.get((nflverse_id, season, week)),
            )
        )
    for player_logs in logs.values():
        player_logs.sort(key=lambda log: log.when)
    if unmatched:
        logger.info("%d nflverse players have no Sleeper id and were left out", len(unmatched))
    games = (game(row) for row in schedule_rows if row.get("game_type") == "REG")
    return Dataset(dict(logs), positions, Schedule(games), unmatched=len(unmatched))


def dataset_to_json(dataset: Dataset) -> dict[str, object]:
    return {
        "logs": {
            player_id: [
                [log.season, log.week, log.team, log.opponent, log.stats, log.snap_share]
                for log in logs
            ]
            for player_id, logs in dataset.logs.items()
        },
        "positions": dataset.positions,
        "games": [
            [
                item.season,
                item.week,
                item.home,
                item.away,
                item.kickoff.isoformat() if item.kickoff else None,
                item.home_implied,
                item.away_implied,
                item.played,
            ]
            for item in dataset.schedule.games
        ],
        "unmatched": dataset.unmatched,
    }


def dataset_from_json(data: object) -> Dataset | None:
    """Rebuild a cached dataset. None if the cached value is not in the expected shape."""
    try:
        if not isinstance(data, dict):
            return None
        logs = {
            player_id: [GameLog(*fields) for fields in player_logs]
            for player_id, player_logs in data["logs"].items()
        }
        games = [
            Game(
                season,
                week,
                home,
                away,
                datetime.fromisoformat(start) if start else None,
                home_implied,
                away_implied,
                played,
            )
            for season, week, home, away, start, home_implied, away_implied, played in data["games"]
        ]
        return Dataset(logs, dict(data["positions"]), Schedule(games), int(data["unmatched"]))
    except KeyError, TypeError, ValueError, AttributeError:
        return None


def _load_snap_shares(nflreadpy: ModuleType, seasons: list[int]) -> dict[SnapKey, float]:
    """The snap shares for these seasons. Empty, with a warning, when they cannot be read.

    Only the usage model reads snap shares, and it works without them, so a season
    without snap counts does not stop the projections.
    """
    wanted = [season for season in seasons if season >= SNAP_FIRST_SEASON]
    if not wanted:
        return {}
    try:
        snap_counts = nflreadpy.load_snap_counts(wanted).select(SNAP_COLUMNS)
        players = nflreadpy.load_players().select(PLAYER_COLUMNS)
    except (OSError, ValueError) as error:
        logger.warning("Could not load nflverse's snap counts, so none are used: %s", error)
        return {}
    return snap_shares(snap_counts.iter_rows(named=True), players.iter_rows(named=True))


def load_dataset(seasons: list[int], cache_dir: Path, cache: Cache) -> Dataset:
    """Download, or read from the cache, what the projections need for these seasons.

    Raises NflverseError if a download fails or cannot be read.
    """
    # The 2 marks the cached shape that holds snap shares.
    key = f"nflverse-dataset:2:{','.join(str(season) for season in seasons)}"
    cached = dataset_from_json(cache.get(key, DATASET_MAX_AGE))
    if cached is not None:
        return cached
    # Imported here because polars is slow to load and a cached dataset does not need it.
    import nflreadpy  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    try:
        stats = nflreadpy.load_player_stats(seasons).select(STAT_FRAME_COLUMNS)
        schedules = nflreadpy.load_schedules(seasons).select(SCHEDULE_COLUMNS)
        ids = nflreadpy.load_ff_playerids().select("gsis_id", "sleeper_id")
    except (OSError, ValueError) as error:
        # nflreadpy raises ConnectionError for a failed download and ValueError for a
        # file it cannot read or a season nflverse does not have.
        raise NflverseError(f"Could not load the nflverse data: {error}") from error
    dataset = build_dataset(
        stats.iter_rows(named=True),
        schedules.iter_rows(named=True),
        ids.iter_rows(named=True),
        _load_snap_shares(nflreadpy, seasons),
    )
    cache.set(key, dataset_to_json(dataset))
    return dataset
