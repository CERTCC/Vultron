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

"""Every message is point to point: no sender builds a multi-recipient one.

The seal refuses any other addressing at run time (OX-08-008); these checks
read every sender before it runs (ADR-0232, OX-08-005, OX-08-006, OX-08-007):

- one fan-out: of the shared emit's subclasses, only
  ``_EmitToEachRecipientBase`` overrides ``_build_all``, so a node with
  several recipients sends one activity to each through it;
- no ``to=`` argument is a list display of more than one entry, or the
  result of a recipient-selection helper (``*_recipients(...)``) passed
  straight in, under ``vultron/``;
- no call passes ``cc=``, ``bto=``, ``bcc=`` or ``audience=`` to an AS2
  activity or factory under ``vultron/``.

Every trigger-port method is also sealed once, with its body's addressing
checked, by
``test/adapters/driven/trigger_activity_adapter/test_sealed_body_audit.py``.
"""

import ast
import importlib
import pkgutil
from pathlib import Path

import pytest

from test.architecture import _corpus

_VULTRON = _corpus.REPO_ROOT / "vultron"

#: CSAF documents carry their own ``audience`` field, which is not AS2
#: addressing.
_NOT_AS2 = (_VULTRON / "wire" / "csaf", _VULTRON / "core" / "models" / "csaf")

_SECONDARY = frozenset({"cc", "bto", "bcc", "audience"})


def _relative(path: Path) -> str:
    return str(path.relative_to(_corpus.REPO_ROOT))


def _is_as2_source(path: Path) -> bool:
    return not any(path.is_relative_to(root) for root in _NOT_AS2)


def _multi_recipient_to(value: ast.expr) -> str | None:
    """Why the ``to=`` *value* names several recipients, or ``None``."""
    if isinstance(value, ast.List | ast.Tuple | ast.Set):
        if len(value.elts) > 1 or any(
            isinstance(e, ast.Starred) for e in value.elts
        ):
            return "a list of more than one entry"
        return None
    if isinstance(value, ast.Call):
        name = _corpus.callee_name(value.func)
        if name is not None and name.endswith("_recipients"):
            return f"the result of {name}()"
    return None


def _violations() -> list[str]:
    found: list[str] = []
    for path, tree in _corpus.all_trees(_VULTRON):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                where = f"{_relative(path)}:{node.lineno}"
                if keyword.arg == "to":
                    why = _multi_recipient_to(keyword.value)
                    if why is not None:
                        found.append(f"{where}: to= is {why}")
                elif keyword.arg in _SECONDARY and _is_as2_source(path):
                    found.append(f"{where}: passes {keyword.arg}=")
    return found


@pytest.mark.spec("OX-08-005")
@pytest.mark.spec("OX-08-006")
def test_no_sender_addresses_several_actors() -> None:
    violations = _violations()
    assert violations == [], (
        "Every message is point to point (ADR-0232): send one activity to"
        " each recipient through _EmitToEachRecipientBase, and address no"
        " one outside `to`:\n  " + "\n  ".join(violations)
    )


def test_the_scan_reads_the_senders() -> None:
    """Positive control: the scan reads the files that address activities."""
    scanned = {_relative(p) for p, _ in _corpus.all_trees(_VULTRON)}
    assert {
        "vultron/core/behaviors/case/nodes/update.py",
        "vultron/core/behaviors/case/nodes/announce_admitted_act.py",
        "vultron/core/behaviors/sync/nodes/fanout.py",
    } <= scanned
    assert _multi_recipient_to(_expression("[a, b]"))
    assert _multi_recipient_to(_expression("case_content_recipients(c, dl)"))
    assert _multi_recipient_to(_expression("[a]")) is None


def _expression(source: str) -> ast.expr:
    """The one expression *source* holds, parsed through the corpus."""
    module = _corpus.parse_inline(source)
    assert isinstance(module, ast.Module)
    [statement] = module.body
    assert isinstance(statement, ast.Expr)
    return statement.value


def _import_behaviors() -> None:
    from vultron.core import behaviors

    for info in pkgutil.walk_packages(
        behaviors.__path__, prefix=f"{behaviors.__name__}."
    ):
        importlib.import_module(info.name)


def _subclasses(cls: type) -> set[type]:
    found: set[type] = set()
    for sub in cls.__subclasses__():
        found |= {sub, *_subclasses(sub)}
    return found


@pytest.mark.spec("OX-08-007")
def test_only_the_per_recipient_emit_overrides_build_all() -> None:
    from vultron.core.behaviors.helpers.emit import (
        _EmitSingleActivityBase,
        _EmitToEachRecipientBase,
    )

    _import_behaviors()
    overriding = {
        f"{cls.__module__}.{cls.__qualname__}"
        for cls in _subclasses(_EmitSingleActivityBase)
        if "_build_all" in vars(cls)
    }
    assert overriding == {
        f"{_EmitToEachRecipientBase.__module__}."
        f"{_EmitToEachRecipientBase.__qualname__}"
    }, overriding
    per_recipient = _subclasses(_EmitToEachRecipientBase)
    assert per_recipient, "the per-recipient emit has users"
    leaves = [
        cls
        for cls in per_recipient
        if not any(
            other is not cls and issubclass(other, cls)
            for other in per_recipient
        )
    ]
    for cls in leaves:
        # Each node a tree runs names its recipients and builds the activity
        # to one; the base's own hooks only raise (ADR-0232).
        assert cls._build_to is not _EmitToEachRecipientBase._build_to, cls
        assert cls._recipients is not _EmitToEachRecipientBase._recipients, cls
