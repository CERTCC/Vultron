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
"""The six steps of the case initialization sequence (CM-14-001).

The CASE_MANAGER runs the sequence when it accepts the report receiver's
``Create(CaseProposal)`` (CM-14-001's note, CP-09), so each test runs that
acceptance in one act (:func:`~test.support.case_creation.accept_case_proposal`)
and reads the order of the store's own writes.  Only this automatic path is
held to the sequence: the manual create-case trigger is not.

"Flush the outbox" is read as the outbox does it: an activity is delivered in
the order it was queued (OX-01-002), and delivery is told of a queued
activity once its act commits (DL-02-004).  So a step that queues and flushes
the ``Create`` comes before a later step when the ``Create`` is queued first.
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
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add

#: CM-14-001's six steps, by the note each one's first write leaves
#: (CM-14-008 through CM-14-013).
_SIX_STEPS = [
    "case",
    f"participant:{OWNER}",
    "embargo",
    "create-queued",
    f"participant:{REPORTER}",
    "ledger",
]

_REORDERED = (
    " the case-proposal tree adds the reporter's record before it"
    " initializes the default embargo and queues the Create. Tracked by #6980."
)


def _initialized() -> CaseCreation:
    """An embargo-eligible case, created from the proposal; it applies."""
    creation = accept_case_proposal()
    assert creation.result.disposition is HandlerDisposition.APPLIED, (
        creation.result.reason
    )
    return creation


def _steps(creation: CaseCreation) -> list[str]:
    """The store's notes, less the CASE_MANAGER's own record (ADR-0041)."""
    return [
        step for step in creation.dl.order if step != f"participant:{MANAGER}"
    ]


@pytest.mark.spec("CM-14-001")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=f"CM-14-001:{_REORDERED}",
)
def test_initialization_runs_the_six_steps_in_order() -> None:
    """Every step runs, once, in CM-14-008 through CM-14-013's order."""
    assert _steps(_initialized()) == _SIX_STEPS


@pytest.mark.spec("CM-14-004")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=f"CM-14-004:{_REORDERED}",
)
def test_the_create_is_queued_before_the_reporter_is_added() -> None:
    """The ``Create(VulnerabilityCase)`` is in the outbox before step 5."""
    order = _initialized().dl.order
    assert order.index("create-queued") < order.index(
        f"participant:{REPORTER}"
    )


@pytest.mark.spec("CM-14-008")
def test_step_one_creates_the_case_attributed_to_the_receiver() -> None:
    """The case is the first write, attributed to the report receiver.

    The receiver is the actor that received the report and proposed the
    case, which stays the case's ``attributed_to`` when the CASE_MANAGER
    creates it (CM-14-001's note, CP-09-001), not the CASE_MANAGER.
    """
    creation = _initialized()

    assert creation.dl.order[0] == "case"
    assert creation.case().attributed_to == OWNER


@pytest.mark.spec("CM-14-013")
def test_step_six_commits_the_ledger_and_fans_it_out_to_all() -> None:
    """The ledger is written last, and every entry goes to every participant.

    The participants other than the committing CASE_MANAGER are the Case
    Owner and the reporter, so each committed entry is queued as one
    ``Add(CaseLedgerEntry)`` to each of them.
    """
    creation = _initialized()
    case = creation.case()

    assert _steps(creation)[-1] == "ledger"
    committed = [entry.id_ for entry in ledger_entries(creation.dl, case.id_)]
    assert committed, "step 6 commits at least one ledger entry"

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
