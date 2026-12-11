import math
from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from sports_tools.projections.base import PointsProjection, StatProjection
from sports_tools.projections.baseline import BaselineConfig
from sports_tools.projections.outlook import PlayerOutlook, Projector
from sports_tools.projections.spread import DEFAULT_SPREAD, SPREAD_SCALE
from sports_tools.sleeper.models import League, Player, ScoringSettings
from tests.fakes import league_json, players_json, standard_dataset

# Plain averages, so the expected points can be worked out by hand.
PLAIN = BaselineConfig(decay=1.0, last_season=1.0, prior_games=0.0)
WEEK = 15


def outlooks(
    player_ids: list[str], teams: Mapping[str, str | None] | None = None
) -> list[PlayerOutlook]:
    """Outlooks for the synthetic players, after moving any in `teams` to a new team."""
    rows = players_json()
    for player_id, team in (teams or {}).items():
        rows[player_id]["team"] = team
    players = {key: Player.model_validate(row) for key, row in rows.items()}
    league = League.model_validate(league_json())
    projector = Projector(standard_dataset(), PLAIN)
    return projector.outlooks(league, player_ids, players, 2026, WEEK)


def test_points_are_scored_under_the_league_s_rules() -> None:
    quarterback, runner, receiver = outlooks(["101", "102", "103"])

    # 257.5 passing yards at 0.04 and 2 touchdowns at 4. Interceptions score nothing here.
    assert quarterback.points == pytest.approx(18.3)
    # The league does not score rushing, so only 3 catches for 20 yards count.
    assert runner.points == pytest.approx(5.0)
    assert receiver.points == pytest.approx(6.0 + 8.5 + 3.0)
    assert [item.games for item in (quarterback, runner, receiver)] == [14, 14, 14]


def test_an_outlook_describes_the_player_and_the_game() -> None:
    home, away = outlooks(["101", "108"])

    assert (home.name, home.position, home.team) == ("Quinn Backer", "QB", "KC")
    assert (home.opponent, home.home, home.bye) == ("DAL", True, False)
    assert (away.opponent, away.home) == ("DET", False)
    assert away.injury_status == "Questionable"
    assert home.kickoff == datetime(2026, 12, 20, 18, tzinfo=UTC)


def test_the_spread_is_the_typical_miss_of_past_projections() -> None:
    quarterback, tight_end = outlooks(["101", "106"])

    # In each of weeks 4 to 14 the quarterback's projection missed by 0.02 points times the
    # week, the receiver's by 0.1 times the week, and the other five players' by nothing.
    # The squares of those weeks add up to 1,001, over 77 projections. Every spread is
    # that typical miss, widened by the setting.
    expected = SPREAD_SCALE * math.sqrt((0.02**2 + 0.1**2) * 1001 / 77)
    assert quarterback.spread == pytest.approx(expected)
    assert tight_end.spread == pytest.approx(expected)


def test_a_player_on_a_bye_has_no_projection() -> None:
    (resting,) = outlooks(["107"])

    assert (resting.points, resting.spread, resting.opponent, resting.home) == (
        None,
        None,
        None,
        None,
    )
    assert resting.bye
    assert resting.name == "Hurt Runner"


def test_players_without_past_games_or_a_team_have_no_projection() -> None:
    free_agent, defence, unknown = outlooks(["110", "DET", "999"])

    assert (free_agent.name, free_agent.points, free_agent.bye) == ("Free Agent", None, False)
    assert (defence.name, defence.position, defence.points) == ("Detroit Lions", "DEF", None)
    assert unknown == PlayerOutlook("999", "Unknown player 999")


def test_the_team_sleeper_gives_decides_the_game() -> None:
    traded, released = outlooks(["102", "103"], {"102": "MIA", "103": None})

    # He last played for DAL, but his new team is at home to BUF.
    assert (traded.team, traded.opponent, traded.home) == ("MIA", "BUF", True)
    # MIA is expected to score 24 points where DAL was expected to score 21, which lifts
    # his 5 points by the most the adjustment allows: 10%.
    assert traded.points == pytest.approx(5.5)
    assert (released.points, released.opponent, released.bye) == (None, None, False)


def test_outlooks_come_back_in_the_order_asked_for() -> None:
    assert [item.player_id for item in outlooks(["108", "999", "101"])] == ["108", "999", "101"]


def test_the_spread_is_measured_once_for_each_scoring() -> None:
    projector = Projector(standard_dataset(), PLAIN)
    yards = ScoringSettings({"rec_yd": 0.1})
    same_yards = ScoringSettings({"rec_yd": 0.1})
    catches = ScoringSettings({"rec": 1.0})

    model = projector.spread_model(yards, 2026, WEEK)

    assert projector.spread_model(same_yards, 2026, WEEK) is model
    assert projector.spread_model(yards, 2026, 10) is not model
    assert model.samples == 77
    # Catches never vary in the synthetic data, so those projections never miss.
    assert projector.spread_model(catches, 2026, WEEK).spread("WR", 6.0) == pytest.approx(0.0)
    assert model.typical_miss("WR", 6.0) == pytest.approx(math.sqrt(0.1**2 * 1001 / 77))
    assert model.spread("WR", 6.0) == pytest.approx(SPREAD_SCALE * model.typical_miss("WR", 6.0))


def test_an_outlook_gives_its_points_projection() -> None:
    quarterback, resting = outlooks(["101", "107"])

    assert quarterback.projection == PointsProjection("101", quarterback.points, quarterback.spread)
    assert resting.projection is None


def test_teammates_and_opponents_play_in_the_same_game() -> None:
    back = PlayerOutlook("1", "Runner", "RB", "KC", opponent="DAL")
    teammate = PlayerOutlook("2", "Catcher", "WR", "KC", opponent="DAL")
    opponent = PlayerOutlook("3", "Rival", "RB", "DAL", opponent="KC")
    elsewhere = PlayerOutlook("4", "Stranger", "RB", "MIA", opponent="BUF")

    assert back.same_game(teammate)
    assert back.same_game(opponent)
    assert opponent.same_game(back)
    assert not back.same_game(elsewhere)
    assert not elsewhere.same_game(back)


def test_a_player_without_a_team_or_a_game_is_in_nobody_s_game() -> None:
    back = PlayerOutlook("1", "Runner", "RB", "KC", opponent="DAL")
    resting = PlayerOutlook("2", "Rester", "RB", "KC", bye=True)
    unsigned = PlayerOutlook("3", "Free Agent", "RB")

    assert not resting.same_game(back)
    assert not resting.same_game(resting)
    assert not unsigned.same_game(back)
    assert not unsigned.same_game(unsigned)


class FixedSource:
    """A projection source that gives one receiver 4 catches every week."""

    def __init__(self) -> None:
        self.teams: list[Mapping[str, str | None] | None] = []

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> Mapping[str, StatProjection]:
        self.teams.append(teams)
        return {"103": StatProjection("103", "WR", {"rec": 4.0}, games=3, opponent="KC")}


def test_any_projection_source_can_stand_in_for_the_baseline() -> None:
    source = FixedSource()
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    league = League.model_validate(league_json())
    projector = Projector(standard_dataset(), source=source)

    receiver, quarterback = projector.outlooks(league, ["103", "101"], players, 2026, WEEK)

    # 4 catches at a point each. The spread is measured on the same source's past weeks,
    # 4 to 14, which are too few projections to measure, so the default is used.
    assert (receiver.points, receiver.games) == (4.0, 3)
    assert receiver.spread == pytest.approx(SPREAD_SCALE * DEFAULT_SPREAD)
    assert projector.spread_model(league.scoring, 2026, WEEK).samples == 11
    assert quarterback.projection is None
    # The week asked for gets every player's current team; the past weeks do not.
    assert source.teams[0] == {key: player.team for key, player in players.items()}
    assert source.teams[1:] == [None] * 11
