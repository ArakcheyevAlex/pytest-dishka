from __future__ import annotations

from asyncio import to_thread
from typing import TYPE_CHECKING

import pytest
from dishka import AsyncContainer, FromDishka, Provider, Scope, make_async_container

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path as OnlyForTypeChecking


class RequestState:
    pass


@pytest.fixture
async def request_container() -> AsyncIterator[AsyncContainer]:
    provider = Provider(scope=Scope.REQUEST)
    provider.provide(RequestState)
    root = make_async_container(provider)
    try:
        async with root() as scoped:
            yield scoped
    finally:
        await root.close()


async def test_same_object(
    first: FromDishka[RequestState],
    second: FromDishka[RequestState],
    tmp_path: OnlyForTypeChecking,
) -> None:
    assert first is second
    assert await to_thread(tmp_path.is_dir)
