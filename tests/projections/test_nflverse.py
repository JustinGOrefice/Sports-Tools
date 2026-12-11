import json
import sys
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sports_tools.projections.models import Dataset
from sports_tools.projections.nflverse import (
    PLAYER_COLUMNS,
    SCHEDULE_COLUMNS,
    SNAP_COLUMNS,
    STAT_FRAME_COLUMNS,
    NflverseError,
    build_dataset,
    dataset_from_json,
    dataset_to_json,
    game,
    kickoff,
    load_dataset,
    player_ids,
    snap_shares,
    stat_line,
)
from sports_tools.sleeper.cache import MemoryCache
from tests.fakes import standard_dataset

# Synthetic rows in nflverse's column names. None of this is real data.
ID_ROWS = [
    {"gsis_id": "00-0000001", "sleeper_id": 101},
    {"gsis_id": "00-0000002", "sleeper_id": 102},
    {"gsis_id": "00-0000003", "sleeper_id": 103},
]
# nflverse's player table, which links the id in its snap counts to the id in its statistics.
PLAYER_ROWS = [
    {"gsis_id": "00-0000001", "pfr_id": "QuarQu00"},
    {"gsis_id": "00-0000002", "pfr_id": "RunnRu00"},
    {"gsis_id": "00-0000003", "pfr_id": None},
    {"gsis_id": None, "pfr_id": "GhosGh00"},
]


def snap_row(pfr_id: str | None, week: int, share: Any, **fields: Any) -> dict[str, Any]:
    row = {
        "season": 2026,
        "week": week,
        "game_type": "REG",
        "pfr_player_id": pfr_id,
        "offense_pct": share,
    }
    return row | fields


def stat_row(player_id: str, position: str, week: int, **fields: Any) -> dict[str, Any]:
    row = {
        "player_id": player_id,
        "position": position,
        "season": 2026,
        "week": week,
        "season_type": "REG",
        "team": "KC",
        "opponent_team": "DAL",
    }
    return row | fields


def schedule_row(week: int, **fields: Any) -> dict[str, Any]:
    row = {
        "season": 2026,
        "week": week,
        "game_type": "REG",
        "gameday": "2026-12-13",
        "gametime": "13:00",
        "home_team": "KC",
        "away_team": "DAL",
        "home_score": 27,
        "spread_line": 3.0,
        "total_line": 45.0,
    }
    return row | fields


def same(first: Dataset, second: Dataset) -> bool:
    return (
        {key: list(logs) for key, logs in first.logs.items()}
        == {key: list(logs) for key, logs in second.logs.items()}
        and first.positions == second.positions
        and first.schedule.games == second.schedule.games
        and first.unmatched == second.unmatched
    )


def test_stat_line_uses_sleeper_s_stat_names() -> None:
    row = {
        "attempts": 30,
        "completions": 20,
        "passing_yards": 250.0,
        "passing_tds": 2,
        "passing_interceptions": 1,
        "carries": 4,
        "rushing_yards": 18.0,
        "sack_fumbles": 1,
        "rushing_fumbles": 1,
        "sack_fumbles_lost": 1,
        "receptions": 0,
        "targets": None,
    }

    assert stat_line(row, "QB") == {
        "pass_att": 30.0,
        "pass_cmp": 20.0,
        "pass_inc": 10.0,
        "pass_yd": 250.0,
        "pass_td": 2.0,
        "pass_int": 1.0,
        "rush_att": 4.0,
        "rush_yd": 18.0,
        "fum": 2.0,
        "fum_lost": 1.0,
    }


def test_stat_line_counts_receptions_for_the_position_s_bonus() -> None:
    stats = stat_line({"receptions": 5, "targets": 8, "receiving_yards": 61.0}, "TE")

    assert stats == {"rec": 5.0, "rec_tgt": 8.0, "rec_yd": 61.0, "bonus_rec_te": 5.0}


def test_stat_line_gives_long_field_goals_as_one_range_and_as_two() -> None:
    row = {"fg_made": 3, "fg_att": 3, "fg_made_30_39": 1, "fg_made_50_59": 1, "fg_made_60_": 1}

    assert stat_line(row, "K") == {
        "fgm": 3.0,
        "fga": 3.0,
        "fgm_30_39": 1.0,
        "fgm_50_59": 1.0,
        "fgm_60p": 1.0,
        "fgm_50p": 2.0,
    }


def test_player_ids_keeps_only_rows_with_both_ids() -> None:
    rows = [
        {"gsis_id": " 00-0000001 ", "sleeper_id": 101.0},
        {"gsis_id": "00-0000002", "sleeper_id": None},
        {"gsis_id": None, "sleeper_id": 103},
        {"gsis_id": " ", "sleeper_id": 104},
    ]

    assert player_ids(rows) == {"00-0000001": "101"}


def test_snap_shares_are_keyed_by_nflverse_id_season_and_week() -> None:
    rows = [
        snap_row("QuarQu00", 1, 1.0),
        snap_row("RunnRu00", 1, 0.62),
        snap_row("RunnRu00", 2, 0),
        # Left out: a playoff game, players the player table does not link, a share that
        # is not a fraction and a row without an id.
        snap_row("QuarQu00", 19, 1.0, game_type="WC"),
        snap_row("NobodNo00", 1, 0.5),
        snap_row("GhosGh00", 1, 0.5),
        snap_row("QuarQu00", 3, 64.0),
        snap_row("QuarQu00", 4, None),
        snap_row(None, 1, 0.5),
    ]

    assert snap_shares(rows, PLAYER_ROWS) == {
        ("00-0000001", 2026, 1): 1.0,
        ("00-0000002", 2026, 1): 0.62,
        ("00-0000002", 2026, 2): 0.0,
    }


def test_kickoff_is_in_us_eastern_time() -> None:
    winter = kickoff({"gameday": "2026-12-13", "gametime": "13:00"})
    summer = kickoff({"gameday": "2026-09-13", "gametime": "20:20"})

    assert winter is not None
    assert (winter.hour, winter.utcoffset()) == (13, timedelta(hours=-5))
    assert summer is not None
    assert (summer.minute, summer.utcoffset()) == (20, timedelta(hours=-4))


def test_no_kickoff_when_the_time_is_not_set() -> None:
    assert kickoff({"gameday": "2026-12-13", "gametime": None}) is None
    assert kickoff({}) is None


def test_a_game_splits_the_total_by_the_spread() -> None:
    match = game(schedule_row(14, home_team="LA", home_score=None))

    # The home team is favoured by 3 in a game expected to have 45 points.
    assert (match.home_implied, match.away_implied) == (24.0, 21.0)
    assert (match.season, match.week, match.home, match.away) == (2026, 14, "LAR", "DAL")
    assert match.kickoff is not None
    assert not match.played


def test_a_game_without_betting_lines() -> None:
    match = game(schedule_row(14, spread_line=None, total_line=None))

    assert (match.home_implied, match.away_implied) == (None, None)
    assert match.played


def test_build_dataset_keys_game_logs_by_sleeper_id() -> None:
    stat_rows = [
        stat_row("00-0000001", "QB", 2, passing_yards=280.0),
        stat_row("00-0000001", "QB", 1, passing_yards=240.0),
        stat_row("00-0000002", "FB", 1, team="LA", opponent_team="SEA", carries=3),
    ]

    dataset = build_dataset(stat_rows, [schedule_row(1), schedule_row(2)], ID_ROWS)

    assert [(log.week, log.stats) for log in dataset.logs["101"]] == [
        (1, {"pass_yd": 240.0}),
        (2, {"pass_yd": 280.0}),
    ]
    assert [(log.team, log.opponent) for log in dataset.logs["102"]] == [("LAR", "SEA")]
    assert dataset.positions == {"101": "QB", "102": "RB"}
    assert [match.week for match in dataset.schedule.games] == [1, 2]
    assert dataset.unmatched == 0


def test_build_dataset_gives_each_game_its_snap_share() -> None:
    stat_rows = [
        stat_row("00-0000002", "RB", 1, carries=12),
        stat_row("00-0000002", "RB", 2, carries=15),
    ]
    snaps = snap_shares([snap_row("RunnRu00", 2, 0.71)], PLAYER_ROWS)

    dataset = build_dataset(stat_rows, [schedule_row(1), schedule_row(2)], ID_ROWS, snaps)

    # The snap counts do not list him in week 1.
    assert [log.snap_share for log in dataset.logs["102"]] == [None, 0.71]


def test_build_dataset_leaves_out_what_the_projections_do_not_cover(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stat_rows = [
        stat_row("00-0000001", "QB", 1, passing_yards=240.0),
        stat_row("00-0000001", "QB", 19, season_type="POST", passing_yards=300.0),
        stat_row("00-0000003", "LB", 1),
        stat_row("00-0000009", "WR", 1, receptions=4),
        stat_row("00-0000009", "WR", 2, receptions=6),
    ]
    schedule_rows = [schedule_row(1), schedule_row(19, game_type="WC")]

    with caplog.at_level("INFO"):
        dataset = build_dataset(stat_rows, schedule_rows, ID_ROWS)

    assert list(dataset.logs) == ["101"]
    assert len(dataset.logs["101"]) == 1
    assert [match.week for match in dataset.schedule.games] == [1]
    # One player has no Sleeper id, however many games he played.
    assert dataset.unmatched == 1
    assert "1 nflverse players have no Sleeper id" in caplog.text


def test_a_dataset_survives_a_trip_through_json() -> None:
    dataset = build_dataset(
        [
            stat_row("00-0000001", "QB", 1, passing_yards=240.0),
            stat_row("00-0000001", "QB", 2, passing_yards=200.0),
            stat_row("00-0000009", "WR", 1),
        ],
        [schedule_row(1), schedule_row(2, gametime=None, spread_line=None, home_score=None)],
        ID_ROWS,
        {("00-0000001", 2026, 1): 0.97},
    )

    restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(dataset))))

    assert restored is not None
    assert same(restored, dataset)
    assert [log.snap_share for log in restored.logs["101"]] == [0.97, None]
    assert restored.unmatched == 1
    assert restored.schedule.game_for(2026, 1, "DAL") == dataset.schedule.game_for(2026, 1, "DAL")


@pytest.mark.parametrize(
    "cached",
    [
        None,
        "text",
        {},
        {"logs": {"101": [[2026, 1]]}, "positions": {}, "games": [], "unmatched": 0},
        {"logs": {}, "positions": {}, "games": [[2026, 1, "KC"]], "unmatched": 0},
        {"logs": {}, "positions": {}, "games": [], "unmatched": "many"},
        {"logs": [], "positions": {}, "games": [], "unmatched": 0},
    ],
)
def test_a_cached_dataset_in_another_shape_is_ignored(cached: object) -> None:
    assert dataset_from_json(cached) is None


class FakeFrame:
    """The two polars methods the loader uses."""

    def __init__(self, rows: Sequence[Mapping[str, Any]]) -> None:
        self.rows = rows

    def select(self, *columns: str | Sequence[str]) -> FakeFrame:
        names = tuple(
            name for column in columns for name in ([column] if isinstance(column, str) else column)
        )
        return FakeFrame([{name: row.get(name) for name in names} for row in self.rows])

    def iter_rows(self, *, named: bool) -> Iterator[Mapping[str, Any]]:
        assert named
        return iter(self.rows)


class FakeNflverse:
    """Stands in for the `nflreadpy` package, and records how it was used."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.config: dict[str, Any] = {}
        # An error for every download to fail with, and one for the snap counts alone.
        self.failure: Exception | None = None
        self.snap_failure: Exception | None = None
        package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
        package.__dict__.update(
            load_player_stats=self.load_player_stats,
            load_schedules=self.load_schedules,
            load_ff_playerids=self.load_ff_playerids,
            load_snap_counts=self.load_snap_counts,
            load_players=self.load_players,
        )
        config.__dict__.update(update_config=self.config.update)
        monkeypatch.setitem(sys.modules, "nflreadpy", package)
        monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    def frame(self, name: str, argument: Any, rows: Sequence[Mapping[str, Any]]) -> FakeFrame:
        self.calls.append((name, argument))
        if self.failure:
            raise self.failure
        return FakeFrame(rows)

    def load_player_stats(self, seasons: list[int]) -> FakeFrame:
        rows = [
            stat_row("00-0000001", "QB", 1, passing_yards=240.0, ignored_column=1),
            stat_row("00-0000002", "RB", 1, team="DAL", opponent_team="KC", rushing_yards=90.0),
        ]
        return self.frame("stats", seasons, rows)

    def load_schedules(self, seasons: list[int]) -> FakeFrame:
        return self.frame("schedules", seasons, [schedule_row(1), schedule_row(2, home_score=None)])

    def load_ff_playerids(self) -> FakeFrame:
        return self.frame("ids", None, [row | {"name": "ignored column"} for row in ID_ROWS])

    def optional(self, name: str, argument: Any, rows: Sequence[Mapping[str, Any]]) -> FakeFrame:
        self.calls.append((name, argument))
        failure = self.failure or self.snap_failure
        if failure:
            raise failure
        return FakeFrame(rows)

    def load_snap_counts(self, seasons: list[int]) -> FakeFrame:
        rows = [snap_row("QuarQu00", 1, 1.0, player="ignored column")]
        return self.optional("snaps", seasons, rows)

    def load_players(self) -> FakeFrame:
        return self.optional("players", None, PLAYER_ROWS)


def test_load_dataset_downloads_and_caches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()

    dataset = load_dataset([2025, 2026], tmp_path / "nflverse", cache)

    assert nflverse.calls == [
        ("stats", [2025, 2026]),
        ("schedules", [2025, 2026]),
        ("ids", None),
        ("snaps", [2025, 2026]),
        ("players", None),
    ]
    # nflreadpy keeps its downloads in the user's cache directory, not in memory.
    assert nflverse.config == {"cache_mode": "filesystem", "cache_dir": tmp_path / "nflverse"}
    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert dataset.logs["102"][0].stats == {"rush_yd": 90.0}
    assert [match.played for match in dataset.schedule.games] == [True, False]
    assert dataset.logs["101"][0].snap_share == 1.0
    assert dataset.logs["102"][0].snap_share is None

    again = load_dataset([2025, 2026], tmp_path / "nflverse", cache)

    assert same(again, dataset)
    assert len(nflverse.calls) == 5


@pytest.mark.parametrize(
    "failure", [ConnectionError("Failed to download"), ValueError("Failed to parse data")]
)
def test_the_projections_load_without_snap_counts_when_those_fail(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.snap_failure = failure

    dataset = load_dataset([2025, 2026], tmp_path, MemoryCache())

    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert dataset.logs["101"][0].snap_share is None
    assert f"Could not load nflverse's snap counts, so none are used: {failure}" in caplog.text


def test_snap_counts_are_asked_for_only_where_nflverse_has_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)

    load_dataset([2011, 2012], tmp_path, MemoryCache())
    load_dataset([2010, 2011], tmp_path, MemoryCache())

    assert [call for call in nflverse.calls if call[0] == "snaps"] == [("snaps", [2012])]


def test_load_dataset_caches_each_set_of_seasons_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()

    load_dataset([2025, 2026], tmp_path, cache)
    load_dataset([2024, 2025], tmp_path, cache)

    assert [call for call in nflverse.calls if call[0] == "stats"] == [
        ("stats", [2025, 2026]),
        ("stats", [2024, 2025]),
    ]


@pytest.mark.parametrize(
    "failure", [ConnectionError("Failed to download"), ValueError("Failed to parse data")]
)
def test_a_download_that_fails_is_reported_and_not_cached(
    failure: Exception, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.failure = failure
    cache = MemoryCache()

    with pytest.raises(NflverseError, match=f"Could not load the nflverse data: {failure}"):
        load_dataset([2025, 2026], tmp_path, cache)

    assert cache.get("nflverse-dataset:2:2025,2026", 60) is None


def test_a_cached_dataset_is_read_without_loading_nflreadpy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = MemoryCache()
    cache.set("nflverse-dataset:2:2025,2026", dataset_to_json(standard_dataset()))
    # Importing a module whose entry is None fails, so this proves it is not imported.
    monkeypatch.setitem(sys.modules, "nflreadpy", None)

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert same(dataset, standard_dataset())


def test_the_loader_asks_for_columns_that_the_rows_are_read_by() -> None:
    assert {"player_id", "season_type", "passing_yards", "fg_made_60_"} <= set(STAT_FRAME_COLUMNS)
    assert len(STAT_FRAME_COLUMNS) == len(set(STAT_FRAME_COLUMNS))
    assert {"game_type", "home_score", "spread_line", "total_line"} <= set(SCHEDULE_COLUMNS)
    assert {"gsis_id", "pfr_id"} == set(PLAYER_COLUMNS)
    assert {"game_type", "pfr_player_id", "offense_pct"} <= set(SNAP_COLUMNS)


def test_a_dataset_cached_before_snap_shares_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    cache.set("nflverse-dataset:2025,2026", dataset_to_json(standard_dataset()))

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 5
    assert dataset.logs["101"][0].snap_share == 1.0


def test_kickoffs_keep_their_time_zone_in_the_cache() -> None:
    dataset = build_dataset([], [schedule_row(1)], [])

    restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(dataset))))

    assert restored is not None
    start = restored.schedule.games[0].kickoff
    assert start == datetime.fromisoformat("2026-12-13T18:00:00+00:00")
