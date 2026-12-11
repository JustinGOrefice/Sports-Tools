import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { settings } from "./fixtures";
import { useInstall } from "./install";
import { SettingsPage } from "./SettingsPage";
import { serve } from "./testing";

// The browser's part is played here. install.test.ts covers the real thing.
vi.mock("./install", () => ({ useInstall: vi.fn() }));

function browser(state: { canInstall: boolean; installed: boolean }) {
  const install = vi.fn(() => Promise.resolve());
  vi.mocked(useInstall).mockReturnValue({ ...state, install });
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

  it("gives the steps even when the service cannot be reached", async () => {
    browser({ canInstall: false, installed: false });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    render(<SettingsPage />);

    expect(screen.getByText(/tap Share, then Add to Home Screen/)).toBeTruthy();
    expect((await screen.findByRole("alert")).textContent).toContain("cannot be reached");
  });
});
