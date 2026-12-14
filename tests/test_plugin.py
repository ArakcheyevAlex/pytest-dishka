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


def test_nested_fixtures(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        markers =
            pg
            slow
            database
        dishka_container_fixtures =
            pg = pg_container
            database = pg_container
    """)
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile(
        test_routes="""
            import pytest
            from dishka import FromDishka

            @pytest.mark.slow
            @pytest.mark.parametrize("number", [pytest.param(1, marks=pytest.mark.pg)])
            def test_default(nested, number):
                assert nested == "[MEMORY]"

            @pytest.mark.pg
            def test_function(nested):
                assert nested == "[PG]"

            @pytest.mark.database
            class TestBackend:
                def test_class(self, nested):
                    assert nested == "[PG]"

                @pytest.mark.pg
                def test_both(self, nested, source: FromDishka[str]):
                    assert (nested, source) == ("[PG]", "pg")
        """,
        test_module="""
            import pytest
            pytestmark = pytest.mark.pg

            def test_module(nested):
                assert nested == "[PG]"
        """,
    )
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=5)


def test_local_override_chain(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        dishka_container_fixture = local_container
    """)
    pytester.makeconftest(_case("nested_fixtures") + """

@pytest.fixture
def local_container():
    pytest.fail("shadowed container")
""")
    child = pytester.mkdir("child")
    (child / "conftest.py").write_text("""
import pytest

@pytest.fixture
def local_container(pg_container):
    return pg_container

@pytest.fixture
def forwarded(view):
    return view

@pytest.fixture
def view(forwarded):
    return forwarded + "!"
""", encoding="utf-8")
    (child / "test_local.py").write_text("""
def test_local(nested):
    assert nested == "[PG!]"
""", encoding="utf-8")
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_fixture_combinations(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(_case("fixture_combinations"))
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=4)


def test_nested_conflict(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        markers =
            pg
            memory
        dishka_container_fixtures =
            pg = pg_container
            memory = dishka_container
    """)
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile("""
        import pytest

        @pytest.mark.pg
        @pytest.mark.memory
        def test_nested(nested):
            pass
    """)
    result = pytester.runpytest_subprocess("--collect-only")
    assert result.ret != 0
    output = str(result.stdout) + str(result.stderr)
    assert "test_nested: conflicting dishka_container_fixtures" in output
    assert "pg = pg_container, memory = dishka_container" in output


def test_fixture_graph_errors(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile(
        test_cycle="""
            import pytest

            @pytest.fixture
            def dishka_container(nested):
                return nested

            def test_cycle(nested):
                pass
        """,
        test_scope="""
            import pytest

            @pytest.fixture(scope="module")
            def wide(nested):
                return nested

            def test_scope(wide):
                pass
        """,
    )
    result = pytester.runpytest_subprocess("-q")
    result.assert_outcomes(errors=2)
    assert "recursive dependency" in str(result.stdout)
    assert "ScopeMismatch" in str(result.stdout)
