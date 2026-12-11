import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { promosRead, promosUnread } from "./fixtures";
import { links } from "./router";
import { headersSent, open, Refusal, serve } from "./testing";

describe("the promotions page", () => {
  it("opens without reading a price", async () => {
    const asked = serve({ "/api/promos": promosUnread, "POST /api/promos/prices": promosRead });

    open(links.promos);

    expect(await screen.findByRole("heading", { name: "Promotions" })).toBeTruthy();
    expect(screen.getByText("No prices have been read yet.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /^Sunday boost: FanDuel 50% profit boost/ })).toBeTruthy();
    expect(screen.getByText("Limits: odds of -200 or longer")).toBeTruthy();
    expect(screen.getByText(/Each promotion's own terms apply/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Promotions" }).getAttribute("aria-current")).toBe("page");
    // Only a press of the button reads prices: opening the page spends nothing.
    expect(asked).toEqual(["/api/promos"]);
    expect(asked.some((request) => request.startsWith("POST"))).toBe(false);
  });

  it("reads prices when the button is pressed, and shows what they allow", async () => {
    const asked = serve({ "/api/promos": promosUnread, "POST /api/promos/prices": promosRead });
    open(links.promos);

    fireEvent.click(await screen.findByRole("button", { name: "Read prices (20 credits)" }));

    expect(screen.getByRole("button", { name: "Reading prices…" })).toHaveProperty("disabled", true);
    expect(
      await screen.findByRole("heading", { name: "Promotions at Thu Dec 17, 7:00 AM EST" }),
    ).toBeTruthy();
    expect(asked).toEqual(["/api/promos", "POST /api/promos/prices"]);
    expect(headersSent()[1]).toEqual({ Accept: "application/json", "X-Sports-Tools": "1" });
    expect(screen.getByText("Prices read 2 min ago.")).toBeTruthy();
    expect(screen.getByText("Dallas Cowboys moneyline +150 at FanDuel")).toBeTruthy();
    expect(screen.getByText("Fair chance 41.2% from 6 books. Price seen 2 min ago.")).toBeTruthy();
    expect(screen.getByText("Expected value: $4.10")).toBeTruthy();
    expect(screen.getByText("No hedge is worked out for a parlay.")).toBeTruthy();
    expect(screen.getByText("1 promotion has expired and is left out.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read prices again" })).toHaveProperty("disabled", false);
  });

  it("keeps the page and says why when a read fails", async () => {
    const asked = serve({
      "/api/promos": promosRead,
      "POST /api/promos/prices": new Refusal(429, "This month's credits at The Odds API are spent."),
    });
    open(links.promos);

    fireEvent.click(await screen.findByRole("button", { name: "Read prices again" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "This month's credits at The Odds API are spent.",
    );
    expect(screen.getByText("Dallas Cowboys moneyline +150 at FanDuel")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Read prices again" })).toHaveProperty("disabled", false);
    expect(asked).toEqual(["/api/promos", "POST /api/promos/prices"]);
  });

  it("clears the last failure when the next read works", async () => {
    const answers: Record<string, unknown> = {
      "/api/promos": promosUnread,
      "POST /api/promos/prices": new Refusal(502, "The Odds API could not be reached."),
    };
    serve(answers);
    open(links.promos);
    fireEvent.click(await screen.findByRole("button", { name: "Read prices (20 credits)" }));
    await screen.findByRole("alert");

    answers["POST /api/promos/prices"] = promosRead;
    fireEvent.click(screen.getByRole("button", { name: "Read prices (20 credits)" }));

    expect(await screen.findByText("Prices read 2 min ago.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("offers no read when the service says none can be made", async () => {
    const asked = serve({
      "/api/promos": {
        ...promosUnread,
        prices: { read: false, lines: ["No key for The Odds API is set."], can_read: false, credits: 0 },
      },
    });

    open(links.promos);

    expect(await screen.findByText("No key for The Odds API is set.")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Read prices" });
    expect(button).toHaveProperty("disabled", true);
    fireEvent.click(button);
    expect(asked).toEqual(["/api/promos"]);
  });

  it("shows the service's own words when there is no promotions file", async () => {
    serve({ "/api/promos": new Refusal(404, "There is no promotions file at promos.toml.") });

    open(links.promos);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "There is no promotions file at promos.toml.",
    );
    expect(screen.queryByRole("button")).toBeNull();
  });
});
