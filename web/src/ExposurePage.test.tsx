import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { exposurePage, overview } from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";

const EXPOSURE = "/api/exposure";

describe("the exposure page", () => {
  it("shows what rides on each game in the service's words", async () => {
    const asked = serve({ "/api/overview": overview, [EXPOSURE]: exposurePage });
    open(links.dashboard());
    await screen.findByRole("heading", { name: "Your leagues" });

    follow(links.exposure());

    expect(await screen.findByRole("heading", { name: "Exposure" })).toBeTruthy();
    expect(asked).toEqual(["/api/overview", EXPOSURE]);
    expect(screen.getByRole("link", { name: "Exposure" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText(/^Exposure in week 15 of 2026: what rides on each game/)).toBeTruthy();
    expect(screen.getByText("Open bets: 2, with $30.00 of your own money on them.")).toBeTruthy();

    const game = screen.getByRole("heading", { name: "DAL at KC, Sun Dec 20, 1:00 PM EST" });
    const card = game.parentElement;
    if (card === null) throw new Error("the game has a card");
    expect(within(card).getByText("For you: 37.5 points to come")).toBeTruthy();
    expect(
      within(card).getByText(
        "Quinn Backer (QB, KC): 19.5 in Synthetic League and 18.0 in Second League",
      ),
    ).toBeTruthy();
    expect(within(card).getByText("#1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "BUF at MIA, on now" })).toBeTruthy();

    for (const title of [
      "Games still to finish",
      "Players in more than one lineup or bet",
      "Open bets on no game above",
      "Leagues left out",
    ]) {
      expect(screen.getByRole("heading", { name: title, level: 2 })).toBeTruthy();
    }
    expect(screen.getByText("Commissioner Only: You have no team in this league.")).toBeTruthy();
    expect(screen.getByText(/nflverse \(CC BY 4.0\)/)).toBeTruthy();
  });

  it("asks for the week in the address, and keeps it on the way to the leagues", async () => {
    const asked = serve({ [`${EXPOSURE}?week=16`]: { ...exposurePage, week: 16 } });

    open(links.exposure(16));

    expect(await screen.findByRole("heading", { name: "Exposure" })).toBeTruthy();
    await screen.findByText("Games still to finish");
    expect(asked).toEqual([`${EXPOSURE}?week=16`]);
    expect(screen.getByRole("combobox")).toHaveProperty("value", "16");
    expect(screen.getByRole("link", { name: "Leagues" }).getAttribute("href")).toBe("#/?week=16");
    expect(screen.getByRole("link", { name: "Exposure" }).getAttribute("href")).toBe(
      "#/exposure?week=16",
    );

    fireEvent.change(screen.getByRole("combobox"), { target: { value: "15" } });

    expect(window.location.hash).toBe("#/exposure");
  });

  it("reads Sleeper again when asked", async () => {
    const asked = serve({ [EXPOSURE]: exposurePage, [`${EXPOSURE}?refresh=true`]: exposurePage });
    open(links.exposure());
    await screen.findByText("Games still to finish");

    fireEvent.click(screen.getByRole("button", { name: "Refresh from Sleeper" }));

    await screen.findByRole("button", { name: "Refresh from Sleeper" });
    expect(asked).toEqual([EXPOSURE, `${EXPOSURE}?refresh=true`]);
  });

  it("says why there is nothing to show, with the way back to this week", async () => {
    serve({
      [`${EXPOSURE}?week=18`]: new Refusal(
        404,
        "The schedule has no regular-season games in week 18 of 2026.",
      ),
    });

    open(links.exposure(18));

    expect(
      await screen.findByText("The schedule has no regular-season games in week 18 of 2026."),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Show this week" }).getAttribute("href")).toBe(
      "#/exposure",
    );
  });
});
