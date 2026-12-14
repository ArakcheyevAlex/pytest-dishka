from asyncio import AbstractEventLoop, get_running_loop
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import pytest
import pytest_asyncio
from dishka import (
    AsyncContainer,
    FromDishka,
    Has,
    Provider,
    Scope,
    make_async_container,
)


@dataclass
class Service:
    name: str
    loop: AbstractEventLoop


class Replacement:
    pass


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def root() -> AsyncIterator[AsyncContainer]:
    session_loop = get_running_loop()
    events: list[str] = []

    async def original() -> AsyncIterator[Service]:
        yield Service("original", get_running_loop())
        events.append("closed original")

    async def replacement() -> AsyncIterator[Service]:
        yield Service("replacement", get_running_loop())
        events.append("closed replacement")

    async def session_resource() -> AsyncIterator[AbstractEventLoop]:
        yield session_loop
        events.append("closed root")

    provider = Provider(scope=Scope.REQUEST)
    provider.provide(session_resource, scope=Scope.APP)
    provider.from_context(Replacement)
    provider.provide(original)
    provider.provide(replacement, when=Has(Replacement))
    async with make_async_container(provider) as container:
        assert await container.get(AbstractEventLoop) is session_loop
        yield container
        assert events == ["closed replacement", "closed original"]
    assert events == ["closed replacement", "closed original", "closed root"]


@pytest_asyncio.fixture(loop_scope="function")
async def dishka_container(
    root: AsyncContainer,
    override: Replacement | None,
) -> AsyncIterator[AsyncContainer]:
    assert await root.get(AbstractEventLoop) is not get_running_loop()
    context = {Replacement: override} if override else {}
    async with root(context=context) as scoped:
        yield scoped
        service = await scoped.get(Service)
        assert service.loop is get_running_loop()


@pytest_asyncio.fixture
async def make_label(service: FromDishka[Service]) -> Callable[[str], str]:
    return lambda value: f"{service.name}:{value}"


@pytest_asyncio.fixture
async def make_pair(
    service: FromDishka[Service],
) -> Callable[[int], tuple[Service, int]]:
    return lambda value: (service, value)


@pytest_asyncio.fixture
async def view(service: FromDishka[Service]) -> str:
    return service.name.upper()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("override", "expected"),
    [(Replacement(), "replacement"), (None, "original")],
)
async def test_factories(
    expected: str,
    make_label: Callable[[str], str],
    make_pair: Callable[[int], tuple[Service, int]],
    view: str,
    service: FromDishka[Service],
) -> None:
    assert service.loop is get_running_loop()
    assert service.name == expected
    assert view == expected.upper()
    assert make_label("item") == f"{expected}:item"
    same, number = make_pair(1)
    assert same is service
    assert number == 1
