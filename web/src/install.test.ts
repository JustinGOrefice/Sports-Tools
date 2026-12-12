import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { install, offersInstall, standalone, useInstall } from "./install";

/** The browser's offer to install, as Chrome sends it. */
function offer(): Event & { prompt: ReturnType<typeof vi.fn> } {
  return Object.assign(new Event("beforeinstallprompt", { cancelable: true }), {
    prompt: vi.fn(() => Promise.resolve()),
  });
}

describe("standalone", () => {
  it("is false in a browser tab", () => {
    expect(standalone()).toBe(false);
  });

  it("is true when the app has a window of its own", () => {
    const matchMedia = vi.fn((query: string) => ({ matches: query === "(display-mode: standalone)" }));
    vi.stubGlobal("matchMedia", matchMedia);

    expect(standalone()).toBe(true);
    expect(matchMedia).toHaveBeenCalledWith("(display-mode: standalone)");

    vi.unstubAllGlobals();
  });

  it("is true when Safari opened the app from the home screen", () => {
    Object.defineProperty(navigator, "standalone", { value: true, configurable: true });

    expect(standalone()).toBe(true);

    Reflect.deleteProperty(navigator, "standalone");
    expect(standalone()).toBe(false);
  });
});

describe("offersInstall", () => {
  it("is false in a browser that has no offer to make", () => {
    expect(offersInstall()).toBe(false);
  });

  it("is true in a browser that offers installs, as Chrome does", () => {
    Object.defineProperty(window, "onbeforeinstallprompt", { value: null, configurable: true });

    expect(offersInstall()).toBe(true);
    const { result } = renderHook(() => useInstall());
    expect(result.current.offers).toBe(true);

    Reflect.deleteProperty(window, "onbeforeinstallprompt");
    expect(offersInstall()).toBe(false);
  });
});

// These follow one browser from its offer to the app being installed, in order: the
// offer is kept by the module, as it has to be in the app.
describe("useInstall", () => {
  it("starts with nothing to offer", async () => {
    const { result } = renderHook(() => useInstall());

    expect(result.current.canInstall).toBe(false);
    expect(result.current.offered).toBe(false);
    expect(result.current.installed).toBe(false);
    await expect(install()).resolves.toBeUndefined();
  });

  it("keeps the browser's offer, and stops the browser's own banner", () => {
    const { result } = renderHook(() => useInstall());
    const event = offer();

    act(() => {
      window.dispatchEvent(event);
    });

    expect(event.defaultPrevented).toBe(true);
    expect(result.current.canInstall).toBe(true);
    expect(result.current.offered).toBe(true);
    expect(result.current.installed).toBe(false);
    expect(event.prompt).not.toHaveBeenCalled();
  });

  it("shows the browser's prompt once when asked, and the offer is then spent", async () => {
    const { result } = renderHook(() => useInstall());
    const event = offer();
    act(() => {
      window.dispatchEvent(event);
    });

    await act(async () => {
      await result.current.install();
    });

    expect(event.prompt).toHaveBeenCalledTimes(1);
    expect(result.current.canInstall).toBe(false);
    // The prompt was turned down: nothing is installed, and an offer did come.
    expect(result.current.installed).toBe(false);
    expect(result.current.offered).toBe(true);

    await act(async () => {
      await result.current.install();
    });
    expect(event.prompt).toHaveBeenCalledTimes(1);
  });

  it("knows when the app has been installed", () => {
    const { result } = renderHook(() => useInstall());
    act(() => {
      window.dispatchEvent(offer());
    });

    act(() => {
      window.dispatchEvent(new Event("appinstalled"));
    });

    expect(result.current.installed).toBe(true);
    expect(result.current.canInstall).toBe(false);
  });
});
