import type { ReactNode } from "react";

import { details, points } from "./format";
import type { Player } from "./types";
import type { Report } from "./useReport";

export function Tag({ kind, children }: { kind?: "new" | "flip"; children: ReactNode }) {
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

export function Card({
  label,
  changed = false,
  reasons,
  children,
}: {
  label: string;
  changed?: boolean;
  reasons: string[];
  children: ReactNode;
}) {
  return (
    <li className={changed ? "card changed" : "card"}>
      <div className="top">
        <span className="slot">{label}</span>
        {children}
      </div>
      {reasons.length > 0 && (
        <ul className="reasons">
          {reasons.map((reason) => (
            <li key={reason}>{reason}</li>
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
        <p key={note}>{note}</p>
      ))}
    </footer>
  );
}

export function ReloadButton({ reloading, reload }: { reloading: boolean; reload: () => void }) {
  return (
    <button type="button" onClick={reload} disabled={reloading}>
      {reloading ? "Reading Sleeper…" : "Refresh from Sleeper"}
    </button>
  );
}

/** A report once it has loaded, and what to say while it has not or when it failed. */
export function Loaded<T>({
  report,
  children,
}: {
  report: Report<T>;
  children: (data: T) => ReactNode;
}) {
  if (report.status === "loading") {
    return (
      <p className="soft" role="status">
        Loading. The first load of the day reads two seasons of results and can take a minute.
      </p>
    );
  }
  if (report.status === "error") {
    return (
      <p className="error" role="alert">
        {report.message}
      </p>
    );
  }
  return <>{children(report.data)}</>;
}
