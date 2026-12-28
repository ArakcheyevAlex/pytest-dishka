"""Validate marker overrides for container fixtures."""

from collections.abc import Sequence
from keyword import iskeyword

import pytest


def _parse_mapping(line: object) -> tuple[str, str]:
    if isinstance(line, str):
        marker, _, fixture = line.partition("=")
        marker, fixture = marker.strip(), fixture.strip()
        if marker.isidentifier() and fixture.isidentifier() and not iskeyword(fixture):
            return marker, fixture
    message = (
        f"dishka_container_fixtures: invalid entry {line!r}. "
        "Expected marker = fixture, e.g. pg = pg_request_container. "
        "Use identifiers and avoid Python keywords for fixtures."
    )
    raise pytest.UsageError(message)


def parse_mappings(lines: Sequence[object]) -> dict[str, str]:
    """Return one container fixture per marker, rejecting duplicate markers."""
    fixtures: dict[str, str] = {}
    for line in lines:
        marker, fixture = _parse_mapping(line)
        if marker in fixtures:
            message = (
                f"dishka_container_fixtures: duplicate marker {marker!r}. "
                "Keep one entry per marker."
            )
            raise pytest.UsageError(message)
        fixtures[marker] = fixture
    return fixtures
