from dataclasses import replace

import pytest

from sports_tools.projections.baseline import Baseline
from sports_tools.projections.model import (
    FITTED_SEASONS,
    MODELLED_STATS,
    ModelConfig,
    UsageModel,
    team_totals,
)
from sports_tools.projections.models import Dataset, Game, GameLog, Schedule
from sports_tools.projections.outlook import Projector
from sports_tools.sleeper.models import ScoringSettings
from tests.fakes import game, log

# A configuration that only shares out and averages, so each rule can be tested on its own.
# Every record below is made up.
PLAIN = ModelConfig(
    usage_decay=1.0,
    last_season=1.0,
    share_prior=0.0,
    snap_prior=0.0,
    snap_weight=0.0,
    count_prior=0.0,
    yards_prior=0.0,
    score_prior=0.0,
    team_decay=1.0,
    team_prior=0.0,
    defence_prior=0.0,
    yards_total=0.0,
    score_total=0.0,
    baseline_weight=0.0,
)


def dataset(
    logs: dict[str, list[GameLog]], games: list[Game], positions: dict[str, str] | None = None
) -> Dataset:
    return Dataset(logs, positions or dict.fromkeys(logs, "WR"), Schedule(games))


def weeks(count: int, home: str = "KC", away: str = "DAL", **fields: float) -> list[Game]:
    return [game(week, home, away, **fields) for week in range(1, count + 1)]


def catches(week: int, targets: float, *, team: str = "KC", season: int = 2026) -> GameLog:
    """A receiver's game: 0.6 catches and 8 yards for each target."""
    opponent = "DAL" if team == "KC" else "KC"
    return log(
        week, team, opponent, season=season, rec_tgt=targets, rec=targets * 0.6, rec_yd=targets * 8
    )


def test_a_player_gets_his_share_of_the_chances_his_team_is_expected_to_have() -> None:
    logs = {
        "1": [catches(week, 10.0) for week in (1, 2)],
        "2": [catches(week, 20.0) for week in (1, 2)],
    }

    projection = UsageModel(dataset(logs, weeks(3)), PLAIN).project_week(2026, 3)["1"]

    # A third of the team's 30 targets, and what he has made of each target.
    assert projection.stats == pytest.approx(
        {"rec_tgt": 10.0, "rec": 6.0, "rec_yd": 80.0, "bonus_rec_wr": 6.0}
    )
    assert projection.games == 2
    assert projection.opponent == "DAL"
    assert projection.position == "WR"
    assert projection.matchup == 1.0


def test_usage_follows_the_latest_games() -> None:
    logs = {
        "1": [catches(week, 16.0 if week == 4 else 4.0) for week in range(1, 5)],
        "2": [catches(week, 14.0 if week == 4 else 26.0) for week in range(1, 5)],
    }
    config = replace(PLAIN, usage_decay=0.5)

    projection = UsageModel(dataset(logs, weeks(5)), config).project_week(2026, 5)["1"]

    # The games count 1, 0.5, 0.25 and 0.125, latest first: 19.5 of the team's 56.25.
    assert projection.stats["rec_tgt"] == pytest.approx(30.0 * 19.5 / 56.25)
    # What he makes of a target is measured over every game alike.
    assert projection.stats["rec_yd"] == pytest.approx(8 * 30.0 * 19.5 / 56.25)


def test_last_season_counts_for_less() -> None:
    logs = {
        "1": [catches(1, 20.0, season=2025), catches(1, 10.0)],
        "2": [catches(1, 10.0, season=2025), catches(1, 20.0)],
    }
    games = [game(1, "KC", "DAL", season=2025), *weeks(2)]
    config = replace(PLAIN, last_season=0.5)

    projection = UsageModel(dataset(logs, games), config).project_week(2026, 2)["1"]

    # 10 of 30 targets this season, and 20 of 30 at half weight from the season before.
    assert projection.stats["rec_tgt"] == pytest.approx(30.0 * 20.0 / 45.0)


def test_only_games_before_the_week_and_back_to_last_season_are_used() -> None:
    logs = {
        "1": [
            catches(1, 30.0, season=2024),
            catches(1, 10.0),
            catches(2, 30.0),
            catches(3, 30.0),
        ],
        "2": [catches(1, 20.0)],
    }
    games = [game(1, "KC", "DAL", season=2024), *weeks(3)]

    projection = UsageModel(dataset(logs, games), PLAIN).project_week(2026, 2)["1"]

    # Not the game two seasons back, the week itself or the week after it.
    assert projection.stats["rec_tgt"] == pytest.approx(10.0)
    assert projection.games == 1


def test_what_a_player_makes_of_a_chance_is_pulled_towards_his_position() -> None:
    logs = {
        "hot": [log(1, "KC", "DAL", rec_tgt=7.0, rec_yd=140.0, rec_td=1.0)],
        "other": [log(1, "KC", "DAL", rec_tgt=21.0, rec_yd=140.0)],
    }
    config = replace(PLAIN, yards_prior=1.0, score_prior=3.0)

    projection = UsageModel(dataset(logs, weeks(2)), config).project_week(2026, 2)["hot"]

    # Wide receivers gain 10 yards a target. His 20 count as 7 targets, and so does the
    # average with a prior of one game, which is 7 targets for a receiver.
    assert projection.stats["rec_tgt"] == pytest.approx(7.0)
    assert projection.stats["rec_yd"] == pytest.approx(7.0 * 15.0)
    # Touchdowns are pulled harder: his one in 7 targets against the average's 3 games.
    assert projection.stats["rec_td"] == pytest.approx(7.0 * (1.0 + 21.0 / 28.0) / 28.0)


def test_the_position_average_is_kept_apart_by_position() -> None:
    logs = {
        "wr": [log(1, "KC", "DAL", rec_tgt=7.0, rec_yd=70.0)],
        "te": [log(1, "KC", "DAL", rec_tgt=7.0, rec_yd=35.0)],
    }
    data = dataset(logs, weeks(2), {"wr": "WR", "te": "TE"})

    projections = UsageModel(data, replace(PLAIN, yards_prior=5.0)).project_week(2026, 2)

    assert projections["wr"].stats["rec_yd"] == pytest.approx(70.0)
    assert projections["te"].stats["rec_yd"] == pytest.approx(35.0)


def snaps(week: int, targets: float, share: float | None) -> GameLog:
    return GameLog(2026, week, "KC", "DAL", {"rec_tgt": targets}, share)


def test_the_snap_share_shows_a_change_of_role_before_the_targets_do() -> None:
    logs = {
        # He played every snap in the latest game, and his targets have not caught up.
        "1": [snaps(1, 5.0, 0.5), snaps(2, 5.0, 0.5), snaps(3, 5.0, 0.5), snaps(4, 5.0, 1.0)],
        "2": [snaps(week, 25.0, 1.0) for week in range(1, 5)],
    }
    data = dataset(logs, weeks(5))
    by_targets = replace(PLAIN, usage_decay=0.5)
    by_snaps = replace(by_targets, snap_weight=1.0)

    direct = UsageModel(data, by_targets).project_week(2026, 5)["1"]
    snapped = UsageModel(data, by_snaps).project_week(2026, 5)["1"]

    assert direct.stats["rec_tgt"] == pytest.approx(5.0)
    # His snap share is 1.4375 / 1.875 of the snaps, weighted to the latest games, and he
    # has had 20 targets for the 75 the team had while he was on the field.
    assert snapped.stats["rec_tgt"] == pytest.approx(30.0 * (1.4375 / 1.875) * (20.0 / 75.0))


def test_the_snap_share_is_pulled_towards_the_position_s() -> None:
    logs = {
        "1": [snaps(1, 10.0, 0.4)],
        "2": [snaps(1, 20.0, 0.8)],
    }
    config = replace(PLAIN, snap_weight=1.0, snap_prior=1.0)

    projection = UsageModel(dataset(logs, weeks(2)), config).project_week(2026, 2)["1"]

    # Halfway from his 0.4 to the position's 0.6, with a target for every 1.2 snap shares.
    assert projection.stats["rec_tgt"] == pytest.approx(30.0 * 0.5 * (10.0 / 12.0))


def test_a_player_the_snap_counts_never_list_is_projected_from_his_chances() -> None:
    logs = {
        "1": [snaps(1, 10.0, None), snaps(2, 10.0, None)],
        "2": [snaps(1, 20.0, 1.0), snaps(2, 20.0, 1.0)],
    }
    config = replace(PLAIN, snap_weight=1.0)

    projection = UsageModel(dataset(logs, weeks(3)), config).project_week(2026, 3)["1"]

    assert projection.stats["rec_tgt"] == pytest.approx(10.0)


def test_without_any_snap_counts_the_model_uses_the_chances_alone() -> None:
    logs = {"1": [catches(1, 10.0)], "2": [catches(1, 20.0)]}
    config = replace(PLAIN, snap_weight=1.0)

    projection = UsageModel(dataset(logs, weeks(2)), config).project_week(2026, 2)["1"]

    assert projection.stats["rec_tgt"] == pytest.approx(10.0)


def four_teams() -> tuple[dict[str, list[GameLog]], list[Game]]:
    """KC gains 10 yards a target on DAL, and the other three teams gain 5 on theirs."""
    games = [
        game(1, "KC", "DAL"),
        game(1, "MIA", "BUF"),
        game(2, "KC", "BUF"),
        game(2, "MIA", "DAL"),
    ]
    logs = {
        "kc": [log(1, "KC", "DAL", rec_tgt=30.0, rec_yd=300.0, rec_td=2.0)],
        "dal": [log(1, "DAL", "KC", rec_tgt=30.0, rec_yd=150.0, rec_td=2.0)],
        "mia": [log(1, "MIA", "BUF", rec_tgt=30.0, rec_yd=150.0, rec_td=2.0)],
        "buf": [log(1, "BUF", "MIA", rec_tgt=30.0, rec_yd=150.0, rec_td=2.0)],
    }
    return logs, games


def test_yards_follow_what_the_opposing_defence_allows() -> None:
    logs, games = four_teams()

    projections = UsageModel(dataset(logs, games), PLAIN).project_week(2026, 2)

    # The league gains 6.25 yards a target. BUF allowed 5, which is 0.8 of that.
    assert projections["kc"].stats["rec_yd"] == pytest.approx(300.0 * 0.8)
    # DAL allowed 10, which is 1.6 times the league, and the adjustment stops at 1.2.
    assert projections["mia"].stats["rec_yd"] == pytest.approx(150.0 * 1.2)
    # Targets and touchdowns are left alone.
    assert projections["mia"].stats["rec_tgt"] == pytest.approx(30.0)
    assert projections["mia"].stats["rec_td"] == pytest.approx(2.0)


def test_a_defence_is_pulled_towards_the_league_s_average() -> None:
    logs, games = four_teams()
    config = replace(PLAIN, defence_prior=1.0)

    projections = UsageModel(dataset(logs, games), config).project_week(2026, 2)

    # BUF's one game allowing 5 counts the same as one game at the league's 6.25.
    assert projections["kc"].stats["rec_yd"] == pytest.approx(300.0 * (5.0 + 6.25) / 2 / 6.25)


def test_a_team_s_chances_are_pulled_towards_the_league_s_average() -> None:
    games = [game(1, "KC", "DAL"), game(2, "KC", "DAL")]
    logs = {
        "kc": [log(1, "KC", "DAL", rec_tgt=40.0)],
        "dal": [log(1, "DAL", "KC", rec_tgt=20.0)],
    }
    config = replace(PLAIN, team_prior=1.0)

    projections = UsageModel(dataset(logs, games), config).project_week(2026, 2)

    assert projections["kc"].stats["rec_tgt"] == pytest.approx(35.0)
    assert projections["dal"].stats["rec_tgt"] == pytest.approx(25.0)


@pytest.mark.parametrize(
    ("expected", "scores", "yards"),
    [(22.0, 1.1, 1.1**0.25), (30.0, 1.2, 1.5**0.25), (10.0, 0.8, 0.5**0.25), (None, 1.0, 1.0)],
)
def test_yards_and_scores_follow_the_points_expected_from_the_team(
    expected: float | None, scores: float, yards: float
) -> None:
    games = [
        game(1, "KC", "DAL", home_implied=20.0, away_implied=20.0),
        game(2, "KC", "DAL", home_implied=expected, away_implied=20.0),
    ]
    logs = {"1": [log(1, "KC", "DAL", rec_tgt=10.0, rec=6.0, rec_yd=100.0, rec_td=1.0)]}
    config = replace(PLAIN, yards_total=0.25, score_total=1.0)

    projection = UsageModel(dataset(logs, games), config).project_week(2026, 2)["1"]

    # Touchdowns follow the expected points one for one, up to the limit either way.
    assert projection.stats["rec_td"] == pytest.approx(scores)
    assert projection.matchup == pytest.approx(scores)
    assert projection.stats["rec_yd"] == pytest.approx(100.0 * yards)
    # Targets and catches do not follow them.
    assert projection.stats["rec_tgt"] == pytest.approx(10.0)
    assert projection.stats["rec"] == pytest.approx(6.0)


def test_no_adjustment_without_betting_lines_for_the_past_games() -> None:
    games = [game(1, "KC", "DAL"), game(2, "KC", "DAL", home_implied=30.0, away_implied=20.0)]
    logs = {"1": [log(1, "KC", "DAL", rec_tgt=10.0, rec_td=1.0)]}
    config = replace(PLAIN, score_total=1.0)

    projection = UsageModel(dataset(logs, games), config).project_week(2026, 2)["1"]

    assert projection.stats["rec_td"] == pytest.approx(1.0)


def test_passing_and_rushing_are_modelled_like_receiving() -> None:
    logs = {
        "qb": [
            log(
                1,
                "KC",
                "DAL",
                pass_att=30.0,
                pass_cmp=20.0,
                pass_yd=240.0,
                pass_td=2.0,
                pass_int=1.0,
                rush_att=5.0,
                rush_yd=20.0,
            )
        ],
        "rb": [log(1, "KC", "DAL", rush_att=15.0, rush_yd=60.0, rush_td=1.0, rec_tgt=4.0, rec=3.0)],
    }
    data = dataset(logs, weeks(2), {"qb": "QB", "rb": "RB"})

    projections = UsageModel(data, PLAIN).project_week(2026, 2)

    assert projections["qb"].stats == pytest.approx(
        {
            "pass_att": 30.0,
            "pass_cmp": 20.0,
            "pass_inc": 10.0,
            "pass_yd": 240.0,
            "pass_td": 2.0,
            "pass_int": 1.0,
            "rush_att": 5.0,
            "rush_yd": 20.0,
        }
    )
    assert projections["rb"].stats == pytest.approx(
        {
            "rush_att": 15.0,
            "rush_yd": 60.0,
            "rush_td": 1.0,
            "rec_tgt": 4.0,
            "rec": 3.0,
            "bonus_rec_rb": 3.0,
        }
    )


def test_what_is_not_modelled_comes_from_the_baseline() -> None:
    logs = {
        "rb": [
            log(week, "KC", "DAL", rush_att=10.0, rush_yd=40.0, fum_lost=0.5) for week in (1, 2)
        ],
        "k": [log(week, "KC", "DAL", xpm=2.0, fgm_30_39=1.0) for week in (1, 2)],
    }
    data = dataset(logs, weeks(3), {"rb": "RB", "k": "K"})

    projections = UsageModel(data, PLAIN).project_week(2026, 3)
    baseline = Baseline(data).project_week(2026, 3)

    # A kicker keeps the baseline's projection whole.
    assert projections["k"] == baseline["k"]
    assert projections["rb"].stats["fum_lost"] == baseline["rb"].stats["fum_lost"]
    assert projections["rb"].stats["rush_yd"] == pytest.approx(40.0)
    assert "fum_lost" not in MODELLED_STATS


def test_the_result_is_blended_with_the_baseline() -> None:
    logs = {
        "1": [catches(1, 16.0), catches(2, 4.0)],
        "2": [catches(1, 14.0), catches(2, 26.0)],
    }
    data = dataset(logs, weeks(3))

    alone = UsageModel(data, PLAIN).project_week(2026, 3)["1"]
    blended = UsageModel(data, replace(PLAIN, baseline_weight=0.25)).project_week(2026, 3)["1"]
    baseline = Baseline(data).project_week(2026, 3)["1"]

    assert baseline.stats["rec_yd"] != pytest.approx(alone.stats["rec_yd"])
    for name in ("rec_tgt", "rec", "rec_yd"):
        assert blended.stats[name] == pytest.approx(
            0.25 * baseline.stats[name] + 0.75 * alone.stats[name]
        )


def test_a_player_on_a_bye_or_without_past_games_is_not_projected() -> None:
    games = [game(1, "KC", "DAL"), game(1, "MIA", "BUF"), game(2, "KC", "DAL")]
    logs = {
        "playing": [catches(1, 10.0)],
        "bye": [log(1, "MIA", "BUF", rec_tgt=10.0)],
        "new": [],
    }

    projections = UsageModel(dataset(logs, games), PLAIN).project_week(2026, 2)

    assert list(projections) == ["playing"]


def test_current_teams_decide_the_next_game_and_the_team_s_chances() -> None:
    games = [
        game(1, "KC", "DAL"),
        game(1, "MIA", "BUF"),
        game(2, "KC", "DAL"),
        game(2, "MIA", "BUF"),
    ]
    logs = {
        "traded": [log(1, "KC", "DAL", rec_tgt=10.0)],
        "stayed": [log(1, "KC", "DAL", rec_tgt=10.0)],
        "mia": [log(1, "MIA", "BUF", rec_tgt=40.0)],
        "cut": [log(1, "MIA", "BUF", rec_tgt=0.0)],
    }
    model = UsageModel(dataset(logs, games), PLAIN)

    projections = model.project_week(2026, 2, {"traded": "MIA", "cut": None})

    assert projections["traded"].opponent == "BUF"
    # Half the targets where he was, of the 40 his new team has.
    assert projections["traded"].stats["rec_tgt"] == pytest.approx(20.0)
    assert projections["stayed"].stats["rec_tgt"] == pytest.approx(10.0)
    assert "cut" not in projections


def test_projections_for_a_week_are_computed_once() -> None:
    logs = {"1": [catches(1, 10.0)]}
    model = UsageModel(dataset(logs, weeks(2)), PLAIN)

    assert model.project_week(2026, 2) is model.project_week(2026, 2)
    # A week projected for other teams is worked out afresh.
    assert model.project_week(2026, 2, {"1": "KC"}) is not model.project_week(2026, 2)


def test_team_totals_add_up_each_team_s_game_and_what_its_opponent_allowed() -> None:
    logs = {
        "1": [log(1, "KC", "DAL", rec_tgt=10.0, rec_yd=80.0, fum_lost=1.0)],
        "2": [log(1, "KC", "DAL", rec_tgt=5.0)],
        "3": [log(1, "DAL", "KC", rush_att=20.0)],
    }

    gained, allowed = team_totals(dataset(logs, weeks(1)))

    assert gained[(2026, 1, "KC")] == {"rec_tgt": 15.0, "rec_yd": 80.0}
    assert allowed[(2026, 1, "DAL")] == {"rec_tgt": 15.0, "rec_yd": 80.0}
    assert allowed[(2026, 1, "KC")] == {"rush_att": 20.0}


def test_the_model_is_a_projection_source() -> None:
    logs = {"1": [catches(week, 10.0) for week in (1, 2, 3)]}
    data = dataset(logs, weeks(4))
    scoring = ScoringSettings({"rec": 0.5, "rec_yd": 0.1})

    projector = Projector(data, source=UsageModel(data, PLAIN))
    spreads = projector.spread_model(scoring, 2026, 4)

    assert projector.source.project_week(2026, 4)["1"].stats["rec_yd"] == pytest.approx(80.0)
    assert spreads is projector.spread_model(scoring, 2026, 4)


def test_the_settings_are_the_ones_fitted_on_the_seasons_named() -> None:
    # The backtest warns when it replays these seasons, so they move with the settings.
    assert FITTED_SEASONS == (2013, 2019)
    assert ModelConfig().baseline_weight == 0.2
    assert 0.0 <= ModelConfig().snap_weight <= 1.0
