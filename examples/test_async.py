"""Reuse the request scope owned by an async fixture."""

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from dishka import AsyncContainer, FromDishka, Provider, Scope, make_async_container


class Cart:
    def __init__(self) -> None:
        self.items: list[str] = []


@pytest_asyncio.fixture
async def dishka_container() -> AsyncIterator[AsyncContainer]:
    provider = Provider(scope=Scope.REQUEST)
    provider.provide(Cart)
    root = make_async_container(provider)
    try:
        async with root() as request:
            yield request
    finally:
        await root.close()


@pytest.mark.asyncio
async def test_shared_cart(
    cart: FromDishka[Cart],
    dishka_container: AsyncContainer,
) -> None:
    cart.items.append("tea")
    same_cart = await dishka_container.get(Cart)
    assert same_cart is cart
    assert same_cart.items == ["tea"]
