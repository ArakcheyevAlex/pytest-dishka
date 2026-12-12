"""Check each Python example independently and keep README line numbers."""

import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> int:
    """Run mypy on the Python blocks and return its exit status."""
    readme = Path("README.md").read_text(encoding="utf-8")
    blocks = re.finditer(r"^```python\n(.*?)^```$", readme, re.MULTILINE | re.DOTALL)
    with TemporaryDirectory() as directory:
        paths: list[Path] = []
        for block in blocks:
            line = readme.count("\n", 0, block.start(1)) + 1
            path = Path(directory) / f"README_L{line}.py"
            path.write_text("\n" * (line - 1) + block.group(1), encoding="utf-8")
            paths.append(path)
        if not paths:
            message = "No Python examples found in README.md"
            raise SystemExit(message)
        return subprocess.call(  # noqa: S603 - paths are generated above
            [sys.executable, "-m", "mypy", *paths],
        )


if __name__ == "__main__":
    sys.exit(main())
