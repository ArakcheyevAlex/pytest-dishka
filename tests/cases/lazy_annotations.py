from pathlib import Path
from typing import Annotated, Never


def unexpected() -> Never:
    raise AssertionError("annotation evaluated during collection")


def test_plain(tmp_path: Annotated[Path, unexpected()]) -> None:
    assert tmp_path.is_dir()
