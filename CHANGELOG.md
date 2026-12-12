# Changelog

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
