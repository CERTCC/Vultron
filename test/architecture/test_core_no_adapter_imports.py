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
"""Architecture boundary test: core layer must not import from adapters layer.

``vultron/core/`` is the innermost layer in the hexagonal architecture.  It
MUST NOT import from ``vultron/adapters/`` — neither at module level nor via
deferred (local) imports.  Adapters are the outermost layer and depend on
core, not the other way around.

Spec: ARCH-01-001

Ratchet pattern
---------------
``KNOWN_VIOLATIONS`` documents every pre-existing violation awaiting
migration.  The test asserts::

    actual_violations == KNOWN_VIOLATIONS

This means:

* **Adding a new violation** causes the test to **fail** immediately.
* **Fixing a violation** also causes the test to **fail** until the resolved
  entry is removed from ``KNOWN_VIOLATIONS``.

Remove entries from ``KNOWN_VIOLATIONS`` one by one as each violation is
fixed.  When the set is empty the boundary is completely clean.
"""

from collections.abc import Iterable
from pathlib import Path

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts

_ADAPTERS_MODULE = "vultron.adapters"
_ADAPTERS_PATH = "vultron/adapters"

_CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"


def _collect_violations(
    files: Iterable[tuple[Path, FileFacts]] | None = None,
) -> frozenset[str]:
    """Return repo-relative paths of core files that import from adapters.

    Read from the fact record, so a deferred (local) import inside a
    function body counts too (``_fact_record.imports_module``).  *files*
    replaces the record, for the control below.
    """
    return _fact_record.relative_importers(
        _ADAPTERS_MODULE, under=_CORE_ROOT, files=files
    )


def test_the_scan_flags_a_deferred_import() -> None:
    """Control: a file importing from ``vultron.adapters`` inside a function
    is a violation, and a module that only shares its prefix is not."""
    package = "vultron.core.sample"
    files = [
        (
            _CORE_ROOT / "sample.py",
            _fact_record.facts_of_source(
                "def f():\n    from vultron.adapters.driven import name\n",
                package,
            ),
        ),
        (
            _CORE_ROOT / "clean.py",
            _fact_record.facts_of_source(
                "import vultron.adapters_lookalike\n", package
            ),
        ),
    ]
    assert _collect_violations(files) == {"vultron/core/sample.py"}


# ---------------------------------------------------------------------------
# Known pre-existing violations awaiting migration.
# All violations have been resolved; this set is intentionally empty.
# ---------------------------------------------------------------------------
KNOWN_VIOLATIONS: frozenset[str] = frozenset()


def test_core_does_not_import_adapters() -> None:
    """vultron/core/ must not import from vultron/adapters/ at any code path.

    Spec: ARCH-01-001

    See module docstring for the ratchet strategy.
    """
    actual = _collect_violations()
    new_violations = actual - KNOWN_VIOLATIONS
    resolved = KNOWN_VIOLATIONS - actual

    diff_lines: list[str] = []
    if new_violations:
        diff_lines.append(
            "NEW violations (core must not import from adapters):"
        )
        diff_lines.extend(f"  + {v}" for v in sorted(new_violations))
    if resolved:
        diff_lines.append(
            "RESOLVED violations (remove these entries from KNOWN_VIOLATIONS):"
        )
        diff_lines.extend(f"  - {v}" for v in sorted(resolved))

    assert actual == KNOWN_VIOLATIONS, "\n\n" + "\n".join(diff_lines)
