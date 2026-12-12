from dataclasses import replace
from datetime import timedelta

from sports_tools.bets.bankroll import HELPLINE
from sports_tools.exposure.report import (
    LEFT_OUT,
    NO_BETS,
    NO_GAMES,
    NOTES,
    PLAYERS,
    notes,
    player_line,
    remarks,
    render_text,
    sections,
)
from sports_tools.exposure.tally import tally
from sports_tools.lineup.matchup import Basis
from sports_tools.lineup.matchup_report import NO_OPPONENT
from tests.exposure.builders import LATE, SCHEDULE, report, skipped, starter, team
from tests.exposure.test_tally import prop, wager
from tests.lineup.builders import KICKOFF

ATTRIBUTION = "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
SOURCE_NOTE = "Projections assume the player plays."


def test_the_report_lists_each_game_the_players_twice_started_and_the_other_bets() -> None:
    teams = [
        team(
            "Alpha League",
            [
                starter("Quinn Backer", "KC", 19.5, position="QB"),
                starter("Shield", "KC", 0.0, basis=Basis.UNPROJECTED, position="DEF"),
                starter("Wade Receiver", "MIA", 9.0),
            ],
            [starter("Rival Back", "KC", 12.0, position="RB")],
        ),
        team(
            "Beta League",
            [starter("Quinn Backer", "KC", 18.0, position="QB")],
            [starter("Twice", "MIA", 7.0)],
        ),
        skipped("Gamma League", NO_OPPONENT),
    ]
    bets = [
        wager(id=1),
        wager(
            id=2,
            event="Buffalo Bills at Miami Dolphins",
            kickoff=LATE,
            market="h2h",
            selection="Miami Dolphins",
            point=None,
            odds=150,
            stake=10,
            bonus_bet=True,
        ),
        wager(
            id=3,
            event="Parlay: Chiefs and Dolphins",
            market="parlay",
            selection="Chiefs ML + Dolphins ML",
            point=None,
            odds=250,
            stake=5,
        ),
    ]

    text = render_text(tally(report(*teams), SCHEDULE, bets))

    assert text == "\n".join(
        [
            (
                "Exposure in week 15 of 2026: what rides on each game, as the lineups are set "
                "and the bets stand"
            ),
            "",
            "Open bets: 3, with $25.00 of your own money on them.",
            "",
            "Games still to finish",
            "  DAL at KC, Sun Dec 20, 1:00 PM EST",
            "    For you: 37.5 points to come",
            "      Quinn Backer (QB, KC): 19.5 in Alpha League and 18.0 in Beta League",
            "      Shield (DEF, KC): no projection in Alpha League",
            "    Against you: 12.0 points to come",
            "      Rival Back (RB, KC): 12.0 in Alpha League",
            "    Open bets: $20.00 of your own money, to win $18.18",
            "      #1 Kansas City Chiefs -6.5 -110 at FanDuel, $20.00",
            "  BUF at MIA, Sun Dec 20, 4:25 PM EST",
            "    For you: 9.0 points to come",
            "      Wade Receiver (WR, MIA): 9.0 in Alpha League",
            "    Against you: 7.0 points to come",
            "      Twice (WR, MIA): 7.0 in Beta League",
            "    Open bets: $0.00 of your own money, to win $15.00",
            "      #2 Miami Dolphins moneyline +150 at FanDuel, $10.00 bonus bet",
            "",
            "Players in more than one lineup or bet",
            "  Quinn Backer (QB, KC): for you in Alpha League (19.5) and Beta League (18.0)",
            "",
            "Open bets on no game above",
            "  #3 open: Chiefs ML + Dolphins ML (parlay) +250 at FanDuel, $5.00",
            (
                "      Parlay: Chiefs and Dolphins, Sun Dec 20, 1:00 PM EST. Placed Thu Dec 10, "
                "4:00 PM EST."
            ),
            "",
            "Leagues left out",
            "  Gamma League: Sleeper lists no opponent for this team this week.",
            "",
            *NOTES,
            SOURCE_NOTE,
            ATTRIBUTION,
            HELPLINE,
        ]
    )


def test_a_game_on_now_and_a_player_for_and_against_you() -> None:
    now = KICKOFF + timedelta(hours=1)
    teams = [
        team(
            "Alpha League",
            [starter("Playing", "KC", 11.75, basis=Basis.LIVE, so_far=4.25)],
            [starter("Shield", "DAL", 0.0, basis=Basis.UNPROJECTED, position="DEF")],
        ),
        team(
            "Beta League",
            [starter("Shield", "DAL", 0.0, basis=Basis.UNPROJECTED, position="DEF")],
            [],
        ),
        team("Gamma League", [], [starter("Playing", "KC", 11.75, basis=Basis.LIVE, so_far=4.25)]),
    ]
    found = tally(report(*teams, now=now), SCHEDULE, None)

    (games, players) = sections(found)

    assert games[1][:3] == [
        "DAL at KC, on now",
        "  For you: 7.5 points to come",
        "    Playing (WR, KC): 4.2 scored and 7.5 to come in Alpha League",
    ]
    assert players == (
        PLAYERS,
        [
            (
                "Playing (WR, KC): for you in Alpha League (4.2 scored and 7.5 to come); "
                "against you in Gamma League (4.2 scored and 7.5 to come)"
            ),
            (
                "Shield (DEF, DAL): for you in Beta League (no projection); against you in "
                "Alpha League (no projection)"
            ),
        ],
    )


def test_three_leagues_are_listed_as_a_sentence_lists_them() -> None:
    teams = [
        team(name, [starter("Quinn", "KC", 10.0)], [])
        for name in ("Alpha League", "Beta League", "Gamma League")
    ]

    (player,) = tally(report(*teams), SCHEDULE, None).players

    assert player_line(player) == (
        "Quinn (WR, KC): for you in Alpha League (10.0), Beta League (10.0) and Gamma League (10.0)"
    )


def test_a_player_with_props_on_him() -> None:
    teams = [team("Alpha League", [starter("Quinn", "KC", 10.0)], [])]
    bets = [prop("Quinn", id=4), prop("Quinn", id=5, odds=150, stake=10, bonus_bet=True)]

    (player,) = tally(report(*teams), SCHEDULE, bets).players

    assert player_line(player) == (
        "Quinn (WR, KC): for you in Alpha League (10.0); 2 open bets on him (#4 and #5): "
        "$20.00 of your own money, to win $33.18"
    )


def test_a_player_only_against_you_and_a_source_without_a_note() -> None:
    teams = [
        team(name, [], [starter("Rival", "KC", 10.0)]) for name in ("Alpha League", "Beta League")
    ]
    found = replace(tally(report(*teams), SCHEDULE, None), source_note="")

    (player,) = found.players

    assert player_line(player) == (
        "Rival (WR, KC): against you in Alpha League (10.0) and Beta League (10.0)"
    )
    assert notes(found) == [*NOTES, ATTRIBUTION]


def test_with_nothing_to_come_and_no_bets_open_the_report_says_so() -> None:
    found = tally(report(skipped("Gamma League", NO_OPPONENT)), SCHEDULE, [])

    assert remarks(found) == [NO_GAMES, NO_BETS]
    assert sections(found) == [
        (LEFT_OUT, ["Gamma League: Sleeper lists no opponent for this team this week."])
    ]
    # With no bet open, the helpline is left to the bet log's own reports.
    assert notes(found) == [*NOTES, SOURCE_NOTE, ATTRIBUTION]


def test_without_the_bet_log_the_bets_go_unmentioned() -> None:
    found = tally(report(team("Alpha League", [starter("Quinn", "KC", 10.0)], [])), SCHEDULE, None)

    assert remarks(found) == []
    assert "bets" not in render_text(found).split("\n\n")[1]
