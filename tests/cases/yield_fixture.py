from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from dishka import (
    AsyncContainer,
    Container,
    FromDishka,
    Provider,
    Scope,
    make_async_container,
    make_container,
)


def record(event: str) -> None:
    with Path("events").open("a", encoding="utf-8") as log:
        log.write(f"{event}\n")


class Service:
    active = True

    def use(self, event: str) -> None:
        assert self.active
        record(event)


def resource() -> Iterator[Service]:
    service = Service()
    record("open")
    yield service
    service.active = False
    record("closed")


def lookup(service: Service) -> str:
    service.use("lookup")
    message = "lookup failed"
    raise LookupError(message)


def services() -> Provider:
    provider = Provider(scope=Scope.APP)
    provider.provide(resource)
    provider.provide(lookup)
    return provider


@pytest.fixture
def dishka_container() -> Iterator[Container]:
    with make_container(services()) as container:
        yield container
        record("owner")


@pytest_asyncio.fixture
async def async_container() -> AsyncIterator[AsyncContainer]:
    async with make_async_container(services()) as container:
        yield container
        record("owner")


def setup(service: Service, outcome: str) -> None:
    service.use("setup")
    if outcome == "setup":
        message = "setup failed"
        raise RuntimeError(message)


class Scenarios:
    @pytest.mark.parametrize("outcome", ["pass", "fail", "setup"])
    def test_use(self, view: Service, outcome: str) -> None:
        view.use(outcome)
        if outcome == "fail":
            pytest.fail("test failed")

    def test_lookup(self, broken: str) -> None:
        pytest.fail(broken)


class TestSync(Scenarios):
    @pytest.fixture
    def view(self, service: FromDishka[Service], outcome: str) -> Iterator[Service]:
        setup(service, outcome)
        yield service
        service.use("cleanup")

    @pytest.fixture
    def broken(self, value: FromDishka[str]) -> Iterator[str]:
        record("unexpected setup")
        yield value
        record("unexpected cleanup")


class TestAsync(Scenarios):
    @pytest_asyncio.fixture
    async def view(
        self, service: FromDishka[Service], outcome: str,
    ) -> AsyncIterator[Service]:
        setup(service, outcome)
        yield service
        service.use("cleanup")

    @pytest_asyncio.fixture
    async def broken(self, value: FromDishka[str]) -> AsyncIterator[str]:
        record("unexpected setup")
        yield value
        record("unexpected cleanup")
