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

"""Creation-time EM operation: ``initialize_creation_embargo``.

At case creation the CASE_OWNER's published default (or the terms the sender
proposed) is proposed and activated in one commit: the register's PROPOSE and
ACTIVATE steps are applied together in memory and only ``EM.ACTIVE`` is ever
persisted (EP-04-002).  Running ``propose_embargo`` and then ``activate_embargo`` would
save the case at ``EM.PROPOSED`` in between, and a failure there left it
stranded, because the once-per-case guard reads any state but ``NONE`` as
"already initialized" (EP-04-012, #4123).

What follows activation — the consent records, the owner's signatory seed
(CM-14-003) and a contested creation's pending revision (EP-04-003) — is
committed with it, in one ``save_many``.  Written after the case was saved
``ACTIVE``, a failure there left the owner unseeded or the revision
unregistered, and the same guard then refused the rerun that would have
finished them (#4142).
"""

import logging
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_register import proposal_changes
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.carried_embargo import (
    create_held_embargo,
    start_held_embargo,
)
from vultron.core.services.embargo_lifecycle.pec import (
    owner_declined_embargo,
)
from vultron.core.services.embargo_lifecycle.proposals import (
    _ProposalOperationsMixin,
)
from vultron.core.services.embargo_lifecycle.results import (
    EmbargoLifecycleResult,
    ParticipantConsentChange,
    TransitionMode,
)
from vultron.core.services.embargo_lifecycle.staged_persistence import (
    StagedCasePersistence,
)
from vultron.core.states.em import EM
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronInvalidStateTransitionError,
    VultronOwnRecordMissingError,
    VultronValidationError,
)
from vultron.primitives import NonEmptyString

logger = logging.getLogger(__name__)


def persist_creation_time_embargo(
    persistence: CasePersistence, embargo: EmbargoEvent, case_id: str
) -> None:
    """Store *embargo* for *case_id*, refusing a stored twin that is not it.

    Before #3392 every creation-time ``EmbargoEvent`` carried a freshly minted
    id, so ``VultronAlreadyExistsError`` could only mean a replay of this same
    write.  The Reporter's own event now arrives under the Reporter's id, and
    an id is a sender-supplied value: when the store already holds it, the
    stored object must be *this* embargo — about this case, ending when this
    one ends — or the case would be bound to someone else's terms while
    shortest-wins compared the terms the sender stated.

    Raises:
        VultronValidationError: when the stored twin is not an
            ``EmbargoEvent`` about *case_id* with the same ``end_time``.  The
            id is the sender's, so the collision refuses its message.
    """
    try:
        create_held_embargo(persistence, embargo)
    except VultronAlreadyExistsError:
        stored = persistence.read(embargo.id_)
        if (
            not isinstance(stored, EmbargoEvent)
            or stored.context != case_id
            or stored.end_time != embargo.end_time
        ):
            raise VultronValidationError(  # noqa: B904  # ruff-baseline #3353
                f"embargo id {embargo.id_!r} is already held by a different"
                f" object ({type(stored).__name__}, context"
                f" {getattr(stored, 'context', None)!r}); refusing to bind"
                f" case {case_id!r} to it (EP-04-004)"
            )
        logger.debug(
            "Embargo %s already stored for case %s — skipping creation",
            embargo.id_,
            case_id,
        )


class CreationRevision(BaseModel):
    """The longer creation-time proposal, with the party that proposed it.

    ``proposer_id`` is the party whose terms lost shortest-wins (EP-04-016):
    the reporter when the sender's proposal lost, the case owner when its
    actor default did.  Proposing is consenting (MSM-07-022), so its record,
    not the executing actor's, gains the revision id (#4152).
    """

    model_config = ConfigDict(frozen=True)

    embargo: EmbargoEvent
    proposer_id: NonEmptyString


class _CreationOperationsMixin(_ProposalOperationsMixin):
    """``initialize_creation_embargo``."""

    def initialize_creation_embargo(
        self,
        *,
        case_id: str,
        embargo: EmbargoEvent,
        accepted_at: datetime,
        actor_id: str | None = None,
        revision: CreationRevision | None = None,
    ) -> EmbargoLifecycleResult:
        """Initialize a case's creation-time embargo in one commit.

        Applies the register's ``PROPOSE`` and ``ACTIVATE`` steps for
        *embargo* in memory, so EM derives ``NONE → PROPOSED → ACTIVE`` and
        the intermediate ``EM.PROPOSED`` is never persisted (EP-04-002).  Every check runs
        before anything is written: the P/X/A eligibility guard (EMB-01-002),
        the case owner's participant record (CM-14-002), the twin check on
        *embargo* (:func:`persist_creation_time_embargo`), the read of the
        ``EmbargoEvent`` being activated (EMB-18-003) and both STRICT
        transitions.

        *embargo* is stored in the same commit as the activation, never
        before it.  A run that stops before the commit therefore leaves no
        event behind, and a redelivery that resolves to a different branch
        (the owner's default, or the sender's own event) cannot orphan the
        first attempt's (EP-04-012, #4182).  An event the store already holds
        under its id is accepted only if it is this embargo (same case, same
        ``end_time``).

        The consent effects are those of ``propose_embargo`` followed by
        ``activate_embargo``: a proposing *actor_id* that is a participant
        marks its row for the id ``AGREED`` (ADR-0093); being a signatory to
        the active embargo is then just that lookup.  The proposal never
        stays open: its register entry is activated in the same commit
        (EP-08-003).
        The case owner — ``attributed_to``, never the executing actor, which
        on the CASE_MANAGER's creation path is someone else — is then seeded
        a signatory of the embargo it set (CM-14-003).  An owner that has
        already ``DECLINED`` is left declined: the seed is not an answer the
        owner gave, so it never overrides one the owner did give
        (CM-18-003).  Only the owner's own Accept changes that answer.

        A *revision* is the longer creation-time proposal that lost
        shortest-wins (EP-04-016).  It is stored and proposed through
        ``propose_embargo`` (``ACTIVE → REVISE``, EMB-18-001) on behalf of
        its ``proposer_id``, whose consent record gains it (MSM-07-022).
        EM is then ``REVISE``.  Its relay (EP-04-011) is the caller's: the
        case tree sends it later in the same act (ADR-0146).

        All of it is staged and committed through one ``save_many``, so any
        refusal or fault leaves the case at ``EM.NONE`` with nothing else
        written, for a redelivered proposal to finish (EP-04-030, #4142).

        Args:
            case_id: ID of the ``VulnerabilityCase`` to initialize.
            embargo: The ``EmbargoEvent`` to store and activate, about
                *case_id* (EP-04-009).
            accepted_at: The instant of the act that creates the case and so
                accepts *embargo*; its register entry and stored record start
                then (VP-05-003), whenever the terms were written.
            actor_id: Optional ID of the proposing actor, for logging and the
                proposer's consent record.
            revision: The losing creation-time proposal and its proposer, to
                register as a pending revision, or ``None`` when there was no
                contest.

        Returns:
            :class:`EmbargoLifecycleResult` from ``NONE`` to the state the
            case was committed at: ``ACTIVE``, or ``REVISE`` with a revision.

        Raises:
            VultronOwnRecordMissingError: If the case does not resolve, or
                the case owner has no participant record.
            VultronValidationError: If *embargo* is not about *case_id*.
            VultronInvalidStateTransitionError: If the case is not at
                ``EM.NONE``, already has an active embargo, or any of P/X/A
                is set.
            VultronValidationError: If *embargo*'s or *revision*'s id is
                held by a different object (``persist_creation_time_embargo``).
        """
        case = self._read_case(case_id)
        em_before = case.em_state
        self._assert_pxa_embargo_eligible(
            case.current_status.pxa.state, case_id, "initialize embargo"
        )
        if em_before is not EM.NONE or case.active_embargo_id is not None:
            # PROPOSE then ACTIVATE is legal with an embargo in force (the
            # activation supersedes it), so the register alone would not
            # refuse a case that has already left NONE; creation is only from
            # NONE, and never replaces an attached embargo (CSB-16: the
            # service checks its own preconditions, not the node ahead of it).
            raise VultronInvalidStateTransitionError(
                f"Cannot initialize the creation-time embargo on case"
                f" '{case_id}': EM state '{em_before}' is not NONE or an"
                f" embargo ('{case.active_embargo_id}') is already attached"
                " (EP-04-012)."
            )
        owner_id = self._owner_with_participant(case)
        if embargo.context != case_id:
            raise VultronValidationError(
                f"Cannot initialize case '{case_id}' with embargo"
                f" '{embargo.id_}': its context is {embargo.context!r}, not"
                " the case (EP-04-009)."
            )
        # The shared helpers below save as they go and re-read what an
        # earlier one saved, so they run against a staging store whose
        # writes reach ``self._persistence`` together, at the flush.  The
        # embargo is staged first, so the fail-closed read of the record
        # being activated (EMB-18-003) sees it.
        staged = StagedCasePersistence(self._persistence)
        work = type(self)(persistence=staged)
        embargo_id = embargo.id_
        persist_creation_time_embargo(staged, embargo, case_id)
        work._activation_arm(
            previous_embargo_id=None, activated_embargo_id=embargo_id
        )
        work._apply_register_step(
            case,
            proposal_changes(embargo),
            transition_mode=TransitionMode.STRICT,
            actor_id=actor_id,
        )
        work._activate_entry(
            case,
            embargo_id,
            accepted_at=accepted_at,
            transition_mode=TransitionMode.STRICT,
            actor_id=actor_id,
        )
        start_held_embargo(staged, embargo_id, accepted_at)
        staged.save(case)
        em_after = case.em_state
        participant_changes: list[ParticipantConsentChange] = (
            work._record_proposer_consent(case, actor_id, embargo_id)
        )
        # CM-14-003: the owner set these terms, so it is their signatory —
        # unless it declined them, which an implicit seed never overrides.
        if not owner_declined_embargo(staged, case, embargo_id):
            participant_changes.extend(
                work._record_actor_acceptance(case, owner_id, embargo_id)
            )
        if revision is not None:
            persist_creation_time_embargo(staged, revision.embargo, case_id)
            em_after = work.propose_embargo(
                case_id=case_id,
                embargo_id=revision.embargo.id_,
                actor_id=revision.proposer_id,
                embargo=revision.embargo,
            ).em_after
        staged.flush()

        logger.info(
            "Actor '%s' initialized creation-time embargo '%s' on case '%s'"
            " (EM %s → %s, EP-04-002; revision %s, EP-04-003)",
            actor_id,
            embargo_id,
            case_id,
            em_before,
            em_after,
            revision.embargo.id_ if revision is not None else None,
        )
        return self._activation_result(
            em_before=em_before,
            em_after=em_after,
            participant_changes=participant_changes,
        )

    def _owner_with_participant(self, case: VulnerabilityCase) -> str:
        """Return the id of *case*'s owner, which must hold a participant.

        The owner's participant record is created before the embargo is
        initialized (CM-14-002), so an owner with no record is a broken
        precondition of this actor's own case: it fails before anything is
        written, rather than an activation reported with no seed (ARCH-15),
        and it is internal, not a refusal (#6922).

        Raises:
            VultronOwnRecordMissingError: If the owner's record does not
                resolve.
        """
        owner_id = case.attributed_to
        if self._participant_for_actor(case, owner_id, "owner seed") is None:
            raise VultronOwnRecordMissingError(
                f"CaseParticipant of case '{case.id_}' for owner",
                str(owner_id),
            )
        return owner_id
