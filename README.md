# pytest-dishka

[![PyPI version](https://img.shields.io/pypi/v/pytest-dishka)](https://pypi.org/project/pytest-dishka/)
[![Python versions](https://img.shields.io/pypi/pyversions/pytest-dishka)](https://pypi.org/project/pytest-dishka/)
[![CI](https://github.com/ArakcheyevAlex/pytest-dishka/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ArakcheyevAlex/pytest-dishka/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/ArakcheyevAlex/pytest-dishka/blob/main/LICENSE)

Use [Dishka](https://dishka.readthedocs.io/) dependencies directly in pytest
tests and function-scoped fixtures. Mark a parameter with `FromDishka[T]` and keep using pytest fixtures
and parametrization alongside it.

```python
from pathlib import Path

from dishka import FromDishka


class Greeter:
    def greet(self, name: str) -> str:
        return f"Hello, {name}!"


def test_greeting(greeter: FromDishka[Greeter], tmp_path: Path) -> None:
    message = tmp_path / "welcome.txt"
    message.write_text(greeter.greet("Ada"), encoding="utf-8")
    assert message.read_text(encoding="utf-8") == "Hello, Ada!"
```

The plugin takes the container from one fixture. Your fixture controls the
scope, provider overrides and cleanup. No injection decorator is needed.

## Installation

Requires Python 3.11+, pytest 9.x, and Dishka 1.10.1 or later in the 1.x series.

```sh
uv add --dev pytest-dishka
```

Or use pip.

```sh
python -m pip install pytest-dishka
```

Pytest loads the installed plugin automatically. If you disable plugin autoload,
pass `-p pytest_dishka.plugin` and explicitly load any async runner you need.

### Install from GitHub

To install a specific release from source, use its Git tag.

```sh
uv add --dev "pytest-dishka @ git+https://github.com/ArakcheyevAlex/pytest-dishka.git@v0.2.0"
```

## Quick start

Save this as `test_greeting.py` and run `python -m pytest test_greeting.py`.

```python
from collections.abc import Iterator

import pytest
from dishka import Container, FromDishka, Provider, Scope, make_container


class Greeter:
    def greet(self, name: str) -> str:
        return f"Hello, {name}!"


@pytest.fixture
def dishka_container() -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(Greeter)
    with make_container(provider) as container:
        yield container


@pytest.mark.parametrize("name", ["Ada", "Grace"])
def test_greeting(greeter: FromDishka[Greeter], name: str) -> None:
    assert greeter.greet(name) == f"Hello, {name}!"
```

Move `dishka_container` to `conftest.py` to share it. Define another fixture
of the same name in `tests/integration/conftest.py` to supply a different
container for that directory. Pytest uses the local fixture for both direct
and nested injection. Tests whose fixture graph has no injected parameters
need no container.

## Use an existing container

The default fixture name is `dishka_container`. If your project already
provides a scoped fixture, set its name in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
dishka_container_fixture = "request_container"
```

The fixture must return or yield a Dishka container. The plugin resolves
dependencies from that exact instance. It never opens a nested scope or
closes the container. If the test explicitly requests the fixture too, the
test receives the same instance.

### Mix injected and explicit dependencies

Suppose `dishka_container` and `archive` each provide a backend name. Request
both to compare them while keeping automatic injection on the selected one.

```python
import pytest
from dishka import Container, FromDishka


@pytest.fixture
def backends(
    name: FromDishka[str],
    dishka_container: Container,
    archive: Container,
) -> tuple[str, str]:
    assert name == dishka_container.get(str)
    return name, archive.get(str)


def test_backends(backends: tuple[str, str]) -> None:
    assert backends == ("live", "archive")
```

Each argument triggers a Dishka lookup with its component. Dishka shares
cached instances within their scope and resolves `cache=False` providers
independently. A recognized annotation takes precedence over a pytest
fixture of the same name. Keep the selected container name available as
a required ordinary argument if you also want the container itself.

An injected fixture needs function scope because the selected container
can change between tests. Ordinary fixtures can still own a session root
and enter a request scope per test. For a wider fixture or one managing
a dedicated scope, request the appropriate container explicitly and call
`get` inside that scope.

### Test compatibility

| Test | Container | AsyncContainer |
| --- | --- | --- |
| `def` | Supported | Requires an async test |
| `async def` | Supported | Supported |

### Return a synchronous factory from async setup

A fixture can await dependency resolution once and return a callable that
tests use without `await`. For example, given a container providing a
request-scoped list of items, build a function that adds an item.

```python
from collections.abc import Callable

import pytest_asyncio
from dishka import FromDishka


@pytest_asyncio.fixture
async def add_item(items: FromDishka[list[str]]) -> Callable[[str], list[str]]:
    def add(item: str) -> list[str]:
        items.append(item)
        return items

    return add


def test_order(add_item: Callable[[str], list[str]]) -> None:
    assert add_item("tea") == ["tea"]
```

Async setup works with either container type. Synchronous fixtures require
a synchronous `Container`, even when the consuming test is async.

Install the runner with `uv add --dev pytest-asyncio`. In strict mode use
`@pytest_asyncio.fixture` for async fixtures and `@pytest.mark.asyncio` for
async tests. With `asyncio_mode = "auto"`, ordinary `@pytest.fixture` works
for async fixtures and async tests need no marker.

In the [runnable example](examples/test_async.py), the session fixture owns
the root on the session loop. A function fixture enters and closes a fresh
request scope on the test loop. Use `@pytest_asyncio.fixture(loop_scope=...)`
to set loop scope explicitly in either mode. Keep loop-bound services on
the loop that uses them. The plugin delegates loop management to the runner.

### Use a service during fixture cleanup

An injected fixture can keep using the same service after `yield`. Pytest
runs this cleanup even if the test fails, before the container fixture
closes its scope. If lookup or setup fails before `yield`, pytest still
tears down resources that finished setup. The plugin never closes the
container.

The [runnable example](examples/test_yield.py) adds a user during setup
and removes it from the injected registry during teardown.

| Fixture | Container | AsyncContainer |
| --- | --- | --- |
| `def` with `return` | Resolve synchronously | Setup error |
| `def` with `yield` | Resolve synchronously | Setup error |
| `async def` with `return` | Resolve synchronously | Await resolution |
| `async def` with `yield` | Resolve synchronously | Await resolution |

## Select a container by marker

If your suite already marks database tests with `pg`, map that mark to a
fixture in `pyproject.toml`. Register the marker as usual.

```toml
[tool.pytest.ini_options]
markers = ["pg: tests that use PostgreSQL"]
dishka_container_fixture = "request_container"
dishka_container_fixtures = [
    "pg = pg_request_container",
]
```

For example, suppose both fixtures provide a `str` identifying the backend.
These tests can run together in one invocation.

```python
import pytest
from dishka import FromDishka


@pytest.fixture
def view(backend: FromDishka[str]) -> str:
    return backend.upper()


@pytest.fixture
def title(view: str) -> str:
    return f"Backend: {view}"


def test_default(title: str) -> None:
    assert title == "Backend: MEMORY"


@pytest.mark.pg
def test_database(title: str) -> None:
    assert title == "Backend: POSTGRES"
```

The mark on `test_database` selects `pg_request_container` for `view` through
`title`. Neither test needs to request a container or a service directly.

In `pytest.ini`, put each `marker = fixture` pair on an indented line under
`dishka_container_fixtures =`. Use valid identifiers and list each marker
once. Unmapped marks have no effect. Multiple matching marks must select
the same fixture or collection fails.

Module-level `pytestmark`, class marks and function marks apply to all
parameter sets. Marks on individual `pytest.param` values do not select a
container because pytest needs the fixture signature before parametrization.
All injected arguments use the selected fixture. Pytest handles its setup
and teardown, including any async loop scope. The plugin never requests
the other fixture, though tests can still request fixtures explicitly.

## Examples

- [Fixtures and parametrization](https://github.com/ArakcheyevAlex/pytest-dishka/blob/main/examples/test_sync.py) combines an injected service with `tmp_path`.
- [Async request scope](https://github.com/ArakcheyevAlex/pytest-dishka/blob/main/examples/test_async.py) shows an injected cart and the same cart resolved directly from the container.
- [Named components](https://github.com/ArakcheyevAlex/pytest-dishka/blob/main/examples/test_components.py) uses `Annotated[str, FromComponent("replica")]` to select a second provider for the same type.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Pytest looks for a fixture named after your dependency | Check plugin discovery with `python -m pytest --trace-config`. Use the names `FromDishka` and `FromComponent` directly for deferred annotations. |
| Pytest cannot find `dishka_container` | Define it in a visible `conftest.py` or configure the existing fixture name. |
| A dependency type cannot be resolved during collection | Import the injected class at module level at runtime. Ordinary fixture annotations may use `TYPE_CHECKING`. |
| A fixture has class, module, package or session scope | Switch the injected fixture to function scope or request a compatible container explicitly and call `get`. |
| The selected container must be a required fixture argument | Rename the injected parameter or remove the default from the explicit container argument. Check marker mappings too. |
| A container fixture returns an invalid value | Return or yield a Dishka `Container` or `AsyncContainer` from the named fixture. |
| Dishka cannot find a provider | Check the type, component and active scope of the fixture. A request-scoped provider needs a container in that scope. |

Injection applies to test functions, methods and function-scoped
fixtures. Parametrize ordinary test
arguments or the container fixture itself. Reserve injected names for Dishka.
Hypothesis and custom collectors have not been verified.

## Development

```sh
uv sync --locked
uv run ruff check .
uv run mypy
uv run python scripts/check_readme.py
uv run pytest
uv build
```

Mypy checks the plugin, examples, scripts and tests, including the Python
files in `tests/cases` that pytester runs in subprocesses. The README check
applies the same settings to each Python block independently.

The suite includes the examples and subprocess tests using pytester. CI
builds the wheel from the source distribution and runs the suite against the
installed package. See the [changelog](https://github.com/ArakcheyevAlex/pytest-dishka/blob/main/CHANGELOG.md) for version history.

## License

[MIT](https://github.com/ArakcheyevAlex/pytest-dishka/blob/main/LICENSE)
