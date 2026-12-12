import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { overview, reviewPage } from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";

const REVIEW = "/api/review";

/** The text of each row of a table, its header first. */
function rows(table: HTMLElement): string[][] {
  return within(table)
    .getAllByRole("row")
    .map((row) => Array.from(row.children, (cell) => cell.textContent));
}

/** The picker with this label. */
function picker(name: string): HTMLElement {
  return screen.getByRole("combobox", { name });
}

/** The text of each option a picker offers. */
function options(picker: HTMLElement): string[] {
  return within(picker)
    .getAllByRole("option")
    .map((option) => option.textContent);
}

describe("the review page", () => {
  it("grades the lineups of the latest season in the service's words", async () => {
    const asked = serve({ "/api/overview": overview, [REVIEW]: reviewPage });
    open(links.dashboard());
    await screen.findByRole("heading", { name: "Your leagues" });

    follow(links.review());

    expect(await screen.findByRole("heading", { name: "Review", level: 1 })).toBeTruthy();
    expect(asked).toEqual(["/api/overview", REVIEW]);
    expect(screen.getByRole("link", { name: "Review" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText("Review of the lineups you set in weeks 1 to 14 of 2026")).toBeTruthy();
    expect(
      screen.getByText("Projections: the baseline, an average of each player's recent games."),
    ).toBeTruthy();

    expect(options(picker("Season"))).toEqual(["2026", "2025"]);
    expect(picker("Season")).toHaveProperty("value", "2026");
    expect(options(picker("Week"))).toEqual([
      "Every finished week",
      ...reviewPage.finished.map(String),
    ]);
    expect(picker("Week")).toHaveProperty("value", "");

    const league = screen.getByRole("heading", { name: "Synthetic League", level: 2 });
    const section = league.parentElement;
    if (section === null) throw new Error("the league has a section");
    expect(within(section).getByText("Synthetic Squad · 8-5-1 · 2026")).toBeTruthy();
    expect(within(section).getByText("2 weeks reviewed, from week 5 to week 13.")).toBeTruthy();
    // Where the tool's difference comes from is listed under the line that leads into it.
    const lead = within(section).getByText(/That difference is made of:$/).closest("p");
    expect(lead?.nextElementSibling?.tagName).toBe("UL");
    expect(lead?.nextElementSibling?.textContent).toBe(
      "+8.50 from 1 call between two players who both played.",
    );
    expect(rows(within(section).getByRole("table", { name: "Week by week in Synthetic League" })))
      .toEqual([
        ["Week", "Yours", "Best", "On bench", "Tool", "Tool - yours", "Result"],
        ["5", "59.00", "71.60", "12.60", "67.50", "+8.50", "Lost 59.00 to 60.00"],
        ["13", "67.42", "67.42", "0.00", "67.42", "+0.00", "Won 67.42 to 50.00"],
      ]);
    const five = within(section).getByRole("heading", { name: "Week 5", level: 3 }).parentElement;
    if (five === null) throw new Error("week 5 has a card");
    expect(within(five).getByText("The tool would have started")).toBeTruthy();
    expect(
      within(five).getByText(
        "Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It stated 55%.",
      ),
    ).toBeTruthy();
    expect(
      within(section).getByText(
        "Week 13: you set the best lineup there was, and the tool would have set the same one.",
      ),
    ).toBeTruthy();

    const other = screen.getByRole("heading", { name: "Commissioner Only", level: 2 }).parentElement;
    if (other === null) throw new Error("the other league has a section");
    expect(within(other).getByText("You have no team in this league.")).toBeTruthy();
    expect(within(other).queryByRole("table")).toBeNull();
    // The note that one season is too few calls to judge by, with the command as code.
    expect(screen.getByText("sports-tools backtest").tagName).toBe("CODE");
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Show the latest season" })).toBeNull();
  });

  it("asks for the season and the week in the address", async () => {
    const asked = serve({
      [`${REVIEW}?season=2025&week=5`]: {
        ...reviewPage,
        season: 2025,
        week: 5,
        title: "Review of the lineup you set in week 5 of 2025",
      },
    });

    open(links.review(2025, 5));

    expect(await screen.findByText("Review of the lineup you set in week 5 of 2025")).toBeTruthy();
    expect(asked).toEqual([`${REVIEW}?season=2025&week=5`]);
    expect(picker("Season")).toHaveProperty("value", "2025");
    expect(picker("Week")).toHaveProperty("value", "5");
  });

  it("goes to the week or the season picked", async () => {
    serve({
      [`${REVIEW}?season=2025`]: { ...reviewPage, season: 2025 },
      [`${REVIEW}?season=2025&week=13`]: { ...reviewPage, season: 2025, week: 13 },
    });
    open(links.review(2025));
    await screen.findByText("Review of the lineups you set in weeks 1 to 14 of 2026");

    // A week keeps the season it is in.
    fireEvent.change(picker("Week"), { target: { value: "13" } });
    expect(window.location.hash).toBe("#/review?season=2025&week=13");
    await waitFor(() => {
      expect(picker("Week")).toHaveProperty("value", "13");
    });
    fireEvent.change(picker("Week"), { target: { value: "" } });
    expect(window.location.hash).toBe("#/review?season=2025");
    await waitFor(() => {
      expect(picker("Week")).toHaveProperty("value", "");
    });

    // The latest season is the page's own address, and a week does not carry to another.
    window.location.hash = links.review(2025, 13);
    await waitFor(() => {
      expect(picker("Week")).toHaveProperty("value", "13");
    });
    fireEvent.change(picker("Season"), { target: { value: "2026" } });
    expect(window.location.hash).toBe("#/review");
  });

  it("says why nothing is reviewed, and offers no week when none is finished", async () => {
    serve({
      [REVIEW]: {
        ...reviewPage,
        finished: [],
        title: "",
        teams: [],
        message: "No week of 2026 is finished yet, so there is nothing to review.",
      },
    });

    open(links.review());

    expect(
      await screen.findByText("No week of 2026 is finished yet, so there is nothing to review."),
    ).toBeTruthy();
    expect(picker("Season")).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "Week" })).toBeNull();
    expect(screen.queryByText(/^Projections:/)).toBeNull();
  });

  it("reads Sleeper again when asked", async () => {
    const asked = serve({ [REVIEW]: reviewPage, [`${REVIEW}?refresh=true`]: reviewPage });
    open(links.review());
    await screen.findByText("Review of the lineups you set in weeks 1 to 14 of 2026");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    await screen.findByRole("button", { name: "Refresh from Sleeper" });
    expect(asked).toEqual([REVIEW, `${REVIEW}?refresh=true`]);
  });

  it("says why a season cannot be reviewed, with the way back to the latest", async () => {
    serve({
      [`${REVIEW}?season=2019`]: new Refusal(404, "Test Manager has no NFL leagues in 2019."),
    });

    open(links.review(2019));

    expect(await screen.findByText("Test Manager has no NFL leagues in 2019.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Show the latest season" }).getAttribute("href")).toBe(
      "#/review",
    );
  });
});
