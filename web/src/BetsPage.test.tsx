import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  bankrollPage,
  betsPage,
  noBankrollPage,
  noBetsPage,
  summaryPage,
} from "./fixtures";
import { links } from "./router";
import { follow, open, Refusal, serve } from "./testing";

const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";

function titles(): (string | null)[] {
  const section = screen.getByRole("heading", { name: "Bets" }).closest("section");
  if (section === null) throw new Error("the bets have a section");
  return within(section)
    .getAllByRole("heading", { level: 3 })
    .map((heading) => heading.textContent);
}

describe("the bet log", () => {
  it("shows the results, the open line and every bet, newest first", async () => {
    const asked = serve({ "/api/bets": betsPage });

    open(links.bets);

    expect(await screen.findByRole("heading", { name: "Bet log: 3 bets" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets"]);
    expect(screen.getByRole("heading", { name: "Results" })).toBeTruthy();
    expect(screen.getByText("Staked $30.00, returned $34.50, profit $4.50")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Closing-line value" })).toBeTruthy();
    expect(screen.getByText("1 bet is open, with $10.00 at stake.")).toBeTruthy();
    expect(titles()).toEqual([
      "3. Dallas Cowboys +3.5 -105 at DraftKings",
      "2. Over 44.5 -110 at FanDuel",
      "1. Green Bay Packers moneyline +130 at FanDuel",
    ]);
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Log" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Bets" }).getAttribute("aria-current")).toBe("page");
  });

  it("can show only the bets that are open", async () => {
    serve({ "/api/bets": betsPage });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    expect(titles()).toEqual(["3. Dallas Cowboys +3.5 -105 at DraftKings"]);
    expect(screen.getByRole("button", { name: "Open" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "All" }));

    expect(titles()).toHaveLength(3);
  });

  it("says when no bet is open", async () => {
    serve({ "/api/bets": { ...betsPage, bets: betsPage.bets.filter((bet) => !bet.open) } });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });

    fireEvent.click(screen.getByRole("button", { name: "Open" }));

    expect(screen.getByText("No open bets.")).toBeTruthy();
  });

  it("says in the service's words when there is no log yet", async () => {
    serve({ "/api/bets": noBetsPage });

    open(links.bets);

    const notice = await screen.findByText(/^There is no bet log yet\./);
    // The command it names is shown as code, without the backticks.
    expect(notice.querySelector("code")?.textContent).toBe("sports-tools bets add");
    expect(notice.textContent).toBe("There is no bet log yet. Add your first bet with sports-tools bets add.");
    expect(screen.queryByRole("heading", { name: "Bets" })).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });

  it("shows the service's own words when it cannot answer", async () => {
    serve({ "/api/bets": new Refusal(403, "The betting pages are off on this address.") });

    open(links.bets);

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The betting pages are off on this address.",
    );
  });
});

describe("the bankroll", () => {
  it("shows where the bankroll stands against its limits", async () => {
    const asked = serve({ "/api/bets": betsPage, "/api/bets/bankroll": bankrollPage });
    open(links.bets);
    await screen.findByRole("heading", { name: "Bet log: 3 bets" });

    follow(links.bankroll);

    expect(await screen.findByText("Loss limit: $100.00 a month, $100.00 left")).toBeTruthy();
    expect(asked).toEqual(["/api/bets", "/api/bets/bankroll"]);
    expect(screen.getByRole("heading", { level: 1, name: "Bankroll" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Limits" })).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Bankroll" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Bets" }).getAttribute("aria-current")).toBe("page");
  });

  it("says in the service's words when no rules are set", async () => {
    serve({ "/api/bets/bankroll": noBankrollPage });

    open(links.bankroll);

    expect(await screen.findByText(/^There is no bankroll file yet\./)).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
  });
});

describe("a year's results", () => {
  it("shows the year the service picks when the address names none", async () => {
    const asked = serve({ "/api/bets/summary": summaryPage });

    open(links.year());

    expect(await screen.findByRole("heading", { name: "Betting results for 2026" })).toBeTruthy();
    expect(asked).toEqual(["/api/bets/summary"]);
    expect(screen.getByText("Made-up figures for your own records, not tax advice.")).toBeTruthy();
    expect(screen.getByLabelText("Year")).toHaveProperty("value", "2026");
    expect(screen.getByRole("heading", { name: "By book" })).toBeTruthy();
    expect(screen.getByText("2 bets, net -$7.00")).toBeTruthy();
    expect(screen.getByText("1 bet is still open and is not counted.")).toBeTruthy();
    expect(screen.getByText(HELPLINE)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Year" }).getAttribute("aria-current")).toBe("page");
  });

  it("asks for the year that is picked", async () => {
    const asked = serve({
      "/api/bets/summary": summaryPage,
      "/api/bets/summary?year=2025": {
        ...summaryPage,
        year: 2025,
        title: ["Betting results for 2025"],
      },
    });
    open(links.year());

    fireEvent.change(await screen.findByLabelText("Year"), { target: { value: "2025" } });

    expect(await screen.findByRole("heading", { name: "Betting results for 2025" })).toBeTruthy();
    expect(window.location.hash).toBe("#/bets/year/2025");
    expect(asked).toEqual(["/api/bets/summary", "/api/bets/summary?year=2025"]);
    expect(screen.getByLabelText("Year")).toHaveProperty("value", "2025");
  });

  it("lists the year shown even when the log holds no bet from it", async () => {
    serve({
      "/api/bets/summary?year=2024": { ...summaryPage, year: 2024, title: [], sections: [] },
    });

    open(links.year(2024));

    const picker = await screen.findByLabelText("Year");
    expect(within(picker).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "2024",
      "2025",
      "2026",
    ]);
    expect(screen.getByRole("heading", { level: 1, name: "The year's results" })).toBeTruthy();
  });

  it("offers the way back from a year the service cannot show", async () => {
    serve({ "/api/bets/summary?year=1999": new Refusal(404, "The log holds no bets from 1999.") });

    open(links.year(1999));

    expect((await screen.findByRole("alert")).textContent).toBe("The log holds no bets from 1999.");
    expect(screen.getByRole("link", { name: "Show this year" }).getAttribute("href")).toBe(
      "#/bets/year",
    );
  });
});
