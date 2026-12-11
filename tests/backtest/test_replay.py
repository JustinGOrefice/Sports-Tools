from collections.abc import Mapping
from dataclasses import replace

import pytest

from sports_tools.backtest.replay import finished_weeks, replay, replay_season, season_window
from sports_tools.projections.base import StatProjection
from sports_tools.projections.baseline import Baseline
from sports_tools.projections.models import Dataset, Game, GameLog, Schedule
from sports_tools.projections.outlook import Projector
from sports_tools.projections.scoring import score
from sports_tools.projections.spread import SPREAD_SCALE
from sports_tools.sleeper.models import ScoringSettings
from tests.backtest.builders import season_dataset

SCORING = ScoringSettings(
    {
        "pass_yd": 0.04,
        "pass_td": 4.0,
        "pass_int": -1.0,
        "rush_yd": 0.1,
        "rush_td": 6.0,
        "rec": 0.5,
        "rec_yd": 0.1,
        "rec_td": 6.0,
        "xpm": 1.0,
        "fgm_30_39": 3.0,
    }
)


def test_the_window_keeps_a_season_and_the_one_before() -> None:
    dataset = season_dataset((2024, 2025, 2026), weeks=2)

    window = season_window(dataset, 2026)

    assert {log.season for logs in window.logs.values() for log in logs} == {2025, 2026}
    assert {game.season for game in window.schedule.games} == {2025, 2026}
    assert window.positions == dataset.positions


def test_the_window_drops_a_player_with_no_game_in_it() -> None:
    dataset = season_dataset((2024, 2025, 2026), weeks=2)
    retired = {"900": [GameLog(2024, 1, "KC", "DAL", {"rec": 1.0})]}
    dataset = Dataset(
        {**dataset.logs, **retired}, {**dataset.positions, "900": "WR"}, dataset.schedule, 3
    )

    window = season_window(dataset, 2026)

    assert "900" not in window.logs
    assert "900" not in window.positions
    assert window.unmatched == 3


def test_finished_weeks_leave_out_a_week_with_a_game_still_to_play() -> None:
    schedule = season_dataset(weeks=4, unplayed=3).schedule

    assert finished_weeks(schedule, 2026) == [1, 2, 4]
    assert finished_weeks(schedule, 2026, first_week=2) == [2, 4]
    assert finished_weeks(schedule, 2025) == [1, 2, 3, 4]
    assert finished_weeks(schedule, 2024) == []


def test_a_week_is_replayed_as_the_weekly_commands_would_have_projected_it() -> None:
    dataset = season_dataset()

    weeks = replay_season(dataset, 2026, SCORING)

    assert [(week.season, week.week) for week in weeks] == [(2026, w) for w in range(1, 7)]
    week = weeks[3]
    # Every player had a game in week 4 and games before it, so each one is graded.
    assert len(week.players) == 28
    projector = Projector(season_window(dataset, 2026))
    spreads = projector.spread_model(SCORING, 2026, 4)
    for player in week.players:
        log = next(log for log in dataset.logs[player.player_id] if log.when == (2026, 4))
        projection = projector.source.project_week(2026, 4)[player.player_id]
        expected = score(projection, SCORING, spreads)
        assert player.projected == pytest.approx(expected.mean)
        assert player.spread == pytest.approx(expected.sd)
        # The replay grades against the spreads the weekly commands use, which hold the
        # setting, so its best-fitting spread is measured against the applied one.
        miss = spreads.typical_miss(player.position, expected.mean)
        assert player.spread == pytest.approx(SPREAD_SCALE * miss)
        assert player.actual == pytest.approx(SCORING.points(log.stats))
        assert (player.team, player.opponent) == (log.team, log.opponent)
        assert player.position == dataset.positions[player.player_id]
        assert player.games == projection.games
        assert player.miss == pytest.approx(player.actual - player.projected)


def test_a_week_is_projected_from_only_what_came_before_it() -> None:
    dataset = season_dataset()
    # Double everything from week 4 of 2026 on. Nothing before it may notice.
    changed = Dataset(
        {
            player_id: [
                replace(log, stats={name: 2 * amount for name, amount in log.stats.items()})
                if log.when >= (2026, 4)
                else log
                for log in logs
            ]
            for player_id, logs in dataset.logs.items()
        },
        dataset.positions,
        dataset.schedule,
    )

    before = replay_season(dataset, 2026, SCORING)
    after = replay_season(changed, 2026, SCORING)

    for week in range(4):
        old = [(player.projected, player.spread) for player in before[week].players]
        new = [(player.projected, player.spread) for player in after[week].players]
        assert new == old
    # Week 4's projections are unchanged too, though its results doubled.
    assert [p.projected for p in after[3].players] == [p.projected for p in before[3].players]
    assert after[3].players[0].actual == pytest.approx(2 * before[3].players[0].actual)
    # Week 5 has seen the bigger games.
    assert after[4].players[0].projected > before[4].players[0].projected


def test_the_data_is_cut_to_the_season_and_the_one_before() -> None:
    longer = season_dataset((2024, 2025, 2026))
    shorter = season_dataset((2025, 2026))

    with_2024 = replay_season(longer, 2026, SCORING)
    without = replay_season(shorter, 2026, SCORING)

    # 2024 is never seen in a replay of 2026, as the weekly commands never load it.
    assert with_2024 == without


def test_only_players_who_played_and_had_a_projection_are_graded() -> None:
    dataset = season_dataset(seasons=(2026,))
    logs = dict(dataset.logs)
    # Player 101 misses week 3, and player 900's first game is in week 3.
    logs["101"] = [log for log in logs["101"] if log.week != 3]
    logs["900"] = [GameLog(2026, 3, "KC", "DAL", {"rec": 4.0, "rec_yd": 40.0})]
    dataset = Dataset(logs, {**dataset.positions, "900": "WR"}, dataset.schedule)

    weeks = replay_season(dataset, 2026, SCORING)

    # Nobody has a game before week 1 of the first season loaded.
    assert weeks[0].players == ()
    third = {player.player_id for player in weeks[2].players}
    assert "101" not in third
    assert "900" not in third
    assert len(third) == 27
    assert weeks[2].players == tuple(sorted(weeks[2].players, key=lambda p: p.player_id))


def test_a_player_is_projected_for_the_team_he_played_for_that_week() -> None:
    games = [
        Game(2026, 1, "KC", "DAL", played=True),
        Game(2026, 1, "MIA", "BUF", played=True),
        # KC has a bye in week 2.
        Game(2026, 2, "MIA", "BUF", played=True),
    ]
    logs = {
        "1": [
            GameLog(2026, 1, "KC", "DAL", {"rec_yd": 50.0}),
            # Traded to MIA, he plays in the week his old team is off.
            GameLog(2026, 2, "MIA", "BUF", {"rec_yd": 70.0}),
        ]
    }
    dataset = Dataset(logs, {"1": "WR"}, Schedule(games))

    weeks = replay_season(dataset, 2026, SCORING)

    (player,) = weeks[1].players
    assert (player.team, player.opponent) == ("MIA", "BUF")
    assert player.actual == pytest.approx(7.0)


def test_replay_starts_at_the_first_week_asked_for() -> None:
    weeks = replay_season(season_dataset(), 2026, SCORING, first_week=5)

    assert [week.week for week in weeks] == [5, 6]


class Flat:
    """A source that projects 100 receiving yards for everyone the baseline projects."""

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset
        self.baseline = Baseline(dataset)

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> Mapping[str, StatProjection]:
        return {
            player_id: replace(projection, stats={"rec_yd": 100.0})
            for player_id, projection in self.baseline.project_week(season, week, teams).items()
        }


def test_another_projection_source_can_be_replayed() -> None:
    built: list[Dataset] = []

    def source(dataset: Dataset) -> Flat:
        built.append(dataset)
        return Flat(dataset)

    weeks = replay_season(season_dataset((2024, 2025, 2026)), 2026, SCORING, source=source)

    assert [player.projected for player in weeks[3].players] == [pytest.approx(10.0)] * 28
    # The source is built from the same cut of the data that it is tested on.
    (seen,) = built
    assert {game.season for game in seen.schedule.games} == {2025, 2026}


def test_replay_covers_each_season_once_and_oldest_first() -> None:
    dataset = season_dataset((2024, 2025, 2026), weeks=3)

    weeks = replay(dataset, [2026, 2025, 2026], SCORING, first_week=2)

    assert [(week.season, week.week) for week in weeks] == [
        (2025, 2),
        (2025, 3),
        (2026, 2),
        (2026, 3),
    ]
    assert replay(dataset, [2019], SCORING) == []
