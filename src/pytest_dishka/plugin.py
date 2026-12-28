"""Expose the container fixture to pytest before it computes fixture dependencies."""

from collections.abc import Generator
from inspect import iscoroutinefunction, isfunction
from keyword import iskeyword
from typing import TYPE_CHECKING, TypeAlias

import pytest

from .fixtures import fixture_graph
from .injection import CollectedCallable, Injection, configure_signatures

if TYPE_CHECKING:
    from types import FunctionType

CollectionNode: TypeAlias = pytest.Item | pytest.Collector
CollectionResult: TypeAlias = CollectionNode | list[CollectionNode] | None
_FIXTURES = pytest.StashKey[dict[str, str]]()


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register the default container fixture and marker overrides."""
    parser.addini(
        "dishka_container_fixture",
        "Fixture providing a scoped Dishka Container or AsyncContainer",
        default="dishka_container",
    )
    parser.addini(
        "dishka_container_fixtures",
        "Container fixtures by pytest marker, one marker = fixture per line",
        type="linelist",
    )


def _parse_mapping(line: object) -> tuple[str, str]:
    if isinstance(line, str):
        marker, _, fixture = line.partition("=")
        marker, fixture = marker.strip(), fixture.strip()
        if marker.isidentifier() and fixture.isidentifier() and not iskeyword(fixture):
            return marker, fixture
    message = (
        f"dishka_container_fixtures: invalid entry {line!r}. "
        "Expected marker = fixture, e.g. pg = pg_request_container. "
        "Use identifiers and avoid Python keywords for fixtures."
    )
    raise pytest.UsageError(message)


def pytest_configure(config: pytest.Config) -> None:
    """Validate marker mappings once before collection."""
    fixtures: dict[str, str] = {}
    try:
        lines: list[object] = config.getini("dishka_container_fixtures")
    except TypeError as exc:
        raise pytest.UsageError(str(exc)) from exc
    for line in lines:
        marker, fixture = _parse_mapping(line)
        if marker in fixtures:
            message = (
                f"dishka_container_fixtures: duplicate marker {marker!r}. "
                "Keep one entry per marker."
            )
            raise pytest.UsageError(message)
        fixtures[marker] = fixture
    config.stash[_FIXTURES] = fixtures
    configure_signatures(config)


def _select_fixture(collector: pytest.Collector, func: "FunctionType") -> str:
    default: str = collector.config.getini("dishka_container_fixture")
    fixtures = collector.config.stash[_FIXTURES]
    if not fixtures:
        return default

    # The function has no pytest item yet. Its parents already expose their marks.
    markers = {mark.name for mark in collector.iter_markers()}
    direct = getattr(func, "pytestmark", [])
    if not isinstance(direct, list):
        direct = [direct]
    markers.update(mark.name for mark in direct)
    matches = {name: fixture for name, fixture in fixtures.items() if name in markers}
    if len(set(matches.values())) > 1:
        details = ", ".join(f"{name} = {value}" for name, value in matches.items())
        message = (
            f"{collector.nodeid}::{func.__name__}: "
            "conflicting dishka_container_fixtures "
            f"({details}). Map matching markers to one fixture or remove a marker."
        )
        raise pytest.UsageError(message)
    return next(iter(matches.values()), default)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_pycollect_makeitem(
    collector: pytest.Collector,
    name: str,
    obj: object,
) -> Generator[None, CollectionResult, CollectionResult]:
    """Expose fixture arguments during collection and wrap the resulting tests."""
    if not isinstance(collector, (pytest.Module, pytest.Class)):
        return (yield)

    func = obj.__func__ if isinstance(obj, (staticmethod, classmethod)) else obj
    if not isfunction(func) or not collector.istestfunction(obj, name):
        return (yield)

    def select_fixture() -> str:
        return _select_fixture(collector, func)

    injection = Injection.for_callable(collector.config, func, select_fixture)

    # Let pytest perform parametrization and other plugins choose the item class.
    # Restore the original function even if collection raises.
    with (
        fixture_graph(collector.session, select_fixture),
        pytest.MonkeyPatch.context() as patch,
    ):
        if injection is not None:
            patch.setattr(func, "__signature__", injection.signature, raising=False)
        result = yield

    if injection is None:
        return result

    for item in result if isinstance(result, list) else [result]:
        if isinstance(item, pytest.Function):
            # Use the collected callable so each method keeps its own instance.
            test: CollectedCallable[object] = item.obj
            if iscoroutinefunction(test):
                item.obj = injection.wrap_async(test)
            else:
                item.obj = injection.wrap_sync(test)
    return result
