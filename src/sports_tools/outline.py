"""A report's indented lines as an outline: each line under the line it is indented beneath.

The command line prints a report as indented lines. The web app shows them as cards with
lists in them, and the HTML reports as nested lists, both from this one reading.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass
class Item:
    """A line of a report, with the lines indented beneath it."""

    text: str
    items: list[Item] = field(default_factory=list)


def nest(lines: Iterable[str]) -> list[Item]:
    """The lines as an outline. Blank lines are left out, and the indents only order them."""
    roots: list[Item] = []
    above: list[tuple[int, Item]] = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        indent = len(line) - len(line.lstrip(" "))
        item = Item(text)
        while above and above[-1][0] >= indent:
            above.pop()
        (above[-1][1].items if above else roots).append(item)
        above.append((indent, item))
    return roots
