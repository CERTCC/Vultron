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

"""Participant status snapshot node for add-participant-status trigger BT.

The write boundary validates its own writes (BTND-10-001, BTND-10-003):
production call sites reach :class:`CreateParticipantStatusNode` without passing
through :class:`~vultron.core.behaviors.case.nodes.participant\
.trigger_validation.ValidateTriggerTransitionsNode` — ``develop_fix.py``,
``deploy_fix.py`` and the closure writer ``participant/rm_closure.py`` that
``leave/advance.py`` uses twice — and for those this node's check is the only
validation.  Both nodes evaluate the same
composed rule set via :func:`~vultron.core.behaviors.case.nodes.participant\
.common.validate_participant_status_write` (BTND-10-002, ADR-0086).
"""

from typing import NamedTuple

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.case.nodes.case_lookup import CaseIdInputPortMixin
from vultron.core.behaviors.case.nodes.participant.common import (
    ParticipantTransitionContext,
    context_after_followed,
    resolve_transition_context_or_report,
    validate_participant_status_write,
)
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.narrative_log import (
    log_cs_transition,
    log_rm_transition,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models._helpers import authored_times
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    DDimension,
    EmDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.participant_status import (
    ParticipantStatus,
    ParticipantTrackingId,
    carried_tracking_ids,
    coerce_cvd_roles,
)
from vultron.core.states.cs import (
    CS_d,
    CS_pxa,
    CS_vf,
    is_pxa_public_aware,
)
from vultron.core.states.rm import RM, RMRule
from vultron.errors import VultronAlreadyExistsError, VultronWiringError

#: The input port a blackboard-read subject comes through; each instance
#: built with a ``subject_key`` binds it to ``/<subject_key>``.
_SUBJECT_PORT = "status_subject"


class _EffectiveStates(NamedTuple):
    """The CS dimension values this node persists.

    Each is the requested value when one was asserted and the participant's
    current value otherwise, with the SM-09-003 promotions applied.  The
    promotions run *after* validation deliberately — they are a forced
    correction at the write boundary, not something the caller asked for — so
    ``vf`` and ``pxa`` can differ from what the evaluator saw.  ``d`` is never
    promoted, and this is the single derivation of it, so validation and
    persistence cannot disagree about the deployer path.
    """

    vf: CS_vf | None
    d: CS_d | None
    pxa: CS_pxa


class CreateParticipantStatusNode(
    CaseIdInputPortMixin, DataLayerActionWithPorts, StateWriteCapable
):
    """Create a ParticipantStatus snapshot and append it to the participant."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        _SUBJECT_PORT: PortInformation(data_type=object, required=False),
    }

    def __init__(
        self,
        actor_id: str,
        rm_state: RM | None,
        vf_state: CS_vf | None,
        d_state: CS_d | None,
        pxa_state: CS_pxa | None,
        result_out: dict | None = None,
        name: str | None = None,
        force_rm_state: bool = False,
        rm_rule: RMRule = RMRule.TRANSITION,
        written_ids: list[str] | None = None,
        attach: bool = True,
        follows: list[str] | None = None,
        tracking_ids: list[ParticipantTrackingId] | None = None,
        subject_key: str | None = None,
    ) -> None:
        """Create the node.

        Args:
            actor_id: The subject — the actor whose participant this write
                records (BTND-10-005).  On the received side it is the sender
                (``request.actor_id``), never the receiving actor whose store
                the tree executes in (RSH-08-001).
            rm_rule: The RM rule the node's own evaluator call applies
                (BTND-10-003).  ``TRANSITION`` (the default) is the adjacency
                rule.  ``DECLARATION`` is the received-side acceptance rule
                for recording what the sender declared about itself: a
                non-adjacent forward move is recorded and a regression is
                still refused (RSH-06-001, RSH-06-002, RSH-06-006).  It is
                not an override — every other rule stays in force, and the
                RM dimension is still checked — so it is not pinned with
                ``force_rm_state``.
            force_rm_state: Skip the RM adjacency rule for this write.

                **Do not add new users.**  Set only by the bootstrap write
                that records a participant's *first* status at a rung other
                than ``RECEIVED``: ``proposal_reporter.py``.
                A first record has no predecessor, so the RM adjacency rule
                (BTND-10-001) has nothing to check it against; every *other*
                rule (VF/D/PXA, role gates, entailments) still applies.

                Closure never uses this override.  A ``Leave`` and the received
                close fan-out reach ``RM.CLOSED`` through ordinary transitions
                (RMB-14-004/005, ADR-0114) via ``RMClosureWriter``, which routes
                a participant on ``VALID`` through ``DEFERRED`` (VP-02-004).
                Closure NEVER advances a non-leaving ("bystander") participant
                (CM-23-012).

                The other two guard-bypassing sites (``develop_fix.py``,
                ``deploy_fix.py``) pass ``rm_state=None`` and so need no
                exemption: they assert nothing about RM.

                ``test/architecture/test_participant_status_validation.py``
                pins the exempt call sites as an exact pinned exemption set
                (ARCH-18-005).
            written_ids: When given, cleared on each run and then given the
                id of the status this node writes, so a
                :class:`~vultron.core.behaviors.case.nodes.participant\
.status_entries.CommitParticipantStatusEntriesNode` after it can commit
                that status as its own entry (CLP-07-013).
            attach: ``False`` stores the status object but does not append it
                to the participant record.  A trigger that sends the status
                to the CASE_MANAGER passes it: the activity carries the
                stored object, and the record changes only when the
                CASE_MANAGER's entry for it is copied, on this replica as on
                every other (RSH-08-003, CM-23-016).
            follows: Ids of statuses this run already stored without attaching
                them; the write is validated as the step after the last of
                them rather than after the record's current status.  A
                trigger that sends two steps in order passes it.
            tracking_ids: The participant's whole set of tracking IDs for the
                status, replacing the previous set; ``[]`` clears it.
                ``None`` (the default) keeps the set of the status the write
                follows (CM-35-004, CM-35-005).
            subject_key: The bare blackboard key the subject is read from
                on every tick, instead of *actor_id*, which must then be
                empty (BT-25-003).  A parent that composes the writer as a
                child and finds the subject at run time publishes it there:
                a :class:`~vultron.core.behaviors.work_list_loop
                .WorkListLoop` item key, or a per-act key a scope seeds.
                An absent, blank or non-string value raises
                :class:`~vultron.errors.VultronWiringError` on the tick: the
                composing tree failed to seed it, never the sender.

        Raises:
            VultronWiringError: *subject_key* is given with a non-empty
                *actor_id* (two channels for one value, BTND-01-007), or is
                empty or ``/``-prefixed.
        """
        if subject_key is not None and (
            actor_id or not subject_key.strip() or subject_key.startswith("/")
        ):
            raise VultronWiringError(
                f"{name or type(self).__name__}: a subject_key must be a"
                " non-empty bare key, given with an empty actor_id, got"
                f" subject_key={subject_key!r}, actor_id={actor_id!r}"
                " (BTND-01-007)"
            )
        super().__init__(name=name or self.__class__.__name__)
        self._actor_id = actor_id
        # The value handed to the constructor is the execution-scoped baseline.
        # ``stop()`` restores it after every tick so a pre-built node re-used
        # for a second actor cannot inherit the first actor's latched id (#3268).
        self._initial_actor_id = actor_id
        self._rm_state = rm_state
        self._vf_state = vf_state
        self._d_state = d_state
        self._pxa_state = pxa_state
        self._result_out = result_out
        self._force_rm_state = force_rm_state
        self._rm_rule = rm_rule
        self._written_ids = written_ids
        self._attach = attach
        self._follows = follows
        self._tracking_ids = tracking_ids
        self._subject_key = subject_key

    def _instance_port_remappings(self) -> dict[str, str]:
        if self._subject_key is None:
            return super()._instance_port_remappings()
        return {
            **super()._instance_port_remappings(),
            _SUBJECT_PORT: f"/{self._subject_key}",
        }

    def initialise(self) -> None:
        super().initialise()
        if self._written_ids is not None:
            self._written_ids.clear()
        if self._subject_key is not None:
            subject = self._try_get_input(_SUBJECT_PORT)
            if not isinstance(subject, str) or not subject.strip():
                # The tree that composes this writer seeds its subject;
                # none on the key is a wiring fault, never a refusal of
                # the sender.
                raise VultronWiringError(
                    f"{self.name}: no subject on '/{self._subject_key}'"
                    f" for the status write (got {subject!r})"
                )
            self._actor_id = subject
        elif not self._actor_id:
            self._actor_id = self.actor_id or ""

    def stop(self, new_status: Status = Status.INVALID) -> None:
        """Reset the execution-scoped actor id after each tick.

        ``_actor_id`` is latched on ``initialise`` when the constructor left
        it empty: from the ``subject_key`` port when the node has one, else
        from the ``actor_id`` port — the executing actor, which is the
        subject when a CASE_MANAGER records its own status, as
        ``AddCaseActorParticipantNode``'s writers do (BTND-10-004,
        ADR-0089).  Without this reset the first execution's actor would
        persist, so a node ticked again for a second actor would silently
        write to the first (issue #3268).  Restoring the constructor value
        makes the actor id execution-scoped: the next ``initialise``
        re-reads it from the port.
        """
        self._actor_id = self._initial_actor_id
        super().stop(new_status)

    def _persist_status(
        self, dl: object, participant_id: str, status: ParticipantStatus
    ) -> None:
        """Write the status to the DataLayer and link it to the participant.

        With ``attach=False`` only the status object is written.
        """
        try:
            dl.create(status)  # type: ignore[attr-defined]
        except VultronAlreadyExistsError:
            dl.save(status)  # type: ignore[attr-defined]
        if not self._attach:
            return
        participant_obj = dl.read(participant_id)  # type: ignore[attr-defined]
        wire_status = dl.read(status.id_)  # type: ignore[attr-defined]
        if isinstance(participant_obj, CaseParticipant) and isinstance(
            wire_status, ParticipantStatus
        ):
            participant_obj.add_participant_status(wire_status)
            dl.save(participant_obj)  # type: ignore[attr-defined]

    def _build_participant_roles(self, participant_obj: object) -> list:
        """Return the status roles derived from the participant object."""
        participant_roles = (
            participant_obj.roles
            if isinstance(participant_obj, CaseParticipant)
            else []
        )
        return coerce_cvd_roles(participant_roles)

    def _apply_ac1_promotions(
        self,
        eff_vf: CS_vf | None,
        eff_pxa: CS_pxa,
    ) -> tuple[CS_vf | None, CS_pxa]:
        """Apply SM-09-003 pX→PX and vP→VP promotions to the actor's own state."""
        if self._pxa_state is None:
            return eff_vf, eff_pxa
        if eff_pxa is CS_pxa.pXa:
            eff_pxa = CS_pxa.PXa
        elif eff_pxa is CS_pxa.pXA:
            eff_pxa = CS_pxa.PXA
        if eff_vf is CS_vf.vf and is_pxa_public_aware(eff_pxa):
            eff_vf = CS_vf.Vf
        return eff_vf, eff_pxa

    def _effective_states(
        self, context: ParticipantTransitionContext
    ) -> _EffectiveStates:
        """Return the post-promotion CS dimension values to persist."""
        eff_vf = (
            self._vf_state
            if self._vf_state is not None
            else context.current_vf
        )
        eff_d = (
            self._d_state if self._d_state is not None else context.current_d
        )
        eff_pxa = (
            self._pxa_state
            if self._pxa_state is not None
            else context.current_pxa
        )
        # AC-1: pX → PX and vP → VP forced promotions (SM-09-003)
        eff_vf, eff_pxa = self._apply_ac1_promotions(eff_vf, eff_pxa)
        return _EffectiveStates(vf=eff_vf, d=eff_d, pxa=eff_pxa)

    def _resolve_target(
        self, case_id: str
    ) -> tuple[VulnerabilityCase, str] | None:
        """Return (case, participant_id), or None after reporting a failure."""
        # Regime 1 (ADR-0087): a case must exist to attach a ParticipantStatus.
        case, failure = self._require_case(case_id)
        if failure is not None:
            return None

        participant_id = case.actor_participant_index.get(self._actor_id)
        if participant_id is None:
            self.logger.error(
                "%s: no participant record for actor '%s' in case '%s'",
                self.name,
                self._actor_id,
                case_id,
            )
            self.feedback_message = (
                f"No participant record for actor '{self._actor_id}'"
                f" in case '{case_id}'"
            )
            return None
        return case, participant_id

    def _build_status(
        self,
        case: VulnerabilityCase,
        context: ParticipantTransitionContext,
        effective: _EffectiveStates,
        case_id: str,
    ) -> ParticipantStatus:
        """Return the ParticipantStatus snapshot for this write."""
        case_status: CaseStatus | None = None
        if self._pxa_state is not None:
            case_status = CaseStatus(
                context=case_id,
                attributed_to=self._actor_id,
                em=EmDimension(state=case.em_state),
                pxa=PxaDimension(state=effective.pxa),
                published=self._require_act_instant(),
            )

        status_roles = self._build_participant_roles(context.participant)
        return ParticipantStatus(
            context=case_id,
            attributed_to=self._actor_id,
            rm=RmDimension(
                state=(
                    self._rm_state
                    if self._rm_state is not None
                    else context.current_rm
                )
            ),
            vf=(
                VfDimension(state=effective.vf)
                if effective.vf is not None
                else None
            ),
            d=(
                DDimension(state=effective.d)
                if effective.d is not None
                else None
            ),
            cvd_role=status_roles,
            tracking_ids=carried_tracking_ids(
                context.previous_status, self._tracking_ids
            ),
            case_status=case_status,
            # The RM rule was checked before this build, in ``update()``, by
            # ``validate_participant_status_write`` with the previous state and
            # the bootstrap override as arguments: the one home of the check
            # (BTND-10-002, RMB-14-005).  The status itself carries neither.
            **authored_times(self._require_act_instant()),
        )

    def update(self) -> Status:
        dl = self.datalayer
        if dl is None:
            self.logger.error("%s: DataLayer not available", self.name)
            self.feedback_message = "DataLayer not available"
            return Status.FAILURE

        case_id = self._resolve_case_id()
        if case_id is None:
            return Status.FAILURE

        target = self._resolve_target(case_id)
        if target is None:
            return Status.FAILURE
        case, participant_id = target

        context = resolve_transition_context_or_report(
            self, dl, case, participant_id
        )
        if isinstance(context, Status):
            return context
        context = context_after_followed(dl, context, self._follows)

        failure = validate_participant_status_write(
            self,
            context,
            case_id=case_id,
            actor_id=self._actor_id,
            rm_state=self._rm_state,
            vf_state=self._vf_state,
            d_state=self._d_state,
            pxa_state=self._pxa_state,
            result_out=self._result_out,
            validate_rm_transition=not self._force_rm_state,
            rm_rule=self._rm_rule,
        )
        if failure is not None:
            return failure

        effective = self._effective_states(context)

        status = self._build_status(case, context, effective, case_id)
        self._persist_status(dl, participant_id, status)
        if self._written_ids is not None:
            self._written_ids.append(status.id_)

        if self._result_out is not None:
            self._result_out["status_id"] = status.id_
            self._result_out["participant_id"] = participant_id

        self.logger.debug(
            "%s: Created ParticipantStatus '%s' for actor '%s' in case '%s'",
            self.name,
            status.id_,
            self._actor_id,
            case_id,
        )
        self._log_transitions(context, effective, case_id)
        return Status.SUCCESS

    def _log_transitions(
        self,
        context: ParticipantTransitionContext,
        effective: _EffectiveStates,
        case_id: str,
    ) -> None:
        """Emit narrative INFO lines for the dimensions this node advanced."""
        if self._rm_state is not None:
            log_rm_transition(
                self.logger,
                self._actor_id,
                case_id,
                context.current_rm,
                self._rm_state,
            )
        # Log VF: if explicitly requested OR if vP promotion forced a change
        if effective.vf is not None:
            log_cs_transition(
                self.logger,
                self._actor_id,
                case_id,
                (
                    context.current_vf
                    if context.current_vf is not None
                    else CS_vf.vf
                ),
                effective.vf,
            )
        if self._d_state is not None:
            log_cs_transition(
                self.logger,
                self._actor_id,
                case_id,
                (
                    context.current_d
                    if context.current_d is not None
                    else CS_d.d
                ),
                self._d_state,
            )
        # Log PXA using the effective (possibly promoted) value
        if self._pxa_state is not None:
            log_cs_transition(
                self.logger,
                self._actor_id,
                case_id,
                context.current_pxa,
                effective.pxa,
            )
