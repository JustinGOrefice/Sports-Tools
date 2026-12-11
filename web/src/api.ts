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

/** Fetch a report. `refresh` asks the service to read the leagues from Sleeper again. */
export async function get<T>(path: string, refresh = false): Promise<T> {
  let response: Response;
  try {
    response = await fetch(refresh ? `${path}?refresh=true` : path, {
      headers: { Accept: "application/json" },
    });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) throw new ApiError(response.status, await detail(response));
  return (await response.json()) as T;
}

export const paths = {
  overview: "/api/overview",
  settings: "/api/settings",
  lineup: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/lineup`,
  waivers: (leagueId: string) => `/api/leagues/${encodeURIComponent(leagueId)}/waivers`,
};
