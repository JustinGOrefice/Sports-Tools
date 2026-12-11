import { describe, expect, it } from "vitest";

import { links, parse } from "./router";

describe("parse", () => {
  it.each(["", "#", "#/"])("reads %j as the dashboard", (hash) => {
    expect(parse(hash)).toEqual({ page: "dashboard" });
  });

  it("reads a league's lineup and its waivers", () => {
    expect(parse("#/leagues/8001")).toEqual({ page: "league", leagueId: "8001", tab: "lineup" });
    expect(parse("#/leagues/8001/waivers")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "waivers",
    });
  });

  it("reads the settings page", () => {
    expect(parse("#/settings")).toEqual({ page: "settings" });
  });

  it.each(["#/leagues", "#/leagues/8001/trades", "#/settings/more", "#/bets"])(
    "does not know %j",
    (hash) => {
      expect(parse(hash)).toEqual({ page: "unknown" });
    },
  );

  // decodeURIComponent throws on these, and a throw while drawing would blank the app.
  it.each(["#/leagues/100%", "#/leagues/%E0", "#/%", "#/leagues/8001/%zz"])(
    "does not know %j, which is not a well-formed address",
    (hash) => {
      expect(parse(hash)).toEqual({ page: "unknown" });
    },
  );

  it("reads back the links it gives, whatever the league's id holds", () => {
    expect(parse(links.lineup("a/b c"))).toEqual({ page: "league", leagueId: "a/b c", tab: "lineup" });
    expect(parse(links.waivers("8001"))).toEqual({ page: "league", leagueId: "8001", tab: "waivers" });
    expect(parse(links.dashboard)).toEqual({ page: "dashboard" });
    expect(parse(links.settings)).toEqual({ page: "settings" });
  });
});
