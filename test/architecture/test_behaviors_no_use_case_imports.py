#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Architecture boundary test: behaviors layer must not import from use_cases layer.

``vultron/core/behaviors/`` MUST NOT import from ``vultron/core/use_cases/`` —
neither at module level nor via deferred (local) imports.  The permitted
direction is one-way: use-cases drive BT trees; BT nodes are the implementation
layer of use-cases, not their consumers.

Spec: BTND-04-003

Ratchet pattern
---------------
``KNOWN_VIOLATIONS`` documents every pre-existing violation awaiting
migration.  The test asserts::

    actual_violations == KNOWN_VIOLATIONS

This means:

* **Adding a new violation** causes the test to **fail** immediately.
* **Fixing a violation** also causes the test to **fail** until the resolved
  entry is removed from ``KNOWN_VIOLATIONS``.

Remove entries from ``KNOWN_VIOLATIONS`` one by one as each violation is fixed.
When the set is empty the boundary is completely clean.
"""

from collections.abc import Iterable
from pathlib import Path

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts

_USE_CASES_MODULE = "vultron.core.use_cases"

_BEHAVIORS_ROOT = _corpus.REPO_ROOT / "vultron" / "core" / "behaviors"


def _collect_violations(
    files: Iterable[tuple[Path, FileFacts]] | None = None,
) -> frozenset[str]:
    """Return repo-relative paths of behaviors files that import from use_cases.

    Read from the fact record, so a deferred (local) import inside a
    function body counts too (``_fact_record.imports_module``).  *files*
    replaces the record, for the control below.
    """
    return _fact_record.relative_importers(
        _USE_CASES_MODULE, under=_BEHAVIORS_ROOT, files=files
    )


def test_the_scan_flags_a_deferred_import() -> None:
    """Control: a file importing from ``vultron.core.use_cases`` inside a function
    is a violation, and a module that only shares its prefix is not."""
    package = "vultron.core.behaviors.sample"
    files = [
        (
            _BEHAVIORS_ROOT / "sample.py",
            _fact_record.facts_of_source(
                "def f():\n    from vultron.core.use_cases.received import name\n",
                package,
            ),
        ),
        (
            _BEHAVIORS_ROOT / "clean.py",
            _fact_record.facts_of_source(
                "import vultron.core.use_cases_lookalike\n", package
            ),
        ),
    ]
    assert _collect_violations(files) == {"vultron/core/behaviors/sample.py"}


# ---------------------------------------------------------------------------
# Known pre-existing violations awaiting migration (BTND-04-003).
# Remove entries here one by one as each violation is fixed.
# ---------------------------------------------------------------------------
# owner: #1906
KNOWN_VIOLATIONS: frozenset[str] = frozenset(
    [
        # These two import helpers other than _as_id and
        # _report_phase_status_id, so neither was covered by the earlier
        # round of migrations.  Migrating them is the remaining work, owned
        # by the marker above.
        "vultron/core/behaviors/embargo/nodes/emit.py",
        "vultron/core/behaviors/sender/nodes/actions.py",
    ]
)


def test_behaviors_does_not_import_use_cases() -> None:
    """vultron/core/behaviors/ must not import from vultron/core/use_cases/.

    Spec: BTND-04-003

    See module docstring for the ratchet strategy.
    """
    actual = _collect_violations()
    new_violations = actual - KNOWN_VIOLATIONS
    resolved = KNOWN_VIOLATIONS - actual

    diff_lines: list[str] = []
    if new_violations:
        diff_lines.append(
            "NEW violations (behaviors/ must not import from use_cases/):"
        )
        diff_lines.extend(f"  + {v}" for v in sorted(new_violations))
    if resolved:
        diff_lines.append(
            "RESOLVED violations (remove these entries from KNOWN_VIOLATIONS):"
        )
        diff_lines.extend(f"  - {v}" for v in sorted(resolved))

    assert actual == KNOWN_VIOLATIONS, "\n\n" + "\n".join(diff_lines)
