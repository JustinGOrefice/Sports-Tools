import { describe as group, expect, it } from "vitest";

import { player } from "./fixtures";
import { describe, details, plural, points, signed } from "./format";

group("format", () => {
  it("shows points to one decimal place", () => {
    expect(points(12.34)).toBe("12.3");
    expect(signed(5.55)).toBe("+5.5");
    expect(signed(0)).toBe("+0.0");
    expect(signed(-2)).toBe("-2.0");
  });

  it("puts a player's position, team and game on one line", () => {
    expect(details(player("A", { position: "QB", team: "KC", game: "DAL" }))).toBe("QB · KC · vs DAL");
    expect(details(player("B", { position: "RB", team: "DAL", game: "@KC" }))).toBe("RB · DAL · @KC");
    expect(details(player("C", { position: "TE", team: "SEA", game: "bye" }))).toBe("TE · SEA · bye");
    expect(details(player("D", { position: null, team: null, game: "" }))).toBe("");
  });

  it("names a player as the reports do", () => {
    expect(describe(player("Tad Ender", { position: "TE", team: "DET" }))).toBe("Tad Ender (TE, DET)");
    expect(describe(player("Free Agent", { position: "WR", team: null }))).toBe("Free Agent (WR)");
    expect(describe(player("Unknown player 999", { position: null, team: null }))).toBe(
      "Unknown player 999",
    );
  });

  it("counts in the singular and the plural", () => {
    expect(plural(1, "change", "changes")).toBe("1 change");
    expect(plural(2, "change", "changes")).toBe("2 changes");
  });
});
