import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DataTable, Lines, Outline, PricesBar, WeekPicker } from "./components";
import { item } from "./fixtures";
import type { Prices } from "./types";

describe("Outline", () => {
  it("makes a card of a line that has lines under it, and nests those as deep as they go", () => {
    const { container } = render(
      <Outline
        items={[
          item("First promotion", "Expires Sunday", item("Best play:", item("The bet", "Its game"))),
          item("Second promotion", "No hedge"),
        ]}
      />,
    );

    const cards = container.querySelectorAll("section.card");
    expect(cards).toHaveLength(2);
    const [first] = cards;
    if (first === undefined) throw new Error("the outline has a card");
    expect(within(first as HTMLElement).getByRole("heading", { name: "First promotion" })).toBeTruthy();
    // Three lists deep: the card's lines, the play's lines and the bet's lines.
    expect(first.querySelectorAll("ul")).toHaveLength(3);
    expect(first.querySelector("ul > li > ul > li > ul > li")?.textContent).toBe("Its game");
    expect(first.querySelector(":scope > ul > li")?.textContent).toBe("Expires Sunday");
  });

  it("shows a line with nothing under it as a plain line", () => {
    const { container } = render(<Outline items={[item("Nothing to show."), item("A", "b")]} />);

    expect(screen.getByText("Nothing to show.").tagName).toBe("P");
    expect(container.querySelectorAll("section.card")).toHaveLength(1);
  });

  it("copes with lines that repeat, and with none at all", () => {
    const { container, rerender } = render(
      <Outline items={[item("Same", "same", "same"), item("Same", "same")]} />,
    );
    expect(screen.getAllByText("same")).toHaveLength(3);

    rerender(<Outline items={[]} />);
    expect(container.querySelector(".outline")?.childElementCount).toBe(0);
  });
});

describe("PricesBar", () => {
  const unread: Prices = {
    read: false,
    lines: ["No prices have been read yet.", "A read costs 20 credits."],
    can_read: true,
    credits: 20,
  };

  it("says where the prices stand and what a first read costs", () => {
    const read = vi.fn();
    render(<PricesBar prices={unread} reading={false} error={null} read={read} />);

    expect(screen.getByText("No prices have been read yet.")).toBeTruthy();
    expect(screen.getByText("A read costs 20 credits.")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Read prices (20 credits)" });
    expect(button).toHaveProperty("disabled", false);
    expect(read).not.toHaveBeenCalled();

    fireEvent.click(button);
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("offers to read again, with no cost named when recent prices are reused", () => {
    render(
      <PricesBar
        prices={{ ...unread, read: true, credits: 0 }}
        reading={false}
        error={null}
        read={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "Read prices again" })).toBeTruthy();
  });

  it("names a single credit as one", () => {
    render(<PricesBar prices={{ ...unread, credits: 1 }} reading={false} error={null} read={vi.fn()} />);

    expect(screen.getByRole("button", { name: "Read prices (1 credit)" })).toBeTruthy();
  });

  it("cannot be pressed when there is no key or nothing to read", () => {
    const read = vi.fn();
    render(
      <PricesBar prices={{ ...unread, can_read: false }} reading={false} error={null} read={read} />,
    );

    const button = screen.getByRole("button", { name: "Read prices (20 credits)" });
    expect(button).toHaveProperty("disabled", true);
    fireEvent.click(button);
    expect(read).not.toHaveBeenCalled();
  });

  it("cannot be pressed twice while it reads, and shows why a read failed", () => {
    const { rerender } = render(<PricesBar prices={unread} reading error={null} read={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Reading prices…" });
    expect(button).toHaveProperty("disabled", true);
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(screen.queryByRole("alert")).toBeNull();

    rerender(<PricesBar prices={unread} reading={false} error="The month's credits are spent." read={vi.fn()} />);
    expect(screen.getByRole("alert").textContent).toBe("The month's credits are spent.");
  });
});

describe("WeekPicker", () => {
  it("adds the week shown when the list lacks it", () => {
    render(<WeekPicker weeks={[1, 2, 4]} current={2} week={3} to={() => "#/"} />);

    const options = within(screen.getByLabelText("Week")).getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(["1", "2 (this week)", "3", "4"]);
    expect(screen.getByLabelText("Week")).toHaveProperty("value", "3");
  });

  it("goes to the address for the week chosen, and to the plain one for this week", () => {
    const to = vi.fn((week?: number) => (week === undefined ? "#/" : `#/?week=${String(week)}`));
    render(<WeekPicker weeks={[1, 2, 3]} current={2} week={2} to={to} />);

    fireEvent.change(screen.getByLabelText("Week"), { target: { value: "3" } });
    expect(to).toHaveBeenLastCalledWith(3);
    expect(window.location.hash).toBe("#/?week=3");

    fireEvent.change(screen.getByLabelText("Week"), { target: { value: "2" } });
    expect(to).toHaveBeenLastCalledWith(undefined);
    expect(window.location.hash).toBe("#/");
  });
});

describe("DataTable", () => {
  it("shows the header and the rows as they are given", () => {
    render(
      <DataTable
        label="Made-up figures"
        table={{ header: ["Stated", "Calls"], rows: [["50% to 60%", "2,000"], ["All calls", "4,321"]] }}
      />,
    );

    const table = screen.getByRole("table", { name: "Made-up figures" });
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Stated",
      "Calls",
    ]);
    expect(within(table).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
      "50% to 60%",
      "2,000",
      "All calls",
      "4,321",
    ]);
    expect(table.parentElement?.className).toBe("scroll");
  });
});

describe("Lines", () => {
  it("gives each line a paragraph, soft when asked", () => {
    const { container } = render(<Lines lines={["One.", "One.", "Two."]} soft />);

    expect(container.querySelectorAll("p.soft")).toHaveLength(3);
  });
});
