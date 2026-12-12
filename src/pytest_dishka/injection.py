"""Build the pytest-facing signature and resolve dependencies at call time."""

import inspect
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from inspect import Parameter, Signature
from types import SimpleNamespace
from typing import Any, get_type_hints

import pytest
from dishka import AsyncContainer, Container, DependencyKey
from dishka.integrations.base import default_parse_dependency


def _mentions_dishka(hint: Any) -> bool:
    return isinstance(hint, str) and ("FromDishka" in hint or "FromComponent" in hint)


def _signature(func: Callable[..., Any]) -> Signature | None:
    if sys.version_info >= (3, 14):
        from annotationlib import Format

        # Like pytest, inspect the source form first. Looking up actual values
        # can execute arbitrary annotation expressions during collection.
        raw = inspect.signature(func, annotation_format=Format.STRING)
        if not any(_mentions_dishka(p.annotation) for p in raw.parameters.values()):
            return None
        return inspect.signature(func, annotation_format=Format.FORWARDREF)
    return inspect.signature(func)


def _dependency(func: Callable[..., Any], param: Parameter) -> DependencyKey | None:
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
    except (NameError, TypeError, SyntaxError) as exc:
        raise pytest.UsageError(
            f"{func.__qualname__}.{param.name}: cannot resolve Dishka annotation. "
            f"Import the dependency at runtime. {exc}"
        ) from exc
    return default_parse_dependency(param, resolved[param.name])


@dataclass(frozen=True)
class Injection:
    signature: Signature
    fixture: str
    dependencies: dict[str, DependencyKey]
    forward_container: bool

    @classmethod
    def for_test(cls, func: Callable[..., Any], fixture: str) -> "Injection | None":
        signature = _signature(func)
        if signature is None:
            return None

        dependencies: dict[str, DependencyKey] = {}
        visible = []
        for param in signature.parameters.values():
            key = _dependency(func, param)
            if key is None:
                visible.append(param)
                continue
            if param.kind not in (Parameter.POSITIONAL_OR_KEYWORD, Parameter.KEYWORD_ONLY):
                raise pytest.UsageError(
                    f"{func.__qualname__}.{param.name}: injection needs a keyword argument"
                )
            dependencies[param.name] = key

        if not dependencies:
            return None
        if not fixture.isidentifier():
            raise pytest.UsageError("dishka_container_fixture must be a fixture name")

        existing = signature.parameters.get(fixture)
        if existing is not None:
            if (
                fixture in dependencies
                or existing.default is not Parameter.empty
                or existing.kind not in (Parameter.POSITIONAL_OR_KEYWORD, Parameter.KEYWORD_ONLY)
            ):
                raise pytest.UsageError(
                    f"{func.__qualname__}: '{fixture}' must be a required fixture argument"
                )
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

    def _container(self, kwargs: dict[str, Any]) -> Container | AsyncContainer:
        container = kwargs[self.fixture] if self.forward_container else kwargs.pop(self.fixture)
        if not isinstance(container, (Container, AsyncContainer)):
            pytest.fail(
                f"Fixture '{self.fixture}' must return a Dishka Container or AsyncContainer, "
                f"got {type(container).__name__}",
                pytrace=False,
            )
        return container

    def wrap(self, func: Callable[..., Any]) -> Callable[..., Any]:
        if inspect.iscoroutinefunction(func):
            @wraps(func)
            async def async_test(*args: Any, **kwargs: Any) -> Any:
                container = self._container(kwargs)
                for name, key in self.dependencies.items():
                    if isinstance(container, AsyncContainer):
                        kwargs[name] = await container.get(key.type_hint, component=key.component)
                    else:
                        kwargs[name] = container.get(key.type_hint, component=key.component)
                return await func(*args, **kwargs)

            return async_test

        @wraps(func)
        def sync_test(*args: Any, **kwargs: Any) -> Any:
            container = self._container(kwargs)
            if isinstance(container, AsyncContainer):
                pytest.fail(
                    f"Fixture '{self.fixture}' returned an AsyncContainer. "
                    "Use an async test or provide a synchronous Container.",
                    pytrace=False,
                )
            for name, key in self.dependencies.items():
                kwargs[name] = container.get(key.type_hint, component=key.component)
            return func(*args, **kwargs)

        return sync_test
