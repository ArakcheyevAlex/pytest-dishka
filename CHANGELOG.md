# Changelog

## 0.1.0

- Inject dependencies into pytest functions and methods with `FromDishka[T]`.
- Select named components with `Annotated[T, FromComponent("name")]`.
- Reuse a synchronous or asynchronous container fixture and its existing scope.
- Choose the fixture with `dishka_container_fixture` and combine injected parameters with ordinary fixtures and parametrization.
