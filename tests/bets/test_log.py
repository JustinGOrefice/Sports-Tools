from pathlib import Path

import pytest

from sports_tools.bets import log
from sports_tools.bets.log import (
    COLUMNS,
    BetLogError,
    find,
    merge,
    next_id,
    parse_bets,
    read_import,
    read_log,
    render_csv,
    replace,
    write_log,
)
from sports_tools.bets.models import Bet
from tests.bets.builders import NOW, bet, settled

EXAMPLE = Path(__file__).parents[2] / "bets.example.csv"

IMPORT = """\
Placed,Book,Event,Market,Selection,Point,Odds,Stake,Bonus Bet,Result
2026-12-10 16:00,fanduel,Cowboys at Chiefs,spreads,Kansas City Chiefs,-6.5,-110,20,no,
12/11/2026 9:30 AM,draftkings,Green Bay Packers at Detroit Lions,h2h,Detroit Lions,,150,40,yes,won
,,,,,,,,,
"""


def test_the_example_file_is_a_log_that_shows_every_result() -> None:
    bets = read_log(EXAMPLE)

    assert {bet.result for bet in bets} == {"open", "won", "lost", "push", "cash_out"}
    assert any(bet.bonus_bet for bet in bets)
    assert any(bet.closing_odds is not None for bet in bets)
    # The examples are made up, and are dated in a year no real bet is in.
    assert {bet.placed.year for bet in bets} == {2030}
    assert EXAMPLE.read_text(encoding="utf-8") == render_csv(bets)


def test_the_log_is_written_and_read_back_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "bets.csv"
    bets = [
        bet(notes='Said "take the points", then did'),
        settled("cash_out", id=2, payout=14.5, odds=152.5, bonus_bet=True, kickoff=None),
        bet(
            id=3,
            closing_odds=-105,
            closing_point=-7.5,
            closing_fair=0.4875,
            closing_seen=NOW,
            market="totals",
            selection="Over",
            point=47,
            event_id=None,
        ),
    ]

    write_log(path, bets)

    assert read_log(path) == bets
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(COLUMNS)
    assert lines[2].startswith("2,2026-12-10T16:00:00-05:00,fanduel,americanfootball_nfl,")
    assert ",+152.5,20.00,yes,cash_out,14.50,2026-12-13T16:00:00-05:00," in lines[2]
    assert [path.name for path in path.parent.iterdir()] == ["bets.csv"]


def test_a_failed_write_leaves_the_old_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "bets.csv"
    write_log(path, [bet()])

    def fail(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", fail)

    with pytest.raises(BetLogError, match=r"could not be written \(PermissionError\)"):
        write_log(path, [bet(), bet(id=2)])

    assert read_log(path) == [bet()]
    assert [path.name for path in tmp_path.iterdir()] == ["bets.csv"]


def test_a_missing_log_is_an_error_unless_it_may_be_empty(tmp_path: Path) -> None:
    path = tmp_path / "bets.csv"

    assert read_log(path, missing_ok=True) == []
    with pytest.raises(BetLogError, match=r"there is no bet log at .*bets\.csv yet"):
        read_log(path)


def test_a_log_that_cannot_be_read_is_reported(tmp_path: Path) -> None:
    (tmp_path / "bets.csv").write_bytes(b"\xff\xfe\x00")

    with pytest.raises(BetLogError, match=r"could not be read \(UnicodeDecodeError\)"):
        read_log(tmp_path / "bets.csv")
    with pytest.raises(BetLogError, match=r"could not be read \(UnicodeDecodeError\)"):
        read_import(tmp_path / "bets.csv")
    with pytest.raises(BetLogError, match=r"absent.csv could not be read \(FileNotFoundError\)"):
        read_import(tmp_path / "absent.csv")


def test_an_import_takes_a_spreadsheet_s_headings_and_dates(tmp_path: Path) -> None:
    path = tmp_path / "from-a-spreadsheet.csv"
    path.write_text("﻿" + IMPORT, encoding="utf-8")

    first, second = read_import(path)

    assert first == bet(event_id=None, kickoff=None, event="Cowboys at Chiefs")
    assert (second.id, second.odds, second.bonus_bet, second.result) == (2, 150, True, "won")
    assert second.placed.isoformat() == "2026-12-11T09:30:00-05:00"


def test_an_import_ignores_the_ids_in_the_file() -> None:
    text = "id," + IMPORT.splitlines()[0] + "\n" + "7," + IMPORT.splitlines()[1] + "\n"

    assert [bet.id for bet in parse_bets(text, number=True)] == [1]


def test_every_problem_in_a_file_is_reported_with_its_line() -> None:
    text = (
        "id,placed,book,event,market,selection,odds,stake,result\n"
        "1,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,\n"
        "1,2026-12-10,betmgm,A game,h2h,Home Team,50,20,\n"
        "3,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,cash_out\n"
        "4,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,won,extra\n"
    )

    with pytest.raises(BetLogError) as caught:
        parse_bets(text)

    assert str(caught.value).splitlines() == [
        "the bet log has problems:",
        "  line 3: book: Input should be 'fanduel' or 'draftkings'",
        ("  line 3: odds: American odds are at least +100 or at most -100, not 50.0"),
        "  line 4: a cashed-out bet needs its payout",
        "  line 5: it has more cells than the header has columns",
    ]


def test_the_same_id_twice_is_a_problem() -> None:
    row = "1,2026-12-10,fanduel,A game,h2h,Home Team,-110,20\n"

    with pytest.raises(BetLogError, match="bet 1 is in the file more than once"):
        parse_bets("id,placed,book,event,market,selection,odds,stake\n" + row + row)


@pytest.mark.parametrize(
    ("header", "problem"),
    [
        ("", "it is empty: the first line must name the columns"),
        ("placed,book,event,market,selection,odds", "it has no stake column"),
        ("placed,book,event,market,selection,odds,stake", "it has no id column"),
        ("id,placed,book,event,market,selection,odds,stake,profit", "profit is not a column"),
        ("id,placed,book,event,market,selection,odds,stake,Stake", "the stake column is there"),
    ],
)
def test_a_header_that_cannot_be_used_is_reported(header: str, problem: str) -> None:
    with pytest.raises(BetLogError, match=problem):
        parse_bets(header + "\n")


def test_an_import_needs_no_id_column() -> None:
    assert parse_bets("placed,book,event,market,selection,odds,stake\n", number=True) == []


def test_importing_adds_what_is_new_and_numbers_it_after_the_log() -> None:
    held = [bet(id=4)]
    new = bet(id=1, selection="Dallas Cowboys", point=6.5)

    result = merge(held, [bet(id=2), new])

    assert result.added == [new.model_copy(update={"id": 5})]
    assert result.bets == [*held, *result.added]
    assert result.duplicates == 1


def test_two_rows_alike_in_one_file_are_two_bets() -> None:
    # A spreadsheet that holds only the date gives two bets of one day the same moment.
    twice = [bet(id=1), bet(id=2)]

    first = merge([], twice)
    again = merge(first.bets, twice)
    third = merge(first.bets, [*twice, bet(id=3)])

    assert [added.id for added in first.added] == [1, 2]
    assert first.duplicates == 0
    assert (again.added, again.duplicates) == ([], 2)
    # A third row alike is one more bet than the log holds.
    assert ([added.id for added in third.added], third.duplicates) == ([3], 2)


def test_a_bet_is_the_same_whatever_case_it_was_typed_in() -> None:
    result = merge([bet()], [bet(selection="kansas city chiefs", event=bet().event.upper())])

    assert (result.added, result.duplicates) == ([], 1)


def test_props_on_two_players_are_two_bets() -> None:
    def prop(player: str) -> Bet:
        return bet(market="player_pass_yds", selection="Over", point=250.5, player=player)

    result = merge([prop("Quinn Backer")], [prop("QUINN BACKER"), prop("Other Passer")])

    assert [added.player for added in result.added] == ["Other Passer"]
    assert result.duplicates == 1


def test_a_log_from_before_the_player_column_still_reads() -> None:
    header = ",".join(name for name in COLUMNS if name != "player")
    row = "1,2026-12-10T16:00:00-05:00,fanduel,americanfootball_nfl,Cowboys at Chiefs,,h2h,"
    row += "Kansas City Chiefs,,-110,20.00,no,open,,,,,,,,"

    (only,) = parse_bets(f"{header}\n{row}\n")

    assert only.player is None
    assert "player" in render_csv([only]).splitlines()[0].split(",")


def test_bets_are_found_numbered_and_replaced_by_id() -> None:
    bets = [bet(), bet(id=3)]
    changed = settled("won", id=3)

    assert next_id([]) == 1
    assert next_id(bets) == 4
    assert find(bets, 3) == bets[1]
    assert replace(bets, changed) == [bets[0], changed]
    with pytest.raises(BetLogError, match="the log has no bet 2"):
        find(bets, 2)


def test_the_log_s_columns_are_the_bet_s_fields() -> None:
    assert set(log.REQUIRED) < set(COLUMNS)
    assert COLUMNS[0] == "id"
