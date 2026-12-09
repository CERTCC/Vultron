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

"""The adoption step of a received status: its gate's evidence rule, the
adopt-or-withhold shape and the teardown wrapper (RSH-01, RSH-07, ADR-0166).

The CASE_MANAGER records every status it receives, and adopts the P, X or A
it reports into the case status only when the adoption gate passes
(RSH-01-001, RSH-01-002).  For a non-owner's report the gate is the Case
Owner's authorization (RSH-07-001), which declines a claim whose evidence
is absent, or present but not verified to support it, before the
authorization is asked (RSH-07-009, RSH-07-010):

    CaseOwnerAuthorization (Sequence)
    ├─ PublicStateClaimsSupportedNode   # Every new P, X or A has evidence
    ├─ PublicStateEvidenceVerified      # ... verified to support it
    │   ├─ NoNewPublicStateClaimNode    # Nothing new: nothing to verify
    │   └─ VerificationWithholds        # Logs a decline
    │       └─ VerifyPublicStateEvidence  # The verification call-out
    └─ CaseOwnerApprovesStatusUpdate    # The authorization call-out

The verification is the bundle's ``verify_public_state_evidence_factory``
Evaluator call-out, whose default answers verified (RSH-07-010); it is
asked only about a status that newly claims P, X or A
(:func:`public_state_evidence_verified`).

A declined claim is not refused: the status is on the participant's record,
its entry is committed, and its evidence is still lifted (CM-34-013).  Only
the adoption, and so the embargo teardown, is withheld
(:func:`adopt_or_withhold`).
"""

import py_trees
from py_trees.common import Access, Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, OBJECT_ID
from vultron.core.behaviors.blackboard_read import value_if_set
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.node_logger import node_logger
from vultron.core.behaviors.run_keys import RUN_KEYS
from vultron.core.services.basis_evidence import (
    received_new_claims,
    received_unsupported_signals,
)

#: The executing actor's id, which ``BTBridge`` places on every run.
_ACTOR_ID = RUN_KEYS["actor_id"]


class _WithholdsAdoption(py_trees.behaviour.Behaviour):
    """A node that can withhold the adoption of a received status's claim.

    A withheld adoption is not a refusal: the status is still recorded, so
    its line is INFO and carries no ``REFUSED`` group (RSH-09-017,
    SL-03-002).  Each node says where it reads the case and actor ids.
    """

    def _adoption_ids(self) -> tuple[str | None, str | None]:
        """The case id and the executing actor's id, for the log line."""
        raise NotImplementedError

    def _withhold(self, reason: str) -> Status:
        """Record *reason*, log the withheld adoption, and return ``FAILURE``."""
        case_id, actor_id = self._adoption_ids()
        self.feedback_message = reason
        node_logger(self).info(
            "%s: case '%s' does not adopt: %s (actor_id=%s)",
            self.name,
            case_id,
            reason,
            actor_id,
        )
        return Status.FAILURE


class _ReceivedClaimConditionNode(
    DataLayerConditionWithPorts, _WithholdsAdoption
):
    """A condition on the P, X or A claims of the received status.

    Reads the case id from ``/case_id`` and the received status's id from
    ``/object_id`` (BTND-01-008); a subclass that reads the records reads
    the status as the append step stored it.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, OBJECT_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID, OBJECT_ID),
        }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def _received_ids(self) -> tuple[str, str]:
        """The case id and the received status's id the node reads."""
        return act_value(self, CASE_ID, str), act_value(self, OBJECT_ID, str)

    def _adoption_ids(self) -> tuple[str | None, str | None]:
        return act_value(self, CASE_ID, str), self.actor_id


class PublicStateClaimsSupportedNode(_ReceivedClaimConditionNode):
    """SUCCESS when every P, X or A the received status newly claims has
    evidence (RSH-07-009, RSH-07-010).

    A claim is a signal the status's embedded case status sets and the
    case's current status does not.  It is supported when a basis the
    status states for it links at least one evidence reference; evidence
    for X supports P too
    (:func:`~vultron.core.services.basis_evidence.unsupported_signals`).
    A status that claims nothing new passes.  ``FAILURE`` withholds the
    adoption: it is not a refusal of the status, which the act still
    records (RSH-09-017).

    Raises:
        VultronOwnRecordMissingError: the case or the received status is not
            stored; the act already read the case and the append step
            stored the status, so the store is broken (#6922).
        ValueError: the case has no case status, which a stored case always
            has, so the store is broken.
    """

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case_id, status_id = self._received_ids()
        unsupported = received_unsupported_signals(
            self.datalayer, case_id, status_id
        )
        if not unsupported:
            return Status.SUCCESS
        signals = "".join(unsupported)
        return self._withhold(
            f"status '{status_id}' claims {signals} with no supporting"
            " evidence (RSH-07-010)",
        )


class NoNewPublicStateClaimNode(_ReceivedClaimConditionNode):
    """SUCCESS when the received status newly claims no P, X or A.

    A claim is a signal the status's embedded case status sets and the
    case's current status does not
    (:func:`~vultron.core.services.basis_evidence.new_claims`).  A status
    with none has no evidence to verify, so the verification call-out is
    not asked about it.

    Raises:
        VultronOwnRecordMissingError: as
            :class:`PublicStateClaimsSupportedNode`.
        ValueError: as :class:`PublicStateClaimsSupportedNode`.
    """

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        claims = received_new_claims(self.datalayer, *self._received_ids())
        return Status.FAILURE if claims else Status.SUCCESS


class VerificationWithholds(
    _WithholdsAdoption, py_trees.decorators.PassThrough
):
    """Pass the verification call-out's answer on, and log a *no*.

    A *no* withholds the adoption, never the record of the status
    (RSH-07-009, RSH-09-017), so the decline is logged at INFO with the
    call-out's reason, through the line the presence rule logs its own
    with.  The case and the status are read from ``/case_id`` and
    ``/object_id``, which the caller seeds for the call-out (BTND-01-008),
    and the executing actor from ``/actor_id``.
    """

    def __init__(
        self,
        child: py_trees.behaviour.Behaviour,
        name: str = "VerificationWithholds",
    ) -> None:
        super().__init__(name=name, child=child)
        self._act = self.attach_blackboard_client(name=f"{name}_act")
        for key in (CASE_ID, OBJECT_ID, _ACTOR_ID):
            self._act.register_key(key.path, Access.READ)

    def update(self) -> Status:
        status = super().update()
        if status != Status.FAILURE:
            return status
        # The call-out seam sets a *no*'s reason, which the answer requires.
        return self._withhold(
            f"status '{value_if_set(self._act, OBJECT_ID.path)}' claims"
            " P, X or A with evidence that is not verified to support it"
            f" (RSH-07-009): {self.decorated.feedback_message}"
        )

    def _adoption_ids(self) -> tuple[str | None, str | None]:
        return (
            value_if_set(self._act, CASE_ID.path),
            value_if_set(self._act, _ACTOR_ID.path),
        )


def public_state_evidence_verified(
    verification: py_trees.behaviour.Behaviour,
) -> py_trees.behaviour.Behaviour:
    """SUCCESS when the status claims nothing new, or *verification* says
    its evidence is verified (RSH-07-009, RSH-07-010).

    *verification* is the ``VerifyPublicStateEvidence`` call-out; the
    caller seeds ``/case_id`` and ``/object_id`` above the result.  A *no*
    is logged (:class:`VerificationWithholds`)::

        PublicStateEvidenceVerified (Selector)
        ├── NoNewPublicStateClaimNode
        └── VerificationWithholds(verification)
    """
    return py_trees.composites.Selector(
        name="PublicStateEvidenceVerified",
        memory=False,
        children=[
            NoNewPublicStateClaimNode(name="NoNewPublicStateClaim"),
            VerificationWithholds(verification),
        ],
    )


class TeardownOrSkip(py_trees.decorators.FailureIsSuccess):
    """Keep the adopting act when the P, X or A teardown fails, and say so.

    The adoption authorizes the teardown, so a ``FAILURE`` here is never a
    refusal: it is a teardown that failed for a reason of its own (ADR-0166).
    The act still commits its adoption, and ``PxaEmInvariantDiagnosticNode``
    reports an embargo left in force beside the adopted value (CSB-18-002 to
    CSB-18-004).  Not every failure leaves that gap (a failed proposal
    abandonment while EM is ``PROPOSED`` does not), so the decorator logs
    every absorbed failure at WARNING, rather than leaving it silent.
    """

    def __init__(
        self,
        child: py_trees.behaviour.Behaviour,
        case_id: str | None,
        name: str = "TeardownOrSkip",
    ) -> None:
        super().__init__(name=name, child=child)
        self._case_id = case_id

    def update(self) -> Status:
        if self.decorated.status == Status.FAILURE:
            node_logger(self).warning(
                "%s: P/X/A embargo teardown failed for case '%s' (%s);"
                " the adoption is kept (ADR-0166)",
                self.name,
                self._case_id,
                self.decorated.feedback_message or "no feedback",
            )
        return super().update()


def adopt_or_withhold(
    adoption_gate: py_trees.behaviour.Behaviour,
    adoption: list[py_trees.behaviour.Behaviour],
) -> py_trees.behaviour.Behaviour:
    """Adopt the status when *adoption_gate* passes; else withhold, and succeed.

    A withheld adoption is not a failure of the act: the raw claim is on the
    participant record and its entry is committed (RSH-01-001, RSH-09-008).
    So the act keeps them, and only a failure of *adoption* itself fails the
    act and rolls it back (CLP-07-015).  The shape is the CASE_MANAGER
    gate's: the ``Inverter`` makes a withheld adoption the Selector's
    success, and a failed adoption its failure::

        AdoptOrWithhold (Selector)
        ├── AdoptionWithheld (Inverter(adoption_gate))
        └── AdoptStatus (Sequence[*adoption])
    """
    return py_trees.composites.Selector(
        name="AdoptOrWithhold",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="AdoptionWithheld", child=adoption_gate
            ),
            py_trees.composites.Sequence(
                name="AdoptStatus", memory=False, children=adoption
            ),
        ],
    )


__all__ = [
    "NoNewPublicStateClaimNode",
    "PublicStateClaimsSupportedNode",
    "VerificationWithholds",
    "TeardownOrSkip",
    "adopt_or_withhold",
    "public_state_evidence_verified",
]
