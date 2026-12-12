import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  lineupPage,
  matchupPage,
  noMovePage,
  notice,
  overview,
  playoffsPage,
  racePage,
  settings,
  waiversPage,
} from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";

const LEAGUE = "800000000000000001";

describe("the dashboard", () => {
  it("lists every league with a line on its lineup", async () => {
    serve({ "/api/overview": overview });

    open("");

    expect(screen.getByRole("status").textContent).toContain("Loading");
    const league = await screen.findByRole("link", { name: /Synthetic League/ });
    expect(league.getAttribute("href")).toBe(`#/leagues/${LEAGUE}`);
    expect(league.textContent).toContain("Synthetic Squad · 8-5-1");
    expect(league.textContent).toContain("Projected points: 61.0 now, 66.6 with these changes (+5.6).");
    expect(league.textContent).toContain("1 alert");
    expect(league.textContent).toContain("1 change to make");
    expect(league.textContent).toContain("2 coin flips");
    expect(screen.getByText("Test Manager · week 15 of 2026")).toBeTruthy();
    const other = screen.getByRole("link", { name: /Commissioner Only/ });
    expect(other.textContent).toContain("You have no team in this league.");
    expect(other.textContent).not.toContain("Lineup set");
    expect(screen.getByRole("link", { name: "Leagues" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when a lineup needs nothing and when a team has no players", async () => {
    const [team] = overview.teams;
    if (team === undefined) throw new Error("the fixture has a team");
    serve({
      "/api/overview": {
        ...overview,
        teams: [
          {
            ...team,
            summary: "Projected points: 66.6. No changes to make.",
            changes: 0,
            coin_flips: 0,
            alerts: 0,
          },
          {
            ...team,
            league: { ...team.league, league_id: "8003", name: "Empty League", record: null },
            summary: null,
          },
        ],
      },
    });

    open("#/");

    const league = await screen.findByRole("link", { name: /Synthetic League/ });
    expect(league.textContent).toContain("Lineup set");
    expect(league.textContent).not.toContain("coin flip");
    expect(league.textContent).not.toContain("alert");
    const empty = screen.getByRole("link", { name: /Empty League/ });
    expect(empty.textContent).toContain("This team has no players.");
    expect(empty.textContent).toContain("Synthetic Squad");
  });

  it("says when there are no leagues", async () => {
    serve({ "/api/overview": { ...overview, teams: [] } });

    open("");

    expect(await screen.findByText("You have no NFL leagues on Sleeper this season.")).toBeTruthy();
  });

  it("shows the service's own words when it cannot answer", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "No Sleeper username is set." }), { status: 503 }),
    );

    open("");

    expect((await screen.findByRole("alert")).textContent).toBe("No Sleeper username is set.");
  });

  it("reads Sleeper again on a refresh, and keeps the page until the answer comes", async () => {
    const asked = serve({
      "/api/overview": overview,
      "/api/overview?refresh=true": { ...overview, week: 16 },
    });
    open("");
    await screen.findByText("Test Manager · week 15 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    const button = screen.getByRole("button", { name: "Reading Sleeper…" });
    expect(button).toHaveProperty("disabled", true);
    expect(screen.getByText("Test Manager · week 15 of 2026")).toBeTruthy();
    expect(await screen.findByText("Test Manager · week 16 of 2026")).toBeTruthy();
    expect(asked).toEqual(["/api/overview", "/api/overview?refresh=true"]);
    expect(screen.getByRole("button", { name: "Refresh from Sleeper" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("shows why a refresh failed", async () => {
    serve({ "/api/overview": overview });
    open("");
    await screen.findByText("Test Manager · week 15 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Not found");
  });
});

describe("a league's lineup", () => {
  it("shows each call with its confidence, its tags and its reasons", async () => {
    const asked = serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage });

    open(links.lineup(LEAGUE));

    expect(await screen.findByRole("heading", { name: "Synthetic League" })).toBeTruthy();
    expect(asked).toEqual([`/api/leagues/${LEAGUE}/lineup`]);
    expect(screen.getByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(screen.getByText(/^Start Flex Option .* at FLEX/)).toBeTruthy();
    expect(screen.getByText(/Make these in Sleeper/)).toBeTruthy();

    const lineup = screen.getByRole("heading", { name: "Recommended lineup" }).parentElement;
    if (lineup === null) throw new Error("the lineup has a section");
    const [quarterback, flex, early, kicker] = within(lineup)
      .getAllByRole("listitem")
      .filter((item) => item.className.startsWith("card"));
    expect(quarterback?.textContent).toContain("QBQuinn Backer QB · KC · vs DAL");
    expect(quarterback?.textContent).toContain("12.3 ± 5.7 · 83%");
    expect(quarterback?.textContent).toContain("2.7 more than Tad Ender");
    expect(quarterback?.className).toBe("card");
    expect(flex?.className).toBe("card changed");
    expect(flex?.textContent).toContain("Questionable");
    expect(flex?.textContent).toContain("New");
    expect(flex?.textContent).toContain("Coin flip");
    expect(flex?.textContent).toContain("52%");
    expect(early?.textContent).toContain("locked");
    expect(early?.textContent).not.toContain("±");
    expect(kicker?.textContent).toContain("Nobody available");
  });

  it("puts a starter who only changes slot under the change he makes room for", async () => {
    const { lineup } = lineupPage;
    if (lineup === null) throw new Error("the fixture has a lineup");
    const [quarterback, flex] = lineup.calls;
    if (quarterback === undefined || flex === undefined) throw new Error("the fixture has calls");
    const room = "To make room, move Quinn Backer from SUPER_FLEX to QB. He starts either way.";
    const moved = {
      ...lineup,
      changes: [{ text: "Start Flex Option (WR, GB) at SUPER_FLEX (+5.6)", room: [room] }],
      // The quarterback starts either way, so only the player coming in is marked as new.
      calls: [{ ...quarterback, reasons: ["Already in your lineup at SUPER_FLEX."] }, flex],
    };
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: { ...lineupPage, lineup: moved } });

    open(links.lineup(LEAGUE));

    const step = await screen.findByText(room);
    expect(step.className).toBe("soft");
    expect(step.parentElement?.textContent).toContain("Start Flex Option (WR, GB) at SUPER_FLEX");
    const section = screen.getByRole("heading", { name: "Recommended lineup" }).parentElement;
    if (section === null) throw new Error("the lineup has a section");
    const cards = within(section)
      .getAllByRole("listitem")
      .filter((item) => item.className.startsWith("card"));
    expect(cards.map((card) => card.className)).toEqual(["card", "card changed"]);
    expect(cards[0]?.textContent).toContain("Already in your lineup at SUPER_FLEX.");
    expect(cards[0]?.textContent).not.toContain("New");
  });

  it("shows the bench and why each player sits", async () => {
    serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage });

    open(links.lineup(LEAGUE));

    const heading = await screen.findByRole("heading", { name: "Bench" });
    const section = heading.parentElement;
    if (section === null) throw new Error("the bench has a section");
    expect(section.textContent).toContain("48% to outscore Flex Option, a coin flip.");
    expect(section.textContent).toContain("Idle Runner RB · SEA · bye");
    expect(section.textContent).toContain("On a bye.");
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when the user has no team, and when the team has no players", async () => {
    const league = { ...lineupPage.league, team_name: null, record: null };
    serve({
      "/api/leagues/a/lineup": { ...lineupPage, league, lineup: null },
      "/api/leagues/b/lineup": { ...lineupPage, lineup: null },
    });

    open(links.lineup("a"));
    expect(await screen.findByText("You have no team in this league.")).toBeTruthy();
    expect(screen.queryByText("This team has no players.")).toBeNull();

    follow(links.lineup("b"));
    expect(await screen.findByText("This team has no players.")).toBeTruthy();
    expect(screen.queryByText("You have no team in this league.")).toBeNull();
  });

  it("says when the league cannot be found", async () => {
    serve({});

    open(links.lineup("123"));

    expect((await screen.findByRole("alert")).textContent).toBe("Not found");
  });
});

describe("a league's waivers", () => {
  it("ranks the targets, names each drop and credits Sleeper", async () => {
    const asked = serve({
      [`/api/leagues/${LEAGUE}/lineup`]: lineupPage,
      [`/api/leagues/${LEAGUE}/waivers`]: waiversPage,
    });
    open(links.lineup(LEAGUE));
    await screen.findByRole("heading", { name: "Synthetic League" });

    follow(links.waivers(LEAGUE));

    expect(await screen.findByRole("heading", { name: "Waiver targets for weeks 15 to 17" })).toBeTruthy();
    expect(asked).toEqual([`/api/leagues/${LEAGUE}/lineup`, `/api/leagues/${LEAGUE}/waivers`]);
    const first = screen.getByText("Add 1").closest("li");
    expect(first?.textContent).toContain("Wire Wonder WR · DET · vs GB");
    expect(first?.textContent).toContain("+15.0 points · >99%");
    expect(first?.textContent).toContain("Drop Tad Ender (TE, DET).");
    expect(first?.textContent).toContain("Suggested bid: $25 of the $63 you have left.");
    expect(first?.textContent).not.toContain("Trending");
    const second = screen.getByText("Add 2").closest("li");
    expect(second?.textContent).toContain("Trending");
    expect(second?.textContent).not.toContain("Drop ");
    expect(screen.getByText("This is a keeper or dynasty league.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Most added on Sleeper and free in this league" })).toBeTruthy();
    expect(screen.getByText("700 adds in the last 24 hours. He has no projection.")).toBeTruthy();
    expect(screen.getByText("Trending adds: Sleeper.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Waivers" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when no move is worth making", async () => {
    serve({ [`/api/leagues/${LEAGUE}/waivers`]: noMovePage });

    open(links.waivers(LEAGUE));

    expect(
      await screen.findByText("No move this week: nobody available clearly beats your bench."),
    ).toBeTruthy();
    expect(screen.queryByText("Add 1")).toBeNull();
    expect(screen.queryByRole("heading", { name: /Most added/ })).toBeNull();
  });

  it("says when the user has no team", async () => {
    const league = { ...waiversPage.league, team_name: null, record: null };
    serve({ [`/api/leagues/${LEAGUE}/waivers`]: { ...waiversPage, league, waivers: null } });

    open(links.waivers(LEAGUE));

    expect(await screen.findByText("You have no team in this league.")).toBeTruthy();
    expect(screen.getByText("Trending adds: Sleeper.")).toBeTruthy();
  });
});

describe("a league's matchup", () => {
  const MATCHUP = `/api/leagues/${LEAGUE}/matchup`;

  /** The cards in the section under a heading. */
  function cardsUnder(name: string): HTMLElement[] {
    const section = screen.getByRole("heading", { name }).parentElement;
    if (section === null) throw new Error(`${name} has a section`);
    return within(section)
      .getAllByRole("listitem")
      .filter((item) => item.className.startsWith("card"));
  }

  it("gives the chance to win, the changes and both lineups", async () => {
    const asked = serve({ [`/api/leagues/${LEAGUE}/lineup`]: lineupPage, [MATCHUP]: matchupPage });
    open(links.lineup(LEAGUE));
    await screen.findByRole("heading", { name: "Synthetic League" });

    follow(links.matchup(LEAGUE));

    const headline = await screen.findByText(
      "Chance to win: 20% with your lineup as set, 35% with the start/sit changes.",
    );
    expect(headline.tagName).toBe("STRONG");
    expect(asked).toEqual([`/api/leagues/${LEAGUE}/lineup`, MATCHUP]);
    expect(screen.getByRole("link", { name: "Matchup" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText(/^Projected score: 51.3 ± 15.5 as set/)).toBeTruthy();
    expect(screen.getByText(/^Games on now, counted at the points so far/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "The start/sit changes" })).toBeTruthy();
    expect(screen.getByText(/^Start Spare Back \(RB, KC\) at FLEX/)).toBeTruthy();
    expect(screen.getByText(/Make these in Sleeper/)).toBeTruthy();
    expect(screen.getByText(/^No bench player raises the chance to win/)).toBeTruthy();

    const [quarterback, flex, superflex] = cardsUnder("Your starters as set");
    expect(quarterback?.textContent).toContain("QBQuinn Backer QB · KC · vs DAL");
    expect(quarterback?.textContent).toContain("19.6 ± 8.3");
    expect(flex?.textContent).toContain("Out");
    expect(flex?.textContent).toContain("0.0 · ruled out");
    expect(flex?.textContent).not.toContain("±");
    expect(superflex?.textContent).toContain("SUPER_FLEXNobody0.0");
    const [early, late] = cardsUnder("Starters for Rival Squad");
    expect(early?.textContent).toContain("17.4 · scored");
    expect(early?.textContent).not.toContain("±");
    expect(late?.textContent).toContain("11.8 ± 3.5 · 4.2 so far, game on");
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
  });

  it("leaves out the changes when there are none", async () => {
    const { matchup } = matchupPage;
    if (matchup === null) throw new Error("the fixture has a matchup");
    const unchanged = {
      ...matchup,
      headline: ["Chance to win: 20% with your lineup as set."],
      recommended_chance: null,
      recommended_chance_text: "",
      changes: [],
      cautions: [],
    };
    serve({ [MATCHUP]: { ...matchupPage, matchup: unchanged } });

    open(links.matchup(LEAGUE));

    expect(await screen.findByText("Chance to win: 20% with your lineup as set.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "The start/sit changes" })).toBeNull();
    expect(screen.queryByText(/Make these in Sleeper/)).toBeNull();
    expect(screen.getByRole("heading", { name: "A riskier or steadier choice" })).toBeTruthy();
  });

  it("says why there is no chance to win", async () => {
    const skipped = "Sleeper lists no opponent for this team this week.";
    serve({ [MATCHUP]: { ...matchupPage, matchup: null, skipped } });

    open(links.matchup(LEAGUE));

    expect(await screen.findByText(skipped)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Your starters as set" })).toBeNull();
  });

  it("says once that the user has no team", async () => {
    const league = { ...matchupPage.league, team_name: null, record: null };
    const skipped = "You have no team in this league.";
    serve({ [MATCHUP]: { ...matchupPage, league, matchup: null, skipped } });

    open(links.matchup(LEAGUE));

    expect(await screen.findAllByText(skipped)).toHaveLength(1);
  });

  it("keeps the week chosen across the league's tabs", async () => {
    const asked = serve({ [`${MATCHUP}?week=14`]: { ...matchupPage, week: 14 } });

    open(links.matchup(LEAGUE, 14));

    await screen.findByRole("heading", { name: "Synthetic League" });
    expect(asked).toEqual([`${MATCHUP}?week=14`]);
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      links.lineup(LEAGUE, 14),
    );
    expect(screen.getByRole("link", { name: "Waivers" }).getAttribute("href")).toBe(
      links.waivers(LEAGUE, 14),
    );
    expect(screen.getByRole("link", { name: "Playoffs" }).getAttribute("href")).toBe(
      links.playoffs(LEAGUE, 14),
    );
  });
});

describe("a league's playoffs", () => {
  const PLAYOFFS = `/api/leagues/${LEAGUE}/playoffs`;

  it("gives the chance to win the title and each contender's chances", async () => {
    const lineup = `/api/leagues/${LEAGUE}/lineup`;
    const asked = serve({ [lineup]: lineupPage, [PLAYOFFS]: playoffsPage });
    open(links.lineup(LEAGUE));
    await screen.findByRole("heading", { name: "Synthetic League" });

    follow(links.playoffs(LEAGUE));

    const headline = await screen.findByText(
      "Chance to win the title: 18%. Chance to reach the final: 41%.",
    );
    expect(headline.tagName).toBe("STRONG");
    expect(asked).toEqual([lineup, PLAYOFFS]);
    const tab = screen.getByRole("link", { name: "Playoffs" });
    expect(tab.getAttribute("aria-current")).toBe("page");
    expect(screen.getByText(/^Next: round 2, in week 16, against Rival Squad \(56%\)/)).toBeTruthy();
    expect(screen.getByText(/^A round over two weeks goes to the team/)).toBeTruthy();
    expect(screen.getByText(/^Each team that can still win it/)).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team that can still win it/ });
    expect(within(table).getAllByRole("row").map((row) => row.textContent)).toEqual([
      "TeamFinalTitle",
      "Top Seed62%34%",
      "Fourth Team38%19%",
      "Synthetic Squad (you)41%18%",
      "Rival Squad33%16%",
      "Third Team26%13%",
    ]);
    // The chance is always from this week, so there is no week to pick.
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
  });

  it("leaves out the table once the title is won", async () => {
    if (playoffsPage.playoffs === null) throw new Error("the fixture has playoffs");
    const { table } = playoffsPage.playoffs;
    const playoffs = {
      ...playoffsPage.playoffs,
      headline: ["Rival Squad won the title."],
      table: { ...table, rows: [] },
      cautions: [],
    };
    serve({ [PLAYOFFS]: { ...playoffsPage, playoffs } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText("Rival Squad won the title.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(/^Each team that can still win it/)).toBeNull();
  });

  it("gives the chance to make the playoffs before they start", async () => {
    serve({ [PLAYOFFS]: racePage });

    open(links.playoffs(LEAGUE));

    const headline = await screen.findByText(
      "Chance to make the playoffs: 49%. Chance of a first-round bye: 2%.",
    );
    expect(headline.tagName).toBe("STRONG");
    expect(screen.getByText("3 of 8 teams make it, after the games of week 14.")).toBeTruthy();
    const table = screen.getByRole("table", { name: /^Each team's record and points/ });
    const rows = within(table).getAllByRole("row");
    expect(rows.map((row) => row.textContent).slice(0, 2)).toEqual([
      "TeamRecordPointsPlayoffsBye",
      "Top Seed10-31548.90100%90%",
    ]);
    expect(rows).toHaveLength(9);
    // The race comes before the title, which takes in every bracket the race may seed.
    const title = screen.getByText("Chance to win the title: 9%. Chance to reach the final: 21%.");
    expect(table.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByRole("table")).toHaveLength(2);
    expect(screen.getByText(/takes in every bracket the games before then may seed/)).toBeTruthy();
  });

  it("says why there is no chance to make the playoffs", async () => {
    const raceSkipped =
      "Sleeper does not say how many teams make the playoffs, so the chance to make the " +
      "playoffs is left out.";
    serve({ [PLAYOFFS]: { ...playoffsPage, race_skipped: raceSkipped } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText(raceSkipped)).toBeTruthy();
    expect(screen.getByText("Chance to win the title: 18%. Chance to reach the final: 41%.")).toBeTruthy();
  });

  it("says why there is no chance to give", async () => {
    const skipped = "Sleeper has no playoff bracket for this league yet.";
    serve({ [PLAYOFFS]: { ...playoffsPage, playoffs: null, skipped } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findByText(skipped)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says once that the user has no team", async () => {
    const league = { ...playoffsPage.league, team_name: null, record: null };
    const skipped = "You have no team in this league.";
    serve({ [PLAYOFFS]: { ...playoffsPage, league, playoffs: null, skipped } });

    open(links.playoffs(LEAGUE));

    expect(await screen.findAllByText(skipped)).toHaveLength(1);
  });

  it("shows this week's chance, and keeps the week chosen on another tab", async () => {
    const asked = serve({ [PLAYOFFS]: playoffsPage });

    open(links.playoffs(LEAGUE, 14));

    await screen.findByRole("heading", { name: "Synthetic League" });
    expect(asked).toEqual([PLAYOFFS]);
    expect(screen.getByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      links.lineup(LEAGUE, 14),
    );
    expect(screen.getByRole("link", { name: "Matchup" }).getAttribute("href")).toBe(
      links.matchup(LEAGUE, 14),
    );
  });
});

describe("the settings page", () => {
  it("shows what the service was started with, and never a key", async () => {
    serve({ "/api/settings": settings });

    open(links.settings);

    expect(await screen.findByText("test_manager")).toBeTruthy();
    expect(screen.getByText("Not set")).toBeTruthy();
    expect(screen.getByText("0.1.0")).toBeTruthy();
    expect(screen.getByText("Leagues, rosters and trending adds: Sleeper.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Settings" }).getAttribute("aria-current")).toBe("page");
  });

  it("says how to put the app on a home screen when the browser has not offered to", async () => {
    serve({ "/api/settings": settings });

    open(links.settings);

    await screen.findByText("test_manager");
    expect(screen.getByRole("heading", { name: "Install" })).toBeTruthy();
    expect(screen.getByText(/tap Share, then Add to Home Screen/)).toBeTruthy();
    expect(screen.getByText(/Install app or Add to Home screen/)).toBeTruthy();
    expect(screen.getByText(/needs the service on https/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Install on this device" })).toBeNull();
  });

  it("says when the username is missing and the key is set", async () => {
    serve({ "/api/settings": { ...settings, sleeper_username: null, odds_api_key_set: true } });

    open(links.settings);

    expect(await screen.findByText("Set")).toBeTruthy();
    expect(screen.getByText("Not set")).toBeTruthy();
  });
});

describe("an address the app does not know", () => {
  it("offers the way back", () => {
    serve({});

    open("#/trades");

    expect(screen.getByRole("heading", { name: "Page not found" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to your leagues" }).getAttribute("href")).toBe("#/");
  });
});

describe("the week picker", () => {
  it("offers the season's weeks and marks this one", async () => {
    serve({ "/api/overview": overview });

    open("");

    const picker = await screen.findByLabelText("Week");
    expect(picker).toHaveProperty("value", "15");
    const options = within(picker).getAllByRole("option");
    expect(options).toHaveLength(18);
    expect(options.map((option) => option.textContent).slice(13, 16)).toEqual([
      "14",
      "15 (this week)",
      "16",
    ]);
  });

  it("changes the address, asks for that week and keeps it on the way to a league", async () => {
    const asked = serve({
      "/api/overview": overview,
      "/api/overview?week=14": { ...overview, week: 14 },
      [`/api/leagues/${LEAGUE}/lineup?week=14`]: { ...lineupPage, week: 14 },
      [`/api/leagues/${LEAGUE}/waivers?week=14`]: { ...waiversPage, week: 14 },
    });
    open("");

    fireEvent.change(await screen.findByLabelText("Week"), { target: { value: "14" } });

    expect(await screen.findByText("Test Manager · week 14 of 2026")).toBeTruthy();
    expect(window.location.hash).toBe("#/?week=14");
    expect(asked).toEqual(["/api/overview", "/api/overview?week=14"]);
    expect(screen.getByLabelText("Week")).toHaveProperty("value", "14");
    const league = screen.getByRole("link", { name: /Synthetic League/ });
    expect(league.getAttribute("href")).toBe(`#/leagues/${LEAGUE}?week=14`);

    follow(`#/leagues/${LEAGUE}?week=14`);

    expect(await screen.findByText("Synthetic Squad · 8-5-1 · week 14")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Waivers" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}/waivers?week=14`,
    );
    expect(screen.getByRole("link", { name: "Leagues" }).getAttribute("href")).toBe("#/?week=14");
    expect(screen.getByRole("link", { name: "Sports Tools" }).getAttribute("href")).toBe("#/");

    follow(`#/leagues/${LEAGUE}/waivers?week=14`);

    expect(await screen.findByRole("heading", { name: /Waiver targets/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Lineup" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}?week=14`,
    );
    expect(asked.slice(2)).toEqual([
      `/api/leagues/${LEAGUE}/lineup?week=14`,
      `/api/leagues/${LEAGUE}/waivers?week=14`,
    ]);
  });

  it("drops the week from the address when this week is chosen again", async () => {
    serve({
      [`/api/leagues/${LEAGUE}/lineup`]: lineupPage,
      [`/api/leagues/${LEAGUE}/lineup?week=14`]: { ...lineupPage, week: 14 },
    });
    open(`#/leagues/${LEAGUE}?week=14`);

    fireEvent.change(await screen.findByLabelText("Week"), { target: { value: "15" } });

    expect(await screen.findByText("Synthetic Squad · 8-5-1 · week 15")).toBeTruthy();
    expect(window.location.hash).toBe(`#/leagues/${LEAGUE}`);
  });

  it("refreshes the week that is shown", async () => {
    const asked = serve({
      "/api/overview?week=14": { ...overview, week: 14 },
      "/api/overview?week=14&refresh=true": { ...overview, week: 14, user: "Test Manager again" },
    });
    open("#/?week=14");
    await screen.findByText("Test Manager · week 14 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    expect(await screen.findByText("Test Manager again · week 14 of 2026")).toBeTruthy();
    expect(asked).toEqual(["/api/overview?week=14", "/api/overview?week=14&refresh=true"]);
  });

  it("offers the way back to this week from a week the service cannot show", async () => {
    serve({});

    open(`#/leagues/${LEAGUE}/waivers?week=18`);

    expect((await screen.findByRole("alert")).textContent).toBe("Not found");
    expect(screen.getByRole("link", { name: "Show this week" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}/waivers`,
    );
  });

  it("links a week that is over to its review, with the command as code", async () => {
    serve({
      [`/api/leagues/${LEAGUE}/lineup?week=8`]: new Refusal(
        404,
        "Week 8 of 2026 is over. Each lineup is read as it is set now, so only week 15 and " +
          "later can be looked at. `sports-tools review --week 8` grades the lineup you set " +
          "in week 8.",
        { review: { season: 2026, week: 8, text: "Review the lineup you set in week 8" } },
      ),
    });

    open(links.lineup(LEAGUE, 8));

    const refusal = await screen.findByRole("alert");
    expect(refusal.querySelector("code")?.textContent).toBe("sports-tools review --week 8");
    expect(refusal.textContent).toBe(
      "Week 8 of 2026 is over. Each lineup is read as it is set now, so only week 15 and later " +
        "can be looked at. sports-tools review --week 8 grades the lineup you set in week 8.",
    );
    expect(
      screen.getByRole("link", { name: "Review the lineup you set in week 8" }).getAttribute("href"),
    ).toBe("#/review?season=2026&week=8");
    expect(screen.getByRole("link", { name: "Show this week" })).toBeTruthy();
  });

  it("links a season that is over to the review of the whole of it", async () => {
    serve({
      "/api/overview": new Refusal(404, "The 2025 season is over.", {
        review: { season: 2025, week: null, text: "Review the lineups you set in 2025" },
      }),
    });

    open("");

    await screen.findByRole("alert");
    expect(
      screen.getByRole("link", { name: "Review the lineups you set in 2025" }).getAttribute("href"),
    ).toBe("#/review?season=2025");
  });

  it("offers no way back when no week was chosen", async () => {
    serve({});

    open("");

    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: "Show this week" })).toBeNull();
  });
});

describe("the main links", () => {
  it("lead to every page and mark the one that is open", async () => {
    serve({});

    open(links.bankroll);

    const nav = screen.getByRole("navigation", { name: "Main" });
    const found = within(nav)
      .getAllByRole("link")
      .map((link) => [link.textContent, link.getAttribute("href")]);
    expect(found).toEqual([
      ["Leagues", "#/"],
      ["Alerts", "#/alerts"],
      ["Exposure", "#/exposure"],
      ["Promotions", "#/promos"],
      ["Smart bets", "#/smart-bets"],
      ["Bets", "#/bets"],
      ["Review", "#/review"],
      ["Backtest", "#/backtest"],
      ["Settings", "#/settings"],
    ]);
    // The bets page has tabs of its own, and each of them is still the bets page.
    expect(within(nav).getByRole("link", { name: "Bets" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Leagues" }).getAttribute("aria-current")).toBeNull();
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeTruthy();
    });
  });
});

describe("the notice under every page", () => {
  it("is the service's, and stays from one page to the next", async () => {
    const asked = serve({ "/api/overview": overview, "/api/settings": settings });

    open("");

    const footer = await screen.findByRole("contentinfo");
    expect(within(footer).getAllByRole("paragraph").map((line) => line.textContent)).toEqual(
      notice.lines,
    );
    follow(links.settings);
    expect(await screen.findByText("test_manager")).toBeTruthy();
    expect(screen.getByRole("contentinfo").textContent).toContain("1-800-GAMBLER");
    // The harness answers the notice and leaves it out of the record.
    expect(asked).toEqual(["/api/overview", "/api/settings"]);
  });

  it("is asked for once, and is not made up when the service does not answer", async () => {
    const asked = serve({
      "/api/overview": overview,
      "/api/settings": settings,
      "/api/notice": new Refusal(500, "The notice could not be read."),
    });

    open("");
    await screen.findByRole("link", { name: /Synthetic League/ });
    follow(links.settings);
    await screen.findByText("test_manager");

    expect(asked.filter((address) => address === "/api/notice")).toHaveLength(1);
    expect(screen.queryByRole("contentinfo")).toBeNull();
    expect(screen.queryByText(/GAMBLER/)).toBeNull();
  });
});
