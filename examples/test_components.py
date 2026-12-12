"""Resolve two values of the same type from different Dishka components."""

from typing import Annotated

import pytest
from dishka import FromComponent, FromDishka, Provider, Scope, make_container


@pytest.fixture
def dishka_container():
    primary = Provider(scope=Scope.APP)
    primary.provide(lambda: "primary.example", provides=str)
    replica = Provider(scope=Scope.APP, component="replica")
    replica.provide(lambda: "replica.example", provides=str)
    with make_container(primary, replica) as container:
        yield container


def test_hosts(
    writer: FromDishka[str],
    reader: Annotated[str, FromComponent("replica")],
):
    assert writer == "primary.example"
    assert reader == "replica.example"
