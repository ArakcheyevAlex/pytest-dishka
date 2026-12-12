from pathlib import Path
from typing import Annotated, Never


def unexpected() -> Never:
    message = "annotation evaluated during collection"
    raise AssertionError(message)


def test_plain(tmp_path: Annotated[Path, unexpected()]) -> None:
    assert tmp_path.is_dir()
