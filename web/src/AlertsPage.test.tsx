import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { alertsPage, overview } from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";

const ALERTS = "/api/alerts";
const LEAGUE = "800000000000000001";

/** The card an alert's message is on. */
function cardOf(message: string): HTMLElement {
  const card = screen.getByText(message).closest("li");
  if (card === null) throw new Error(`${message} is on a card`);
  return card;
}

describe("the alerts page", () => {
  it("shows what needs fixing in each league in the service's words", async () => {
    const asked = serve({ "/api/overview": overview, [ALERTS]: alertsPage });
    open(links.dashboard());
    await screen.findByRole("heading", { name: "Your leagues" });

    follow(links.alerts());

    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeTruthy();
    expect(asked).toEqual(["/api/overview", ALERTS]);
    expect(screen.getByRole("link", { name: "Alerts" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText("Lineup alerts for week 15 of 2026: 2 to look at")).toBeTruthy();

    const league = screen.getByRole("heading", { name: "Synthetic League", level: 2 });
    expect(within(league).getByRole("link").getAttribute("href")).toBe(`#/leagues/${LEAGUE}`);
    expect(screen.getByText("Synthetic Squad")).toBeTruthy();

    const empty = cardOf("Nobody starts here.");
    expect(empty.className).toBe("card alert");
    expect(within(empty).getByText("FLEX")).toBeTruthy();
    expect(
      within(empty).getByText("You could start: Tad Ender (TE, DET), Last Man (WR, DAL)."),
    ).toBeTruthy();
    const questionable = cardOf(
      "Flex Option is listed Questionable: check that he is active before kickoff. His game " +
        "kicks off Sun Dec 20, 1:00 PM EST.",
    );
    expect(questionable.className).toBe("card warning");
    expect(
      within(questionable).getByText("If he sits, you could start: Last Man (WR, DAL)."),
    ).toBeTruthy();

    expect(screen.getByRole("heading", { name: "Commissioner Only", level: 2 })).toBeTruthy();
    expect(screen.getByText("You have no team in this league.")).toBeTruthy();
    expect(screen.getByText(/^Injury statuses come from Sleeper's player list/)).toBeTruthy();
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
  });

  it("says when nothing needs fixing", async () => {
    const [team] = alertsPage.teams;
    if (team === undefined) throw new Error("the fixture has a team");
    const nothing =
      "Nothing to fix: every starter whose game is still to come has a game and no injury " +
      "listed.";
    serve({
      [ALERTS]: {
        ...alertsPage,
        heading: "Lineup alerts for week 15 of 2026: none",
        teams: [{ ...team, alerts: [], remark: nothing }],
      },
    });

    open(links.alerts());

    expect(await screen.findByText(nothing)).toBeTruthy();
    expect(screen.queryByRole("listitem")).toBeNull();
  });

  it("asks for the week in the address, and keeps it on the way to the leagues", async () => {
    const asked = serve({ [`${ALERTS}?week=16`]: { ...alertsPage, week: 16 } });

    open(links.alerts(16));

    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeTruthy();
    await screen.findByText("Nobody starts here.");
    expect(asked).toEqual([`${ALERTS}?week=16`]);
    expect(screen.getByRole("combobox")).toHaveProperty("value", "16");
    expect(screen.getByRole("link", { name: "Leagues" }).getAttribute("href")).toBe("#/?week=16");
    expect(screen.getByRole("link", { name: "Alerts" }).getAttribute("href")).toBe(
      "#/alerts?week=16",
    );
    expect(screen.getByRole("link", { name: "Synthetic League" }).getAttribute("href")).toBe(
      `#/leagues/${LEAGUE}?week=16`,
    );

    fireEvent.change(screen.getByRole("combobox"), { target: { value: "15" } });

    expect(window.location.hash).toBe("#/alerts");
  });

  it("reads Sleeper again when asked", async () => {
    const asked = serve({ [ALERTS]: alertsPage, [`${ALERTS}?refresh=true`]: alertsPage });
    open(links.alerts());
    await screen.findByText("Nobody starts here.");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    await screen.findByRole("button", { name: "Refresh from Sleeper" });
    expect(asked).toEqual([ALERTS, `${ALERTS}?refresh=true`]);
  });

  it("says why there is nothing to show, with the way back to this week", async () => {
    serve({
      [`${ALERTS}?week=18`]: new Refusal(
        404,
        "The schedule has no regular-season games in week 18 of 2026.",
      ),
    });

    open(links.alerts(18));

    expect(
      await screen.findByText("The schedule has no regular-season games in week 18 of 2026."),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Show this week" }).getAttribute("href")).toBe(
      "#/alerts",
    );
  });
});
