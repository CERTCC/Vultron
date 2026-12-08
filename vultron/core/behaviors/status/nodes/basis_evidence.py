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

"""Lift a received status's public-state evidence into the case's references.

A status that raises P, X or A may link evidence to each basis, as case
references (SDO-03-011).  Whether that evidence becomes the case's own
references is the Case Owner's choice, which it may delegate to the
CASE_MANAGER and set as a default policy (CM-34-012); this codebase's
default lifts it (CM-34-013).  The choice is the ``LiftPublicStateEvidence``
call-out point, and the lift takes the reference-offer path's change step:
each new reference is the CASE_MANAGER's own ``Add(CaseReference)`` with the
case as its target, committed as its own entry after the status's entry,
then listed on the case (CM-34-005, CLP-07-021).  Each names the status
update that carried it in ``inReplyTo`` (RF-08-005).

A reference the case already holds, by id or by link, is not added again,
however many bases or updates carry it (CM-34-014,
:func:`~vultron.core.services.basis_evidence.evidence_lift`).

    LiftBasisEvidence (Selector)
    ├─ NoBasisEvidenceToLift (Inverter)
    │   └─ HasBasisEvidenceToLiftNode   # A reference the case lacks and can take
    ├─ BasisEvidenceKeptOnStatus (Inverter)
    │   └─ LiftPublicStateEvidence       # Call-out: the Case Owner's choice
    └─ LiftBasisEvidenceNode             # One Add(CaseReference) entry each

Both nodes read the case from ``/case_id`` and the received status from
``/object_id`` (BTND-01-008).
"""

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, OBJECT_ID
from vultron.core.behaviors.call_out.bundles.public_state_evidence import (
    PUBLIC_STATE_EVIDENCE_DETERMINISTIC,
    PublicStateEvidenceCallOutBundle,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_entries import (
    ComposesLedgerCommits,
    PlannedLedgerEntry,
)
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.basis_evidence import EvidenceLift, evidence_lift
from vultron.core.services.case_content import attach_case_content
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronOwnRecordMissingError,
)

_ADD_CASE_REFERENCE = MessageSemantics.ADD_CASE_REFERENCE_TO_CASE.value

#: The ports both nodes read: the case and the received status.
_KEY_PORTS: dict[str, PortInformation] = act_key_ports(CASE_ID, OBJECT_ID)


def received_status_evidence(
    dl: CasePersistence, case: VulnerabilityCase, status_id: str
) -> EvidenceLift:
    """The evidence the stored status *status_id* links, against *case*.

    Read from the status as the append step stored it, as received
    (RSH-09-016).  A status that embeds no case status states no basis.

    Raises:
        VultronOwnRecordMissingError: no ``ParticipantStatus`` is stored at
            *status_id*; the append step stored it, so this is a broken
            store (#6922).
    """
    status = dl.read(status_id)
    if not isinstance(status, ParticipantStatus):
        raise VultronOwnRecordMissingError("ParticipantStatus", status_id)
    if status.case_status is None:
        return EvidenceLift()
    return evidence_lift(dl, case, status.case_status.public_state_basis)


class HasBasisEvidenceToLiftNode(DataLayerConditionWithPorts):
    """SUCCESS when the received status's bases link a reference the case lacks.

    So the Case Owner's choice is asked only when there is something to
    choose: a status with no evidence, or only evidence the case holds or
    cannot take, skips the lift (CM-34-014).  A reference whose id names
    another stored object is reported here at WARNING, whatever the choice:
    listing the id would list that other object.

    Raises:
        VultronOwnRecordMissingError: the case or the received status is not
            stored; the act already read both, so the store is broken.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **_KEY_PORTS,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID, OBJECT_ID),
        }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case_id = act_value(self, CASE_ID, str)
        case, failure = self._require_case(case_id)
        if failure is not None:
            # The act already read this case, so a miss is a broken store,
            # never a reason to skip the lift (#6922).
            raise VultronOwnRecordMissingError("VulnerabilityCase", case_id)
        status_id = act_value(self, OBJECT_ID, str)
        lift = received_status_evidence(self.datalayer, case, status_id)
        for reference in lift.clashing:
            self.logger.warning(
                "%s: evidence reference '%s' of status '%s' cannot be lifted"
                " into case '%s': its id names another stored object",
                self.name,
                reference.id_,
                status_id,
                case_id,
            )
        if lift.new:
            return Status.SUCCESS
        self.logger.debug(
            "%s: status '%s' links no evidence case '%s' can take",
            self.name,
            status_id,
            case_id,
        )
        return Status.FAILURE


class LiftBasisEvidenceNode(
    ReceivedRequestInputMixin, ComposesLedgerCommits, StateWriteCapable
):
    """Add each new evidence reference as a case reference (CM-34-013).

    One CASE_MANAGER ``Add(CaseReference)`` per reference the case does not
    hold, in the order the bases state them, each committed as its own entry
    and then listed on the case, as an admitted reference offer is
    (CM-34-005, CLP-07-021).  Each names the received status update in
    ``inReplyTo``: the status carried the reference, so it is the change's
    cause, whatever an earlier node of the run declared (RF-08-005).

    A reference whose id names another stored object is not lifted
    (:class:`HasBasisEvidenceToLiftNode` reports it).  The status keeps
    every reference as received.

    Raises:
        VultronOwnRecordMissingError: the case or the received status is not
            stored, before or after a commit.

    The entries run in the received act's transaction, so a refused commit
    rolls the act back with them (CLP-07-015).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **_KEY_PORTS,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID, OBJECT_ID),
        }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._lifted: list[str] = []

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        case_id = act_value(self, CASE_ID, str)
        status_id = act_value(self, OBJECT_ID, str)
        case, failure = self._require_case(case_id)
        if failure is not None:
            # As in HasBasisEvidenceToLiftNode: a broken store (#6922).
            raise VultronOwnRecordMissingError("VulnerabilityCase", case_id)
        lift = received_status_evidence(self.datalayer, case, status_id)
        # A missing port is a wiring fault, raised before anything is
        # planned (ARCH-15-001).
        self._require_trigger_activity_port()
        self._lifted = []
        self._publish_entries(
            [self._planned(case_id, reference) for reference in lift.new]
        )
        return Status.SUCCESS

    def _planned(
        self, case_id: str, reference: CaseReference
    ) -> PlannedLedgerEntry:
        """The entry adding *reference*, built at its turn, listed once it commits."""

        def build() -> LedgerEntryToCommit:
            assert self.actor_id is not None
            port = self._require_trigger_activity_port()
            activity_id, blob = port.record_case_reference_added(
                reference,
                case_id,
                self.actor_id,
                in_reply_to=self._received_request_id(),
                at=self._require_act_instant(),
            )
            return self._sent_activity_entry(
                case_id=case_id,
                activity_id=activity_id,
                activity_blob=blob,
                semantic_type=_ADD_CASE_REFERENCE,
            )

        def on_commit(_entry: LedgerEntryToCommit) -> None:
            self._list(case_id, reference)

        return PlannedLedgerEntry(build=build, on_commit=on_commit)

    def _list(self, case_id: str, reference: CaseReference) -> None:
        """List *reference* on the case once its ``Add`` commits.

        The case is read after the commit, which moved its ledger position,
        so the save keeps it (SYNC-16-005).

        Raises:
            VultronOwnRecordMissingError: the case is gone.
            VultronInvalidStateTransitionError: the case already lists it.
                :func:`evidence_lift` makes this unreachable; raised, not
                logged, so a committed ``Add`` that changed nothing rolls
                back with the act.
        """
        assert self.datalayer is not None
        case = self.datalayer.read(case_id)
        if not isinstance(case, VulnerabilityCase):
            raise VultronOwnRecordMissingError("VulnerabilityCase", case_id)
        if not attach_case_content(
            self.datalayer, case, "case_references", reference
        ):
            raise VultronInvalidStateTransitionError(
                f"case reference '{reference.id_}' is already listed on"
                f" case '{case_id}'"
            )
        self._lifted.append(reference.id_)

    def _after_commit(self) -> Status:
        if self._lifted:
            self.logger.info(
                "%s: case '%s' lists %d evidence reference(s) of status"
                " '%s' (CM-34-013): %s",
                self.name,
                act_value(self, CASE_ID, str),
                len(self._lifted),
                act_value(self, OBJECT_ID, str),
                ", ".join(self._lifted),
            )
        return Status.SUCCESS


def lift_basis_evidence(
    call_out: PublicStateEvidenceCallOutBundle = PUBLIC_STATE_EVIDENCE_DETERMINISTIC,
) -> py_trees.behaviour.Behaviour:
    """The lift of a received status's evidence, asked of *call_out*.

    Succeeds having lifted nothing when the bases link nothing new, or when
    the Case Owner's choice keeps the evidence on the status (CM-34-012);
    otherwise its result is the lift's.  The caller binds ``/case_id`` and
    ``/object_id``, the received status.
    """
    return py_trees.composites.Selector(
        name="LiftBasisEvidence",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="NoBasisEvidenceToLift",
                child=HasBasisEvidenceToLiftNode(),
            ),
            py_trees.decorators.Inverter(
                name="BasisEvidenceKeptOnStatus",
                child=call_out.lift_evidence_factory(
                    "LiftPublicStateEvidence"
                ),
            ),
            LiftBasisEvidenceNode(),
        ],
    )


__all__ = [
    "HasBasisEvidenceToLiftNode",
    "LiftBasisEvidenceNode",
    "lift_basis_evidence",
    "received_status_evidence",
]
