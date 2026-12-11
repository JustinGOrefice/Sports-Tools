"""The review of the trades as text, on made-up trades."""

from datetime import UTC, datetime

from sports_tools.review.draft import Outcome
from sports_tools.review.trade_report import (
    HEADER,
    KEEPER_NOTE,
    NOTES,
    budget_lines,
    describe_pick,
    drafted_line,
    heading,
    joined,
    pick_lines,
    player_row,
    released_line,
    render_text,
    result_line,
    since_line,
    summary_line,
    title,
    trade_lines,
)
from sports_tools.review.trade_review import NO_TRADES, TeamTrades, TradesReview
from sports_tools.review.trades import Moved, Released, Trade, TradesSummary
from sports_tools.sleeper.lineup import LeagueLineup, TeamLineup
from sports_tools.sleeper.models import BudgetMove, TradedPick
from tests.review.builders import league

NAMES = {1: "your team", 2: "Rival Manager", 3: "team 3"}
MADE = datetime(2026, 11, 17, 12, tzinfo=UTC)


def player(  # noqa: PLR0913 - every argument is one column of the table
    name: str,
    position: str | None,
    sender: int,
    receiver: int,
    *,
    started: float = 0.0,
    weeks: tuple[int, int] = (0, 0),
    since: float | None = None,
    pick: TradedPick | None = None,
) -> Moved:
    player_id = name.lower().replace(" ", "")
    outcome = None if since is None else Outcome(player_id, name, position or "", since, 4)
    return Moved(
        player_id,
        name,
        position,
        sender,
        receiver,
        outcome,
        started=started,
        rostered=started,
        weeks_started=weeks[0],
        weeks_rostered=weeks[1],
        pick=pick,
    )


FLEX = player("Flex Option", "WR", 2, 1, started=30.0, weeks=(3, 4), since=42.0)
TAD = player("Tad Ender", "TE", 1, 2, started=16.0, weeks=(2, 4), since=40.0)
HURT = Released("107", "Hurt Runner", "RB", 1, Outcome("107", "Hurt Runner", "RB", 0.0, 4))
FUTURE = TradedPick(season="2027", round=2, roster_id=2, previous_owner_id=2, owner_id=1)
BUDGET = BudgetMove(sender=1, receiver=2, amount=10)


def trade(*moved: Moved, **fields: object) -> Trade:
    values: dict[str, object] = {
        "transaction_id": "1",
        "week": 10,
        "made": MADE,
        "rosters": (1, 2),
        "weeks": (11, 12, 13, 14),
        "moved": moved,
    }
    return Trade(**(values | fields))  # type: ignore[arg-type]


def test_the_title_names_the_season() -> None:
    assert title(TradesReview(2026, [1, 2], [])) == "Review of your teams' trades in 2026"


def test_names_are_joined_into_a_sentence() -> None:
    assert joined([]) == ""
    assert joined(["A"]) == "A"
    assert joined(["A", "B"]) == "A and B"
    assert joined(["A", "B", "C"]) == "A, B and C"


def test_a_pick_is_named_by_the_team_whose_place_it_is() -> None:
    mine = TradedPick(season="2026", round=5, roster_id=1)

    assert describe_pick(FUTURE, NAMES) == "Rival Manager's 2027 round 2 pick"
    assert describe_pick(mine, NAMES) == "your 2026 round 5 pick"
    assert describe_pick(TradedPick(season="2026", round=1, roster_id=9), NAMES) == (
        "team 9's 2026 round 1 pick"
    )


def test_the_heading_says_who_with_and_which_weeks_count() -> None:
    assert heading(trade(), 1, NAMES) == (
        "Week 10 trade with Rival Manager, graded on weeks 11 to 14."
    )
    assert heading(trade(rosters=(3, 1, 2), weeks=(14,)), 1, NAMES) == (
        "Week 10 trade with team 3 and Rival Manager, graded on week 14."
    )
    assert heading(trade(week=None, weeks=()), 1, NAMES) == (
        "Trade with Rival Manager. No week has finished since, so there is nothing to grade."
    )
    assert heading(trade(weeks=(), out_after=9), 1, NAMES) == (
        "Week 10 trade with Rival Manager. Your team was out of the league after week 9, so "
        "there is nothing to grade it on."
    )


def test_the_result_line_sets_the_lineup_points_against_each_other() -> None:
    assert result_line(trade(FLEX, TAD), 1, NAMES) == (
        "You got 30.00 points in your lineup from it, and Rival Manager got 16.00 in theirs "
        "from the players you gave up: +14.00 to you."
    )
    assert result_line(trade(FLEX, TAD), 2, NAMES) == (
        "You got 16.00 points in your lineup from it, and your team got 30.00 in theirs from "
        "the players you gave up: -14.00 against you."
    )


def test_the_result_line_when_nothing_changed_or_no_player_went_out() -> None:
    level = trade(FLEX, player("Even Steven", "WR", 1, 2, started=30.0))

    assert result_line(level, 1, NAMES).endswith(": level.")
    assert result_line(trade(FLEX), 1, NAMES) == (
        "You got 30.00 points in your lineup from it, and gave up no player: +30.00 to you."
    )


def test_the_result_line_with_players_sent_to_two_teams() -> None:
    three = trade(
        FLEX,
        TAD,
        player("Third Wheel", "RB", 1, 3, started=4.0),
        rosters=(1, 2, 3),
    )

    assert result_line(three, 1, NAMES) == (
        "You got 30.00 points in your lineup from it, and the teams that got your players got "
        "20.00 in theirs from the players you gave up: +10.00 to you."
    )


def test_the_since_line_counts_released_players_among_what_was_given_up() -> None:
    assert since_line(trade(FLEX, TAD), 1) == (
        "Since the trade, wherever they played, the players you got scored 42.00 and the ones "
        "you gave up 40.00."
    )
    assert since_line(trade(FLEX, TAD, released=(HURT,)), 1) == (
        "Since the trade, wherever they played, the players you got scored 42.00 and the ones "
        "you gave up or released 40.00."
    )


def test_no_since_line_when_the_statistics_follow_nobody_in_the_trade() -> None:
    defence = player("Detroit Lions", "DEF", 2, 1, started=14.0, weeks=(2, 2))

    assert since_line(trade(defence), 1) is None


def test_a_player_as_a_row_of_the_table() -> None:
    assert player_row(FLEX) == (
        "      Flex Option (WR)                            30.00         3 of 4            42.00"
    )
    defence = player("Detroit Lions", "DEF", 2, 1, started=14.0, weeks=(2, 2))
    assert player_row(defence) == (
        "      Detroit Lions (DEF)                         14.00         2 of 2                 "
    )
    unknown = player("Unknown player 777", None, 2, 1)
    assert player_row(unknown).startswith("      Unknown player 777                ")


def test_the_players_taken_with_picks_of_this_season() -> None:
    first = TradedPick(season="2026", round=3, roster_id=2, previous_owner_id=2, owner_id=1)
    second = TradedPick(season="2026", round=5, roster_id=1, previous_owner_id=1, owner_id=2)
    wire = player("Wire Wonder", "WR", 2, 1, pick=first)
    last = player("Last Man", "WR", 1, 2, pick=second)

    assert drafted_line(trade(wire), 1, NAMES) == (
        "Wire Wonder was taken with Rival Manager's 2026 round 3 pick."
    )
    assert drafted_line(trade(wire, last), 1, NAMES) == (
        "Wire Wonder was taken with Rival Manager's 2026 round 3 pick, and Last Man with your "
        "2026 round 5 pick."
    )
    assert drafted_line(trade(FLEX), 1, NAMES) is None


def test_the_picks_not_followed_to_a_player() -> None:
    gave = TradedPick(season="2028", round=1, roster_id=1, previous_owner_id=1, owner_id=2)

    assert pick_lines((FUTURE, gave), 1, NAMES) == [
        "You also got Rival Manager's 2027 round 2 pick, not valued here.",
        "You also gave up your 2028 round 1 pick, not valued here.",
    ]
    assert pick_lines((), 1, NAMES) == []
    # A pick between two other teams in a three-team trade is nobody's here.
    assert pick_lines((FUTURE,), 3, NAMES) == []


def test_the_waiver_budget_sent_and_received() -> None:
    assert budget_lines((BUDGET,), 1, NAMES) == ["You sent $10 of waiver budget to Rival Manager."]
    assert budget_lines((BUDGET,), 2, NAMES) == ["You got $10 of waiver budget from your team."]
    assert budget_lines((BUDGET,), 3, NAMES) == []


def test_the_players_released_to_make_room() -> None:
    nobody = Released("DET", "Detroit Lions", "DEF", 1, None)

    assert released_line((HURT,)) == (
        "To make room you released Hurt Runner (RB), who scored 0.00 since."
    )
    assert released_line((HURT, nobody)) == (
        "To make room you released Hurt Runner (RB), who scored 0.00 since and Detroit Lions (DEF)."
    )
    assert released_line(()) is None


def test_a_trade_as_lines() -> None:
    full = trade(FLEX, TAD, released=(HURT,), picks=(FUTURE,), budget=(BUDGET,))

    assert trade_lines(full, 1, NAMES) == [
        "  Week 10 trade with Rival Manager, graded on weeks 11 to 14.",
        (
            "    You got 30.00 points in your lineup from it, and Rival Manager got 16.00 in "
            "theirs from the players you gave up: +14.00 to you."
        ),
        (
            "    Since the trade, wherever they played, the players you got scored 42.00 and the "
            "ones you gave up or released 40.00."
        ),
        HEADER,
        "    You got",
        player_row(FLEX),
        "    You gave up",
        player_row(TAD),
        "    To make room you released Hurt Runner (RB), who scored 0.00 since.",
        "    You also got Rival Manager's 2027 round 2 pick, not valued here.",
        "    You sent $10 of waiver budget to Rival Manager.",
    ]


def test_an_ungraded_trade_lists_its_players_without_figures() -> None:
    assert trade_lines(trade(FLEX, weeks=()), 1, NAMES) == [
        (
            "  Week 10 trade with Rival Manager. No week has finished since, so there is nothing "
            "to grade."
        ),
        HEADER,
        "    You got",
        player_row(FLEX),
    ]


def test_a_trade_with_players_going_out_only() -> None:
    assert trade_lines(trade(TAD), 1, NAMES)[3:] == [
        HEADER,
        "    You gave up",
        player_row(TAD),
    ]


def test_a_trade_of_picks_alone_has_no_table() -> None:
    assert trade_lines(trade(picks=(FUTURE,)), 1, NAMES) == [
        "  Week 10 trade with Rival Manager, graded on weeks 11 to 14.",
        "    You got 0.00 points in your lineup from it, and gave up no player: level.",
        "    You also got Rival Manager's 2027 round 2 pick, not valued here.",
    ]


def summary(**fields: object) -> TradesSummary:
    values: dict[str, object] = {
        "trades": 2,
        "graded": 2,
        "got_started": 54.0,
        "gave_started": 44.0,
        "got_since": 308.0,
        "gave_since": 68.0,
        "ahead": 1,
        "behind": 1,
        "level": 0,
    }
    return TradesSummary(**(values | fields))  # type: ignore[arg-type]


def test_a_leagues_trades_in_a_sentence_or_two() -> None:
    assert summary_line(summary()) == (
        "Your team made 2 trades. The players you got scored 54.00 points in your lineup, and "
        "the players you gave up 44.00 in the lineups of the teams that got them: +10.00 to "
        "you. By that measure you came out ahead in 1 and behind in 1."
    )
    assert summary_line(summary(trades=1, graded=1, ahead=1, behind=0)) == (
        "Your team made 1 trade. The players you got scored 54.00 points in your lineup, and "
        "the players you gave up 44.00 in the lineups of the teams that got them: +10.00 to "
        "you."
    )
    assert summary_line(
        summary(trades=3, graded=2, got_started=44.0, ahead=0, behind=0, level=2)
    ) == (
        "Your team made 3 trades. 2 of them have a finished week since. The players you got "
        "scored 44.00 points in your lineup, and the players you gave up 44.00 in the lineups "
        "of the teams that got them, which is level. By that measure you came out level in 2."
    )
    assert summary_line(summary(trades=1, graded=0)) == (
        "Your team made 1 trade. No week has finished since, so there is nothing to grade."
    )
    assert summary_line(summary(trades=1, graded=0), out_after=4) == (
        "Your team made 1 trade. Your team was out of the league after week 4, so there is "
        "nothing to grade them on."
    )


def entry(**settings: int) -> LeagueLineup:
    lineup = TeamLineup("Synthetic Squad", 8, 5, 1, (), (), (), ())
    return LeagueLineup(league("QB", "RB", "WR", **settings), lineup)


def test_the_whole_report() -> None:
    mine = TeamTrades(entry(), 1, (trade(FLEX, TAD),), NAMES, summary(trades=1, graded=1))
    none = TeamTrades(entry(), 1, skipped=NO_TRADES)
    report = TradesReview(2026, list(range(1, 15)), [mine, none])

    text = render_text(report)

    assert text.startswith(
        "Review of your teams' trades in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Your team made 1 trade. The players you got scored 54.00 points"
    )
    assert "\n\n  Week 10 trade with Rival Manager, graded on weeks 11 to 14.\n" in text
    assert "\n\nSynthetic League (2026): Synthetic Squad\n  Sleeper lists no trade" in text
    assert text.endswith(
        "\n".join(NOTES)
        + "\nPlayer statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )
    assert KEEPER_NOTE not in text


def test_a_team_the_league_put_out_says_so() -> None:
    mine = TeamTrades(
        entry(), 1, (trade(FLEX, TAD),), NAMES, summary(trades=1, graded=1), out_after=11
    )

    text = render_text(TradesReview(2026, list(range(1, 15)), [mine]))

    assert (
        "\n  Sleeper shows your team without players from week 12 on, so nothing after week 11 "
        "is graded.\n\n  Week 10 trade"
    ) in text


def test_a_keeper_league_gets_its_note() -> None:
    mine = TeamTrades(entry(type=1), 1, (trade(FLEX, TAD),), NAMES, summary(trades=1, graded=1))

    text = render_text(TradesReview(2026, [1], [mine]))

    assert text.count(f"\n\n  {KEEPER_NOTE}\n") == 1


def test_a_team_without_a_league_entry_shows_only_why() -> None:
    skipped = TeamTrades(LeagueLineup(league("QB"), None), skipped="You have no team here.")

    text = render_text(TradesReview(2026, [1], [skipped]))

    assert "Synthetic League (2026)\n  You have no team here.\n" in text
