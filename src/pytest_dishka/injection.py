"""Build the pytest-facing signature and resolve dependencies at call time."""

import ast
import builtins
import inspect
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache, wraps
from inspect import Parameter, Signature
from types import FunctionType, SimpleNamespace
from typing import Protocol, TypeVar, get_type_hints

import pytest
from dishka import AsyncContainer, Component, Container
from dishka.integrations.base import default_parse_dependency

if sys.version_info >= (3, 14):
    from annotationlib import Format

_Result_co = TypeVar("_Result_co", covariant=True)


class CollectedCallable(Protocol[_Result_co]):
    """Represent a test or fixture called with collected arguments."""

    def __call__(self, *args: object, **kwargs: object) -> _Result_co:
        """Preserve the callable's return type."""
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


_SIGNATURES = pytest.StashKey[Callable[[FunctionType], Signature]]()


def configure_signatures(config: pytest.Config) -> None:
    """Keep only raw signatures for the lifetime of this pytest invocation."""
    signatures = lru_cache(maxsize=1024)(_signature)
    lookup: Callable[[FunctionType], Signature] = signatures
    config.stash[_SIGNATURES] = lookup
    config.add_cleanup(signatures.cache_clear)


def _signature(func: FunctionType) -> Signature:
    if sys.version_info >= (3, 14):
        # Like pytest, inspect the source form first. Looking up actual values
        # can execute arbitrary annotation expressions during collection.
        return inspect.signature(func, annotation_format=Format.STRING)
    return inspect.signature(func)


def _annotation_namespace(func: FunctionType) -> dict[str, object]:
    if sys.version_info < (3, 14):
        return func.__globals__
    annotate = func.__annotate__
    if not isinstance(annotate, FunctionType) or not annotate.__closure__:
        return func.__globals__
    # The annotation function captures the defining class namespace and
    # enclosing names. Calling it would evaluate unrelated parameters too.
    names = func.__globals__.copy()
    original = names.get("__builtins__", builtins)
    builtin_names = (original if isinstance(original, dict) else vars(original)).copy()
    names["__builtins__"] = builtin_names
    for name, cell in zip(
        annotate.__code__.co_freevars, annotate.__closure__, strict=True,
    ):
        try:
            names[name] = cell.cell_contents
        except ValueError:
            # Empty cells shadow globals and builtins. Let lookup fail only
            # when the selected annotation actually reads this name.
            names.pop(name, None)
            builtin_names.pop(name, None)
    if "__classdict__" in annotate.__code__.co_freevars:
        names.update(names.get("__classdict__", {}))
    return names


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

    original = inspect.unwrap(func)
    source = SimpleNamespace(__annotations__={param.name: hint})
    try:
        resolved = get_type_hints(
            source,
            globalns=_annotation_namespace(original),
            include_extras=True,
        )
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
    def for_callable(
        cls,
        config: pytest.Config,
        func: FunctionType,
        select_fixture: Callable[[], str],
        *,
        owner: str | None = None,
    ) -> "Injection | None":
        """Hide injected parameters and request the container when needed."""
        signature = config.stash[_SIGNATURES](func)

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

    async def _resolve_async(self, kwargs: dict[str, object]) -> None:
        container = self._container(kwargs)
        for name, key in self.dependencies.items():
            if isinstance(container, AsyncContainer):
                kwargs[name] = await container.get(
                    key.type_hint,
                    component=key.component,
                )
            else:
                kwargs[name] = container.get(key.type_hint, component=key.component)

    def wrap_async_generator(
        self,
        func: CollectedCallable[AsyncIterator[_Result_co]],
    ) -> CollectedCallable[AsyncIterator[_Result_co]]:
        """Keep the async generator visible to the runner."""

        @wraps(func)
        async def fixture(*args: object, **kwargs: object) -> AsyncIterator[_Result_co]:
            await self._resolve_async(kwargs)
            async for value in func(*args, **kwargs):
                yield value

        return fixture

    def wrap_async(
        self,
        func: CollectedCallable[Awaitable[_Result_co]],
    ) -> CollectedCallable[Awaitable[_Result_co]]:
        """Resolve dependencies before awaiting the test or fixture."""

        @wraps(func)
        async def wrapped(*args: object, **kwargs: object) -> _Result_co:
            await self._resolve_async(kwargs)
            return await func(*args, **kwargs)

        return wrapped

    def wrap_sync(
        self,
        func: CollectedCallable[_Result_co],
        *,
        fixture_name: str | None = None,
    ) -> CollectedCallable[_Result_co]:
        """Resolve dependencies before calling the test or fixture."""

        @wraps(func)
        def wrapped(*args: object, **kwargs: object) -> _Result_co:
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

        return wrapped

    def wrap_generator(
        self,
        func: CollectedCallable[Iterator[_Result_co]],
        *,
        fixture_name: str,
    ) -> CollectedCallable[Iterator[_Result_co]]:
        """Let pytest advance the fixture through setup and teardown."""
        resolve = self.wrap_sync(func, fixture_name=fixture_name)

        @wraps(func)
        def fixture(*args: object, **kwargs: object) -> Iterator[_Result_co]:
            yield from resolve(*args, **kwargs)

        return fixture
