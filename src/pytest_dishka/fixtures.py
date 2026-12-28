"""Adapt pytest 9 fixture definitions while collecting a single test."""

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass, field
from inspect import (
    isasyncgenfunction,
    iscoroutinefunction,
    isfunction,
    isgeneratorfunction,
    ismethod,
)
from types import MethodType
from typing import TYPE_CHECKING, overload

import pytest

from .injection import CollectedCallable, Injection

if TYPE_CHECKING:
    from _pytest.nodes import Node

    _Slice = slice[int | None, int | None, int | None]


def _adapt(
    definition: pytest.FixtureDef[object],
    config: pytest.Config,
    select_fixture: Callable[[], str],
) -> pytest.FixtureDef[object]:
    original = definition.func
    func = original.__func__ if ismethod(original) else original
    if not isfunction(func):
        return definition
    injection = Injection.for_callable(
        config, func, select_fixture, owner=definition.argname,
    )
    if injection is None:
        return definition

    if definition.scope != "function":
        message = (
            f"Fixture '{definition.argname}' has {definition.scope} scope. "
            "For Dishka dependencies, use function scope or explicit lookup "
            "with container.get()."
        )
        raise pytest.UsageError(message)

    wrapped: CollectedCallable[object]
    if isasyncgenfunction(func):
        wrapped = injection.wrap_async_generator(func)
    elif isgeneratorfunction(func):
        wrapped = injection.wrap_generator(func, fixture_name=definition.argname)
    elif iscoroutinefunction(func):
        wrapped = injection.wrap_async(func)
    else:
        wrapped = injection.wrap_sync(func, fixture_name=definition.argname)
    if ismethod(original):
        wrapped = MethodType(wrapped, original.__self__)

    # Keep pytest's own handling of method receivers and decorated fixtures.
    names = tuple(n for n in definition.argnames if n not in injection.dependencies)
    if injection.fixture not in names:
        names += (injection.fixture,)

    # Keep registration metadata across pytest 9 versions. The function-scoped
    # copy must own both its cached value and its finalizer stack.
    adapted = copy(definition)
    vars(adapted).update(
        func=wrapped, argnames=names, cached_result=None, _finalizers=[],
    )
    return adapted


_Definition = pytest.FixtureDef[object]


@dataclass
class _Overrides(Sequence[_Definition]):
    """Adapt only the levels pytest reaches, including indirect parent requests."""

    definitions: Sequence[_Definition]
    config: pytest.Config
    select_fixture: Callable[[], str]
    adapted: dict[_Definition, _Definition] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.definitions)

    @overload
    def __getitem__(self, index: int) -> _Definition: ...

    @overload
    def __getitem__(self, index: "_Slice") -> Sequence[_Definition]: ...

    def __getitem__(
        self, index: "int | _Slice",
    ) -> _Definition | Sequence[_Definition]:
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        definition = self.definitions[index]
        if definition not in self.adapted:
            self.adapted[definition] = _adapt(
                definition, self.config, self.select_fixture,
            )
        return self.adapted[definition]


@contextmanager
def fixture_graph(
    session: pytest.Session,
    select_fixture: Callable[[], str],
) -> Iterator[None]:
    """Supply test-local definitions before closure and parametrization."""
    manager = session._fixturemanager  # noqa: SLF001
    lookup = manager.getfixturedefs

    def getfixturedefs(
        argname: str,
        node: "Node",
    ) -> Sequence[pytest.FixtureDef[object]] | None:
        definitions = lookup(argname, node)
        if not definitions:
            return definitions
        if len(definitions) == 1:
            return (_adapt(definitions[0], session.config, select_fixture),)
        return _Overrides(definitions, session.config, select_fixture)

    # Only intercept this session's lookup for the duration of makeitem.
    # pytest stores the returned definitions on the test for setup and teardown.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(manager, "getfixturedefs", getfixturedefs)
        yield
