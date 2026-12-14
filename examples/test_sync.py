"""Use a service alongside parametrization and a built-in fixture."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from dishka import Container, FromDishka, Provider, Scope, make_container


class Greeter:
    def greet(self, name: str) -> str:
        return f"Hello, {name}!"


@pytest.fixture
def dishka_container() -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(Greeter)
    with make_container(provider) as container:
        yield container


@pytest.fixture
def message(greeter: FromDishka[Greeter], name: str, tmp_path: Path) -> Path:
    path = tmp_path / "welcome.txt"
    path.write_text(greeter.greet(name), encoding="utf-8")
    return path


@pytest.mark.parametrize("name", ["Ada", "Grace"])
def test_welcome(message: Path, name: str) -> None:
    assert message.read_text(encoding="utf-8") == f"Hello, {name}!"
