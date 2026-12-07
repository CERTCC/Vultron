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


"""CaseActor and CASE_OWNER participant-registration nodes.

Register the CaseActor (COORDINATOR + CASE_MANAGER) and the report receiver
(CASE_OWNER) as case participants during CaseActor-native initialization
(ADR-0041). The reporter participant node lives in ``proposal_reporter.py``
(BTND-07-004 headroom). Composed by ``create_case_proposal_received_tree``
(BTND-07-003), each through its registration step
(:func:`case_actor_registration`, :func:`owner_registration`): the node
seats the record and publishes the subject, and the step's status writers
record the bootstrap statuses as children of the act's tree (BT-25-001).
"""

import logging
from collections.abc import Sequence

import py_trees
from py_trees.common import Status
from py_trees.ports import NoDataAvailable, PortInformation

from vultron.core.behaviors.case.nodes.participant.common import (
    _create_and_attach_participant,
)
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.case.nodes.participant.status_subjects import (
    STATUS_SUBJECT_KEY,
    STATUS_SUBJECTS_PORT,
    for_each_status_subject,
    status_subjects_output,
)
from vultron.core.behaviors.case.nodes.proposal_case_inputs import (
    REPORT_CASE_INPUTS_KEY,
)
from vultron.core.behaviors.case.report_author import report_author_id
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models._helpers import _as_id, authored_times
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.predicates.addressing import (
    participant_id_for_actor,
    same_actor_id,
)
from vultron.core.services.report_case_inputs import ReportCaseInputs
from vultron.core.services.report_statements import (
    statements_from_proposed,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import BtNodePreconditionError, VultronNotFoundError
from vultron.primitives import normalise_actor_id

logger = logging.getLogger(__name__)

#: Where :class:`AddCaseActorParticipantNode` publishes its subjects.
CASE_ACTOR_STATUS_SUBJECTS_KEY = "case_actor_status_subjects"
#: Where :class:`AddOwnerParticipantNode` publishes its subjects.
OWNER_STATUS_SUBJECTS_KEY = "owner_status_subjects"

#: The CaseActor's bootstrap RM lifecycle, in order (CM-23-005, ADR-0051).
_CASE_ACTOR_BOOTSTRAP: tuple[RM, ...] = (RM.RECEIVED, RM.VALID, RM.ACCEPTED)


def _effective_case_roles(
    proposer_case_roles: Sequence[CVDRole],
) -> list[CVDRole]:
    """Return the effective case roles for the case owner participant.

    Prepends the roles the proposer stated on its proposal to ``CASE_OWNER``,
    deduplicating while preserving order (CP-09-007, ADR-0133).  Moved here
    from the deleted ``participant.owner`` module in issue #4353.
    """
    return list(dict.fromkeys([*proposer_case_roles, CVDRole.CASE_OWNER]))


class AddCaseActorParticipantNode(DataLayerActionWithPorts, StateWriteCapable):
    """Register the CaseActor itself as COORDINATOR + CASE_MANAGER participant.

    Under ADR-0041 the CaseActor creates the VulnerabilityCase, so it must
    also register itself as the CASE_MANAGER so that ResolveCaseManagerNode
    can locate it later (e.g. add-note-to-case, send_tree).

    Per CM-23-005 and ADR-0051, the CaseActor MUST have a full RM lifecycle.
    Three bootstrap ParticipantStatus records are written at creation by the
    writers of :func:`case_actor_registration`, which compose this node:
      - RM.RECEIVED  = CaseProposal received and being evaluated
      - RM.VALID     = CaseProposal validated; case creation begun
      - RM.ACCEPTED  = VulnerabilityCase successfully created and coordinated

    These statuses are later committed as CaseLedgerEntries by
    CommitNativeLedgerEntriesNode (CM-23-007).

    Reads ``case_id`` from the blackboard.  Seats the record and publishes
    the CaseActor as the one subject of the writers; publishes ``[]`` if the
    CaseActor is already in ``actor_participant_index`` (idempotent on
    duplicate delivery), so no status is written.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "case_id": PortInformation(data_type=str, required=False),
    }
    OUTPUT_PORTS: dict[str, PortInformation] = status_subjects_output()

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            "case_id": "/case_id",
            STATUS_SUBJECTS_PORT: f"/{CASE_ACTOR_STATUS_SUBJECTS_KEY}",
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id_bb = None
        try:
            self._case_id_bb = self.get_input("case_id")
        except NoDataAvailable, NotImplementedError:
            pass

    def _register_participant(self, case_id: str) -> Status:
        """Create the participant and publish the CaseActor as the subject."""
        assert self.datalayer is not None
        assert self.actor_id is not None

        participant = CaseParticipant(
            attributed_to=normalise_actor_id(self.actor_id),
            context=case_id,
            name=f"CaseActor for {case_id}",
            case_roles=[CVDRole.COORDINATOR, CVDRole.CASE_MANAGER],
            participant_statuses=[],
            **authored_times(self._require_act_instant()),
        )

        updated_case = _create_and_attach_participant(
            self.datalayer,
            participant,
            case_id,
            self.actor_id,
            self.logger,
        )
        if updated_case is None:
            self.feedback_message = f"Case '{case_id}' not found in DataLayer"
            return Status.FAILURE

        self.datalayer.save(updated_case)

        # RECEIVED → VALID → ACCEPTED are written by the step's writers, the
        # sole status writer composed as children (ADR-0089, BT-25-001).
        self._set_output(STATUS_SUBJECTS_PORT, [self.actor_id])
        logger.debug(
            "%s: Registering CaseActor '%s' as CASE_MANAGER for case '%s'"
            " with bootstrap RM lifecycle (RM.RECEIVED → RM.VALID →"
            " RM.ACCEPTED) per CM-23-005/ADR-0051",
            self.name,
            self.actor_id,
            case_id,
        )
        return Status.SUCCESS

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None

        case_id = self._case_id_bb
        if not isinstance(case_id, str):
            self.feedback_message = "case_id not found in blackboard"
            return Status.FAILURE

        # Regime 3 (ADR-0087): idempotency probe during case construction, not
        # a coordination guard. A truly-absent case falls through to the
        # register path, which hard-fails via _create_and_attach_participant
        # (returns None → FAILURE). Graceful ``is not None`` is intentional.
        stored_case = self.datalayer.read_case(case_id)
        if (
            stored_case is not None
            and self.actor_id in stored_case.actor_participant_index
        ):
            self._set_output(STATUS_SUBJECTS_PORT, [])
            return Status.SUCCESS

        return self._register_participant(case_id)


def case_actor_registration(
    node: AddCaseActorParticipantNode,
) -> py_trees.composites.Sequence:
    """*node*, then the CaseActor's three bootstrap statuses as its writes.

    The writers are the sole status writer, built once with no actor of
    their own: each reads the subject *node* published (BT-25-003), so an
    internal error in one is the act's (BT-25-001).
    """
    return for_each_status_subject(
        node,
        py_trees.composites.Sequence(
            name=f"{node.name}.BootstrapStatuses",
            memory=False,
            children=[
                CreateParticipantStatusNode(
                    actor_id="",
                    rm_state=rm_state,
                    vf_state=None,
                    d_state=None,
                    pxa_state=None,
                    subject_key=STATUS_SUBJECT_KEY,
                    name=f"{node.name}.CreateParticipantStatus.{rm_state.name}",
                )
                for rm_state in _CASE_ACTOR_BOOTSTRAP
            ],
        ),
        work_list_key=CASE_ACTOR_STATUS_SUBJECTS_KEY,
        name=f"{node.name}Step",
    )


class AddOwnerParticipantNode(DataLayerActionWithPorts, StateWriteCapable):
    """Add the report receiver as CASE_OWNER participant at RM.RECEIVED.

    The actor that sent the proposal is the case owner (receiver of the
    original vulnerability report).  Per ADR-0041 AC-1, the CaseActor adds
    them as CASE_OWNER at RM.RECEIVED in its own DataLayer.

    The receiver's additional CVD roles are the ones it stated on its proposal
    (*proposer_case_roles*, CP-09-007, ADR-0133), which it copied from its own
    ``ActorConfig.default_case_roles`` (CFG-07-002, CP-01-013).  This node never
    reads its own configuration for them: the CaseActor may run in another
    container (DEMOMA-06-004), and its configuration says nothing about the
    receiver.
    They must not be hard-coded either: a coordinator that receives a report is
    a CASE_OWNER but never a VENDOR, and giving it ``CVDRole.VENDOR`` makes
    downstream VFD fix-lifecycle guards demand a fix it will never produce.

    Reads ``case_id`` from the blackboard (written by ResolveCaseIdSelector).
    Seats the record and publishes the owner as the one subject of
    :func:`owner_registration`'s RM.RECEIVED writer; publishes ``[]``
    whenever it adds no participant, so no status is written.
    Adds nothing when *owner_uri* is not the case's ``attributed_to``: a
    redelivered proposal resolves to the case its stored ``Accept`` names
    (CP-05-006), and after an ownership transfer its proposer is a former
    owner, which must not hold CASE_OWNER again (CM-21-001, #4650).
    """

    def __init__(
        self,
        owner_uri: str,
        report_id: str | None,
        proposer_case_roles: Sequence[CVDRole] = (),
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._owner_uri = owner_uri
        self._report_id = report_id
        self._case_roles = tuple(proposer_case_roles)

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "case_id": PortInformation(data_type=str, required=False),
        REPORT_CASE_INPUTS_KEY: PortInformation(
            data_type=ReportCaseInputs, required=False
        ),
    }
    OUTPUT_PORTS: dict[str, PortInformation] = status_subjects_output()

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            "case_id": "/case_id",
            REPORT_CASE_INPUTS_KEY: f"/{REPORT_CASE_INPUTS_KEY}",
            STATUS_SUBJECTS_PORT: f"/{OWNER_STATUS_SUBJECTS_KEY}",
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id_bb = None
        try:
            self._case_id_bb = self.get_input("case_id")
        except NoDataAvailable, NotImplementedError:
            pass

    def _report_statements(
        self,
        case: VulnerabilityCase,
        roles: Sequence[CVDRole],
        reporter_id: str | None,
    ) -> tuple[list[Product], list[ProductStatus]]:
        """The Case Owner's products and the reporter's statuses of them.

        From the new case's inputs, which ``ResolveReportCaseInputsNode``
        wrote this run, since a record is seated only for a case created
        now: the products named under the Case Owner's vendor name, and
        each item's statuses of them, authored by the report's sender
        (ADR-0220, CM-37-001).  The case lists its items in the inputs'
        order (``CreateCaseFromProposalNode``), which pairs each status with
        its item's id.  Nothing for a Case Owner that is no vendor, whose
        record holds no product (CM-36-002); no status with no
        *reporter_id*, whose statuses they are.

        Raises:
            BtNodePreconditionError: The case lists a different number of
                items than the inputs it was built from this run.
        """
        inputs = self._try_get_input(REPORT_CASE_INPUTS_KEY)
        if (
            not isinstance(inputs, ReportCaseInputs)
            or not inputs.owner_products
        ):
            return [], []
        if CVDRole.VENDOR not in roles:
            self.logger.warning(
                "%s: the proposal states %d product(s) for Case Owner '%s',"
                " which holds no VENDOR role, so its record holds none"
                " (CM-36-002)",
                self.name,
                len(inputs.owner_products),
                self._owner_uri,
            )
            return [], []
        item_ids = [_as_id(ref) or "" for ref in case.vulnerability_items]
        if len(item_ids) != len(inputs.proposed_items):
            raise BtNodePreconditionError(
                f"case '{case.id_}' lists {len(item_ids)} item(s) but was"
                f" built from {len(inputs.proposed_items)}"
            )
        statuses = (
            [
                (item_id, item.reporter_statuses)
                for item_id, item in zip(
                    item_ids, inputs.proposed_items, strict=True
                )
            ]
            if reporter_id is not None
            else []
        )
        return statements_from_proposed(
            inputs.owner_products,
            statuses,
            reporter_id=reporter_id or "",
            case_id=case.id_,
            at=self._require_act_instant(),
        )

    def _reporter_id(self) -> str | None:
        """The report's sender, whose statuses these are.

        ``None`` when the case comes from no report.

        Raises:
            VultronNotFoundError: The report is not stored.
            BtNodePreconditionError: The report names no sender.
        """
        assert self.datalayer is not None
        if self._report_id is None:
            return None
        return report_author_id(self.datalayer, self._report_id)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        if not self.actor_id:
            self.feedback_message = "actor_id not set"
            return Status.FAILURE

        case_id = self._case_id_bb
        if not isinstance(case_id, str):
            self.feedback_message = "case_id not found in blackboard"
            return Status.FAILURE

        # Regime 3 (ADR-0087): idempotency probe during case construction. A
        # truly-absent case falls through to _create_and_attach_participant
        # below, which hard-fails (returns None → FAILURE at the guard).
        stored_case = self.datalayer.read_case(case_id)
        # A redelivered proposal resolves to the case its stored Accept names
        # (CP-05-006).  After an ownership transfer the proposer no longer
        # owns that case, so it is not given CASE_OWNER again: the CASE_OWNER
        # is the case's attributed_to (CP-09-001), and there is only one
        # (CM-21-001).  The former owner stays a participant (CM-21-009).
        if stored_case is not None and not same_actor_id(
            stored_case.attributed_to, self._owner_uri
        ):
            logger.info(
                "%s: proposer '%s' does not own case '%s' (owner '%s'), so"
                " it is not added as CASE_OWNER (CM-21-001)",
                self.name,
                self._owner_uri,
                case_id,
                stored_case.attributed_to,
            )
            self._set_output(STATUS_SUBJECTS_PORT, [])
            return Status.SUCCESS
        # Skip if the owner already has a participant in this case.
        if (
            stored_case is not None
            and participant_id_for_actor(
                stored_case.actor_participant_index, self._owner_uri
            )
            is not None
        ):
            logger.debug(
                "%s: report receiver '%s' already in actor_participant_index"
                " for case '%s' — skipping",
                self.name,
                self._owner_uri,
                case_id,
            )
            self._set_output(STATUS_SUBJECTS_PORT, [])
            return Status.SUCCESS

        # Roles come from the proposal (CP-09-007, ADR-0133) so role guards
        # (e.g. CheckVendorRoleNode) work for a VENDOR-role owner without
        # mislabelling a coordinator owner as a VENDOR.
        roles = _effective_case_roles(self._case_roles)
        products: list[Product] = []
        product_statuses: list[ProductStatus] = []
        if stored_case is not None:
            try:
                reporter_id = self._reporter_id()
            except (VultronNotFoundError, BtNodePreconditionError) as exc:
                # The statuses are the reporter's; with no reporter to name,
                # the record is seated without them (ADR-0220).
                self.logger.warning(
                    "%s: no reporter for the Case Owner's report statuses"
                    " in case '%s', which are not added: %s",
                    self.name,
                    case_id,
                    exc,
                )
                reporter_id = None
            products, product_statuses = self._report_statements(
                stored_case, roles, reporter_id
            )
        participant = CaseParticipant(
            attributed_to=self._owner_uri,
            context=case_id,
            case_roles=roles,
            participant_statuses=[],
            # ADR-0220: the record is born with the products the report
            # names for it and the reporter's statuses of them, so the entry
            # that carries the record carries them (CLP-07-021).
            products=products,
            product_statuses=product_statuses,
            **authored_times(self._require_act_instant()),
        )

        updated_case = _create_and_attach_participant(
            self.datalayer,
            participant,
            case_id,
            self._owner_uri,
            self.logger,
        )
        if updated_case is None:
            self.feedback_message = f"Case '{case_id}' not found in DataLayer"
            return Status.FAILURE

        self.datalayer.save(updated_case)

        # RM.RECEIVED is written by the step's writer (owner_registration).
        self._set_output(STATUS_SUBJECTS_PORT, [self._owner_uri])
        logger.debug(
            "%s: Adding report receiver '%s' with roles %s at RM.RECEIVED"
            " in case '%s', with %d product(s) and %d reporter status(es)"
            " from its report (ADR-0041 AC-1, ADR-0220)",
            self.name,
            self._owner_uri,
            [r.value for r in participant.case_roles],
            case_id,
            len(products),
            len(product_statuses),
        )
        return Status.SUCCESS


def owner_registration(
    node: AddOwnerParticipantNode,
) -> py_trees.composites.Sequence:
    """*node*, then the Case Owner's RM.RECEIVED status as its write.

    The writer reads the subject *node* published (BT-25-003) and runs as a
    child of the act's tree, in the CaseActor's store (BT-25-001).
    """
    return for_each_status_subject(
        node,
        CreateParticipantStatusNode(
            actor_id="",
            rm_state=RM.RECEIVED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
            subject_key=STATUS_SUBJECT_KEY,
            name=f"{node.name}.CreateParticipantStatus.RECEIVED",
        ),
        work_list_key=OWNER_STATUS_SUBJECTS_KEY,
        name=f"{node.name}Step",
    )
