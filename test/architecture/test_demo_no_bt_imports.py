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
"""Architecture boundary test: demo layer must not import the legacy simulator.

``vultron/demo/`` demonstrates the **production** protocol (API server, core,
and wire layers).  It MUST NOT import from the frozen legacy ``vultron/bt/``
custom-engine simulator — neither at module level nor via deferred (local)
imports.

Spec: ARCH-01-006 (refines ARCH-01-001)

The sole permitted exception is the unified demo CLI aggregator
(``vultron/demo/cli/vultrabot_commands.py``, mandated by DC-01-001), which
surfaces the standalone
``vultron/bt/``-based behaviour-tree demos (pacman, robot, cvd) as a
``vultrabot`` sub-group.

Pinned exemption set
--------------------
``KNOWN_VIOLATIONS`` is a pinned exemption set (ARCH-18-005), not a ratchet:
its one entry is the permanent exception above, and it has no terminal value.  The test
asserts::

    actual_violations == KNOWN_VIOLATIONS

This means:

* **Adding a new violation** causes the test to **fail** immediately.
* **Removing the documented exception** (or fixing it) also causes the test to
  **fail** until the resolved entry is removed from ``KNOWN_VIOLATIONS``.

Follows the ARCH-18 bidirectional-equality pattern used by
``test/architecture/test_core_no_wire_imports.py``.
"""

from collections.abc import Iterable
from pathlib import Path

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts

_BT_MODULE = "vultron.bt"

_DEMO_ROOT = _corpus.REPO_ROOT / "vultron" / "demo"


def _collect_violations(
    files: Iterable[tuple[Path, FileFacts]] | None = None,
) -> frozenset[str]:
    """Return repo-relative paths of demo files that import from vultron.bt.

    Read from the fact record, so a deferred (local) import inside a
    function body counts too (``_fact_record.imports_module``).  *files*
    replaces the record, for the control below.
    """
    return _fact_record.relative_importers(
        _BT_MODULE, under=_DEMO_ROOT, files=files
    )


def test_the_scan_flags_a_deferred_import() -> None:
    """Control: a file importing from ``vultron.bt`` inside a function
    is a violation, and a module that only shares its prefix is not."""
    package = "vultron.demo.sample"
    files = [
        (
            _DEMO_ROOT / "sample.py",
            _fact_record.facts_of_source(
                "def f():\n    from vultron.bt.base import name\n", package
            ),
        ),
        (
            _DEMO_ROOT / "clean.py",
            _fact_record.facts_of_source(
                "import vultron.bt_lookalike\n", package
            ),
        ),
    ]
    assert _collect_violations(files) == {"vultron/demo/sample.py"}


# ---------------------------------------------------------------------------
# Pinned exemption set (ARCH-18-005), not a backlog.
# Only the unified demo CLI aggregator may import the standalone bt-tree demos
# (pacman, robot, cvd) to surface them as the ``vultrabot`` sub-group. This is
# the single documented bridge to the legacy simulator (ARCH-01-006, DC-01-001).
# ---------------------------------------------------------------------------
# permanent: ARCH-01-006 (its one sanctioned exception, mandated by DC-01-001)
KNOWN_VIOLATIONS: frozenset[str] = frozenset(
    {"vultron/demo/cli/vultrabot_commands.py"}
)


def test_demo_does_not_import_bt() -> None:
    """vultron/demo/ must not import from vultron/bt/ except the CLI aggregator.

    Spec: ARCH-01-006

    See module docstring for the ratchet strategy.
    """
    actual = _collect_violations()
    new_violations = actual - KNOWN_VIOLATIONS
    resolved = KNOWN_VIOLATIONS - actual

    diff_lines: list[str] = []
    if new_violations:
        diff_lines.append(
            "NEW violations (demo must not import from the legacy bt simulator):"
        )
        diff_lines.extend(f"  + {v}" for v in sorted(new_violations))
    if resolved:
        diff_lines.append(
            "RESOLVED violations (remove these entries from KNOWN_VIOLATIONS):"
        )
        diff_lines.extend(f"  - {v}" for v in sorted(resolved))

    assert actual == KNOWN_VIOLATIONS, "\n\n" + "\n".join(diff_lines)
