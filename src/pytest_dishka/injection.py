"""Build the pytest-facing signature and resolve dependencies at call time."""

import ast
import inspect
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import wraps
from inspect import Parameter, Signature
from types import FunctionType, SimpleNamespace
from typing import Protocol, TypeVar, get_type_hints

import pytest
from dishka import AsyncContainer, Component, Container
from dishka.integrations.base import default_parse_dependency

if sys.version_info >= (3, 14):
    from annotationlib import Format

_Result_co = TypeVar("_Result_co", covariant=True)


class CollectedTest(Protocol[_Result_co]):
    """Represent a test called with dynamically collected fixture arguments."""

    def __call__(self, *args: object, **kwargs: object) -> _Result_co:
        """Run the test and preserve its return type."""
        ...


class _Dependency(Protocol):
    """Expose the fields needed for lookup without propagating Dishka's Any."""

    @property
    def type_hint(self) -> object: ...

    @property
    def component(self) -> Component | None: ...


def _mentions_dishka(hint: str) -> bool:
    """Ignore lookalike names and string metadata before resolving the hint."""
    if "FromDishka" not in hint and "FromComponent" not in hint:
        return False
    try:
        expr = ast.parse(hint, mode="eval").body
    except SyntaxError:
        # Keep the resolution diagnostic for malformed dependency hints.
        return True
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return _mentions_dishka(expr.value)
    for node in ast.walk(expr):
        match node:
            case ast.Name(id="FromDishka" | "FromComponent") | ast.Attribute(
                attr="FromDishka" | "FromComponent",
            ):
                return True
    return False


def _signature(func: FunctionType) -> Signature:
    if sys.version_info >= (3, 14):
        # Like pytest, inspect the source form first. Looking up actual values
        # can execute arbitrary annotation expressions during collection.
        return inspect.signature(func, annotation_format=Format.STRING)
    return inspect.signature(func)


def _dependency(
    func: FunctionType, param: Parameter, owner: str,
) -> _Dependency | None:
    hint = param.annotation
    # Resolve one annotation at a time. Other fixtures may use TYPE_CHECKING.
    if isinstance(hint, str):
        if not _mentions_dishka(hint):
            return None
    elif default_parse_dependency(param, hint) is None:
        return None

    namespace = inspect.unwrap(func).__globals__
    source = SimpleNamespace(__annotations__={param.name: hint})
    try:
        resolved = get_type_hints(source, globalns=namespace, include_extras=True)
    except (AttributeError, NameError, TypeError, SyntaxError) as exc:
        message = (
            f"{owner}.{param.name}: cannot resolve Dishka annotation. "
            f"Import the dependency at runtime. {exc}"
        )
        raise pytest.UsageError(message) from exc
    return default_parse_dependency(param, resolved[param.name])


@dataclass(frozen=True)
class Injection:
    """Describe the pytest signature and dependencies of a test or fixture."""

    signature: Signature
    fixture: str
    dependencies: dict[str, _Dependency]
    forward_container: bool

    @classmethod
    def for_test(
        cls,
        func: FunctionType,
        select_fixture: Callable[[], str],
        *,
        owner: str | None = None,
    ) -> "Injection | None":
        """Hide injected parameters and request the container when needed."""
        signature = _signature(func)

        owner = owner or func.__qualname__
        dependencies: dict[str, _Dependency] = {}
        visible: list[Parameter] = []
        for param in signature.parameters.values():
            key = _dependency(func, param, owner)
            if key is None:
                visible.append(param)
                continue
            if param.kind not in (
                Parameter.POSITIONAL_OR_KEYWORD,
                Parameter.KEYWORD_ONLY,
            ):
                message = (
                    f"{owner}.{param.name}: "
                    "injection needs a keyword argument"
                )
                raise pytest.UsageError(message)
            dependencies[param.name] = key

        if not dependencies:
            return None
        fixture = select_fixture()
        if not fixture.isidentifier():
            message = "dishka_container_fixture must be a fixture name"
            raise pytest.UsageError(message)

        existing = signature.parameters.get(fixture)
        if existing is not None:
            if (
                fixture in dependencies
                or existing.default is not Parameter.empty
                or existing.kind
                not in (Parameter.POSITIONAL_OR_KEYWORD, Parameter.KEYWORD_ONLY)
            ):
                message = (
                    f"{owner}.{fixture}: selected container "
                    "must be a required fixture argument. "
                    "Use a different name for the injected dependency."
                )
                raise pytest.UsageError(message)
        else:
            index = len(visible)
            if visible and visible[-1].kind is Parameter.VAR_KEYWORD:
                index -= 1
            visible.insert(index, Parameter(fixture, Parameter.KEYWORD_ONLY))

        return cls(
            signature.replace(parameters=visible),
            fixture,
            dependencies,
            existing is not None,
        )

    def _container(self, kwargs: dict[str, object]) -> Container | AsyncContainer:
        container = (
            kwargs[self.fixture] if self.forward_container else kwargs.pop(self.fixture)
        )
        if not isinstance(container, (Container, AsyncContainer)):
            pytest.fail(
                f"Fixture '{self.fixture}' must return a Dishka Container "
                "or AsyncContainer, "
                f"got {type(container).__name__}",
                pytrace=False,
            )
        return container

    def wrap_async(
        self,
        func: CollectedTest[Awaitable[_Result_co]],
    ) -> CollectedTest[Awaitable[_Result_co]]:
        """Resolve dependencies before awaiting the test or fixture."""

        @wraps(func)
        async def async_test(*args: object, **kwargs: object) -> _Result_co:
            container = self._container(kwargs)
            for name, key in self.dependencies.items():
                if isinstance(container, AsyncContainer):
                    kwargs[name] = await container.get(
                        key.type_hint,
                        component=key.component,
                    )
                else:
                    kwargs[name] = container.get(key.type_hint, component=key.component)
            return await func(*args, **kwargs)

        return async_test

    def wrap_sync(
        self,
        func: CollectedTest[_Result_co],
        *,
        fixture_name: str | None = None,
    ) -> CollectedTest[_Result_co]:
        """Resolve dependencies before calling the test or fixture."""

        @wraps(func)
        def sync_test(*args: object, **kwargs: object) -> _Result_co:
            container = self._container(kwargs)
            if isinstance(container, AsyncContainer):
                remedy = (
                    f"async setup for fixture '{fixture_name}'"
                    if fixture_name is not None
                    else "an async test"
                )
                pytest.fail(
                    f"Fixture '{self.fixture}' returned an AsyncContainer. "
                    f"Use {remedy} or provide a synchronous Container.",
                    pytrace=False,
                )
            for name, key in self.dependencies.items():
                kwargs[name] = container.get(key.type_hint, component=key.component)
            return func(*args, **kwargs)

        return sync_test
