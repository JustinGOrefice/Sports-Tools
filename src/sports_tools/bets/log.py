"""The bet log, kept as one CSV file.

CSV opens in any spreadsheet, which matters for a record that may be handed to a tax
preparer, and it is the format bets are imported in. `bets.example.csv` shows the columns.

The log holds the owner's real bets, so it stays out of the repository: `bets.csv` is
ignored by git. The file is rewritten whole and swapped into place, so a failed write
leaves the old log as it was.
"""

import contextlib
import csv
import io
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from sports_tools.bets.models import Bet, BetsError
from sports_tools.promos.models import PENNSYLVANIA

# The columns of the log, in the order they are written.
COLUMNS = tuple(Bet.model_fields)
# What an imported file must carry. Every other column has a default.
REQUIRED = ("placed", "book", "event", "market", "selection", "odds", "stake")

_YES_NO = {True: "yes", False: "no"}
_MONEY = frozenset({"stake", "payout"})


class BetLogError(BetsError):
    """The bet log is missing, or something in it cannot be used."""


@dataclass(frozen=True)
class Imported:
    """The log after an import, with what was added and what was already there."""

    bets: list[Bet]
    added: list[Bet]
    duplicates: int


def parse_bets(text: str, *, what: str = "the bet log", number: bool = False) -> list[Bet]:
    """The bets in the text of a CSV file.

    `number=True` is for a file being imported: its rows are numbered from 1, whatever
    ids it carries, and the caller renumbers the ones it keeps.
    """
    reader = csv.DictReader(io.StringIO(text.removeprefix("﻿")))
    header = [_column(name) for name in reader.fieldnames or ()]
    problems = _header_problems(header, number)
    if problems:
        raise BetLogError(_report(what, problems))
    bets: list[Bet] = []
    for raw in reader:
        cells = [raw.get(name) or "" for name in reader.fieldnames or ()]
        if not any(cell.strip() for cell in cells):
            continue
        where = f"line {reader.line_num}"
        if None in raw:
            problems.append(f"{where}: it has more cells than the header has columns")
            continue
        values = {name: cell for name, cell in zip(header, cells, strict=True) if cell.strip()}
        if number:
            values["id"] = str(len(bets) + 1)
        try:
            bets.append(Bet.model_validate(values))
        except ValidationError as error:
            problems += [f"{where}: {problem}" for problem in _row_problems(error)]
    seen: set[int] = set()
    for bet in bets:
        if bet.id in seen:
            problems.append(f"bet {bet.id} is in the file more than once")
        seen.add(bet.id)
    if problems:
        raise BetLogError(_report(what, problems))
    return bets


def read_log(path: Path, *, missing_ok: bool = False) -> list[Bet]:
    """The bets in the log. A missing log is empty only when `missing_ok` says so."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if missing_ok:
            return []
        raise BetLogError(
            f"there is no bet log at {path} yet. Add a bet with `sports-tools bets add`, "
            "import a file with `sports-tools bets import`, or pass --file."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise BetLogError(
            f"the bet log at {path} could not be read ({type(error).__name__})"
        ) from None
    return parse_bets(text, what=f"the bet log at {path}")


def read_import(path: Path) -> list[Bet]:
    """The bets in a CSV file to import, numbered from 1."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise BetLogError(f"{path} could not be read ({type(error).__name__})") from None
    return parse_bets(text, what=str(path), number=True)


def render_csv(bets: Iterable[Bet]) -> str:
    """The bets as the text of the log."""
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(_row(bet) for bet in bets)
    return out.getvalue()


def write_log(path: Path, bets: Iterable[Bet]) -> None:
    """Replace the log with these bets. The old log stays if the write fails."""
    text = render_csv(bets)
    partial: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write beside the log and rename, so the log is never left half written.
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            partial = Path(file.name)
            file.write(text)
        partial.replace(path)
    except OSError as error:
        if partial is not None:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        raise BetLogError(
            f"the bet log at {path} could not be written ({type(error).__name__})"
        ) from None


def next_id(bets: Sequence[Bet]) -> int:
    return max((bet.id for bet in bets), default=0) + 1


def merge(log: Sequence[Bet], incoming: Sequence[Bet]) -> Imported:
    """Add imported bets to the log, leaving out any bet the log already holds.

    Two bets are the same when they were placed at the same moment at the same book, on
    the same side at the same odds for the same stake. Each bet in the log accounts for
    one such row, so importing a file twice adds nothing the second time, and two rows
    alike in one file are both kept: they can be two bets placed on the same day.
    """
    held = Counter(_identity(bet) for bet in log)
    bets = list(log)
    added: list[Bet] = []
    duplicates = 0
    for bet in incoming:
        key = _identity(bet)
        if held[key] > 0:
            held[key] -= 1
            duplicates += 1
            continue
        new = bet.model_copy(update={"id": next_id(bets)})
        bets.append(new)
        added.append(new)
    return Imported(bets, added, duplicates)


def find(bets: Sequence[Bet], bet_id: int) -> Bet:
    for bet in bets:
        if bet.id == bet_id:
            return bet
    raise BetLogError(f"the log has no bet {bet_id}")


def replace(bets: Sequence[Bet], changed: Bet) -> list[Bet]:
    """The log with one bet swapped for its new version."""
    return [changed if bet.id == changed.id else bet for bet in bets]


def _identity(bet: Bet) -> tuple[object, ...]:
    return (
        bet.placed,
        bet.book,
        bet.event.casefold(),
        bet.market,
        bet.selection.casefold(),
        (bet.player or "").casefold(),
        bet.point,
        bet.odds,
        bet.stake,
        bet.bonus_bet,
    )


def _column(name: str) -> str:
    """A column heading as the log names it: `Closing Odds` is `closing_odds`."""
    return "_".join(name.strip().lower().replace("-", " ").split())


def _header_problems(header: Sequence[str], importing: bool) -> list[str]:
    if not header:
        return ["it is empty: the first line must name the columns"]
    problems = [f"it has no {name} column" for name in REQUIRED if name not in header]
    if not importing and "id" not in header:
        problems.append("it has no id column")
    problems += [f"{name} is not a column of the bet log" for name in header if name not in COLUMNS]
    problems += [
        f"the {name} column is there more than once"
        for name in dict.fromkeys(header)
        if header.count(name) > 1
    ]
    return problems


def _row_problems(error: ValidationError) -> list[str]:
    problems = []
    for issue in error.errors():
        column = ".".join(str(part) for part in issue["loc"])
        message = issue["msg"].removeprefix("Value error, ")
        problems.append(f"{column + ': ' if column else ''}{message}")
    return problems


def _report(what: str, problems: Sequence[str]) -> str:
    return f"{what} has problems:\n  " + "\n  ".join(problems)


def _row(bet: Bet) -> dict[str, str]:
    values: Mapping[str, object] = bet.model_dump()
    return {name: _cell(name, values[name]) for name in COLUMNS}


def _cell(name: str, value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return _YES_NO[value]
    if isinstance(value, datetime):
        return value.astimezone(PENNSYLVANIA).isoformat(timespec="seconds")
    return _number(name, value) if isinstance(value, float) else str(value)


def _number(name: str, value: float) -> str:
    if name in _MONEY:
        return f"{value:.2f}"
    if name.endswith("odds"):
        return f"{value:+.10g}"
    return f"{value:.4f}" if name == "closing_fair" else f"{value:.10g}"
