import { useSyncExternalStore } from "react";

// The app's pages live after the # in the address, so the service only ever serves one
// file and a reload or a home-screen launch lands on the same page.

export type Route =
  | { page: "dashboard" }
  | { page: "league"; leagueId: string; tab: "lineup" | "waivers" }
  | { page: "settings" }
  | { page: "unknown" };

/** The parts of an address after the #, or null when one is not a well-formed escape. */
function decode(hash: string): string[] | null {
  try {
    return hash
      .replace(/^#/, "")
      .split("/")
      .filter((part) => part !== "")
      .map((part) => decodeURIComponent(part));
  } catch {
    // decodeURIComponent throws on a stray %, as in "#/leagues/100%". The address stays
    // after a reload, so a throw here would leave the app blank for good.
    return null;
  }
}

export function parse(hash: string): Route {
  const parts = decode(hash);
  if (parts === null) return { page: "unknown" };
  const [first, second, third] = parts;
  if (first === undefined) return { page: "dashboard" };
  if (first === "settings" && parts.length === 1) return { page: "settings" };
  if (first === "leagues" && second !== undefined) {
    if (parts.length === 2) return { page: "league", leagueId: second, tab: "lineup" };
    if (parts.length === 3 && third === "waivers") {
      return { page: "league", leagueId: second, tab: "waivers" };
    }
  }
  return { page: "unknown" };
}

export const links = {
  dashboard: "#/",
  settings: "#/settings",
  lineup: (leagueId: string) => `#/leagues/${encodeURIComponent(leagueId)}`,
  waivers: (leagueId: string) => `#/leagues/${encodeURIComponent(leagueId)}/waivers`,
};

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
