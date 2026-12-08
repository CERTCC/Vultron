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

"""The EP-05-001 activation arm: what an activation reads, and which arm it takes.

Every activation of a register entry reads the record it names first
(EMB-18-003), and a revision compares the embargo it activates (B) with the
one it replaces (A) to decide whether existing signatories carry over or
must re-consent (EP-05-001).  Both reads go through
:func:`~vultron.core.services.embargo_ordering.read_embargo_event`, so an
unreadable record fails closed before the case is mutated.
"""

import logging
from datetime import datetime

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_register import (
    activation_changes,
    apply_register_step,
    proposal_changes,
    register_step_is_legal,
)
from vultron.core.services.embargo_lifecycle.base import _LifecycleBase
from vultron.core.services.embargo_lifecycle.results import (
    EmbargoLifecycleResult,
    ParticipantConsentChange,
    TransitionMode,
)
from vultron.core.services.embargo_ordering import (
    earliest_expiring_embargo_id,
    read_embargo_event,
)
from vultron.core.states.em import EM
from vultron.errors import VultronInvalidStateTransitionError

logger = logging.getLogger(__name__)


def _propose_then_activate_is_legal(
    case: VulnerabilityCase, embargo: EmbargoEvent, accepted_at: datetime
) -> bool:
    """Whether proposing *embargo* and then activating it are both legal."""
    try:
        proposed = apply_register_step(
            case.embargo_register, proposal_changes(embargo)
        )
    except VultronInvalidStateTransitionError:
        return False
    return register_step_is_legal(
        proposed,
        activation_changes(proposed, embargo.id_, start_time=accepted_at),
    )


class _ActivationArmMixin(_LifecycleBase):
    """Fail-closed embargo reads shared by the activation writers."""

    def _revision_ends_no_later(
        self, *, previous_embargo_id: str, revised_embargo_id: str
    ) -> bool:
        """True when revision B ends no later than the embargo A it replaces.

        The A-vs-B comparison shares :func:`earliest_expiring_embargo_id`'s
        read path (EP-08), so an unreadable record fails closed rather than
        silently deciding the arm; a tie keeps B, the first candidate, so
        equal terms carry everyone over.  Call it *before* the case is
        mutated, so a failure leaves EM and ``active_embargo`` untouched.

        Raises:
            VultronNotFoundError: If either embargo does not resolve.
            VultronValidationError: If either record is not an ``EmbargoEvent``.
        """
        return (
            earliest_expiring_embargo_id(
                self._persistence, [revised_embargo_id, previous_embargo_id]
            )
            == revised_embargo_id
        )

    def _activation_arm(
        self, *, previous_embargo_id: str | None, activated_embargo_id: str
    ) -> bool | None:
        """Read what an activation needs and decide its EP-05-001 arm.

        The one fail-closed read of an activation writer (EMB-18-003): the
        record of the embargo being activated is read on every activation,
        first or replacement, so a case never names an embargo its store
        cannot read; on a replacement the embargo it replaces is read too, by
        :meth:`_revision_ends_no_later`.  Call it *before* the case is
        mutated, so a failure leaves EM, ``active_embargo``, the proposal
        records and every participant's consent untouched.

        Returns:
            ``None`` when nothing is replaced (a first activation, or
            *activated_embargo_id* is already the case's active embargo);
            otherwise :meth:`_revision_ends_no_later`'s answer.

        Raises:
            VultronNotFoundError: If either embargo does not resolve.
            VultronValidationError: If either record is not an ``EmbargoEvent``.
        """
        read_embargo_event(self._persistence, activated_embargo_id)
        if (
            previous_embargo_id is None
            or previous_embargo_id == activated_embargo_id
        ):
            return None
        return self._revision_ends_no_later(
            previous_embargo_id=previous_embargo_id,
            revised_embargo_id=activated_embargo_id,
        )

    def _activate_entry(
        self,
        case: VulnerabilityCase,
        embargo_id: str,
        *,
        accepted_at: datetime,
        transition_mode: TransitionMode,
        actor_id: str | None = None,
    ) -> bool:
        """Activate *embargo_id* in *case*'s register, in memory.

        One step: ``ACTIVATE`` the entry, starting it at *accepted_at*
        (VP-05-003), ``SUPERSEDE`` any ``ACTIVE`` one, and record what it
        replaced (ADR-0122); the entry leaves the open proposals with it
        (EP-08-003).  In ``OBSERVED`` mode a replica that
        never recorded the proposal adds it first, so it can follow the
        CASE_MANAGER's activation.  Call it only after
        :meth:`_activation_arm` has passed, so nothing is decided until the
        records it reads are known to be readable.

        Returns:
            ``True`` when the activation was applied; ``False`` only in
            ``OBSERVED`` mode, for a step the register refused.
        """
        if (
            transition_mode == TransitionMode.OBSERVED
            and case.registered_embargo(embargo_id) is None
        ):
            # Check both steps before the first one lands: proposing saves
            # the new UNINVITED rows on every participant, and a refused
            # activation after it would leave those rows for an entry the
            # unsaved case never records (ADR-0122).
            embargo = read_embargo_event(self._persistence, embargo_id)
            if not _propose_then_activate_is_legal(case, embargo, accepted_at):
                logger.warning(
                    "OBSERVED mode: activation of unrecorded embargo '%s' on"
                    " case '%s' refused, case left unchanged",
                    embargo_id,
                    case.id_,
                )
                return False
            self._apply_register_step(
                case,
                proposal_changes(embargo),
                transition_mode=transition_mode,
                actor_id=actor_id,
            )
        return self._apply_register_step(
            case,
            activation_changes(
                case.embargo_register, embargo_id, start_time=accepted_at
            ),
            transition_mode=transition_mode,
            actor_id=actor_id,
        )

    @staticmethod
    def _unchanged_result(em_state: EM) -> EmbargoLifecycleResult:
        """The result of an operation that changed nothing."""
        return EmbargoLifecycleResult(
            em_before=em_state,
            em_after=em_state,
            case_changed=False,
            case_embargo_changed=False,
        )

    @staticmethod
    def _activation_result(
        *,
        em_before: EM,
        em_after: EM,
        participant_changes: list[ParticipantConsentChange],
    ) -> EmbargoLifecycleResult:
        """The result of an activation: case and active embargo changed."""
        return EmbargoLifecycleResult(
            em_before=em_before,
            em_after=em_after,
            case_changed=True,
            case_embargo_changed=True,
            participant_changes=participant_changes,
        )
