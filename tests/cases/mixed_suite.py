import pytest
from dishka import FromDishka


async def test_default(value: FromDishka[str], events: list[str]) -> None:
    assert value == "default"
    assert events == ["open default"]


@pytest.mark.slow
@pytest.mark.parametrize("factor", [pytest.param(2, marks=pytest.mark.pg)])
async def test_unmapped(value: FromDishka[str], factor: int) -> None:
    assert value * factor == "defaultdefault"


@pytest.mark.pg
@pytest.mark.database
async def test_function(
    value: FromDishka[str],
    size: FromDishka[int],
    events: list[str],
) -> None:
    assert value == "pg"
    assert size == len(value)
    assert events == ["open pg"]


@pytest.mark.pg
class TestMarked:
    async def test_method(self, value: FromDishka[str]) -> None:
        assert value == "pg"

    def test_ordinary(self, events: list[str]) -> None:
        assert events == []
