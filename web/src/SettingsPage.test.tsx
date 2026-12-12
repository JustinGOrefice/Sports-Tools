import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { settings } from "./fixtures";
import { useInstall } from "./install";
import { SettingsPage } from "./SettingsPage";
import { serve } from "./testing";

// The browser's part is played here. install.test.ts covers the real thing.
vi.mock("./install", () => ({ useInstall: vi.fn() }));

/** A browser in some state. One that `offers` installs is Chrome, Edge or Android's. */
function browser(state: {
  canInstall: boolean;
  installed: boolean;
  offers?: boolean;
  offered?: boolean;
}) {
  const install = vi.fn(() => Promise.resolve());
  vi.mocked(useInstall).mockReturnValue({ offers: true, offered: false, ...state, install });
  return install;
}

describe("installing from the settings page", () => {
  it("offers a button when the browser can install the app", async () => {
    const install = browser({ canInstall: true, installed: false });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    fireEvent.click(screen.getByRole("button", { name: "Install on this device" }));
    expect(install).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/Add to Home Screen/)).toBeNull();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("says so when the app is installed", async () => {
    browser({ canInstall: false, installed: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(screen.getByText("Installed on this device.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("says why there is no button when the browser has not offered to install", async () => {
    browser({ canInstall: false, installed: false, offers: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/^This browser has not offered to install the app/).textContent).toContain(
      "It does not once the app is installed on this device, so look for Sports Tools among your apps.",
    );
    // The steps follow, with the browser's own ways to install.
    expect(screen.getByText(/install icon at the right of the address bar/).textContent).toContain(
      "install entry in its menu under Cast, save, and share. Edge has one in its menu under Apps.",
    );
    expect(screen.queryByText("To put the app on a home screen:")).toBeNull();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("does not claim there was no offer after the prompt was turned down", async () => {
    // The button was pressed and the prompt cancelled: the offer is spent, nothing installed.
    browser({ canInstall: false, installed: false, offers: true, offered: true });
    serve({ "/api/settings": settings });

    render(<SettingsPage />);

    expect(screen.getByText("To put the app on a home screen:")).toBeTruthy();
    expect(screen.queryByText(/has not offered/)).toBeNull();
    expect(screen.getByText(/install icon at the right of the address bar/)).toBeTruthy();
    expect(await screen.findByText("test_manager")).toBeTruthy();
  });

  it("gives the steps even when the service cannot be reached", async () => {
    // Safari, say: it makes no offer, so there is no reason to give for the missing button.
    browser({ canInstall: false, installed: false, offers: false });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    render(<SettingsPage />);

    expect(screen.getByText("To put the app on a home screen:")).toBeTruthy();
    expect(screen.getByText(/tap Share, then Add to Home Screen/)).toBeTruthy();
    expect(screen.queryByText(/has not offered/)).toBeNull();
    expect((await screen.findByRole("alert")).textContent).toContain("cannot be reached");
  });
});
