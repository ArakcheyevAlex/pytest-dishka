"""Remove a temporary user before the registry's container closes."""

from collections.abc import Iterator

import pytest
from dishka import Container, FromDishka, Provider, Scope, make_container


class Registry:
    def __init__(self) -> None:
        self.users: set[str] = set()


@pytest.fixture
def dishka_container() -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(Registry)
    with make_container(provider) as container:
        yield container
        assert not container.get(Registry).users


@pytest.fixture
def username(registry: FromDishka[Registry]) -> Iterator[str]:
    registry.users.add("Ada")
    yield "Ada"
    registry.users.remove("Ada")


def test_registered(username: str, registry: FromDishka[Registry]) -> None:
    assert username in registry.users
