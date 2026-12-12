// Reads from the service. Every address is under /api on the app's own origin.

import type { ReviewLink } from "./types";

export class ApiError extends Error {
  readonly status: number;
  /** Where to look back instead, when the week asked for is over. */
  readonly review: ReviewLink | null;

  constructor(status: number, message: string, review: ReviewLink | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.review = review;
  }
}

const UNREACHABLE =
  "The service cannot be reached. Start it with `uv run sports-tools serve` and try again.";

/** What goes after the ? in an address. A value that is undefined is left out. */
export type Params = Record<string, string | number | boolean | undefined>;

/** An address with its query. The path may carry a query already, which is kept. */
export function address(path: string, params: Params = {}): string {
  const [base = "", existing = ""] = path.split("?", 2);
  const query = new URLSearchParams(existing);
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined) query.set(name, String(value));
  }
  const text = query.toString();
  return text === "" ? base : `${base}?${text}`;
}

function isReviewLink(value: unknown): value is ReviewLink {
  return (
    typeof value === "object" &&
    value !== null &&
    "season" in value &&
    typeof value.season === "number" &&
    "week" in value &&
    (value.week === null || typeof value.week === "number") &&
    "text" in value &&
    typeof value.text === "string"
  );
}

/** The error the service answered with, in its words. */
async function refusal(response: Response): Promise<ApiError> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      if (typeof body.detail === "string") {
        const review = "review" in body && isReviewLink(body.review) ? body.review : null;
        return new ApiError(response.status, body.detail, review);
      }
    }
  } catch {
    // Not JSON: fall through to the status.
  }
  const message = `The service answered with an error (HTTP ${String(response.status)}).`;
  return new ApiError(response.status, message);
}

async function ask<T>(to: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(to, init);
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) throw await refusal(response);
  return (await response.json()) as T;
}

/**
 * Fetch a report. `refresh: true` in the params asks the service to read the leagues
 * from Sleeper again, and `week` asks for another week.
 */
export function get<T>(path: string, params: Params = {}): Promise<T> {
  return ask<T>(address(path, params), { headers: { Accept: "application/json" } });
}

/**
 * Ask the service to do something: read prices, which spends credits of The Odds API, or
 * run the backtest. The service refuses a POST without this header, and a page on another
 * site cannot send it, so no other website can set one off through this browser.
 */
export function post<T>(path: string): Promise<T> {
  return ask<T>(path, {
    method: "POST",
    headers: { Accept: "application/json", "X-Sports-Tools": "1" },
  });
}

export const paths = {
  overview: "/api/overview",
  alerts: "/api/alerts",
  settings: "/api/settings",
  notice: "/api/notice",
  lineup: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/lineup`,
  waivers: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/waivers`,
  matchup: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/matchup`,
  playoffs: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/playoffs`,
  exposure: "/api/exposure",
  review: "/api/review",
  reviewDraft: "/api/review/draft",
  reviewTrades: "/api/review/trades",
  reviewWaivers: "/api/review/waivers",
  promos: "/api/promos",
  promoPrices: "/api/promos/prices",
  smartBets: "/api/smart-bets",
  smartBetPrices: "/api/smart-bets/prices",
  bets: "/api/bets",
  bankroll: "/api/bets/bankroll",
  summary: "/api/bets/summary",
  backtest: "/api/backtest",
  backtestRun: "/api/backtest/run",
};
