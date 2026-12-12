from __future__ import annotations

from typing import TYPE_CHECKING

from dishka import FromDishka  # noqa: TC002 - resolved at collection time

if TYPE_CHECKING:

    class Unknown:
        pass


def test_unknown(value: FromDishka[Unknown]) -> None:
    pass
