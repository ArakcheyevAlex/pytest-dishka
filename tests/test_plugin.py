"""Exercise collection and execution in an isolated pytest process."""

import json
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

from pytest_dishka.mapping import parse_mappings


def _case(name: str) -> str:
    return (Path(__file__).parent / "cases" / f"{name}.py").read_text(encoding="utf-8")


_SUCCESS_CASES = (
    "sync_injection", "ordinary", "fixture_combinations", "fixture_identity",
)


class _Phase(NamedTuple):
    when: str
    outcome: str


class _SuccessRun(NamedTuple):
    exit_code: int
    reports: dict[str, list[_Phase]]
    output: str

    def assert_passes(self, case: str, count: int) -> None:
        files = {node.partition("::")[0] for node in self.reports}
        assert files <= {f"test_{name}.py" for name in _SUCCESS_CASES}, self.output
        # A failed test affects the process status even for its passing siblings.
        failed = any(
            phase.outcome == "failed"
            for phases in self.reports.values()
            for phase in phases
        )
        expected = pytest.ExitCode.TESTS_FAILED if failed else pytest.ExitCode.OK
        assert self.exit_code == expected, self.output
        results = {
            node: phases
            for node, phases in self.reports.items()
            if node.startswith(f"test_{case}.py::")
        }
        assert len(results) == count, self.output
        for node, phases in results.items():
            assert phases == [
                _Phase("setup", "passed"),
                _Phase("call", "passed"),
                _Phase("teardown", "passed"),
            ], (node, self.output)


@pytest.fixture(scope="module")
def success_cache() -> list[_SuccessRun]:
    return []


@pytest.fixture
def success_run(
    pytester: pytest.Pytester, success_cache: list[_SuccessRun],
) -> _SuccessRun:
    if not success_cache:
        pytester.makeconftest("""
            import json
            from pathlib import Path

            reports = {}

            def pytest_runtest_logreport(report):
                outcome = "xfail" if hasattr(report, "wasxfail") else report.outcome
                reports.setdefault(report.nodeid, []).append([report.when, outcome])

            def pytest_sessionfinish():
                Path("reports.json").write_text(json.dumps(reports), encoding="utf-8")
        """)
        files = {f"test_{name}": _case(name) for name in _SUCCESS_CASES}
        pytester.makepyfile(**files)
        result = pytester.runpytest_subprocess("-q", *(f"{name}.py" for name in files))
        path = pytester.path / "reports.json"
        raw = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )
        reports = {
            node: [_Phase(*phase) for phase in phases]
            for node, phases in raw.items()
        }
        output = result.stdout.str() + result.stderr.str()
        success_cache.append(_SuccessRun(result.ret, reports, output))
    return success_cache[0]


def test_sync_injection(success_run: _SuccessRun) -> None:
    success_run.assert_passes("sync_injection", 6)


def test_async_scope_and_postponed_annotations(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        dishka_container_fixture = request_container
        asyncio_mode = auto
    """)
    pytester.makepyfile(_case("async_scope"))
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_ordinary_tests_do_not_request_container(success_run: _SuccessRun) -> None:
    success_run.assert_passes("ordinary", 1)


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


@pytest.mark.skipif(sys.version_info < (3, 14), reason="lazy annotations")
def test_method_annotation_scope(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        from pathlib import Path
        from typing import Annotated

        import pytest
        from dishka import FromComponent, Provider, Scope, make_container

        COMPONENT = "default"
        evaluations = []

        def unexpected():
            evaluations.append("evaluated")

        @pytest.fixture
        def dishka_container():
            default = Provider(scope=Scope.APP, component="default")
            default.provide(lambda: "primary", provides=str)
            replica = Provider(scope=Scope.APP, component="replica")
            replica.provide(lambda: "secondary", provides=str)
            with make_container(default, replica) as container:
                yield container

        class TestBackend:
            COMPONENT = "replica"

            @pytest.fixture
            def view(self, source: Annotated[str, FromComponent(COMPONENT)]):
                return source.upper()

            def test_read(
                self,
                request: TypeOnly,
                tmp_path: Annotated[Path, unexpected()],
                value: Annotated[str, FromComponent(COMPONENT)],
                view,
            ):
                assert value == "secondary"
                assert view == "SECONDARY"
                assert evaluations == []
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="lazy annotations")
def test_fixture_annotation_closure(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile("""
        from typing import TYPE_CHECKING

        import pytest
        from dishka import FromDishka

        Source = int

        def make_view():
            if TYPE_CHECKING:
                from pathlib import Path

            Source = str

            @pytest.fixture
            def view(tmp_path: Path, source: FromDishka[Source]):
                return tmp_path / source

            return view

        view = make_view()

        def test_read(view, tmp_path):
            assert view == tmp_path / "memory"
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="lazy annotations")
def test_empty_dependency_cell_shadows_global(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile("""
        from typing import TYPE_CHECKING

        import pytest
        from dishka import FromDishka

        Source = str

        def make_view():
            if TYPE_CHECKING:
                from pathlib import Path as Source

            @pytest.fixture
            def view(source: FromDishka[Source]):
                return source

            return view

        view = make_view()

        def test_read(view):
            assert view == "memory"
    """)
    result = pytester.runpytest_subprocess("--collect-only")
    assert result.ret != 0
    output = str(result.stdout) + str(result.stderr)
    assert "view.source: cannot resolve Dishka annotation" in output
    assert "Source" in output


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
def test_invalid_mapping(mapping: str, error: str) -> None:
    with pytest.raises(pytest.UsageError, match=error):
        parse_mappings(mapping.splitlines())


def test_malformed_ini_mapping(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\ndishka_container_fixtures =\n    pg")
    result = pytester.runpytest_subprocess("-q")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "dishka_container_fixtures: invalid entry 'pg'." in str(result.stderr)
    assert "Expected marker = fixture" in str(result.stderr)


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


def test_fixture_combinations(success_run: _SuccessRun) -> None:
    success_run.assert_passes("fixture_combinations", 4)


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


_WIDE_SCOPES = ("class", "module", "package", "session")
_ANNOTATION_ERRORS = {
    "unresolved": (
        "source: FromDishka[Missing]",
        "view.source: cannot resolve Dishka annotation",
    ),
    "missing-attribute": (
        "source: FromDishka[pytest.Missing]",
        "view.source: cannot resolve Dishka annotation",
    ),
    "collision": (
        "dishka_container: FromDishka[str]",
        "view.dishka_container: selected container",
    ),
}


class _CollectionRun(NamedTuple):
    exit_code: int
    errors: dict[str, list[str]]
    output: str

    def error_for(self, case: str) -> str:
        assert self.exit_code == pytest.ExitCode.INTERRUPTED, self.output
        expected = {f"test_{key}.py" for key in (*_WIDE_SCOPES, *_ANNOTATION_ERRORS)}
        assert self.errors.keys() <= expected, self.output
        errors = self.errors.get(f"test_{case}.py", [])
        assert len(errors) == 1, self.output
        return errors[0]


@pytest.fixture(scope="module")
def collection_cache() -> list[_CollectionRun]:
    return []


@pytest.fixture
def collection_run(
    pytester: pytest.Pytester, collection_cache: list[_CollectionRun],
) -> _CollectionRun:
    if collection_cache:
        return collection_cache[0]

    pytester.makeconftest("""
        import json
        from pathlib import Path

        errors = {}

        def pytest_collectreport(report):
            if report.nodeid.endswith(".py") or report.failed:
                errors.setdefault(report.nodeid, [])
                if report.failed:
                    errors[report.nodeid].append(str(report.longrepr))

        def pytest_sessionfinish():
            Path("errors.json").write_text(json.dumps(errors), encoding="utf-8")
    """)
    for scope in _WIDE_SCOPES:
        pytester.makepyfile(**{f"test_{scope}": f"""
            import pytest
            from dishka import FromDishka

            @pytest.fixture(name="view", scope="{scope}")
            def make_view(source: FromDishka[str]):
                return source

            def test_view(view):
                pass
        """})
    for case, (parameter, _) in _ANNOTATION_ERRORS.items():
        pytester.makepyfile(**{f"test_{case}": f"""
            from __future__ import annotations

            import pytest
            from dishka import FromDishka

            @pytest.fixture(name="view")
            def prepare({parameter}):
                pass

            def test_view(view):
                pass
        """})
    result = pytester.runpytest_subprocess("--collect-only")
    path = pytester.path / "errors.json"
    errors = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    output = result.stdout.str() + result.stderr.str()
    collection_cache.append(_CollectionRun(result.ret, errors, output))
    return collection_cache[0]


@pytest.mark.parametrize("scope", _WIDE_SCOPES)
def test_wide_injected_fixture(collection_run: _CollectionRun, scope: str) -> None:
    error = collection_run.error_for(scope)
    assert f"Fixture 'view' has {scope} scope" in error
    assert "use function scope or explicit lookup" in error


@pytest.mark.parametrize("case", _ANNOTATION_ERRORS)
def test_fixture_annotation_error(collection_run: _CollectionRun, case: str) -> None:
    assert _ANNOTATION_ERRORS[case][1] in collection_run.error_for(case)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="lazy annotations")
def test_lazy_fixture_annotations(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile("""
        from pathlib import Path
        from typing import Annotated

        import pytest
        from dishka import FromDishka

        evaluations = []

        def unexpected():
            evaluations.append("evaluated")

        @pytest.fixture
        def combined(
            request: TypeOnly,
            source: FromDishka[str],
            tmp_path: Annotated[Path, unexpected()],
        ):
            return tmp_path / source

        def test_path(combined, tmp_path):
            assert combined == tmp_path / "memory"
            assert evaluations == []
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_fixture_identity(success_run: _SuccessRun) -> None:
    success_run.assert_passes("fixture_identity", 1)


def test_invalid_fixture_container(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        dishka_container_fixture = backend
    """)
    pytester.makepyfile("""
        import pytest
        from dishka import FromDishka

        @pytest.fixture
        def backend():
            return "memory"

        @pytest.fixture
        def view(source: FromDishka[str]):
            return source

        def test_view(view):
            pass
    """)
    result = pytester.runpytest_subprocess("-q")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines([
        "*Fixture 'backend' must return a Dishka Container or AsyncContainer, got str*",
    ])


def test_unrelated_dishka_names(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(_case("nested_fixtures"))
    pytester.makepyfile("""
        from __future__ import annotations

        from pathlib import Path
        from typing import Annotated

        import pytest
        from dishka import FromDishka

        def unexpected():
            raise AssertionError("unrelated metadata evaluated")

        @pytest.fixture
        def combined(
            request: FromComponentSettings,
            tmp_path: Annotated[Path, "FromDishka", unexpected()],
            source: "FromDishka[str]",
        ):
            return tmp_path / source

        def test_path(combined, tmp_path):
            assert combined == tmp_path / "memory"
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_async_view_from_sync_container(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        import pytest
        import pytest_asyncio
        from dishka import FromDishka, Provider, Scope, make_container

        @pytest.fixture
        def dishka_container():
            provider = Provider(scope=Scope.APP)
            provider.provide(lambda: "tea", provides=str)
            container = make_container(provider)
            yield container
            container.close()

        @pytest_asyncio.fixture
        async def view(source: FromDishka[str]):
            return source.upper()

        def test_view(view):
            assert view == "TEA"
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_async_container_in_sync_fixture(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        import pytest
        import pytest_asyncio
        from dishka import FromDishka, make_async_container

        @pytest_asyncio.fixture
        async def dishka_container():
            async with make_async_container() as container:
                yield container

        @pytest.fixture
        def view(source: FromDishka[str]):
            pytest.fail("fixture body ran")

        def test_view(view):
            pytest.fail("test body ran")
    """)
    result = pytester.runpytest_subprocess("-q")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines([
        "*returned an AsyncContainer*async setup*view*synchronous Container*",
    ])


@pytest.mark.parametrize("mode", ["auto", "strict"])
def test_async_factories(pytester: pytest.Pytester, mode: str) -> None:
    case = _case("async_factories")
    if mode == "auto":
        case = case.replace("@pytest_asyncio.fixture\n", "@pytest.fixture\n")
        case = case.replace("@pytest.mark.asyncio\n", "")
    pytester.makepyfile(case)
    pytester.runpytest_subprocess("-q", f"--asyncio-mode={mode}").assert_outcomes(
        passed=2,
    )


@pytest.mark.parametrize(
    ("suite", "mode", "container"),
    [
        ("TestSync", "strict", "dishka_container"),
        ("TestAsync", "strict", "async_container"),
        ("TestAsync", "strict", "dishka_container"),
        ("TestAsync", "auto", "async_container"),
        ("TestAsync", "auto", "dishka_container"),
    ],
)
def test_yield_cleanup(
    pytester: pytest.Pytester, suite: str, mode: str, container: str,
) -> None:
    pytester.makeconftest(r"""
        from pathlib import Path

        import pytest

        @pytest.hookimpl(tryfirst=True)
        def pytest_runtest_makereport(item, call):
            if call.when == "setup" and call.excinfo is not None:
                error = call.excinfo.value
                with Path("errors").open("a", encoding="utf-8") as log:
                    log.write(f"{item.nodeid} {type(error).__name__}: {error}\n")
    """)
    case = _case("yield_fixture")
    if mode == "auto":
        case = case.replace("@pytest_asyncio.fixture", "@pytest.fixture")
    path = pytester.makepyfile(case)
    result = pytester.runpytest_subprocess(
        "-q", f"{path}::{suite}", f"--asyncio-mode={mode}",
        "-o", f"dishka_container_fixture={container}",
    )
    result.assert_outcomes(passed=1, failed=1, errors=2)
    result.stdout.fnmatch_lines(["*Failed: test failed*"])
    assert (pytester.path / "errors").read_text(encoding="utf-8").splitlines() == [
        f"{path.name}::{suite}::test_use[setup] RuntimeError: setup failed",
        f"{path.name}::{suite}::test_lookup LookupError: lookup failed",
    ]
    assert (pytester.path / "events").read_text(encoding="utf-8").splitlines() == [
        "open", "setup", "pass", "cleanup", "owner", "closed",
        "open", "setup", "fail", "cleanup", "owner", "closed",
        "open", "setup", "owner", "closed",
        "open", "lookup", "owner", "closed",
    ]


def test_async_container_in_sync_generator(pytester: pytest.Pytester) -> None:
    path = pytester.makepyfile(_case("yield_fixture"))
    result = pytester.runpytest_subprocess(
        "-q", f"{path}::TestSync::test_use[pass]",
        "-o", "dishka_container_fixture=async_container",
    )
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines([
        "*returned an AsyncContainer*async setup*view*synchronous Container*",
    ])
    assert (pytester.path / "events").read_text(encoding="utf-8") == "owner\n"
