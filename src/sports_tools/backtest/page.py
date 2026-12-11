"""A backtest's results as the web app shows them, and as the store keeps them.

Every line and every cell is text the report module worded, so the page says what the
terminal says. The chart's points are the one thing kept as numbers, for the page to draw.
"""

import logging
from datetime import datetime

from pydantic import BaseModel, ConfigDict, ValidationError

from sports_tools.backtest.report import (
    ACCURACY_HEADER,
    ACCURACY_NOTE,
    CALLS_HEADER,
    CHART_NOTE,
    NO_CALLS,
    NOTES,
    TITLE,
    BacktestReport,
    accuracy_rows,
    accuracy_title,
    band_label,
    calls_rows,
    calls_title,
    score_lines,
    setup_lines,
)
from sports_tools.config import Settings
from sports_tools.projections.nflverse import ATTRIBUTION
from sports_tools.store import StoreError, open_store

logger = logging.getLogger(__name__)

# Where a run was started, as the page says it after "Run from".
FROM_COMMAND_LINE = "the command line"
FROM_APP = "the app"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


class Table(_Model):
    """A table as the report words it: every cell is already text."""

    header: list[str]
    rows: list[list[str]]


class BandPoint(_Model):
    """One band of calls on the calibration chart. The figures are probabilities."""

    label: str
    stated: float
    right: float
    margin: float | None


class BacktestRun(_Model):
    generated: datetime
    source: str
    title: str
    setup: list[str]
    # "Start/sit calls: 1,234 graded", or that none could be graded.
    calls_title: str
    bands: Table | None
    chart: list[BandPoint]
    chart_note: str
    scores: list[str]
    accuracy_title: str | None
    accuracy: Table | None
    accuracy_note: str
    notes: list[str]


def run_page(report: BacktestReport, source: str) -> BacktestRun:
    """The results of a run, worded by the report module."""
    graded = report.overall is not None
    return BacktestRun(
        generated=report.generated,
        source=source,
        title=TITLE,
        setup=setup_lines(report),
        calls_title=calls_title(report) if graded else NO_CALLS,
        bands=Table(header=list(CALLS_HEADER), rows=calls_rows(report)) if graded else None,
        chart=[
            BandPoint(
                label=band_label(band), stated=band.stated, right=band.right, margin=band.margin
            )
            for band in report.bands
        ],
        chart_note=CHART_NOTE,
        scores=score_lines(report) if graded else [],
        accuracy_title=accuracy_title(report) if report.accuracy else None,
        accuracy=(
            Table(header=list(ACCURACY_HEADER), rows=accuracy_rows(report))
            if report.accuracy
            else None
        ),
        accuracy_note=ACCURACY_NOTE,
        notes=[*NOTES, ATTRIBUTION],
    )


def save_run(settings: Settings, run: BacktestRun) -> bool:
    """Keep a run for the web app to show. False, with a warning, when it could not be kept."""
    store = open_store(settings)
    if store is None:
        return False
    try:
        store.save_backtest(run.generated, run.source, run.model_dump_json())
    except StoreError as error:
        logger.warning("The backtest was not kept for the web app: %s", error)
        return False
    return True


def latest_run(settings: Settings) -> BacktestRun | None:
    """The last run kept. None when there is none, or when it cannot be read."""
    store = open_store(settings)
    if store is None:
        return None
    try:
        payload = store.latest_backtest()
        return None if payload is None else BacktestRun.model_validate_json(payload)
    except (StoreError, ValidationError) as error:
        logger.warning("The last backtest kept could not be read (%s)", type(error).__name__)
        return None
