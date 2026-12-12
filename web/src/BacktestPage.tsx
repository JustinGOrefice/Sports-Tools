import { useEffect } from "react";

import { paths } from "./api";
import { DataTable, Lines, Loaded, Notes, Prose } from "./components";
import type { BacktestPage as Backtest, BacktestRun, BandPoint } from "./types";
import { useReport } from "./useReport";

// The chart is drawn as the engine draws it in its HTML report, in
// src/sports_tools/backtest/report.py, from the same figures.
const SIZE = 320;
const PAD = 40;
const LOW = 0.4;
const HIGH = 1.0;
const TICKS = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0];

/** How long to wait before asking again whether a run started elsewhere has finished. */
const CHECK_EVERY_MS = 5000;

function place(chance: number): number {
  const held = Math.min(Math.max(chance, LOW), HIGH);
  return (held - LOW) / (HIGH - LOW);
}

/** A place on the chart to a tenth of a unit, which is as fine as the engine draws it. */
function tenth(value: number): number {
  return Math.round(value * 10) / 10;
}

function across(chance: number): number {
  return tenth(PAD + place(chance) * (SIZE - 2 * PAD));
}

function up(chance: number): number {
  return tenth(SIZE - PAD - place(chance) * (SIZE - 2 * PAD));
}

function percent(chance: number, digits = 0): string {
  return `${(chance * 100).toFixed(digits)}%`;
}

/** The calibration chart: each band's share of right calls against what it stated. */
export function CalibrationChart({ bands }: { bands: BandPoint[] }) {
  const low = PAD;
  const high = SIZE - PAD;
  return (
    <svg
      className="chart"
      viewBox={`0 0 ${String(SIZE)} ${String(SIZE)}`}
      role="img"
      aria-label="Calibration chart: how often the calls in each band were right, against the confidence they stated"
    >
      {TICKS.map((tick) => (
        <g key={tick}>
          <line className="grid" x1={across(tick)} y1={low} x2={across(tick)} y2={high} />
          <line className="grid" x1={low} y1={up(tick)} x2={high} y2={up(tick)} />
          <text x={across(tick)} y={high + 14} textAnchor="middle">
            {percent(tick)}
          </text>
          <text x={low - 6} y={up(tick) + 4} textAnchor="end">
            {percent(tick)}
          </text>
        </g>
      ))}
      <line className="axis" x1={low} y1={high} x2={high} y2={high} />
      <line className="axis" x1={low} y1={low} x2={low} y2={high} />
      {/* Calls on this line were right exactly as often as they said they would be. */}
      <line className="even" x1={across(LOW)} y1={up(LOW)} x2={across(HIGH)} y2={up(HIGH)} />
      {bands.map((band, index) => (
        <g key={index}>
          {band.margin !== null && (
            <line
              className="band"
              x1={across(band.stated)}
              y1={up(band.right + band.margin)}
              x2={across(band.stated)}
              y2={up(band.right - band.margin)}
            />
          )}
          <circle className="band" cx={across(band.stated)} cy={up(band.right)} r={4}>
            <title>
              {`${band.label}: stated ${percent(band.stated, 1)}, right ${percent(band.right, 1)}`}
            </title>
          </circle>
        </g>
      ))}
      <text x={SIZE / 2} y={SIZE - 4} textAnchor="middle">
        Confidence stated
      </text>
      <text
        x={12}
        y={SIZE / 2}
        textAnchor="middle"
        transform={`rotate(-90 12 ${String(SIZE / 2)})`}
      >
        Calls that were right
      </text>
    </svg>
  );
}

function When({ time }: { time: string }) {
  const date = new Date(time);
  // A time the browser cannot read is shown as it came.
  const text = Number.isNaN(date.getTime())
    ? time
    : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return <time dateTime={time}>{text}</time>;
}

function Run({ run }: { run: BacktestRun }) {
  return (
    <>
      <h2>{run.title}</h2>
      <p className="soft">
        Run on <When time={run.generated} /> from {run.source}.
      </p>
      <Lines lines={run.setup} soft />
      <section>
        <h2>{run.calls_title}</h2>
        {run.chart.length > 0 && (
          <>
            <CalibrationChart bands={run.chart} />
            <p className="soft">
              <Prose text={run.chart_note} />
            </p>
          </>
        )}
        {run.bands !== null && <DataTable table={run.bands} label={run.calls_title} />}
        {run.scores.length > 0 && (
          <ul>
            {run.scores.map((line, index) => (
              <li key={index}>
                <Prose text={line} />
              </li>
            ))}
          </ul>
        )}
      </section>
      {run.accuracy !== null && (
        <section>
          <h2>{run.accuracy_title}</h2>
          <DataTable table={run.accuracy} label={run.accuracy_title ?? "Projection accuracy"} />
          <p className="soft">
            <Prose text={run.accuracy_note} />
          </p>
        </section>
      )}
      <Notes notes={run.notes} />
    </>
  );
}

/**
 * The backtest's last run, and a button to run it again. A run replays past seasons,
 * which takes a few minutes, so it only starts when the button is pressed.
 */
export function BacktestPage() {
  const { report, again, acting, actionError, act } = useReport<Backtest>(paths.backtest);
  const elsewhere = report.status === "ready" && report.data.running && !acting;

  // A run started from another window finishes without telling this one, so ask now and
  // then until it has. Asking is a plain read: it starts nothing.
  useEffect(() => {
    if (!elsewhere) return;
    const timer = window.setInterval(again, CHECK_EVERY_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [elsewhere, again]);

  return (
    <main>
      <h1>Backtest</h1>
      <Loaded report={report} loading="Loading.">
        {(page) => {
          const running = acting || page.running;
          return (
            <>
              <Lines lines={page.how} soft />
              <p>
                <button
                  type="button"
                  disabled={running}
                  aria-busy={running}
                  onClick={() => {
                    act(paths.backtestRun);
                  }}
                >
                  {running ? "Running… this can take a few minutes" : "Run the backtest"}
                </button>
              </p>
              {actionError !== null && (
                <p className="error" role="alert">
                  <Prose text={actionError} />
                </p>
              )}
              {page.run === null ? (
                <p>No backtest has been run yet.</p>
              ) : (
                <Run run={page.run} />
              )}
            </>
          );
        }}
      </Loaded>
    </main>
  );
}
