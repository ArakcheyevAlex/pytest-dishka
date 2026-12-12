"""Expose the container fixture to pytest before it computes fixture dependencies."""

from collections.abc import Generator
from inspect import isfunction
from typing import Any

import pytest

from .injection import Injection


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini(
        "dishka_container_fixture",
        "Fixture providing a scoped Dishka Container or AsyncContainer",
        default="dishka_container",
    )


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_pycollect_makeitem(
    collector: pytest.Collector, name: str, obj: object,
) -> Generator[None, Any, Any]:
    if not isinstance(collector, (pytest.Module, pytest.Class)):
        return (yield)

    func = obj.__func__ if isinstance(obj, (staticmethod, classmethod)) else obj
    if not isfunction(func) or not collector.istestfunction(obj, name):
        return (yield)

    fixture = collector.config.getini("dishka_container_fixture")
    injection = Injection.for_test(func, fixture)
    if injection is None:
        return (yield)

    # Let pytest perform parametrization and other plugins choose the item class.
    # Restore the original function even if collection raises.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(func, "__signature__", injection.signature, raising=False)
        result = yield

    for item in result if isinstance(result, list) else [result]:
        if isinstance(item, pytest.Function):
            # Use the collected callable so each method keeps its own instance.
            item.obj = injection.wrap(item.obj)
    return result
