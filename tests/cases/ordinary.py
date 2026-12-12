from typing import TYPE_CHECKING, Never

import pytest

if TYPE_CHECKING:
    from pathlib import Path as MissingType


@pytest.fixture
def dishka_container() -> Never:
    pytest.fail("unnecessary container")


def test_regular(tmp_path: "MissingType") -> None:
    assert tmp_path.is_dir()
