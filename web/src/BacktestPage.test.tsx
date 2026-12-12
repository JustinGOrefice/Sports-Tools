import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CalibrationChart } from "./BacktestPage";
import { backtestPage, noBacktestPage } from "./fixtures";
import { links } from "./router";
import { headersSent, open, Refusal, serve } from "./testing";

afterEach(() => {
  vi.useRealTimers();
});

describe("the backtest page", () => {
  it("shows the last run without starting one", async () => {
    const asked = serve({ "/api/backtest": backtestPage });

    open(links.backtest);

    expect(await screen.findByRole("heading", { name: "Backtest of the start/sit calls" })).toBeTruthy();
    expect(asked).toEqual(["/api/backtest"]);
    expect(screen.getByText(/replays past seasons/)).toBeTruthy();
    // The command the page points to is shown as code, without the backticks.
    expect(screen.getByText(/^A run reads no league/).querySelector("code")?.textContent).toBe(
      "sports-tools backtest",
    );
    expect(screen.getByText(/^A run reads no league/).textContent).not.toContain("`");
    expect(screen.getByText(/from the app\./)).toBeTruthy();
    expect(document.querySelector("time")?.getAttribute("datetime")).toBe("2026-12-17T12:00:00Z");
    expect(screen.getByText("Seasons 2024 to 2025, 20 made-up leagues of 12 teams.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Start/sit calls: 4,321 graded" })).toBeTruthy();
    expect(screen.getByRole("img", { name: /^Calibration chart/ })).toBeTruthy();
    expect(screen.getByText(/^Each dot is one band of calls/)).toBeTruthy();

    const bands = screen.getByRole("table", { name: "Start/sit calls: 4,321 graded" });
    expect(within(bands).getAllByRole("columnheader")).toHaveLength(6);
    expect(within(bands).getAllByRole("row")).toHaveLength(4);
    expect(within(bands).getByText("too confident")).toBeTruthy();

    // A score line the app has never seen is shown like any other.
    expect(screen.getByText("Brier score: 0.231 (0.250 is a coin flip).")).toBeTruthy();
    expect(screen.getByText("A line the app has not seen before.")).toBeTruthy();

    const accuracy = screen.getByRole("table", { name: "Projection accuracy: 9,876 player weeks" });
    expect(accuracy.parentElement?.className).toBe("scroll");
    expect(within(accuracy).getByText("+0.3")).toBeTruthy();
    expect(screen.getByText("Points are fantasy points.")).toBeTruthy();
    expect(screen.getByText(/It does not promise the future/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Backtest" }).getAttribute("aria-current")).toBe("page");
  });

  it("says when nothing has been run yet", async () => {
    serve({ "/api/backtest": noBacktestPage });

    open(links.backtest);

    expect(await screen.findByText("No backtest has been run yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run the backtest" })).toHaveProperty("disabled", false);
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("runs the backtest when the button is pressed, and shows the new run", async () => {
    const asked = serve({ "/api/backtest": noBacktestPage, "POST /api/backtest/run": backtestPage });
    open(links.backtest);

    fireEvent.click(await screen.findByRole("button", { name: "Run the backtest" }));

    const busy = screen.getByRole("button", { name: "Running… this can take a few minutes" });
    expect(busy).toHaveProperty("disabled", true);
    expect(await screen.findByRole("heading", { name: "Backtest of the start/sit calls" })).toBeTruthy();
    expect(asked).toEqual(["/api/backtest", "POST /api/backtest/run"]);
    expect(headersSent()[1]).toEqual({ Accept: "application/json", "X-Sports-Tools": "1" });
    expect(screen.queryByText("No backtest has been run yet.")).toBeNull();
    expect(screen.getByRole("button", { name: "Run the backtest" })).toHaveProperty("disabled", false);
  });

  it("keeps the last run and says why when a run is refused", async () => {
    serve({
      "/api/backtest": backtestPage,
      "POST /api/backtest/run": new Refusal(409, "A backtest is already running."),
    });
    open(links.backtest);

    fireEvent.click(await screen.findByRole("button", { name: "Run the backtest" }));

    expect((await screen.findByRole("alert")).textContent).toBe("A backtest is already running.");
    expect(screen.getByRole("heading", { name: "Backtest of the start/sit calls" })).toBeTruthy();
  });

  it("waits for a run started elsewhere, asking now and then until it is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers: Record<string, unknown> = {
      "/api/backtest": { ...noBacktestPage, running: true },
    };
    const asked = serve(answers);
    open(links.backtest);

    const button = await screen.findByRole("button", {
      name: "Running… this can take a few minutes",
    });
    expect(button).toHaveProperty("disabled", true);
    fireEvent.click(button);

    answers["/api/backtest"] = backtestPage;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });

    expect(await screen.findByRole("heading", { name: "Backtest of the start/sit calls" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Run the backtest" })).toHaveProperty("disabled", false);
    // It only ever read: nothing was started from this page.
    expect(asked).toEqual(["/api/backtest", "/api/backtest"]);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000);
    });
    expect(asked).toHaveLength(2);
  });

  it("keeps the page when asking again fails", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers: Record<string, unknown> = {
      "/api/backtest": { ...backtestPage, running: true },
    };
    serve(answers);
    open(links.backtest);
    await screen.findByRole("heading", { name: "Backtest of the start/sit calls" });

    answers["/api/backtest"] = new Refusal(502, "Not now.");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });

    expect(screen.getByRole("heading", { name: "Backtest of the start/sit calls" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows a run that graded no call and has no accuracy table", async () => {
    const { run } = backtestPage;
    if (run === null) throw new Error("the fixture has a run");
    serve({
      "/api/backtest": {
        ...backtestPage,
        run: {
          ...run,
          calls_title: "No start/sit call could be graded.",
          bands: null,
          chart: [],
          scores: [],
          accuracy_title: null,
          accuracy: null,
        },
      },
    });

    open(links.backtest);

    expect(
      await screen.findByRole("heading", { name: "No start/sit call could be graded." }),
    ).toBeTruthy();
    // With no chart, there is nothing for the chart's note to explain.
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByText(/^Each dot is one band of calls/)).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows a time it cannot read as it came", async () => {
    const { run } = backtestPage;
    if (run === null) throw new Error("the fixture has a run");
    serve({ "/api/backtest": { ...backtestPage, run: { ...run, generated: "some time ago" } } });

    open(links.backtest);

    expect(await screen.findByText("some time ago")).toBeTruthy();
  });
});

describe("the calibration chart", () => {
  const bands = [
    { label: "50% to 60%", stated: 0.55, right: 0.5, margin: 0.05 },
    { label: "90% to 100%", stated: 1.0, right: 0.7, margin: null },
    { label: "Below the chart", stated: 0.2, right: 0.3, margin: null },
  ];

  it("places a dot for each band as the engine's own chart does", () => {
    const { container } = render(<CalibrationChart bands={bands} />);

    const dots = [...container.querySelectorAll("circle.band")];
    expect(dots).toHaveLength(3);
    // The chart runs from 40% to 100% over 240 units, 40 in from each edge.
    expect(dots.map((dot) => [dot.getAttribute("cx"), dot.getAttribute("cy")])).toEqual([
      ["100", "240"],
      ["280", "160"],
      // A figure off the chart is held at its edge.
      ["40", "280"],
    ]);
    expect(dots.map((dot) => dot.querySelector("title")?.textContent)).toEqual([
      "50% to 60%: stated 55.0%, right 50.0%",
      "90% to 100%: stated 100.0%, right 70.0%",
      "Below the chart: stated 20.0%, right 30.0%",
    ]);
  });

  it("draws a margin bar only for a band that has one", () => {
    const { container } = render(<CalibrationChart bands={bands} />);

    const bars = container.querySelectorAll("line.band");
    expect(bars).toHaveLength(1);
    const [bar] = bars;
    expect(bar?.getAttribute("x1")).toBe("100");
    // From 55% right down to 45%: a margin of 5 points either side of 50%.
    expect(bar?.getAttribute("y1")).toBe("220");
    expect(bar?.getAttribute("y2")).toBe("260");
  });

  it("has the even line, the axes and their labels", () => {
    const { container } = render(<CalibrationChart bands={[]} />);

    const even = container.querySelector("line.even");
    expect(
      ["x1", "y1", "x2", "y2"].map((name) => even?.getAttribute(name)),
    ).toEqual(["40", "280", "280", "40"]);
    expect(container.querySelectorAll("line.axis")).toHaveLength(2);
    expect(container.querySelectorAll("line.grid")).toHaveLength(14);
    const labels = [...container.querySelectorAll("text")].map((text) => text.textContent);
    expect(labels).toContain("40%");
    expect(labels).toContain("100%");
    expect(labels).toContain("Confidence stated");
    expect(labels).toContain("Calls that were right");
    expect(container.querySelector("svg")?.getAttribute("role")).toBe("img");
  });
});
