from collections.abc import AsyncIterator

import pytest_asyncio
from dishka import AsyncContainer, FromDishka, make_async_container


@pytest_asyncio.fixture
async def dishka_container() -> AsyncIterator[AsyncContainer]:
    container = make_async_container()
    try:
        yield container
    finally:
        await container.close()


def test_wrong_mode(value: FromDishka[int]) -> None:
    message = f"unexpectedly injected {value!r} into a synchronous test"
    raise AssertionError(message)
