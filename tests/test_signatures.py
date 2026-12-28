import inspect
import sys

import pytest


def _shared() -> int:
    return 1


shared = pytest.fixture(_shared, name="shared")


def test_signature_cache_per_session(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytester.makeini("""
        [pytest]
        asyncio_default_fixture_loop_scope = function
    """)
    signature = inspect.signature
    calls = 0

    class Counter:
        # Exclude pytest's own signature lookup during fixture registration.
        @staticmethod
        @pytest.hookimpl(tryfirst=True)
        def pytest_collection() -> None:
            nonlocal calls
            calls = 0

    def count(func: object, **kwargs: object) -> inspect.Signature:
        nonlocal calls
        if func is _shared:
            calls += 1
        return signature(func, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(inspect, "signature", count)
    names = [f"test_{i}" for i in range(128)]
    pytester.makepyfile(test_shared="\n".join(
        f"def {name}(shared): pass" for name in names
    ))
    pytester.makepyfile(test_broken="raise ValueError('collection failed')")
    pytester.makepyfile(test_eviction="\n".join([
        "def test_first(shared): pass",
        *(f"def test_gap_{i}(): pass" for i in range(1024)),
        "def test_last(shared): pass",
    ]))

    def collect(*files: str) -> tuple[pytest.RunResult, int]:
        # Register the same fixture function in every in-process session.
        result = pytester.runpytest_inprocess(
            "--collect-only", "-q", *files,
            plugins=[sys.modules[__name__], Counter()],
        )
        return result, calls

    result, first = collect("test_shared.py")
    assert result.ret == pytest.ExitCode.OK
    assert result.stdout.lines[:len(names)] == [
        f"test_shared.py::{name}" for name in names
    ]
    failed, second = collect("test_shared.py", "test_broken.py")
    assert failed.ret == pytest.ExitCode.INTERRUPTED
    repeated, third = collect("test_shared.py")
    assert repeated.ret == pytest.ExitCode.OK
    evicted, last = collect("test_eviction.py")
    assert evicted.ret == pytest.ExitCode.OK
    assert (first, second, third, last) == (1, 1, 1, 2)
