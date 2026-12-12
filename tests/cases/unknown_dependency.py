from __future__ import annotations

from typing import TYPE_CHECKING

from dishka import FromDishka

if TYPE_CHECKING:
    class Unknown:
        pass


def test_unknown(value: FromDishka[Unknown]) -> None:
    pass
