import type { ReactNode } from "react";

import { details, plural, points } from "./format";
import { go, links } from "./router";
import type { Item, Player, Prices, Table } from "./types";
import type { Report } from "./useReport";

// Text between two backticks, which the engine's sentences use to name a command. The text
// between them is captured, so splitting a sentence on this puts it at every odd place.
const CODE = /`([^`]+)`/;

/**
 * A sentence of the service's. A command it names between backticks, as in "run
 * `sports-tools backtest`", is shown as code, as Markdown would show it, and without the
 * backticks. The words stay the engine's own: only how they look changes. A backtick with
 * no partner is shown as it came.
 */
export function Prose({ text }: { text: string }) {
  return (
    <>
      {text.split(CODE).map((part, index) =>
        index % 2 === 1 ? <code key={index}>{part}</code> : part,
      )}
    </>
  );
}

export function Tag({ kind, children }: { kind?: "new" | "flip" | "alert"; children: ReactNode }) {
  return <span className={kind ? `tag ${kind}` : "tag"}>{children}</span>;
}

/** A player's name, where he plays and his injury status, with any tags after them. */
export function PlayerName({ player, children }: { player: Player; children?: ReactNode }) {
  return (
    <span className="name">
      {player.name} <span className="soft">{details(player)}</span>{" "}
      {player.injury_status && <Tag kind="flip">{player.injury_status}</Tag>}
      {children}
    </span>
  );
}

/** Projected points and the spread around them, then a verdict in bold. */
export function Figures({ player, verdict }: { player: Player; verdict?: string }) {
  const { points: expected, spread } = player;
  const projected = expected !== null && spread !== null;
  if (!projected && !verdict) return null;
  return (
    <span className="figures">
      {projected && (
        <>
          {points(expected)} <span className="soft">± {points(spread)}</span>
        </>
      )}
      {projected && verdict && " · "}
      {verdict && <strong>{verdict}</strong>}
    </span>
  );
}

/**
 * A card with a label at its left and reasons under it. A card for a change is marked, and
 * so is one for an alert, by how sure it is: a slot that will not score, or one that may not.
 */
export function Card({
  label,
  changed = false,
  tone,
  reasons,
  children,
}: {
  label: string;
  changed?: boolean;
  tone?: "alert" | "warning";
  reasons: string[];
  children: ReactNode;
}) {
  const marks = [changed && "changed", tone].filter(Boolean).join(" ");
  return (
    <li className={marks ? `card ${marks}` : "card"}>
      <div className="top">
        <span className="slot">{label}</span>
        {children}
      </div>
      {reasons.length > 0 && (
        <ul className="reasons">
          {reasons.map((reason) => (
            <li key={reason}>
              <Prose text={reason} />
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export function Notes({ notes }: { notes: string[] }) {
  return (
    <footer className="soft">
      {notes.map((note) => (
        <p key={note}>
          <Prose text={note} />
        </p>
      ))}
    </footer>
  );
}

export function ReloadButton({ reloading, reload }: { reloading: boolean; reload: () => void }) {
  return (
    <button type="button" onClick={reload} disabled={reloading} aria-busy={reloading}>
      {reloading ? "Reading Sleeper…" : "Refresh from Sleeper"}
    </button>
  );
}

const SLOW_LOAD =
  "Loading. The first load of the day reads two seasons of results and can take a minute.";

/** A report once it has loaded, and what to say while it has not or when it failed. */
export function Loaded<T>({
  report,
  loading = SLOW_LOAD,
  back,
  children,
}: {
  report: Report<T>;
  loading?: string;
  /** A way out to offer under an error, such as back to this week from a week with no games. */
  back?: { href: string; text: string };
  children: (data: T) => ReactNode;
}) {
  if (report.status === "loading") {
    return (
      <p className="soft" role="status">
        {loading}
      </p>
    );
  }
  if (report.status === "error") {
    return (
      <>
        <p className="error" role="alert">
          <Prose text={report.message} />
        </p>
        {report.review !== null && (
          <p>
            <a href={links.review(report.review.season, report.review.week ?? undefined)}>
              {report.review.text}
            </a>
          </p>
        )}
        {back && (
          <p>
            <a href={back.href}>{back.text}</a>
          </p>
        )}
      </>
    );
  }
  return <>{children(report.data)}</>;
}

/** Lines of a report, one paragraph each. Lines can repeat, so each is keyed by its place. */
export function Lines({ lines, soft = false }: { lines: string[]; soft?: boolean }) {
  return (
    <>
      {lines.map((line, index) => (
        <p key={index} className={soft ? "soft" : undefined}>
          <Prose text={line} />
        </p>
      ))}
    </>
  );
}

function Nested({ items }: { items: Item[] }) {
  return (
    <ul>
      {items.map((item, index) => (
        <li key={index}>
          <Prose text={item.text} />
          {item.items.length > 0 && <Nested items={item.items} />}
        </li>
      ))}
    </ul>
  );
}

/**
 * A report as the command line lays it out: a card for each line that has lines indented
 * under it, with those lines nested as deep as they go, and a plain line for one that has
 * none. The words are the engine's own.
 */
export function Outline({ items }: { items: Item[] }) {
  return (
    <div className="outline">
      {items.map((item, index) =>
        item.items.length === 0 ? (
          <p key={index}>
            <Prose text={item.text} />
          </p>
        ) : (
          <section key={index} className="card">
            <h3>
              <Prose text={item.text} />
            </h3>
            <Nested items={item.items} />
          </section>
        ),
      )}
    </div>
  );
}

/**
 * Where the page's prices stand, and the one button that reads them. Reading prices
 * spends credits of The Odds API, so it only ever happens when this button is pressed.
 */
export function PricesBar({
  prices,
  reading,
  error,
  read,
}: {
  prices: Prices;
  reading: boolean;
  error: string | null;
  read: () => void;
}) {
  const action = prices.read ? "Read prices again" : "Read prices";
  const cost = prices.credits > 0 ? ` (${plural(prices.credits, "credit", "credits")})` : "";
  return (
    <section className="prices" aria-label="Prices">
      <div>
        <Lines lines={prices.lines} soft />
      </div>
      <button
        type="button"
        onClick={read}
        disabled={reading || !prices.can_read}
        aria-busy={reading}
      >
        {reading ? "Reading prices…" : `${action}${cost}`}
      </button>
      {error !== null && (
        <p className="error" role="alert">
          <Prose text={error} />
        </p>
      )}
    </section>
  );
}

/**
 * Chooses the week a page shows. `to` gives the page's address for a week, and for no
 * week at all, which is how the address asks for this week.
 */
export function WeekPicker({
  weeks,
  current,
  week,
  to,
}: {
  weeks: number[];
  current: number;
  week: number;
  to: (week?: number) => string;
}) {
  // The week shown is always on the list, even if the service's list should lack it.
  const options = weeks.includes(week) ? weeks : [...weeks, week].sort((a, b) => a - b);
  return (
    <label className="week">
      Week{" "}
      <select
        value={week}
        onChange={(event) => {
          const chosen = Number(event.target.value);
          go(to(chosen === current ? undefined : chosen));
        }}
      >
        {options.map((option) => (
          <option key={option} value={option}>
            {option === current ? `${String(option)} (this week)` : option}
          </option>
        ))}
      </select>
    </label>
  );
}

/** A table of the engine's figures. It scrolls sideways on a narrow screen. */
export function DataTable({
  table,
  label,
  className,
}: {
  table: Table;
  label: string;
  /** A class for the table, for a layout of its own. */
  className?: string;
}) {
  return (
    <div className="scroll">
      <table aria-label={label} className={className}>
        <thead>
          <tr>
            {table.header.map((cell, index) => (
              <th key={index} scope="col">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, index) => (
            <tr key={index}>
              {row.map((cell, place) => (
                <td key={place}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
