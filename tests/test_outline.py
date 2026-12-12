"""How a report's indented lines become an outline."""

from sports_tools.outline import Item, nest


def test_lines_sit_under_the_line_they_are_indented_beneath() -> None:
    items = nest(
        [
            "First",
            "  under the first",
            "    deeper",
            "  a second under the first",
            "",
            "Second",
            "      far under the second",
            "  back under the second",
        ]
    )

    assert items == [
        Item(
            "First",
            [Item("under the first", [Item("deeper")]), Item("a second under the first")],
        ),
        Item("Second", [Item("far under the second"), Item("back under the second")]),
    ]


def test_a_report_that_starts_indented_still_has_every_line() -> None:
    assert [item.text for item in nest(["  indented", "plain"])] == ["indented", "plain"]
