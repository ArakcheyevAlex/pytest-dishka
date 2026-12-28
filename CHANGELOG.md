# Changelog

## 0.2.1

- Cache function signatures within each pytest session to avoid repeated
  inspection when many tests use the same fixture.

## 0.2.0

- Automatically inject `FromDishka` dependencies into function-scoped pytest
  fixtures. Both sync and async fixtures can return a value or yield it
  and use the same dependencies during cleanup.
- **Breaking change:** pytest 8 is no longer supported. Upgrade to pytest 9
  (`pytest>=9.0,<10`) before installing this release.

## 0.1.5

- Publish release distributions to PyPI from GitHub Actions using Trusted Publishing.
- Document installation with uv and pip and link to examples from the PyPI page.

## 0.1.4

- Select a container fixture by module, class or function marks with
  `dishka_container_fixtures`. Unmatched tests keep using `dishka_container_fixture`.
- Report invalid mappings and conflicting fixture selections during pytest startup
  or collection.

## 0.1.2

- Add Ruff to the development dependencies and run it in CI on pushes and pull requests.
- Enable Ruff's `ALL` rule set with project-specific exceptions.
- Document how the plugin collects tests and resolves dependencies.

## 0.1.1

- Ship a `py.typed` marker so type checkers can use the plugin's inline annotations.
- Tighten types for dependency resolution, pytest collection and test wrappers.
- Add type annotations to the examples, README snippets and pytester scenarios.
- Run strict mypy checks in CI for the plugin, tests, examples and README snippets.

## 0.1.0

- Inject dependencies into pytest functions and methods with `FromDishka[T]`.
- Select named components with `Annotated[T, FromComponent("name")]`.
- Reuse a synchronous or asynchronous container fixture and its existing scope.
- Choose the fixture with `dishka_container_fixture` and combine injected parameters with ordinary fixtures and parametrization.
