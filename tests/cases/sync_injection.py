from collections.abc import Iterator
from typing import TYPE_CHECKING, Annotated

import pytest
from dishka import Container, FromComponent, FromDishka, Provider, Scope, make_container

if TYPE_CHECKING:
    from pathlib import Path


OTHER_VALUE = 42


@pytest.fixture(params=[3, 5])
def dishka_container(request: pytest.FixtureRequest) -> Iterator[Container]:
    provider = Provider(scope=Scope.APP)
    provider.provide(lambda: request.param, provides=int)
    other = Provider(scope=Scope.APP, component="other")
    other.provide(lambda: OTHER_VALUE, provides=int)
    with make_container(provider, other) as container:
        yield container


class TestNumbers:
    @pytest.mark.parametrize("factor", [2, 4])
    def test_multiply(
        self,
        value: FromDishka[int],
        factor: int,
        tmp_path: "Path",
        *,
        other: Annotated[int, FromComponent("other")],
    ) -> None:
        assert isinstance(self, TestNumbers)
        assert value * factor in {6, 10, 12, 20}
        assert other == OTHER_VALUE
        assert tmp_path.is_dir()


def test_visible_container(dishka_container: Container, value: FromDishka[int]) -> None:
    assert value == dishka_container.get(int)
