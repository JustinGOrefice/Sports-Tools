import { useSyncExternalStore } from "react";

// The app's pages live after the # in the address, so the service only ever serves one
// file and a reload or a home-screen launch lands on the same page. A week other than
// this one rides along as "?week=14", after the page: "#/leagues/8001/waivers?week=14".

export type BetsTab = "log" | "bankroll" | "year";

export type LeagueTab = "lineup" | "matchup" | "waivers" | "playoffs";

/** The reviews that look at a whole season, beside the lineups. */
export const ROSTER_TABS = ["draft", "trades", "waivers"] as const;
export type RosterTab = (typeof ROSTER_TABS)[number];
export type ReviewTab = "lineups" | RosterTab;

export type Route =
  | { page: "dashboard"; week?: number }
  | { page: "alerts"; week?: number }
  | { page: "league"; leagueId: string; tab: LeagueTab; week?: number }
  | { page: "exposure"; week?: number }
  | { page: "review"; tab: ReviewTab; season?: number; week?: number }
  | { page: "promos" }
  | { page: "smart-bets" }
  | { page: "bets"; tab: BetsTab; year?: number }
  | { page: "backtest" }
  | { page: "settings" }
  | { page: "unknown" };

const FIRST_WEEK = 1;
const LAST_WEEK = 18;

/** The parts of an address's path, or null when one is not a well-formed escape. */
function decode(path: string): string[] | null {
  try {
    return path
      .split("/")
      .filter((part) => part !== "")
      .map((part) => decodeURIComponent(part));
  } catch {
    // decodeURIComponent throws on a stray %, as in "#/leagues/100%". The address stays
    // after a reload, so a throw here would leave the app blank for good.
    return null;
  }
}

/** The week an address asks for. Anything but a whole week of the season is ignored. */
function weekIn(query: string): number | undefined {
  const text = new URLSearchParams(query).get("week");
  if (text === null || !/^\d{1,2}$/.test(text)) return undefined;
  const week = Number(text);
  return week >= FIRST_WEEK && week <= LAST_WEEK ? week : undefined;
}

/** The season an address asks for: four digits, or nothing. */
function seasonIn(query: string): number | undefined {
  const text = new URLSearchParams(query).get("season");
  return text !== null && /^\d{4}$/.test(text) ? Number(text) : undefined;
}

/** The review's tabs: only the lineups are reviewed a week at a time. */
function review(parts: string[], query: string, week: number | undefined): Route {
  const [, second] = parts;
  const season = seasonIn(query);
  if (parts.length === 1) return { page: "review", tab: "lineups", season, week };
  const tab = ROSTER_TABS.find((name) => name === second);
  if (parts.length === 2 && tab !== undefined) return { page: "review", tab, season };
  return { page: "unknown" };
}

function bets(parts: string[]): Route {
  const [, second, third] = parts;
  if (parts.length === 1) return { page: "bets", tab: "log" };
  if (second === "bankroll" && parts.length === 2) return { page: "bets", tab: "bankroll" };
  if (second === "year") {
    if (parts.length === 2) return { page: "bets", tab: "year" };
    if (parts.length === 3 && third !== undefined && /^\d{4}$/.test(third)) {
      return { page: "bets", tab: "year", year: Number(third) };
    }
  }
  return { page: "unknown" };
}

// A Map, so that a name every object has, such as "constructor", is not taken for a page.
const PLAIN = new Map<string, Route>([
  ["promos", { page: "promos" }],
  ["smart-bets", { page: "smart-bets" }],
  ["backtest", { page: "backtest" }],
  ["settings", { page: "settings" }],
]);

export function parse(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#/, "").split("?", 2);
  const parts = decode(path);
  if (parts === null) return { page: "unknown" };
  const [first, second, third] = parts;
  const week = weekIn(query);
  if (first === undefined) return { page: "dashboard", week };
  if (first === "leagues" && second !== undefined) {
    if (parts.length === 2) return { page: "league", leagueId: second, tab: "lineup", week };
    if (
      parts.length === 3 &&
      (third === "matchup" || third === "waivers" || third === "playoffs")
    ) {
      return { page: "league", leagueId: second, tab: third, week };
    }
    return { page: "unknown" };
  }
  if (first === "alerts" || first === "exposure") {
    return parts.length === 1 ? { page: first, week } : { page: "unknown" };
  }
  if (first === "bets") return bets(parts);
  if (first === "review") return review(parts, query, week);
  return (parts.length === 1 ? PLAIN.get(first) : undefined) ?? { page: "unknown" };
}

function withWeek(week: number | undefined): string {
  return week === undefined ? "" : `?week=${String(week)}`;
}

function withSeason(season: number | undefined): string {
  return season === undefined ? "" : `?season=${String(season)}`;
}

export const links = {
  dashboard: (week?: number) => `#/${withWeek(week)}`,
  alerts: (week?: number) => `#/alerts${withWeek(week)}`,
  lineup: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}${withWeek(week)}`,
  waivers: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}/waivers${withWeek(week)}`,
  matchup: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}/matchup${withWeek(week)}`,
  // The playoffs are always from this week. A week chosen on another tab rides along, so
  // going back to that tab keeps it.
  playoffs: (leagueId: string, week?: number) =>
    `#/leagues/${encodeURIComponent(leagueId)}/playoffs${withWeek(week)}`,
  exposure: (week?: number) => `#/exposure${withWeek(week)}`,
  // The latest season, every finished week of it, when neither is given.
  review: (season?: number, week?: number) => {
    const query = new URLSearchParams();
    if (season !== undefined) query.set("season", String(season));
    if (week !== undefined) query.set("week", String(week));
    const text = query.toString();
    return text === "" ? "#/review" : `#/review?${text}`;
  },
  reviewDraft: (season?: number) => `#/review/draft${withSeason(season)}`,
  reviewTrades: (season?: number) => `#/review/trades${withSeason(season)}`,
  reviewWaivers: (season?: number) => `#/review/waivers${withSeason(season)}`,
  promos: "#/promos",
  smartBets: "#/smart-bets",
  bets: "#/bets",
  bankroll: "#/bets/bankroll",
  year: (year?: number) => (year === undefined ? "#/bets/year" : `#/bets/year/${String(year)}`),
  backtest: "#/backtest",
  settings: "#/settings",
};

/** Go to another page of the app, as following a link does. */
export function go(link: string): void {
  window.location.hash = link;
}

function subscribe(changed: () => void): () => void {
  window.addEventListener("hashchange", changed);
  return () => {
    window.removeEventListener("hashchange", changed);
  };
}

/** The address after the #, which changes as links are followed. */
export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}
