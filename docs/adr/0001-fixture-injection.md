# Select the container while pytest builds each test's fixture graph

## Context

Two tests can use the same nested fixture and select different containers
through markers. A container fixture can itself be parametrized. Pytest
needs its name when it computes the transitive dependencies of each test.
By the time `pytest_generate_tests` runs, that dependency set already
exists. Looking up the container during setup would also miss parameter
combinations.

## Decision

During `pytest_pycollect_makeitem`, intercept fixture lookup on the current
session's fixture manager. Restore the lookup when the hook exits, including
on collection errors. Keep the pytest 9 internals in
`src/pytest_dishka/fixtures.py`.

For an injected fixture, copy its definition for the consuming test.
Replace injected arguments in the dependency list with the selected
container fixture, preserving explicit requests. Give the copy its own
cached result and finalizers. Leave ordinary definitions shared so pytest
retains their scope and caching rules.

Require function scope for injected fixtures. A wider scope could reuse a
service selected by an earlier test with different markers. Container
owners may still share a session root. Fixtures that need a separate
lifetime can request a container explicitly and manage their own scope.

## Consequences

Pytest schedules the container before the injected fixture and tears it
down afterwards. The async runner owns the event loop. Dishka decides
whether repeated lookups return the same service.

Changes to fixture lookup, definition fields or collection order in pytest
can break this integration. Exercise overrides, parametrization and teardown
against both the minimum and current pytest 9 releases before widening
the supported range.
