"""Exercise collection and execution in an isolated pytest process."""

import sys
from pathlib import Path

import pytest


def _case(name: str) -> str:
    return (Path(__file__).parent / "cases" / f"{name}.py").read_text(encoding="utf-8")


def test_sync_injection(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_case("sync_injection"))
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=6)


def test_async_scope_and_postponed_annotations(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        dishka_container_fixture = request_container
        asyncio_mode = auto
    """)
    pytester.makepyfile(_case("async_scope"))
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_ordinary_tests_do_not_request_container(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_case("ordinary"))
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_async_container_in_sync_test(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_case("wrong_mode"))
    result = pytester.runpytest_subprocess("-q")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*returned an AsyncContainer*"])


def test_unknown_dependency_type(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_case("unknown_dependency"))
    result = pytester.runpytest_subprocess("-q")
    assert result.ret != 0
    assert "Import the dependency at runtime" in str(result.stdout) + str(result.stderr)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="lazy annotations")
def test_unrelated_annotations_remain_lazy(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_case("lazy_annotations"))
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)
