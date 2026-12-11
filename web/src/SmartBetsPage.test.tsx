import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { smartBetsRead, smartBetsUnread } from "./fixtures";
import { links } from "./router";
import { headersSent, open, Refusal, serve } from "./testing";

const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";

describe("the smart bets page", () => {
  it("opens without reading a price, and with the line on betting within your means", async () => {
    const asked = serve({
      "/api/smart-bets": smartBetsUnread,
      "POST /api/smart-bets/prices": smartBetsRead,
    });

    open(links.smartBets);

    expect(await screen.findByRole("heading", { name: "Smart bets" })).toBeTruthy();
    expect(screen.getByText("No prices have been read yet.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Smart bets" }).getAttribute("aria-current")).toBe("page");
    // Only a press of the button reads prices: opening the page spends nothing.
    expect(asked).toEqual(["/api/smart-bets"]);
  });

  it("reads prices when the button is pressed, and lists the bets in the service's words", async () => {
    const asked = serve({
      "/api/smart-bets": smartBetsUnread,
      "POST /api/smart-bets/prices": smartBetsRead,
    });
    open(links.smartBets);

    fireEvent.click(await screen.findByRole("button", { name: "Read prices (1 credit)" }));

    expect(
      await screen.findByRole("heading", { name: "Smart bets at Thu Dec 17, 7:00 AM EST" }),
    ).toBeTruthy();
    expect(asked).toEqual(["/api/smart-bets", "POST /api/smart-bets/prices"]);
    expect(headersSent()[0]).toEqual({ Accept: "application/json" });
    expect(headersSent()[1]).toEqual({ Accept: "application/json", "X-Sports-Tools": "1" });
    expect(screen.getByText(/^1 price at FanDuel and DraftKings beats the fair price/)).toBeTruthy();
    expect(screen.getByText(/^Stakes are 25% of the Kelly amount/)).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: "1. Dallas Cowboys +3.5 -105 at DraftKings" }),
    ).toBeTruthy();
    expect(screen.getByText("Estimated edge: 5.2%, or $5.20 for each $100 staked.")).toBeTruthy();
    expect(screen.getByText("Stake: $6.20, which is 25% of the Kelly amount.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("keeps the list and says why when a read fails", async () => {
    serve({
      "/api/smart-bets": smartBetsRead,
      "POST /api/smart-bets/prices": new Refusal(502, "The Odds API could not be reached."),
    });
    open(links.smartBets);

    fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));

    expect((await screen.findByRole("alert")).textContent).toBe("The Odds API could not be reached.");
    expect(screen.getByRole("heading", { name: "1. Dallas Cowboys +3.5 -105 at DraftKings" })).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("shows the service's own words when it cannot answer", async () => {
    serve({ "/api/smart-bets": new Refusal(403, "The betting pages are off on this address.") });

    open(links.smartBets);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The betting pages are off on this address.",
    );
  });
});
