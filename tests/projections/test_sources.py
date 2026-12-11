import pytest

from sports_tools.projections.baseline import Baseline
from sports_tools.projections.model import UsageModel
from sports_tools.projections.sources import (
    BASELINE,
    DEFAULT_SOURCE,
    DESCRIPTIONS,
    MODEL,
    SOURCES,
    UnknownSourceError,
    build_source,
    source_factory,
)
from tests.fakes import standard_dataset


def test_the_baseline_is_the_default() -> None:
    assert DEFAULT_SOURCE == BASELINE
    assert SOURCES == (BASELINE, MODEL)


def test_every_source_is_described() -> None:
    assert set(DESCRIPTIONS) == set(SOURCES)


def test_a_source_is_built_by_name() -> None:
    dataset = standard_dataset()

    assert isinstance(build_source(BASELINE, dataset), Baseline)
    model = build_source(MODEL, dataset)
    assert isinstance(model, UsageModel)
    assert model.dataset is dataset
    assert source_factory(MODEL) is UsageModel


def test_a_name_no_source_has_is_refused() -> None:
    with pytest.raises(UnknownSourceError, match="'magic' is not a projection source") as raised:
        source_factory("magic")

    assert "Set SPORTS_TOOLS_PROJECTIONS to baseline or model." in str(raised.value)
