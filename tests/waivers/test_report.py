from sports_tools.sleeper.lineup import LeagueLineup
from sports_tools.sleeper.models import League
from sports_tools.waivers.report import (
    KEEPER_NOTE,
    NO_MOVE,
    TeamWaivers,
    WaiverReport,
    describe_bid,
    describe_move,
    html_section,
    render_text,
    verdict,
    weeks_label,
)
from sports_tools.waivers.targets import WaiverAdvice, WeekOutlooks, find_targets
from tests.fakes import league_json
from tests.lineup.builders import BEFORE, player, team_lineup

LEAGUE = League.model_validate(league_json())
DYNASTY = League.model_validate(league_json(settings={"type": 2}))

FOOTER = (
    "A target's points are the expected points the move adds to your best lineup over the "
    "weeks shown. Each target is judged alone, against your roster as it is now.\n"
    "The percentage is the probability that the move adds points. A move within 5 percentage "
    "points of 50% is left out, so no move is a normal result.\n"
    "These figures are estimates. `sports-tools backtest` checks the projections behind them "
    "against past seasons, but not the waiver percentages or the bids.\n"
    "A dropped player's worth as cover for an injury is not counted, so look at the drop "
    "before you make it.\n"
    "A bid is a rule of thumb from the size of the gain. It knows nothing about how your "
    "league bids.\n"
    "The projections are slow to notice a change in a player's role, which is often why a "
    "player is being added. Check the news on the most-added players.\n"
    "Trending adds: Sleeper.\n"
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."
)

STARTER, SCRUB = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
LINEUP = team_lineup([("QB", player("Passer", "QB", 27.0)), ("WR", STARTER)], [SCRUB])


def advise(
    *free: tuple[str, float | None],
    open_spots: int = 0,
    trending: dict[str, int] | None = None,
    budget_left: int | None = None,
) -> WaiverAdvice:
    """The advice for a team with one receiver slot, given free-agent receivers by name."""
    outlooks = [player("Passer", "QB", 27.0), STARTER, SCRUB]
    outlooks += [player(name, "WR", points, team="MIA") for name, points in free]
    return find_targets(
        LINEUP,
        [name for name, _ in free],
        [WeekOutlooks(15, {item.player_id: item for item in outlooks})],
        BEFORE,
        open_spots=open_spots,
        trending=trending,
        budget_left=budget_left,
    )


def report(advice: WaiverAdvice | None, league: League = LEAGUE) -> WaiverReport:
    entry = LeagueLineup(league, LINEUP if advice else None)
    return WaiverReport(2026, 15, [TeamWaivers(entry, advice)])


def test_the_weeks_a_report_covers() -> None:
    assert weeks_label([15]) == "week 15"
    assert weeks_label([15, 17]) == "weeks 15 to 17"


def test_a_move_is_described_with_its_drop() -> None:
    with_drop = advise(("Wire", 15.0)).targets[0]
    without = advise(("Wire", 15.0), open_spots=1).targets[0]

    assert describe_move(with_drop) == "Add Wire (WR, MIA), drop Scrub (WR, KC)"
    assert describe_move(without) == "Add Wire (WR, MIA)"
    assert verdict(with_drop) == "+7.0 points, 84% to add points"


def test_a_bid_is_described_against_the_budget_left() -> None:
    target = advise(("Wire", 15.0), budget_left=63).targets[0]
    spent = advise(("Wire", 15.0), budget_left=0).targets[0]
    no_budget = advise(("Wire", 15.0)).targets[0]

    assert describe_bid(target, 63) == "Suggested bid: $32 of the $63 you have left."
    assert describe_bid(spent, 0) == "Suggested bid: $0, because your budget is spent."
    assert describe_bid(no_budget, None) is None


def test_the_text_report_ranks_the_targets_and_lists_the_trending_players() -> None:
    advice = advise(
        ("Wire", 15.0),
        ("Depth", 6.0),
        ("Unknown", None),
        budget_left=63,
        trending={"Wire": 2600, "Depth": 900, "Unknown": 700},
    )

    assert render_text(report(advice)) == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Waiver targets for week 15\n"
        "    1. Add Wire (WR, MIA), drop Scrub (WR, KC): +7.0 points, 84% to add points\n"
        "         - Suggested bid: $32 of the $63 you have left.\n"
        "         - Week 15: starts at WR for a projected 15.0 points, and Starter leaves "
        "your lineup (+7.0).\n"
        "         - Dropping Scrub costs your lineup nothing in these weeks.\n"
        "         - Trending on Sleeper: added 2,600 times in the last 24 hours.\n"
        "  Most added on Sleeper and free in this league\n"
        "    Depth (WR, MIA): 900 adds in the last 24 hours. The projections do not rate him "
        "among the best pickups for your team.\n"
        "    Unknown (WR, MIA): 700 adds in the last 24 hours. He has no projection.\n"
        "\n"
        f"{FOOTER}"
    )


def test_the_text_report_says_when_there_is_no_move() -> None:
    assert render_text(report(advise(("Depth", 6.0)))) == (
        f"Synthetic League (2026), week 15: Synthetic Squad\n  {NO_MOVE}\n\n{FOOTER}"
    )
    assert NO_MOVE == "No move this week: nobody available clearly beats your bench."


def test_the_text_report_for_a_league_without_a_team() -> None:
    assert render_text(report(None)) == (
        f"Synthetic League (2026), week 15\n  You have no team in this league.\n\n{FOOTER}"
    )


def test_a_keeper_league_s_targets_carry_a_warning() -> None:
    with_targets = render_text(report(advise(("Wire", 15.0)), DYNASTY))
    without = render_text(report(advise(("Depth", 6.0)), DYNASTY))
    redraft = render_text(report(advise(("Wire", 15.0))))

    assert f"  {KEEPER_NOTE}\n" in with_targets
    assert KEEPER_NOTE not in without
    assert KEEPER_NOTE not in redraft


def test_the_html_section_shows_each_target_as_a_card() -> None:
    advice = advise(
        ("Wire", 15.0),
        ("Tom & Jerry", 12.0),
        ("Depth", 6.0),
        budget_left=63,
        trending={"Wire": 2600, "Depth": 900},
    )

    section = html_section(LEAGUE, advice)

    assert section.startswith("<h3>Waiver targets for week 15</h3>\n")
    assert '<span class="slot">Add 1</span><span class="name">Wire ' in section
    assert '<span class="figures">+7.0 points · <strong>84%</strong></span>' in section
    assert "<li>Drop Scrub (WR, KC).</li>" in section
    assert "<li>Suggested bid: $32 of the $63 you have left.</li>" in section
    # Names are escaped, and a target who is not trending carries no tag.
    assert '<span class="slot">Add 2</span><span class="name">Tom &amp; Jerry ' in section
    assert section.count('<span class="tag new">Trending</span>') == 1
    assert "<h3>Most added on Sleeper and free in this league</h3>" in section
    assert '<span class="slot">Trending</span><span class="name">Depth ' in section
    assert "<li>900 adds in the last 24 hours. The projections do not rate him" in section
    assert KEEPER_NOTE not in section


def test_the_html_section_escapes_a_near_certain_chance() -> None:
    section = html_section(LEAGUE, advise(("Wire", 60.0)))

    assert "<strong>&gt;99%</strong>" in section


def test_the_html_section_without_a_drop_or_a_budget() -> None:
    section = html_section(LEAGUE, advise(("Wire", 15.0), open_spots=1))

    assert "<li>Drop " not in section
    assert "Suggested bid" not in section
    assert "<li>You have an open roster spot, so nobody has to be dropped.</li>" in section
    assert "Most added on Sleeper" not in section


def test_the_html_section_says_when_there_is_no_move() -> None:
    section = html_section(DYNASTY, advise(("Depth", 6.0)))

    assert section == f"<h3>Waiver targets for week 15</h3>\n<p>{NO_MOVE}</p>"


def test_the_html_section_warns_about_a_keeper_league() -> None:
    section = html_section(DYNASTY, advise(("Wire", 15.0)))

    assert f'<p class="soft">{KEEPER_NOTE}</p>' in section
