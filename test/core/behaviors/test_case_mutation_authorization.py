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
"""The CASE_MANAGER checks the sender of every case mutation (CM-02-006).

Another actor changes a case only by an activity the CASE_MANAGER
receives, and each received use case declares, once, the standing its
sender needs (HP-01-007).  The receive-tree factory composes the guard from
that declaration alone, ahead of any write or commit (HP-01-006,
HP-01-025), and on the manager path it reads the ``at_case_manager`` side:
an empty side admits no sender, and only ``ANY_ACTOR`` composes no guard
(``compose_sender_guard``).

So the CASE_MANAGER applies a received mutation unchecked only when a use
case admits any actor on its manager side, or declares an exemption that
owes a check.  These tests enumerate every handled semantic in the
registry and find neither.
"""

import pytest

from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderExemption,
    SenderRule,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.semantic_registry import SEMANTIC_REGISTRY


def _handled() -> list[tuple[MessageSemantics, type]]:
    """Every registered semantic with a use case, and that use case."""
    return [
        (entry.semantics, entry.use_case_class)
        for entry in SEMANTIC_REGISTRY
        if entry.use_case_class is not None
    ]


_HANDLED = _handled()


def test_the_registry_has_use_cases_to_check() -> None:
    """The enumeration reads something, so the checks below are not vacuous."""
    assert len(_HANDLED) > 50


@pytest.mark.spec("CM-02-006")
@pytest.mark.parametrize(
    ("semantics", "use_case_class"),
    _HANDLED,
    ids=[semantics.name for semantics, _ in _HANDLED],
)
def test_no_received_use_case_admits_any_sender_at_the_case_manager(
    semantics: MessageSemantics, use_case_class: type
) -> None:
    """The manager side of every rule names a standing the guard checks.

    A use case with no sender check at all may only be one that applies
    nothing (``no_sender_check``); one that still owes its check
    (``exempt``) would let any actor change the case.
    """
    declared = getattr(use_case_class, "sender_entitlement", None)

    if isinstance(declared, SenderExemption):
        assert declared.permanent, (
            f"{use_case_class.__name__} ({semantics.name}) runs no sender"
            f" check yet ({declared.tracking_issue}), so the CASE_MANAGER"
            " would apply it from any actor"
        )
        return
    assert isinstance(declared, SenderRule), use_case_class.__name__
    assert SenderEntitlementKind.ANY_ACTOR not in declared.at_case_manager, (
        f"{use_case_class.__name__} ({semantics.name}) admits any actor at"
        " the CASE_MANAGER, so no guard checks who changes the case"
    )
