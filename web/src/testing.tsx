// What the tests share: a made-up service to answer the app, and ways to open a page.

import { act, render } from "@testing-library/react";
import { vi } from "vitest";

import { paths } from "./api";
import { App } from "./App";
import { notice } from "./fixtures";

// The headers of the requests the last `serve` recorded.
let sent: (HeadersInit | undefined)[] = [];

/** An answer the service refuses with, in its own words. */
export class Refusal {
  constructor(
    readonly status: number,
    readonly detail: string,
    /** Anything else the service sends with the error, such as a link to a review. */
    readonly extra: Record<string, unknown> = {},
  ) {}
}

/**
 * Answer each address the app asks for from a table, and record what was asked.
 *
 * A read is recorded and answered by its address alone, and anything else with its method
 * in front, as in "POST /api/promos/prices". An address the table lacks answers 404.
 *
 * The notice under every page is asked for once, when the app opens. It is answered from
 * the fixture and left out of the record, so a test lists only what its page asked for.
 * A table that answers the notice itself has it recorded like any other address.
 */
export function serve(answers: Record<string, unknown>): string[] {
  const asked: string[] = [];
  sent = [];
  vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const address = typeof input === "string" ? input : "";
    const method = init?.method ?? "GET";
    const key = method === "GET" ? address : `${method} ${address}`;
    if (key === paths.notice && !(key in answers)) {
      return Promise.resolve(new Response(JSON.stringify(notice)));
    }
    asked.push(key);
    sent.push(init?.headers);
    const body = answers[key];
    if (body === undefined) {
      return Promise.resolve(new Response(JSON.stringify({ detail: "Not found" }), { status: 404 }));
    }
    if (body instanceof Refusal) {
      return Promise.resolve(
        new Response(JSON.stringify({ detail: body.detail, ...body.extra }), {
          status: body.status,
        }),
      );
    }
    return Promise.resolve(new Response(JSON.stringify(body)));
  });
  return asked;
}

/** The headers each recorded request carried, in the order they were made. */
export function headersSent(): (HeadersInit | undefined)[] {
  return sent;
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
