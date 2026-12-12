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


def test_container_selection_by_marker(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        asyncio_mode = auto
        markers =
            pg
            slow
            database
        dishka_container_fixture = request_container
        dishka_container_fixtures =
            pg = pg_request_container
            database = pg_request_container
    """)
    pytester.makeconftest(_case("marked_containers"))
    pytester.makepyfile(
        test_mixed=_case("mixed_suite"),
        test_module=_case("marked_module"),
    )
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=7)


@pytest.mark.parametrize(
    ("mapping", "error"),
    [
        ("pg", "Expected marker = fixture"),
        ("pg = bad name", "Expected marker = fixture"),
        ("pg = class", "avoid Python keywords"),
        ("pg = one\n    pg = two", "duplicate marker 'pg'"),
    ],
)
def test_invalid_mapping(pytester: pytest.Pytester, mapping: str, error: str) -> None:
    pytester.makeini(f"[pytest]\ndishka_container_fixtures =\n    {mapping}")
    result = pytester.runpytest_subprocess("-q")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert error in str(result.stderr)


def test_non_string_mapping(pytester: pytest.Pytester) -> None:
    (pytester.path / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\ndishka_container_fixtures = [42]\n",
        encoding="utf-8",
    )
    result = pytester.runpytest_subprocess("-q")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "dishka_container_fixtures" in str(result.stderr)


def test_conflicting_markers(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        markers =
            pg
            slow
        dishka_container_fixtures =
            pg = one
            slow = two
    """)
    pytester.makepyfile("""
        import pytest
        from dishka import FromDishka

        pytestmark = pytest.mark.pg

        @pytest.mark.slow
        def test_conflict(value: FromDishka[str]) -> None:
            pass
    """)
    result = pytester.runpytest_subprocess("-q")
    assert result.ret != 0
    output = str(result.stdout) + str(result.stderr)
    assert "test_conflict: conflicting dishka_container_fixtures" in output
    assert "pg = one, slow = two" in output
