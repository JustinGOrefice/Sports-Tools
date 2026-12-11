from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from sports_tools.sleeper.models import (
    Draft,
    DraftPick,
    League,
    LeagueUser,
    Matchup,
    NflState,
    Player,
    Roster,
    RosterSlots,
    ScoringSettings,
    User,
)


def test_league_reads_scoring_and_roster_slots() -> None:
    league = League.model_validate(
        {
            "league_id": "1",
            "name": "Synthetic League",
            "season": "2026",
            "scoring_settings": {"rec": 0.5, "rec_yd": 0.1, "rec_td": 6, "fum_lost": -2},
            "roster_positions": ["QB", "RB", "RB", "WR", "FLEX", "BN", "BN"],
            "settings": {"waiver_type": 2, "something_new": "ignored"},
            "a_field_sleeper_adds_later": True,
        }
    )

    assert league.roster_slots == RosterSlots(starting=("QB", "RB", "RB", "WR", "FLEX"), bench=2)
    assert league.scoring.points_per_reception == 0.5
    assert league.scoring.points({"rec": 6, "rec_yd": 84, "rec_td": 1, "fum_lost": 1}) == (
        pytest.approx(15.4)
    )
    assert league.settings.uses_waiver_budget


def test_league_tolerates_nulls_and_missing_fields() -> None:
    league = League.model_validate(
        {
            "league_id": 123,
            "name": "Bare League",
            "season": "2026",
            "scoring_settings": None,
            "roster_positions": None,
        }
    )

    assert league.league_id == "123"
    assert league.roster_slots == RosterSlots(starting=(), bench=0)
    assert league.scoring.points({"rec": 5}) == 0
    assert league.scoring.points_per_reception == 0
    assert not league.settings.uses_waiver_budget


def test_league_requires_an_id() -> None:
    with pytest.raises(ValidationError):
        League.model_validate({"name": "No id", "season": "2026"})


def test_a_statistic_the_league_does_not_score_counts_nothing() -> None:
    assert ScoringSettings({"pass_yd": 0.04}).points({"pass_yd": 250, "rush_yd": 40}) == 10


@pytest.mark.parametrize(
    ("slot", "positions"),
    [
        ("QB", {"QB"}),
        ("FLEX", {"RB", "WR", "TE"}),
        ("SUPER_FLEX", {"QB", "RB", "WR", "TE"}),
        ("WRRB_FLEX", {"RB", "WR"}),
        ("REC_FLEX", {"WR", "TE"}),
        ("IDP_FLEX", {"DL", "LB", "DB"}),
        ("K", {"K"}),
    ],
)
def test_eligible_positions(slot: str, positions: set[str]) -> None:
    assert RosterSlots.eligible_positions(slot) == positions


def test_roster_bench_excludes_starters_reserve_and_taxi() -> None:
    roster = Roster.model_validate(
        {
            "roster_id": 1,
            "owner_id": "u1",
            "co_owners": ["u2"],
            "starters": ["1", "2", "0"],
            "players": ["1", "2", "3", "4", "5"],
            "reserve": ["4"],
            "taxi": ["5"],
            "settings": {"wins": 3, "fpts": 1200, "fpts_decimal": 5, "fpts_against": 1100},
        }
    )

    assert roster.bench == ["3"]
    assert roster.is_managed_by("u1")
    assert roster.is_managed_by("u2")
    assert not roster.is_managed_by("u3")
    assert roster.settings.points_for == pytest.approx(1200.05)
    assert roster.settings.points_against == 1100


def test_an_empty_roster_has_empty_lists() -> None:
    roster = Roster.model_validate(
        {"roster_id": 2, "owner_id": None, "starters": None, "players": None, "reserve": None}
    )

    assert roster.starters == []
    assert roster.bench == []
    assert not roster.is_managed_by("u1")
    assert roster.settings.wins == 0


def test_matchup_before_kickoff() -> None:
    matchup = Matchup.model_validate({"roster_id": 2, "matchup_id": None, "points": None})

    assert matchup.points is None
    assert matchup.starters_points == []
    assert matchup.players_points == {}


def test_player_names() -> None:
    assert Player.model_validate({"player_id": 7, "full_name": "Quinn Backer"}).name == (
        "Quinn Backer"
    )
    defence = Player.model_validate(
        {"player_id": "DET", "first_name": "Detroit", "last_name": "Lions", "position": "DEF"}
    )
    assert defence.name == "Detroit Lions"
    assert Player.model_validate({"player_id": 7}).name == "7"


def test_user_and_league_user_names() -> None:
    assert User.model_validate({"user_id": "1", "display_name": "Shown"}).name == "Shown"
    assert User.model_validate({"user_id": "1", "username": "handle"}).name == "handle"
    assert User.model_validate({"user_id": "1"}).name == "1"

    named = LeagueUser.model_validate({"user_id": "1", "metadata": {"team_name": "Squad"}})
    assert named.team_name == "Squad"
    assert LeagueUser.model_validate({"user_id": "1", "metadata": None}).team_name is None
    assert LeagueUser.model_validate({"user_id": "1", "metadata": {"team_name": ""}}).team_name is (
        None
    )


def test_state_prefers_the_league_season() -> None:
    offseason = NflState.model_validate(
        {"season": "2026", "season_type": "off", "week": 0, "league_season": "2027"}
    )
    in_season = NflState.model_validate({"season": "2026", "season_type": "regular", "week": 15})

    assert offseason.current_league_season == "2027"
    assert in_season.current_league_season == "2026"


def test_a_draft_knows_when_it_is_finished_and_how_it_was_run() -> None:
    snake = Draft.model_validate({"draft_id": 7, "type": "snake", "status": "complete"})
    auction = Draft.model_validate({"draft_id": "8", "type": "auction", "status": "drafting"})
    bare = Draft.model_validate({"draft_id": "9", "settings": None})

    assert (snake.draft_id, snake.is_complete, snake.is_auction) == ("7", True, False)
    assert (auction.is_complete, auction.is_auction) == (False, True)
    assert (bare.is_complete, bare.is_auction, bare.settings.teams) == (False, False, None)


def test_a_draft_in_a_list_does_not_say_who_began_where() -> None:
    listed = Draft.model_validate({"draft_id": "1", "slot_to_roster_id": None})

    assert listed.slot_to_roster_id == {}
    assert listed.first_owner(1) is None


def test_a_pick_tolerates_what_sleeper_leaves_out() -> None:
    pick = DraftPick.model_validate({"player_id": 103, "pick_no": 12, "round": 1, "metadata": None})

    assert (pick.player_id, pick.pick_no, pick.round) == ("103", 12, 1)
    assert (pick.roster_id, pick.picked_by, pick.is_keeper, pick.draft_slot) == (
        None,
        None,
        None,
        None,
    )
    assert pick.metadata.name is None


def test_a_pick_s_name_is_made_of_the_parts_there_are() -> None:
    def name(**metadata: str) -> str | None:
        pick = {"player_id": "1", "pick_no": 1, "round": 1, "metadata": metadata}
        return DraftPick.model_validate(pick).metadata.name

    assert name(first_name="Wade", last_name="Receiver") == "Wade Receiver"
    assert name(last_name="Receiver") == "Receiver"
    assert name() is None


def test_a_draft_ended_with_its_last_pick_or_else_when_it_began() -> None:
    began = datetime(2026, 8, 29, 2, 40, tzinfo=UTC)
    last_pick = datetime(2026, 8, 31, 16, tzinfo=UTC)

    def ended(**times: datetime | None) -> datetime | None:
        # Sleeper gives a draft's times in milliseconds.
        stamps = {name: when and int(when.timestamp() * 1000) for name, when in times.items()}
        return Draft.model_validate({"draft_id": "1", **stamps}).ended

    assert ended(start_time=began, last_picked=last_pick) == last_pick
    assert ended(start_time=began) == began
    assert ended(start_time=None, last_picked=None) is None
    assert ended() is None
