from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import pytest
from dishka import AsyncContainer, FromDishka, Provider, Scope, make_async_container

if TYPE_CHECKING:
    from pathlib import Path as OnlyForTypeChecking


@pytest.fixture
async def request_container() -> AsyncIterator[AsyncContainer]:
    provider = Provider(scope=Scope.REQUEST)
    provider.provide(lambda: object(), provides=object)
    root = make_async_container(provider)
    try:
        async with root() as scoped:
            yield scoped
    finally:
        await root.close()


async def test_same_object(
    first: FromDishka[object], second: FromDishka[object],
    tmp_path: OnlyForTypeChecking,
) -> None:
    assert first is second
    assert tmp_path.is_dir()
