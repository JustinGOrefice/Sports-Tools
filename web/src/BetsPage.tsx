import { useState } from "react";

import { paths } from "./api";
import { Lines, Loaded, Notes, Outline, Prose } from "./components";
import { go, links } from "./router";
import type { BetsTab } from "./router";
import type { BankrollPage, BetItem, BetsPage as Bets, SummaryPage } from "./types";
import { useReport } from "./useReport";

// The bet log is read as the service finds it. Bets are added and settled from the
// command line: these pages change nothing.

function BetList({ bets }: { bets: BetItem[] }) {
  const [openOnly, setOpenOnly] = useState(false);
  const shown = openOnly ? bets.filter((bet) => bet.open) : bets;
  return (
    <section>
      <div className="heading">
        <h2>Bets</h2>
        <div className="choice" role="group" aria-label="Which bets to show">
          <button
            type="button"
            aria-pressed={!openOnly}
            onClick={() => {
              setOpenOnly(false);
            }}
          >
            All
          </button>
          <button
            type="button"
            aria-pressed={openOnly}
            onClick={() => {
              setOpenOnly(true);
            }}
          >
            Open
          </button>
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="soft">No open bets.</p>
      ) : (
        <Outline items={shown.map((bet) => bet.item)} />
      )}
    </section>
  );
}

function LogTab() {
  const { report } = useReport<Bets>(paths.bets);
  return (
    <Loaded report={report} loading="Loading.">
      {(page) => (
        <>
          <h1>{page.heading}</h1>
          {page.notice !== null && (
            <p>
              <Prose text={page.notice} />
            </p>
          )}
          <Outline items={page.sections} />
          {page.open !== null && (
            <p>
              <Prose text={page.open} />
            </p>
          )}
          {page.bets.length > 0 && <BetList bets={page.bets} />}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

function BankrollTab() {
  const { report } = useReport<BankrollPage>(paths.bankroll);
  return (
    <>
      <h1>Bankroll</h1>
      <Loaded report={report} loading="Loading.">
        {(page) => (
          <>
            {page.notice !== null && (
              <p>
                <Prose text={page.notice} />
              </p>
            )}
            <Outline items={page.sections} />
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </>
  );
}

function YearPicker({ page }: { page: SummaryPage }) {
  // The year shown is always on the list, even when the log holds no bet from it.
  const years = page.years.includes(page.year)
    ? page.years
    : [...page.years, page.year].sort((a, b) => a - b);
  return (
    <label className="week">
      Year{" "}
      <select
        value={page.year}
        onChange={(event) => {
          go(links.year(Number(event.target.value)));
        }}
      >
        {years.map((year) => (
          <option key={year} value={year}>
            {year}
          </option>
        ))}
      </select>
    </label>
  );
}

function YearTab({ year }: { year: number | undefined }) {
  const { report } = useReport<SummaryPage>(paths.summary, { year });
  return (
    <Loaded
      report={report}
      loading="Loading."
      back={year === undefined ? undefined : { href: links.year(), text: "Show this year" }}
    >
      {(page) => {
        const [title, ...rest] = page.title;
        return (
          <>
            <h1>{title ?? "The year's results"}</h1>
            <Lines lines={rest} soft />
            <YearPicker page={page} />
            <Outline items={page.sections} />
            <Lines lines={page.remarks} />
            <Notes notes={page.notes} />
          </>
        );
      }}
    </Loaded>
  );
}

const TABS: [BetsTab, string, string][] = [
  ["log", "Log", links.bets],
  ["bankroll", "Bankroll", links.bankroll],
  ["year", "Year", links.year()],
];

export function BetsPage({ tab, year }: { tab: BetsTab; year?: number }) {
  return (
    <main>
      <nav className="tabs" aria-label="Bets">
        {TABS.map(([name, label, href]) => (
          <a key={name} href={href} aria-current={tab === name ? "page" : undefined}>
            {label}
          </a>
        ))}
      </nav>
      {tab === "log" && <LogTab />}
      {tab === "bankroll" && <BankrollTab />}
      {tab === "year" && <YearTab year={year} />}
    </main>
  );
}
