import importlib

import pytest


@pytest.mark.parametrize(
    "module_name",
    [
        "context_engine.domain",
        "context_engine.persistence",
        "context_engine.persistence.sqlite",
        "context_engine.observation",
        "context_engine.investigation",
        "context_engine.context",
        "context_engine.affordances",
        "context_engine.cli",
    ],
)
def test_architectural_boundaries_exist(module_name: str) -> None:
    importlib.import_module(module_name)
