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
"""The CASE_MANAGER role stays assigned while the case is open (CM-02-003).

What persists is the role assignment: the participant record that holds
``CVDRole.CASE_MANAGER`` keeps it (the requirement's note, ADR-0088).  The
tests take the acts an open case can see that rewrite the roster or its
roles, and check the holder keeps the role through each:

- the Case Owner's ``Remove`` naming the CASE_MANAGER, which is refused;
- an ownership transfer, whose entries rewrite participant records on the
  CASE_MANAGER and on every replica;
- and, by inspection of ``vultron/``, every call that takes a role off a
  participant record, none of which takes ``CASE_MANAGER``.
"""

import ast
from pathlib import Path

import pytest

import vultron
from test.core.use_cases.received.test_ownership_transfer_replay import (
    _transferred,
)
from test.core.use_cases.received.test_participant_removal_planned import (
    MANAGER as REMOVAL_MANAGER,
    _RemovalCase,
    _seed,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.enums.roles import CVDRole

from ._ledger_network import MANAGER, REPLICAS


def _manager_record(removal: _RemovalCase) -> CaseParticipant:
    """The CASE_MANAGER's own record, read through the case's index."""
    record = removal.dl.read(
        removal.read_case().actor_participant_index[REMOVAL_MANAGER]
    )
    assert isinstance(record, CaseParticipant)
    return record


def _holders(roster: dict[str, CaseParticipant]) -> list[str]:
    """The actors in *roster* whose record holds ``CASE_MANAGER``."""
    return [
        actor_id
        for actor_id, record in roster.items()
        if record.has_role(CVDRole.CASE_MANAGER)
    ]


@pytest.mark.spec("CM-02-003")
def test_the_owners_removal_of_the_case_manager_leaves_its_role() -> None:
    """A Remove naming the CASE_MANAGER is refused, and the role stays."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=REMOVAL_MANAGER)
    removal = _RemovalCase(dl=dl, case=_seed(dl))
    assert _manager_record(removal).has_role(CVDRole.CASE_MANAGER)

    result = removal.remove(REMOVAL_MANAGER)

    assert result.disposition is HandlerDisposition.REFUSED
    manager = _manager_record(removal)
    assert manager.has_role(CVDRole.CASE_MANAGER)
    assert not manager.removed


@pytest.mark.spec("CM-02-003")
def test_an_ownership_transfer_leaves_the_case_manager_role_where_it_was() -> (
    None
):
    """Rewritten participant records keep the CASE_MANAGER on its holder.

    The transfer's entries carry the old and the new owner's records in
    full; each store, the CASE_MANAGER's and every replica's, still has the
    one holder it had before.
    """
    net = _transferred("https://example.org/cases/cm-role-persists")

    for store_of in (MANAGER, *REPLICAS):
        case = net.case(store_of)
        roster = {
            actor_id: net.record(store_of, actor_id)
            for actor_id in case.actor_participant_index
        }
        assert _holders(roster) == [MANAGER], store_of


def _remove_role_calls() -> list[tuple[str, ast.Call]]:
    """Every ``<record>.remove_role(...)`` call in ``vultron/``."""
    root = Path(vultron.__file__).parent
    calls: list[tuple[str, ast.Call]] = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        # Parse only the modules that could hold a call: parsing all of
        # vultron/ costs most of the unit-test budget.
        if "remove_role" not in source:
            continue
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "remove_role"
            ):
                where = f"{path.relative_to(root.parent)}:{node.lineno}"
                calls.append((where, node))
    return calls


def _named_role(call: ast.Call) -> str | None:
    """The ``CVDRole`` member *call* removes, when it names one literally."""
    role = call.args[0] if call.args else None
    if (
        isinstance(role, ast.Attribute)
        and isinstance(role.value, ast.Name)
        and role.value.id == "CVDRole"
    ):
        return role.attr
    return None


@pytest.mark.spec("CM-02-003")
def test_no_role_removal_in_vultron_takes_the_case_manager_role() -> None:
    """Nothing revokes ``CASE_MANAGER`` (the requirement's verification).

    A call whose role is not a literal ``CVDRole`` member could remove any
    role, so it fails here too, naming its place.
    """
    calls = _remove_role_calls()
    assert calls, "no remove_role call found; the scan reads nothing"

    offending = [
        where
        for where, call in calls
        if _named_role(call) in (None, CVDRole.CASE_MANAGER.name)
    ]

    assert offending == []
