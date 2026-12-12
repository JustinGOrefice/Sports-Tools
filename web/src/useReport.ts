import { useCallback, useEffect, useState } from "react";

import { address, ApiError, get, post } from "./api";
import type { Params } from "./api";
import type { ReviewLink } from "./types";

export type Report<T> =
  | { status: "loading" }
  /** `review` is where to look back instead, when the week asked for is over. */
  | { status: "error"; message: string; review: ReviewLink | null }
  | { status: "ready"; data: T };

interface Held<T> {
  path: string;
  report: Report<T>;
}

interface Failed {
  path: string;
  message: string;
}

const NONE: Params = {};

function failure(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

/** A report that failed, with the link to the review the service may have given. */
function errorReport<T>(error: unknown): Report<T> {
  const review = error instanceof ApiError ? error.review : null;
  return { status: "error", message: failure(error), review };
}

/**
 * A report from the service, loaded when the path or its params change.
 *
 * `reload` reads it again, asking the service to go back to Sleeper, and `reloading` is
 * true while it does. The report on screen stays until the new one arrives. `again` reads
 * it again as it was first read, and keeps the report on screen if that fails.
 *
 * `act` sends a POST, which is the only way the app spends credits or starts a long run,
 * so nothing here calls it: a page does, when a button is pressed. Its answer takes the
 * report's place. When it fails the report stays, and `actionError` says why.
 */
export function useReport<T>(
  path: string,
  params: Params = NONE,
): {
  report: Report<T>;
  reloading: boolean;
  reload: () => void;
  again: () => void;
  acting: boolean;
  actionError: string | null;
  act: (to: string) => void;
} {
  const key = address(path, params);
  const [held, setHeld] = useState<Held<T> | null>(null);
  const [reloading, setReloading] = useState(false);
  const [acting, setActing] = useState(false);
  const [failed, setFailed] = useState<Failed | null>(null);

  const show = useCallback(
    (report: Report<T>) => {
      // An answer for another path is the last page's, and is dropped.
      setHeld((now) => (now?.path === key ? { path: key, report } : now));
    },
    [key],
  );

  useEffect(() => {
    let current = true;
    get<T>(key).then(
      (data) => {
        if (current) setHeld({ path: key, report: { status: "ready", data } });
      },
      (error: unknown) => {
        if (current) setHeld({ path: key, report: errorReport(error) });
      },
    );
    return () => {
      current = false;
    };
  }, [key]);

  const reload = useCallback(() => {
    setReloading(true);
    get<T>(key, { refresh: true })
      .then(
        (data) => {
          show({ status: "ready", data });
        },
        (error: unknown) => {
          show(errorReport(error));
        },
      )
      .finally(() => {
        setReloading(false);
      });
  }, [key, show]);

  const again = useCallback(() => {
    get<T>(key).then(
      (data) => {
        show({ status: "ready", data });
      },
      () => {
        // The report on screen is still the newest there is.
      },
    );
  }, [key, show]);

  const act = useCallback(
    (to: string) => {
      setActing(true);
      setFailed(null);
      post<T>(to)
        .then(
          (data) => {
            show({ status: "ready", data });
          },
          (error: unknown) => {
            setFailed({ path: key, message: failure(error) });
          },
        )
        .finally(() => {
          setActing(false);
        });
    },
    [key, show],
  );

  // A report for another path is the last page's: this one is still loading.
  const report: Report<T> = held?.path === key ? held.report : { status: "loading" };
  const actionError = failed?.path === key ? failed.message : null;
  return { report, reloading, reload, again, acting, actionError, act };
}
