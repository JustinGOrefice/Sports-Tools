"""The projection sources there are to choose from, by name.

The baseline is the default. `SPORTS_TOOLS_PROJECTIONS` in `.env` chooses another for the
weekly commands and the web service, and `--source` chooses one for a single run.
"""

from collections.abc import Callable, Mapping

from sports_tools.projections.base import ProjectionSource
from sports_tools.projections.baseline import Baseline
from sports_tools.projections.model import UsageModel
from sports_tools.projections.models import Dataset

BASELINE = "baseline"
MODEL = "model"
DEFAULT_SOURCE = BASELINE

# Builds a source from the data it may see.
SourceFactory = Callable[[Dataset], ProjectionSource]

FACTORIES: Mapping[str, SourceFactory] = {BASELINE: Baseline, MODEL: UsageModel}
SOURCES = tuple(FACTORIES)

# Each source, as the end of "Projections: ...".
DESCRIPTIONS: Mapping[str, str] = {
    BASELINE: "the baseline, an average of each player's recent games",
    MODEL: "the usage model, built from snaps, targets, carries, the matchup and team totals",
}


class UnknownSourceError(ValueError):
    """A projection source was asked for by a name that none has."""


def source_factory(name: str) -> SourceFactory:
    """What builds the source called `name`. Raises UnknownSourceError for no such name."""
    try:
        return FACTORIES[name]
    except KeyError:
        known = " or ".join(SOURCES)
        raise UnknownSourceError(
            f"{name!r} is not a projection source. Set SPORTS_TOOLS_PROJECTIONS to {known}."
        ) from None


def build_source(name: str, dataset: Dataset) -> ProjectionSource:
    """The source called `name`, reading `dataset`."""
    return source_factory(name)(dataset)
