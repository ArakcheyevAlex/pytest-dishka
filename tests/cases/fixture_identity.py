from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, NamedTuple

import pytest
from dishka import Container, FromComponent, FromDishka, Provider, Scope, make_container

if TYPE_CHECKING:
    from collections.abc import Iterator


class Service:
    pass


class Token:
    pass


@pytest.fixture(scope="session")
def dishka_container() -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(Service)
    provider.provide(Token, cache=False)
    replica = Provider(scope=Scope.APP, component="replica")
    replica.provide(Service)
    with make_container(provider, replica) as root:
        yield root


@pytest.fixture
def second_container() -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(Service)
    with make_container(provider) as other:
        yield other


@pytest.fixture(scope="module")
def service() -> Service:
    pytest.fail("the injected parameter should take precedence")


class Sources(NamedTuple):
    container: Container
    service: Service
    replica: Service
    first: Token
    second: Token


@pytest.fixture
def sources(
    dishka_container: Container,
    service: FromDishka[Service],
    replica: Annotated[Service, FromComponent("replica")],
    first: FromDishka[Token],
    second: FromDishka[Token],
) -> Sources:
    assert replica is dishka_container.get(Service, component="replica")
    assert replica is not service
    return Sources(dishka_container, service, replica, first, second)


@pytest.fixture
def nested(
    sources: Sources,
    service: FromDishka[Service],
) -> Sources:
    assert service is sources.service
    return sources


def test_access(
    nested: Sources,
    service: FromDishka[Service],
    token: FromDishka[Token],
    dishka_container: Container,
    second_container: Container,
) -> None:
    assert nested.container is dishka_container
    assert nested.service is service is dishka_container.get(Service)
    other = second_container.get(Service)
    assert other is not service
    assert other is not nested.replica
    assert nested.first is not nested.second
    assert token is not nested.first
    assert token is not nested.second
