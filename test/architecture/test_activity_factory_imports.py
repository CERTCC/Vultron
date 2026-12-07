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
"""Architecture boundary test: vocab.activities import enforcement.

``vultron.wire.as2.vocab.activities`` contains internal Pydantic validator
subclasses used exclusively by the factory layer.  Production code (core,
adapters, demo) and test code (use-case tests, BT tests) **MUST** construct
activities via factory functions in ``vultron.wire.as2.factories`` instead of
importing these internal classes directly.

Spec: AF-05-001, AF-06-001, AF-06-002

Ratchet pattern
---------------
``ALLOWED_PREFIXES`` lists repo-relative path prefixes where imports from
``vultron.wire.as2.vocab.activities`` are *expected and legitimate*.

``KNOWN_VIOLATIONS`` documents every pre-existing violation that has not yet
been migrated (AF.8–10 migration debt).  The test asserts::

    actual_violations == KNOWN_VIOLATIONS

This means:

* **Adding a new violation** (growing ``actual``) causes the test to **fail**
  immediately — no new imports of internal classes are allowed.
* **Fixing a violation** (shrinking ``actual``) also causes the test to
  **fail** until the resolved entry is removed from ``KNOWN_VIOLATIONS`` —
  keeping the allowlist tidy.

Remove entries from ``KNOWN_VIOLATIONS`` one by one as each call site in
AF.8–10 is migrated to factory functions.  When the set is empty the boundary
is completely clean.
"""

import ast
from collections.abc import Callable, Iterable
from pathlib import Path

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts

_VOCAB_ACTIVITIES = "vultron.wire.as2.vocab.activities"

# ---------------------------------------------------------------------------
# Paths that are ALLOWED to import from vultron.wire.as2.vocab.activities
# ---------------------------------------------------------------------------
# Only the narrowest set that genuinely needs the internal classes:
#   - vocab/activities/ itself (the class definitions)
#   - factories/         (factory functions directly instantiate these classes)
#   - test/wire/as2/vocab/ (white-box tests for the vocabulary layer)
#   - test/architecture/   (this file)
ALLOWED_PREFIXES: tuple[str, ...] = (
    "vultron/wire/as2/vocab/activities/",
    "vultron/wire/as2/factories/",
    "test/wire/as2/vocab/",
    "test/architecture/",
    "vultron/semantic_registry/",
)

# ---------------------------------------------------------------------------
# Known pre-existing violations  (AF.8–10 migration debt)
# ---------------------------------------------------------------------------
# All call sites have been migrated to vultron.wire.as2.factories.
KNOWN_VIOLATIONS: frozenset[str] = frozenset()


_SCAN_ROOTS: tuple[str, ...] = ("vultron", "test")


def _imports_the_package_bare(tree: ast.AST) -> bool:
    """Whether *tree* holds an ``import vultron.wire.as2.vocab.activities``
    statement, or one of a submodule: what the old tree walk flagged that a
    name below the package does not show."""
    return any(
        isinstance(node, ast.Import)
        and any(
            _fact_record.names_in([alias.name], _VOCAB_ACTIVITIES)
            for alias in node.names
        )
        for node in ast.walk(tree)
    )


def _collect_violations(
    files: Iterable[tuple[Path, FileFacts]] | None = None,
    *,
    tree_of: Callable[[Path], ast.AST] = _corpus.tree_of,
) -> frozenset[str]:
    """Return repo-relative paths of files that violate the boundary rule.

    Only ``vultron/`` and ``test/`` are scanned — the only directories that
    can meaningfully import from the internal vocab activities layer.  Read
    from the fact record, so a deferred import counts too.  *files* and
    *tree_of* replace the record and the corpus, for the control below.

    A name below the package is a violation (``below_only``).  The package
    itself is named both by ``from vultron.wire.as2.vocab import
    activities``, which registers its types and takes no class, and by
    ``import vultron.wire.as2.vocab.activities``, which the rule refuses; a
    file whose record names only the package is parsed to tell the two
    apart (:func:`_imports_the_package_bare`).  The reading can miss a
    class reached as ``activities.case.X`` after the registering form; no
    file under the scan roots does that today.
    """
    found: set[str] = set()
    for root_name in _SCAN_ROOTS:
        scan_root = _corpus.REPO_ROOT / root_name
        scanned = list(_fact_record.files_or_record(scan_root, files))
        found |= _fact_record.relative_importers(
            _VOCAB_ACTIVITIES, under=scan_root, files=scanned, below_only=True
        )
        found.update(
            path.relative_to(_corpus.REPO_ROOT).as_posix()
            for path in _fact_record.importers_of(_VOCAB_ACTIVITIES, scanned)
            if path.is_relative_to(scan_root)
            and _imports_the_package_bare(tree_of(path))
        )
    return frozenset(
        rel
        for rel in found
        if not any(rel.startswith(prefix) for prefix in ALLOWED_PREFIXES)
    )


def test_the_scan_flags_an_import_outside_the_allowed_layer() -> None:
    """Control: an import of the vocab activities from ``vultron/core``, by
    a name below the package or by a bare ``import`` of it, is a violation;
    the same import inside an allowed prefix, and an import of the package
    for its registrations, are not."""
    importing = "from vultron.wire.as2.vocab.activities.case import X\n"
    bare = "def f():\n    import vultron.wire.as2.vocab.activities\n"
    registering = "from vultron.wire.as2.vocab import activities\n"
    sources = {
        _corpus.REPO_ROOT / "vultron" / "core" / "sample.py": importing,
        _corpus.REPO_ROOT / "vultron" / "core" / "bare.py": bare,
        _corpus.REPO_ROOT
        / "vultron"
        / "wire"
        / "as2"
        / "factories"
        / "s.py": (importing),
        _corpus.REPO_ROOT
        / "vultron"
        / "adapters"
        / "registers.py": registering,
    }
    files = [
        (path, _fact_record.facts_of_source(source, "vultron.core"))
        for path, source in sources.items()
    ]
    assert _collect_violations(
        files, tree_of=lambda path: _corpus.parse_inline(sources[path])
    ) == {"vultron/core/sample.py", "vultron/core/bare.py"}


def test_vocab_activities_boundary() -> None:
    """No file outside the allowed layer may import internal vocab activity classes.

    Spec: AF-05-001, AF-06-001

    See module docstring for the ratchet strategy.  To add a migration:

    1. Rewrite the call site to use ``vultron.wire.as2.factories``.
    2. Remove the corresponding entry from ``KNOWN_VIOLATIONS``.
    3. Run this test to confirm the set shrinks as expected.
    """
    actual = _collect_violations()
    new_violations = actual - KNOWN_VIOLATIONS
    resolved = KNOWN_VIOLATIONS - actual

    diff_lines: list[str] = []
    if new_violations:
        diff_lines.append(
            "NEW violations (must migrate to factories or add to KNOWN_VIOLATIONS):"
        )
        diff_lines.extend(f"  + {v}" for v in sorted(new_violations))
    if resolved:
        diff_lines.append(
            "RESOLVED violations (remove these entries from KNOWN_VIOLATIONS):"
        )
        diff_lines.extend(f"  - {v}" for v in sorted(resolved))

    assert actual == KNOWN_VIOLATIONS, "\n\n" + "\n".join(diff_lines)
