#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

"""The authoritative case-state model, and the measures over it, never
reach the legacy one.

``vultron/core/states/`` is the case-state model the protocol runs on;
``vultron/core/case_states/`` is a reference model and the test oracle for
its invariants, never a protocol path (ADR-0060, ``notes/case-state-model.md``
§ "Where the CS Rules Live").  So no module under ``vultron/core/states/``
imports the legacy package, at module level or deferred, and importing
``vultron.core.states`` leaves the legacy package unloaded (#6328).  The
measure layer, ``vultron/measure/``, reads case states through the same
authoritative model and is held to the same rule (#6515).

The source scan names the offending file; the fresh-interpreter probe also
catches an indirect import through a module outside ``vultron/core/states/``.
"""

import ast
from pathlib import Path

import pytest

from test.architecture import _corpus
from test.support.fresh_imports import loaded_under

_LEGACY = "vultron.core.case_states"

#: Each guarded package, by its import name.
_GUARDED = ("vultron.core.states", "vultron.measure")


def _root(package: str) -> Path:
    return _corpus.REPO_ROOT.joinpath(*package.split("."))


def _modules(package: str) -> list[str]:
    """Every importable module under *package*; a ``__main__`` runs a
    command on import, so it is left out."""
    names = []
    for path in _corpus.paths_under(_root(package)):
        if path.stem == "__main__":
            continue
        owner = _corpus.package_of(path)
        names.append(
            owner if path.stem == "__init__" else f"{owner}.{path.stem}"
        )
    return sorted(names)


def _imports_legacy(tree: ast.AST, package: str) -> bool:
    return any(
        name == _LEGACY or name.startswith(f"{_LEGACY}.")
        for name in _corpus.imported_modules(tree, package)
    )


#: A module inside ``vultron/core/states/cs/`` and the package's own
#: ``__init__``, the two places a relative import resolves from.
_IN_CS = "vultron.core.states.cs"
_IN_STATES = "vultron.core.states"


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("import vultron.core.case_states", _IN_CS),
        ("import vultron.core.case_states.validations as v", _IN_CS),
        (
            "from vultron.core.case_states.validations import is_valid_state",
            _IN_CS,
        ),
        ("from vultron.core import case_states", _IN_CS),
        (
            "def f():\n    from vultron.core.case_states import patterns\n",
            _IN_CS,
        ),
        ("from ...case_states.validations import ensure_valid_state", _IN_CS),
        ("from ... import case_states", _IN_CS),
        ("from ..case_states import validations", _IN_STATES),
        ("from .. import case_states", _IN_STATES),
        (
            "import importlib\n"
            "importlib.import_module('vultron.core.case_states.patterns')",
            _IN_CS,
        ),
        ("__import__('vultron.core.case_states')", _IN_CS),
        (
            "def f():\n"
            "    from importlib import import_module as im\n"
            "    return im('...case_states', 'vultron.core.states.cs')\n",
            _IN_CS,
        ),
    ],
)
def test_the_detector_catches_each_import_shape(
    source: str, package: str
) -> None:
    assert _imports_legacy(_corpus.parse_inline(source), package)


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("import vultron.core.case_states_other", _IN_CS),
        ("from vultron.core import case_statesx", _IN_CS),
        ("x = 'vultron.core.case_states'", _IN_CS),
        ("from .. import case_states", _IN_CS),
        ("from . import case_states", _IN_STATES),
        (
            "import importlib\nimportlib.import_module('vultron.core.states')",
            _IN_CS,
        ),
    ],
)
def test_the_detector_ignores_near_misses(source: str, package: str) -> None:
    assert not _imports_legacy(_corpus.parse_inline(source), package)


@pytest.mark.parametrize("package", _GUARDED)
def test_no_guarded_module_imports_the_legacy_case_state_package(
    package: str,
) -> None:
    root = _root(package)
    trees = list(_corpus.all_trees(root))
    assert trees, f"found no modules under {root}"
    offending = sorted(
        path.relative_to(_corpus.REPO_ROOT).as_posix()
        for path, tree in trees
        if _imports_legacy(tree, _corpus.package_of(path))
    )
    assert offending == []


@pytest.mark.parametrize("package", _GUARDED)
def test_importing_a_guarded_package_loads_no_legacy_case_state_module(
    package: str,
) -> None:
    """Indirect imports count too, so ask a fresh interpreter, which
    imports every module under the package."""
    modules = _modules(package)
    assert modules, f"found no modules under {package}"
    assert loaded_under(modules, [_LEGACY]) == []
