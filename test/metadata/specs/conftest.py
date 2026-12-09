"""Shared fixtures for test/metadata/specs/ tests (SR.1–SR.5)."""

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml

from vultron.metadata.specs.registry import SpecRegistry, load_registry

MINIMAL_YAML = {
    "id": "TST",
    "title": "Test Spec File",
    "description": "A spec file for unit testing",
    "scope": ["production"],
    "groups": [
        {
            "id": "TST-01",
            "title": "Test Group One",
            "specs": [
                {
                    "id": "TST-01-001",
                    "priority": "MUST",
                    "kind": "protocol",
                    "statement": "TST-01-001 MUST satisfy the test",
                    "rationale": "Required for test coverage",
                    "tags": ["testing"],
                }
            ],
        }
    ],
}

SECOND_YAML = {
    "id": "MOR",
    "title": "More Test Specs",
    "description": "Additional spec file for testing",
    "scope": ["production"],
    "groups": [
        {
            "id": "MOR-01",
            "title": "More Group",
            "specs": [
                {
                    "id": "MOR-01-001",
                    "priority": "SHOULD",
                    "kind": "protocol",
                    "statement": "MOR-01-001 SHOULD also work correctly",
                    "rationale": "Multi-file registry testing",
                    "tags": ["testing"],
                }
            ],
        }
    ],
}


@pytest.fixture
def spec_dir(tmp_path: Path) -> Path:
    """Single-file spec directory with a minimal valid YAML spec."""
    (tmp_path / "test_specs.yaml").write_text(yaml.dump(MINIMAL_YAML))
    return tmp_path


@pytest.fixture
def multi_spec_dir(tmp_path: Path) -> Path:
    """Multi-file spec directory with two distinct valid YAML specs."""
    (tmp_path / "test_specs.yaml").write_text(yaml.dump(MINIMAL_YAML))
    (tmp_path / "more_specs.yaml").write_text(yaml.dump(SECOND_YAML))
    return tmp_path


@pytest.fixture
def loaded_registry(spec_dir: Path) -> SpecRegistry:
    """Loaded SpecRegistry from the minimal single-file spec_dir."""
    return load_registry(spec_dir)


def spec_file_data(
    items: Iterable[tuple[str, str, str, Mapping[str, object]]],
    file_id: str = "TST",
    group_id: str = "TST-01",
) -> dict[str, Any]:
    """A loadable spec-file dict from ``(id, priority, kind, extra)`` rows.

    The one builder for tests that need a small corpus with mixed priorities
    and kinds; ``extra`` merges into the item (``verification``,
    ``lint_suppress``, ``stories``, ...).
    """
    specs = []
    for spec_id, priority, kind, extra in items:
        spec: dict[str, object] = {
            "id": spec_id,
            "priority": priority,
            "kind": kind,
            "statement": f"{spec_id} states the thing",
            "rationale": "Because testing.",
        }
        spec.update(extra)
        specs.append(spec)
    return {
        "id": file_id,
        "title": "Test File",
        "description": "Test spec file",
        "scope": ["production"],
        "groups": [{"id": group_id, "title": "Group", "specs": specs}],
    }


def lint_clean_spec_file_data(
    items: Iterable[tuple[str, str, str, Mapping[str, object]]],
) -> dict[str, Any]:
    """:func:`spec_file_data` rows with tags and a story added.

    Those two keep the advisory and SR-11 story checks quiet, so only the
    ``verification:`` rules under test can fail ``lint()``.
    """
    return spec_file_data(
        (
            spec_id,
            priority,
            kind,
            {"tags": ["testing"], "stories": ["story_2022_001"], **extra},
        )
        for spec_id, priority, kind, extra in items
    )
