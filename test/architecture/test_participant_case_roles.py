"""Architecture tests: case_roles access discipline in core (PRM-05-004, PRM-05-005, PRM-01-003)."""

import re
import time

import pytest

from test.architecture import _corpus

# vultron/core/ root
_CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"
# The module that is permitted to access case_roles directly
_ALLOWED_MODULES = frozenset(
    [_CORE_ROOT / "models" / "case_participant" / "participant.py"]
)

# Patterns that indicate direct case_roles mutation on an instance:
#   .case_roles = ...   (attribute assignment)
#   .case_roles.append  (in-place list mutation)
_MUTATION_RE = re.compile(r"\.case_roles\s*=|\.case_roles\s*\.\s*append")

# Pattern that indicates a direct getattr read of case_roles:
#   getattr(..., "case_roles", ...)  or  getattr(..., 'case_roles', ...)
_GETATTR_READ_RE = re.compile(r"""getattr\s*\([^)]+,\s*['"]case_roles['"]""")


def _case_roles_mutations() -> list[str]:
    """Return each direct ``case_roles`` mutation in core, outside the model."""
    violations: list[str] = []
    for py_file, source in _corpus.sources_mentioning(
        ".case_roles", under=_CORE_ROOT
    ):
        if py_file in _ALLOWED_MODULES:
            continue
        for lineno, line in enumerate(source.splitlines(), 1):
            if _MUTATION_RE.search(line):
                violations.append(
                    f"{py_file.relative_to(_CORE_ROOT)}:{lineno}: {line.strip()}"
                )
    return violations


@pytest.mark.spec("PRM-05-004")
def test_no_direct_case_roles_mutation_in_core() -> None:
    """No core file outside case_participant/participant.py mutates case_roles.

    Direct mutation is reserved for the participant mutators (PRM-05-004).

    Constructor keyword-argument form (`case_roles=...`) is permitted and is
    NOT flagged by this test because it lacks the leading dot.
    """
    violations = _case_roles_mutations()
    assert not violations, (
        "Direct case_roles mutation found in vultron/core/ outside case_participant/participant.py:\n"
        + "\n".join(violations)
    )


@pytest.mark.spec("PRM-05-005")
def test_case_roles_mutation_scan_completes_within_one_second() -> None:
    """The PRM-05-004 scan finishes within its one-second budget (PRM-05-005).

    The scan runs in about 0.01 s, so the budget leaves a wide margin for a
    loaded CI worker.
    """
    started = time.perf_counter()
    _case_roles_mutations()
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0, f"case_roles mutation scan took {elapsed:.3f} s"


def test_no_getattr_case_roles_read_in_core() -> None:
    """No core file outside case_participant/participant.py reads case_roles.

    A ``getattr()`` read is reserved for the participant module (PRM-01-003).

    Use ``participant.roles`` (property) or ``participant.has_role(role)`` instead.
    Constructor keyword-argument form (``case_roles=...``) is permitted and is
    NOT flagged because it lacks the leading ``getattr(`` wrapper.
    """
    violations: list[str] = []
    for py_file, source in _corpus.sources_mentioning(
        ".case_roles", under=_CORE_ROOT
    ):
        if py_file in _ALLOWED_MODULES:
            continue
        for lineno, line in enumerate(source.splitlines(), 1):
            if _GETATTR_READ_RE.search(line):
                violations.append(
                    f"{py_file.relative_to(_CORE_ROOT)}:{lineno}: {line.strip()}"
                )
    assert not violations, (
        "getattr() read of case_roles found in vultron/core/ outside case_participant/participant.py "
        "(use .roles or .has_role() instead — PRM-01-003):\n"
        + "\n".join(violations)
    )
