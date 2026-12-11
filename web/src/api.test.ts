import { describe, expect, it, vi } from "vitest";

import { ApiError, get, paths } from "./api";

function answer(body: unknown, status = 200): Response {
  return new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
}

describe("get", () => {
  it("reads a report from the app's own origin", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ week: 15 }));

    await expect(get(paths.overview)).resolves.toEqual({ week: 15 });

    expect(fetch).toHaveBeenCalledWith("/api/overview", { headers: { Accept: "application/json" } });
  });

  it("asks for Sleeper to be read again on a refresh", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({}));

    await get(paths.lineup("8001"), true);

    expect(fetch.mock.calls[0]?.[0]).toBe("/api/leagues/8001/lineup?refresh=true");
  });

  it("gives the service's own words for an error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer({ detail: "No Sleeper username is set." }, 503));

    const error = await get(paths.overview).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 503, message: "No Sleeper username is set." });
  });

  it.each([
    ["not JSON", "Bad Gateway"],
    ["JSON without a detail", { error: "x" }],
    ["a detail that is not text", { detail: [{ msg: "x" }] }],
    ["JSON that is not an object", null],
  ])("falls back to the status for an error that is %s", async (_, body) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(answer(body, 502));

    await expect(get(paths.overview)).rejects.toThrow("The service answered with an error (HTTP 502).");
  });

  it("says how to start the service when it cannot be reached", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    const error = await get(paths.settings).catch((caught: unknown) => caught);

    expect(error).toMatchObject({ status: 0 });
    expect((error as ApiError).message).toContain("uv run sports-tools serve");
  });
});

describe("paths", () => {
  it("escapes a league's id", () => {
    expect(paths.waivers("a/b")).toBe("/api/leagues/a%2Fb/waivers");
  });
});
