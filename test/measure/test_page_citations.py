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

"""Every page the measurement layer's sources cite exists (#6990 AC-4).

A docstring that cites ``twelve_desiderata.md`` as a page sends a reader to
nothing when the file is only an include fragment.  A cited path with a
directory must exist from the repository root; a bare file name must be a
file at the root or exactly one page under ``docs/``, an include fragment
not counting.
"""

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_MEASURE = _ROOT / "vultron" / "measure"
_DOCS = _ROOT / "docs"

_CITATION = re.compile(r"[\w./-]*\w\.md\b")


def _pages_named(name: str) -> list[Path]:
    """The pages under ``docs/`` named *name*, include fragments not
    counting."""
    return [
        p
        for p in _DOCS.rglob(name)
        if "includes" not in p.relative_to(_DOCS).parts
    ]


def _resolves(citation: str) -> bool:
    if "/" in citation:
        return (_ROOT / citation).is_file()
    return (_ROOT / citation).is_file() or len(_pages_named(citation)) == 1


def _citations(text: str) -> set[str]:
    return set(_CITATION.findall(text))


@pytest.mark.parametrize(
    ("citation", "resolves"),
    [
        ("docs/topics/measuring_cvd/random_walk.md", True),
        ("random_walk.md", True),
        ("LICENSE.md", True),
        # An include fragment, not a page.
        ("twelve_desiderata.md", False),
        ("docs/topics/measuring_cvd/no_such_page.md", False),
    ],
)
def test_a_citation_resolves_only_to_a_page_that_exists(
    citation: str, resolves: bool
) -> None:
    assert _resolves(citation) is resolves


def test_every_page_a_measure_source_cites_exists() -> None:
    files = sorted(_MEASURE.rglob("*.py"))
    assert files
    missing = sorted(
        f"{path.relative_to(_ROOT)}: {citation}"
        for path in files
        for citation in _citations(path.read_text(encoding="utf-8"))
        if not _resolves(citation)
    )
    assert not missing, f"cited pages that do not exist: {missing}"
