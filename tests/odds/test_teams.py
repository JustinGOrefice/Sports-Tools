import pytest

from sports_tools.odds.teams import NFL_TEAMS, named_in, nickname


def test_every_team_has_a_nickname_no_other_team_has() -> None:
    nicknames = [nickname(team) for team in NFL_TEAMS]

    assert len(NFL_TEAMS) == 32
    assert len(set(nicknames)) == 32
    assert nickname("KC") == "Chiefs"
    assert nickname("SF") == "49ers"
    assert nickname("XYZ") is None


@pytest.mark.parametrize(
    "text",
    [
        "Dallas Cowboys at Kansas City Chiefs",
        "cowboys @ chiefs",
        "Parlay: Chiefs ML and Bills ML",
    ],
)
def test_a_team_is_named_by_its_nickname_in_any_case(text: str) -> None:
    assert named_in(text, "KC")


@pytest.mark.parametrize(
    ("text", "team"),
    [
        # Part of a word is not the team.
        ("Chiefsworth Invitational", "KC"),
        # Nor is the city alone, which two teams can share.
        ("Los Angeles at Denver", "LAR"),
        ("Dallas Cowboys at Kansas City Chiefs", "XYZ"),
    ],
)
def test_a_team_is_not_named_otherwise(text: str, team: str) -> None:
    assert not named_in(text, team)
