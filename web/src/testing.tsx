// What the tests share: a made-up service to answer the app, and ways to open a page.

import { act, render } from "@testing-library/react";
import { vi } from "vitest";

import { App } from "./App";

/** An answer the service refuses with, in its own words. */
export class Refusal {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {}
}

/**
 * Answer each address the app asks for from a table, and record what was asked.
 *
 * A read is recorded and answered by its address alone, and anything else with its method
 * in front, as in "POST /api/promos/prices". An address the table lacks answers 404.
 */
export function serve(answers: Record<string, unknown>): string[] {
  const asked: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const address = typeof input === "string" ? input : "";
    const method = init?.method ?? "GET";
    const key = method === "GET" ? address : `${method} ${address}`;
    asked.push(key);
    const body = answers[key];
    if (body === undefined) {
      return Promise.resolve(new Response(JSON.stringify({ detail: "Not found" }), { status: 404 }));
    }
    if (body instanceof Refusal) {
      return Promise.resolve(
        new Response(JSON.stringify({ detail: body.detail }), { status: body.status }),
      );
    }
    return Promise.resolve(new Response(JSON.stringify(body)));
  });
  return asked;
}

/** The headers each request carried, in the order they were made. */
export function headersSent(): (HeadersInit | undefined)[] {
  return vi.mocked(globalThis.fetch).mock.calls.map(([, init]) => init?.headers);
}

/** Open the app at an address. */
export function open(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

/** Follow a link to another address of the app. */
export function follow(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}
