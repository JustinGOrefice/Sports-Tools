import { describe, expect, it } from "vitest";

import { links, parse } from "./router";

describe("parse", () => {
  it.each(["", "#", "#/"])("reads %j as the dashboard", (hash) => {
    expect(parse(hash)).toEqual({ page: "dashboard" });
  });

  it("reads a league's lineup, its matchup, its waivers and its playoffs", () => {
    expect(parse("#/leagues/8001")).toEqual({ page: "league", leagueId: "8001", tab: "lineup" });
    expect(parse("#/leagues/8001/matchup")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "matchup",
    });
    expect(parse("#/leagues/8001/waivers")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "waivers",
    });
    expect(parse("#/leagues/8001/playoffs")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "playoffs",
    });
  });

  it("reads the alerts page, with the week it asks for", () => {
    expect(parse("#/alerts")).toEqual({ page: "alerts" });
    expect(parse("#/alerts?week=16")).toEqual({ page: "alerts", week: 16 });
    expect(parse("#/alerts?week=0")).toEqual({ page: "alerts" });
  });

  it("reads the exposure page, with the week it asks for", () => {
    expect(parse("#/exposure")).toEqual({ page: "exposure" });
    expect(parse("#/exposure?week=16")).toEqual({ page: "exposure", week: 16 });
    expect(parse("#/exposure?week=19")).toEqual({ page: "exposure" });
  });

  it("reads the pages that stand alone", () => {
    expect(parse("#/settings")).toEqual({ page: "settings" });
    expect(parse("#/promos")).toEqual({ page: "promos" });
    expect(parse("#/smart-bets")).toEqual({ page: "smart-bets" });
    expect(parse("#/backtest")).toEqual({ page: "backtest" });
  });

  it("reads the review of the lineups, with the season and the week it asks for", () => {
    expect(parse("#/review")).toEqual({ page: "review", tab: "lineups" });
    expect(parse("#/review?season=2025")).toEqual({ page: "review", tab: "lineups", season: 2025 });
    expect(parse("#/review?week=8")).toEqual({ page: "review", tab: "lineups", week: 8 });
    expect(parse("#/review?season=2025&week=8")).toEqual({
      page: "review",
      tab: "lineups",
      season: 2025,
      week: 8,
    });
  });

  it("reads the review of the draft, the trades and the waivers, with a season but no week", () => {
    expect(parse("#/review/draft")).toEqual({ page: "review", tab: "draft" });
    expect(parse("#/review/trades?season=2025")).toEqual({
      page: "review",
      tab: "trades",
      season: 2025,
    });
    expect(parse("#/review/waivers?season=2025&week=8")).toEqual({
      page: "review",
      tab: "waivers",
      season: 2025,
    });
  });

  it.each(["25", "02025", "20x5", "", "next", "2025.0"])("ignores a season of %j", (season) => {
    expect(parse(`#/review?season=${season}`)).toEqual({ page: "review", tab: "lineups" });
    expect(parse(`#/review/draft?season=${season}`)).toEqual({ page: "review", tab: "draft" });
  });

  it("reads the bet log, the bankroll and a year's results", () => {
    expect(parse("#/bets")).toEqual({ page: "bets", tab: "log" });
    expect(parse("#/bets/bankroll")).toEqual({ page: "bets", tab: "bankroll" });
    expect(parse("#/bets/year")).toEqual({ page: "bets", tab: "year" });
    expect(parse("#/bets/year/2026")).toEqual({ page: "bets", tab: "year", year: 2026 });
  });

  it("reads the week an address asks for", () => {
    expect(parse("#/?week=14")).toEqual({ page: "dashboard", week: 14 });
    expect(parse("#?week=1")).toEqual({ page: "dashboard", week: 1 });
    expect(parse("#/leagues/8001?week=18")).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "lineup",
      week: 18,
    });
    expect(parse("#/leagues/123/waivers?week=14")).toEqual({
      page: "league",
      leagueId: "123",
      tab: "waivers",
      week: 14,
    });
  });

  it.each(["0", "19", "-3", "1.5", "14x", "", "two", "014", "1e1"])(
    "ignores a week of %j",
    (week) => {
      expect(parse(`#/?week=${week}`).page).toBe("dashboard");
      expect(parse(`#/?week=${week}`)).toHaveProperty("week", undefined);
      expect(parse(`#/leagues/8001?week=${week}`)).toHaveProperty("week", undefined);
    },
  );

  it("ignores a week on a page that has none", () => {
    expect(parse("#/settings?week=14")).toEqual({ page: "settings" });
    expect(parse("#/bets?week=14")).toEqual({ page: "bets", tab: "log" });
  });

  it.each([
    "#/leagues",
    "#/leagues/8001/trades",
    "#/leagues/8001/matchup/more",
    "#/leagues/8001/playoffs/2026",
    "#/exposure/more",
    "#/alerts/more",
    "#/settings/more",
    "#/trades",
    "#/promos/more",
    "#/bets/more",
    "#/bets/bankroll/more",
    "#/bets/year/26",
    "#/bets/year/next",
    "#/bets/year/2026/more",
    "#/review/2025",
    "#/review/lineups",
    "#/review/draft/2025",
    "#/review/playoffs",
    "#/constructor",
  ])("does not know %j", (hash) => {
    expect(parse(hash)).toEqual({ page: "unknown" });
  });

  // decodeURIComponent throws on these, and a throw while drawing would blank the app.
  it.each(["#/leagues/100%", "#/leagues/%E0", "#/%", "#/leagues/8001/%zz", "#/%?week=14"])(
    "does not know %j, which is not a well-formed address",
    (hash) => {
      expect(parse(hash)).toEqual({ page: "unknown" });
    },
  );

  it("reads back the links it gives, whatever the league's id holds", () => {
    expect(parse(links.lineup("a/b c"))).toEqual({ page: "league", leagueId: "a/b c", tab: "lineup" });
    expect(parse(links.lineup("a?b", 3))).toEqual({
      page: "league",
      leagueId: "a?b",
      tab: "lineup",
      week: 3,
    });
    expect(parse(links.waivers("8001"))).toEqual({ page: "league", leagueId: "8001", tab: "waivers" });
    expect(parse(links.matchup("a/b c", 16))).toEqual({
      page: "league",
      leagueId: "a/b c",
      tab: "matchup",
      week: 16,
    });
    expect(parse(links.playoffs("8001", 14))).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "playoffs",
      week: 14,
    });
    expect(parse(links.waivers("8001", 14))).toEqual({
      page: "league",
      leagueId: "8001",
      tab: "waivers",
      week: 14,
    });
    expect(parse(links.dashboard())).toEqual({ page: "dashboard" });
    expect(parse(links.dashboard(14))).toEqual({ page: "dashboard", week: 14 });
    expect(parse(links.exposure())).toEqual({ page: "exposure" });
    expect(parse(links.exposure(16))).toEqual({ page: "exposure", week: 16 });
    expect(parse(links.alerts())).toEqual({ page: "alerts" });
    expect(parse(links.alerts(16))).toEqual({ page: "alerts", week: 16 });
    expect(parse(links.settings)).toEqual({ page: "settings" });
    expect(parse(links.promos)).toEqual({ page: "promos" });
    expect(parse(links.smartBets)).toEqual({ page: "smart-bets" });
    expect(parse(links.bets)).toEqual({ page: "bets", tab: "log" });
    expect(parse(links.bankroll)).toEqual({ page: "bets", tab: "bankroll" });
    expect(parse(links.year())).toEqual({ page: "bets", tab: "year" });
    expect(parse(links.year(2025))).toEqual({ page: "bets", tab: "year", year: 2025 });
    expect(parse(links.backtest)).toEqual({ page: "backtest" });
    expect(parse(links.review())).toEqual({ page: "review", tab: "lineups" });
    expect(parse(links.review(2025, 8))).toEqual({
      page: "review",
      tab: "lineups",
      season: 2025,
      week: 8,
    });
    expect(parse(links.reviewDraft())).toEqual({ page: "review", tab: "draft" });
    expect(parse(links.reviewTrades(2025))).toEqual({ page: "review", tab: "trades", season: 2025 });
    expect(parse(links.reviewWaivers())).toEqual({ page: "review", tab: "waivers" });
  });
});

describe("links", () => {
  it("carry a week only when one is chosen", () => {
    expect(links.dashboard()).toBe("#/");
    expect(links.dashboard(14)).toBe("#/?week=14");
    expect(links.lineup("123")).toBe("#/leagues/123");
    expect(links.waivers("123", 14)).toBe("#/leagues/123/waivers?week=14");
    expect(links.matchup("123")).toBe("#/leagues/123/matchup");
    expect(links.matchup("123", 14)).toBe("#/leagues/123/matchup?week=14");
    expect(links.playoffs("123")).toBe("#/leagues/123/playoffs");
    expect(links.playoffs("123", 14)).toBe("#/leagues/123/playoffs?week=14");
    expect(links.exposure()).toBe("#/exposure");
    expect(links.exposure(14)).toBe("#/exposure?week=14");
    expect(links.alerts()).toBe("#/alerts");
    expect(links.alerts(14)).toBe("#/alerts?week=14");
    expect(links.review()).toBe("#/review");
    expect(links.review(2025)).toBe("#/review?season=2025");
    expect(links.review(undefined, 8)).toBe("#/review?week=8");
    expect(links.review(2025, 8)).toBe("#/review?season=2025&week=8");
    expect(links.reviewDraft()).toBe("#/review/draft");
    expect(links.reviewTrades(2025)).toBe("#/review/trades?season=2025");
    expect(links.reviewWaivers(2025)).toBe("#/review/waivers?season=2025");
  });
});
