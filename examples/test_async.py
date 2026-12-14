"""Reuse the request scope owned by an async fixture."""

from collections.abc import AsyncIterator, Callable

import pytest
import pytest_asyncio
from dishka import AsyncContainer, FromDishka, Provider, Scope, make_async_container


class Cart:
    def __init__(self) -> None:
        self.items: list[str] = []


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def root() -> AsyncIterator[AsyncContainer]:
    provider = Provider(scope=Scope.REQUEST)
    provider.provide(Cart)
    async with make_async_container(provider) as container:
        yield container


@pytest_asyncio.fixture(loop_scope="function")
async def dishka_container(root: AsyncContainer) -> AsyncIterator[AsyncContainer]:
    async with root() as request:
        yield request


@pytest_asyncio.fixture
async def add_item(cart: FromDishka[Cart]) -> Callable[[str], None]:
    return cart.items.append


@pytest.mark.asyncio
async def test_shared_cart(
    add_item: Callable[[str], None],
    cart: FromDishka[Cart],
    dishka_container: AsyncContainer,
) -> None:
    add_item("tea")
    same_cart = await dishka_container.get(Cart)
    assert same_cart is cart
    assert same_cart.items == ["tea"]
