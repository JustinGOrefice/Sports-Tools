import { useCallback, useEffect, useState } from "react";

import { get } from "./api";

export type Report<T> =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };

interface Held<T> {
  path: string;
  report: Report<T>;
}

function failure(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

/**
 * A report from the service, loaded when the path changes.
 *
 * `reload` reads it again, asking the service to go back to Sleeper, and `reloading` is
 * true while it does. The report on screen stays until the new one arrives.
 */
export function useReport<T>(path: string): {
  report: Report<T>;
  reloading: boolean;
  reload: () => void;
} {
  const [held, setHeld] = useState<Held<T> | null>(null);
  const [reloading, setReloading] = useState(false);

  useEffect(() => {
    let current = true;
    get<T>(path).then(
      (data) => {
        if (current) setHeld({ path, report: { status: "ready", data } });
      },
      (error: unknown) => {
        if (current) setHeld({ path, report: { status: "error", message: failure(error) } });
      },
    );
    return () => {
      current = false;
    };
  }, [path]);

  const reload = useCallback(() => {
    setReloading(true);
    get<T>(path, true)
      .then(
        (data) => {
          setHeld((now) => (now?.path === path ? { path, report: { status: "ready", data } } : now));
        },
        (error: unknown) => {
          setHeld((now) =>
            now?.path === path
              ? { path, report: { status: "error", message: failure(error) } }
              : now,
          );
        },
      )
      .finally(() => {
        setReloading(false);
      });
  }, [path]);

  // A report for another path is the last page's: this one is still loading.
  const report: Report<T> = held?.path === path ? held.report : { status: "loading" };
  return { report, reloading, reload };
}
