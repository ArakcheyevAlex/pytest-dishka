from collections.abc import Iterator

import pytest
from dishka import Container, FromDishka, Provider, Scope, make_container


@pytest.fixture
def events() -> Iterator[list[str]]:
    log: list[str] = []
    yield log
    assert log in (
        [],  # A dependency cycle can prevent container setup.
        ["open memory", "close memory"],
        ["open pg", "close pg"],
    )


def backend(name: str, events: list[str]) -> Iterator[Container]:
    events.append(f"open {name}")
    provider = Provider(scope=Scope.APP)
    provider.provide(lambda: name, provides=str)
    with make_container(provider) as container:
        yield container
    events.append(f"close {name}")


@pytest.fixture
def dishka_container(events: list[str]) -> Iterator[Container]:
    yield from backend("memory", events)


@pytest.fixture
def pg_container(events: list[str]) -> Iterator[Container]:
    yield from backend("pg", events)


@pytest.fixture
def view(source: FromDishka[str], events: list[str]) -> str:
    assert events == [f"open {source}"]
    return source.upper()


@pytest.fixture
def nested(view: str) -> str:
    return f"[{view}]"
