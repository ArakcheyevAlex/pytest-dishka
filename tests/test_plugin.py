"""Exercise collection and execution in an isolated pytest process."""

import sys

import pytest


def test_sync_injection(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        from typing import Annotated, TYPE_CHECKING
        import pytest
        from dishka import FromComponent, FromDishka, Provider, Scope, make_container

        if TYPE_CHECKING:
            from pathlib import Path

        @pytest.fixture(params=[3, 5])
        def dishka_container(request):
            provider = Provider(scope=Scope.APP)
            provider.provide(lambda: request.param, provides=int)
            other = Provider(scope=Scope.APP, component="other")
            other.provide(lambda: 42, provides=int)
            with make_container(provider, other) as container:
                yield container

        class TestNumbers:
            @pytest.mark.parametrize("factor", [2, 4])
            def test_multiply(
                self, value: FromDishka[int], factor, tmp_path: "Path",
                *, other: Annotated[int, FromComponent("other")],
            ):
                assert isinstance(self, TestNumbers)
                assert value * factor in {6, 10, 12, 20}
                assert other == 42
                assert tmp_path.is_dir()

        def test_visible_container(dishka_container, value: FromDishka[int]):
            assert value == dishka_container.get(int)
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=6)


def test_async_scope_and_postponed_annotations(pytester: pytest.Pytester) -> None:
    pytester.makeini("""
        [pytest]
        dishka_container_fixture = request_container
        asyncio_mode = auto
    """)
    pytester.makepyfile("""
        from __future__ import annotations
        import pytest
        from dishka import FromDishka, Provider, Scope, make_async_container

        @pytest.fixture
        async def request_container():
            provider = Provider(scope=Scope.REQUEST)
            provider.provide(lambda: object(), provides=object)
            root = make_async_container(provider)
            try:
                async with root() as scoped:
                    yield scoped
            finally:
                await root.close()

        async def test_same_object(
            first: FromDishka[object], second: FromDishka[object],
            tmp_path: OnlyForTypeChecking,
        ):
            assert first is second
            assert tmp_path.is_dir()
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_ordinary_tests_do_not_request_container(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        import pytest

        @pytest.fixture
        def dishka_container():
            pytest.fail("unnecessary container")

        def test_regular(tmp_path: "MissingType"):
            assert tmp_path.is_dir()
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)


def test_async_container_in_sync_test(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        import pytest_asyncio
        from dishka import FromDishka, make_async_container

        @pytest_asyncio.fixture
        async def dishka_container():
            container = make_async_container()
            try:
                yield container
            finally:
                await container.close()

        def test_wrong_mode(value: FromDishka[int]):
            raise AssertionError("should not reach the test")
    """)
    result = pytester.runpytest_subprocess("-q")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*returned an AsyncContainer*"])


def test_unknown_dependency_type(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        from __future__ import annotations
        from dishka import FromDishka

        def test_unknown(value: FromDishka[Unknown]):
            pass
    """)
    result = pytester.runpytest_subprocess("-q")
    assert result.ret != 0
    assert "Import the dependency at runtime" in str(result.stdout) + str(result.stderr)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="lazy annotations")
def test_unrelated_annotations_remain_lazy(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("""
        def unexpected():
            raise AssertionError("annotation evaluated during collection")

        def test_plain(tmp_path: unexpected()):
            assert tmp_path.is_dir()
    """)
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1)
