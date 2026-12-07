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
"""What a case holds before its ``Create`` goes out (CM-14-001).

The CASE_MANAGER initializes the case when it accepts the report receiver's
``Create(CaseProposal)`` (CM-14-001's note, CP-09), so each test runs that
acceptance in one act (:func:`~test.support.case_creation.accept_case_proposal`).
Only this automatic path is held to CM-14-001: the manual create-case
trigger is not.

CM-14-001 asks that the needed records be present before the
``Create(VulnerabilityCase)`` goes out, not the order they were added in, so
the tests read the case as it stood when the ``Create`` was queued
(:class:`~test.support.case_creation.StateAtCreate`) and the case the
``Create``'s sealed body carries.
"""

import pytest

from test.support.case_creation import (
    MANAGER,
    OWNER,
    REPORTER,
    CaseCreation,
    accept_case_proposal,
)
from test.support.ledger import ledger_entries
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add


def _initialized() -> CaseCreation:
    """An embargo-eligible case, created from the proposal; it applies."""
    creation = accept_case_proposal()
    assert creation.result.disposition is HandlerDisposition.APPLIED, (
        creation.result.reason
    )
    return creation


@pytest.mark.spec("CM-14-001")
def test_the_case_holds_every_initialization_record_when_its_create_is_queued() -> (
    None
):
    """The owner's and reporter's records and the signed default embargo."""
    at_create = _initialized().at_create()

    owner = at_create.records[OWNER]
    reporter = at_create.records[REPORTER]
    assert CVDRole.CASE_OWNER in owner.case_roles
    assert CVDRole.REPORTER in reporter.case_roles
    embargo = at_create.embargo
    assert embargo is not None
    assert at_create.case.active_embargo_id == embargo.id_
    assert owner.is_signatory(embargo.id_)
    assert reporter.is_signatory(embargo.id_)


@pytest.mark.spec("CM-14-001")
def test_the_create_carries_every_initialization_record() -> None:
    """The ``Create`` carries the records as they stood when it was queued.

    So the receiver can seed its replica from it and relay it to the
    reporter it introduces the CASE_MANAGER to (CP-09-004, CBT-01-019).
    """
    creation = _initialized()
    at_create = creation.at_create()
    carried = creation.carried()
    records = creation.carried_records()

    assert carried["id"] == at_create.case.id_
    assert {actor: r["id"] for actor, r in records.items()} == {
        actor: record.id_ for actor, record in at_create.records.items()
    }
    assert at_create.embargo is not None
    embargo_id = at_create.embargo.id_
    assert [e["id"] for e in carried["embargoRegister"]] == [embargo_id]
    for actor in (OWNER, REPORTER):
        assert {
            c["embargoId"]: c["state"]
            for c in records[actor]["embargoConsents"]
        } == {embargo_id: "AGREED"}


@pytest.mark.spec("CM-14-008")
def test_the_case_is_attributed_to_the_receiver() -> None:
    """The case is attributed to the report receiver, in store and on the wire.

    The receiver is the actor that received the report and proposed the
    case, which stays the case's ``attributed_to`` when the CASE_MANAGER
    creates it (CM-14-001's note, CP-09-001), not the CASE_MANAGER.
    """
    creation = _initialized()

    assert creation.at_create().case.attributed_to == OWNER
    assert creation.carried()["attributedTo"] == OWNER


@pytest.mark.spec("CM-14-013")
def test_initialization_commits_the_ledger_and_fans_it_out_to_all() -> None:
    """Every committed entry goes to every participant.

    The participants other than the committing CASE_MANAGER are the Case
    Owner and the reporter, so each committed entry is queued as one
    ``Add(CaseLedgerEntry)`` to each of them.
    """
    creation = _initialized()
    case = creation.case()

    committed = [entry.id_ for entry in ledger_entries(creation.dl, case.id_)]
    assert committed, "initialization commits at least one ledger entry"

    recipients_by_entry: dict[str, set[str]] = {}
    for activity_id in creation.dl.outbox_list():
        activity = creation.dl.read(activity_id)
        if isinstance(activity, as_Add) and isinstance(
            entry := activity.object_, CaseLedgerEntry
        ):
            recipients_by_entry.setdefault(entry.id_, set()).update(
                str(recipient) for recipient in activity.to or []
            )
    participants = set(case.actor_participant_index) - {MANAGER}
    assert participants == {OWNER, REPORTER}
    assert recipients_by_entry == {
        entry_id: participants for entry_id in committed
    }
