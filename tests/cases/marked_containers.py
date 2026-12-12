from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio
from dishka import AsyncContainer, Provider, Scope, make_async_container


@pytest.fixture
def events() -> Iterator[list[str]]:
    log: list[str] = []
    yield log
    assert log in ([], ["open default", "close default"], ["open pg", "close pg"])


def _container(prefix: str) -> AsyncContainer:
    provider = Provider(scope=Scope.APP)
    provider.provide(lambda: prefix, provides=str)
    provider.provide(lambda: len(prefix), provides=int)
    return make_async_container(provider)


@pytest_asyncio.fixture
async def request_container(events: list[str]) -> AsyncIterator[AsyncContainer]:
    events.append("open default")
    async with _container("default") as container:
        yield container
    events.append("close default")


@pytest_asyncio.fixture(loop_scope="module")
async def pg_request_container(events: list[str]) -> AsyncIterator[AsyncContainer]:
    events.append("open pg")
    async with _container("pg") as container:
        yield container
    events.append("close pg")
