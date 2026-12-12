// Reads from the service. Every address is under /api on the app's own origin.

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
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

async function detail(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      if (typeof body.detail === "string") return body.detail;
    }
  } catch {
    // Not JSON: fall through to the status.
  }
  return `The service answered with an error (HTTP ${String(response.status)}).`;
}

async function ask<T>(to: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(to, init);
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) throw new ApiError(response.status, await detail(response));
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
