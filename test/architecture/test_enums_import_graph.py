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

"""Import-graph invariant tests for the ``vultron.enums`` and ``vultron.config``
neutral layers.

Enforces the bottom-of-stack constraints from
``docs/adr/0031-vultron-enums-neutral-layer.md`` and
``specs/configuration.yaml`` CFG-07-006:

- ``vultron.enums`` MUST NOT import from ``vultron.core``, ``vultron.config``,
  or ``vultron.adapters``.
- ``vultron.config`` MUST NOT import from ``vultron.core`` or
  ``vultron.adapters``.
"""

from collections.abc import Iterable
from pathlib import Path

import pytest

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts


def _forbidden_imports(
    source_dir: Path,
    forbidden_prefix: str,
    files: Iterable[tuple[Path, FileFacts]] | None = None,
) -> list[str]:
    """``path: imports name`` for each import under *source_dir* of
    *forbidden_prefix* or a submodule.

    Read from the fact record, so a deferred import counts too; *files*
    replaces the record, for the control below.
    """
    scanned = _fact_record.facts_under(source_dir) if files is None else files
    return [
        f"{path.relative_to(source_dir.parent)}: imports {name}"
        for path, facts in scanned
        for name in _fact_record.names_in(facts.imports, forbidden_prefix)
    ]


def _assert_no_forbidden_imports(
    source_dir: Path, layer: str, forbidden_prefix: str
) -> None:
    """Raise AssertionError if any .py file under *source_dir* imports from *forbidden_prefix*."""
    assert any(_fact_record.facts_under(source_dir)), (
        f"the fact record holds no file under {source_dir}"
    )
    violations = _forbidden_imports(source_dir, forbidden_prefix)
    assert not violations, (
        f"{layer} MUST NOT import from {forbidden_prefix}:\n"
        + "\n".join(violations)
    )


def test_the_scan_names_each_forbidden_import() -> None:
    """Control: a deferred import of the forbidden layer is named, and a
    module that only shares its prefix is not."""
    enums = _corpus.REPO_ROOT / "vultron" / "enums"
    facts = _fact_record.facts_of_source(
        "import vultron.core_lookalike\n"
        "def f():\n    from vultron.core.models import case\n",
        "vultron.enums",
    )
    assert _forbidden_imports(
        enums, "vultron.core", [(enums / "sample.py", facts)]
    ) == [
        "enums/sample.py: imports vultron.core.models",
        "enums/sample.py: imports vultron.core.models.case",
    ]


class TestEnumsLayerImportGraph:
    """``vultron.enums`` must be the bottom of the import stack."""

    @pytest.fixture(autouse=True)
    def _import_enums(self) -> None:
        import vultron.enums  # side-effect: populates sys.modules
        import vultron.enums.roles  # noqa: F401

    def test_enums_does_not_import_vultron_core(self) -> None:
        """``vultron.enums`` MUST NOT import from ``vultron.core``."""
        _assert_no_forbidden_imports(
            _corpus.REPO_ROOT / "vultron" / "enums",
            "vultron.enums",
            "vultron.core",
        )

    def test_enums_does_not_import_vultron_config(self) -> None:
        """``vultron.enums`` MUST NOT import from ``vultron.config``."""
        _assert_no_forbidden_imports(
            _corpus.REPO_ROOT / "vultron" / "enums",
            "vultron.enums",
            "vultron.config",
        )

    def test_enums_does_not_import_vultron_adapters(self) -> None:
        """``vultron.enums`` MUST NOT import from ``vultron.adapters``."""
        _assert_no_forbidden_imports(
            _corpus.REPO_ROOT / "vultron" / "enums",
            "vultron.enums",
            "vultron.adapters",
        )


class TestConfigLayerImportGraph:
    """``vultron.config`` must not import from core or adapters."""

    def test_config_does_not_import_vultron_core(self) -> None:
        """``vultron.config`` MUST NOT import from ``vultron.core``."""
        _assert_no_forbidden_imports(
            _corpus.REPO_ROOT / "vultron" / "config",
            "vultron.config",
            "vultron.core",
        )

    def test_config_does_not_import_vultron_adapters(self) -> None:
        """``vultron.config`` MUST NOT import from ``vultron.adapters``."""
        _assert_no_forbidden_imports(
            _corpus.REPO_ROOT / "vultron" / "config",
            "vultron.config",
            "vultron.adapters",
        )
