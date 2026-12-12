import pytest
from dishka import FromDishka

pytestmark = pytest.mark.pg


@pytest.mark.parametrize("suffix", ["one", "two"])
async def test_module(value: FromDishka[str], suffix: str, events: list[str]) -> None:
    assert value + suffix == "pg" + suffix
    assert events == ["open pg"]
