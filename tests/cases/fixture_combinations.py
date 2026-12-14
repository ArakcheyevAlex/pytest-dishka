from collections.abc import Iterator

import pytest
from dishka import Container, FromDishka, Provider, Scope, make_container


@pytest.fixture(scope="session")
def combinations() -> Iterator[list[str]]:
    seen: list[str] = []
    yield seen
    assert sorted(seen) == ["a1", "a2", "b1", "b2"]


@pytest.fixture
def events() -> Iterator[list[str]]:
    log: list[str] = []
    yield log
    assert log == ["open", "view", "test", "cleanup", "close"]


@pytest.fixture(params=["a", "b"])
def dishka_container(
    request: pytest.FixtureRequest,
    events: list[str],
) -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(lambda: request.param, provides=str)
    with make_container(provider) as container:
        events.append("open")
        yield container
    events.append("close")


@pytest.fixture(params=[1, 2])
def view(
    source: FromDishka[str],
    request: pytest.FixtureRequest,
    events: list[str],
) -> str:
    events.append("view")
    # Exercise cleanup on a returning fixture.
    request.addfinalizer(lambda: events.append("cleanup"))  # noqa: PT021
    return f"{source}{request.param}"


@pytest.fixture
def nested(view: str) -> str:
    return view


def test_combinations(
    nested: str,
    view: str,
    events: list[str],
    combinations: list[str],
) -> None:
    assert nested == view
    combinations.append(nested)
    events.append("test")
