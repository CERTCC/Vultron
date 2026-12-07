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

"""``TransitionRMtoValid``: RM.VALID on the case participant and the report link.

Case-scoped first, then the report link (DUR-07-004, ID-04-005).  The steps
the node composes live in :mod:`.valid_steps`.
"""

import py_trees

from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.named_subtree import NamedSubtree
from vultron.core.behaviors.report.nodes.rm_transitions.valid_steps import (
    LatchReportLinkValidNode,
    ParticipantAlreadyValidNode,
    ParticipantMayBecomeValidNode,
    ReportLinkMayBecomeValidNode,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.states.rm import RM, RMRule


class TransitionRMtoValid(NamedSubtree, StateWriteCapable):
    """Advance RM to VALID on the case participant and the report link, in one node.

    ``RM.VALID`` is *both* case-scoped and report-phase (ID-04-005): it advances
    the actor's RM state on the ``CaseParticipant`` *and* records ``RM.VALID``
    on the report's ``VultronReportCaseLink`` — the field ``CheckRMStateValid``
    reads.

    Issue #3267: when these were the two children of a ``Sequence``, a partial
    failure (participant advanced, link write failed) left the two records
    disagreeing.  ``CheckRMStateValid`` — reading only the link — then reported
    the report as not-valid forever.  This node is not a database transaction:
    it performs both writes in one execution and *orders* them so a failure
    cannot permanently strand the records.  It is one fixed subtree, its
    steps and the writer composed as children (BT-25-001, ADR-0089)::

        TransitionRMtoValid
        └── <name>Steps (Sequence)
            ├── ReportLinkMayBecomeValid          # step 1
            ├── <name>._AdvanceParticipant (Selector)
            │   ├── ParticipantAlreadyValid       # RSH-08-002 skip
            │   └── CreateRMValidStatus           # step 2
            └── LatchReportLinkValid              # step 3

    With ``record_participant=False`` (the trigger side) the steps are the
    link check and ``ParticipantMayBecomeValid``, which checks the sender's move
    and writes nothing (RSH-08-006).  The steps:

    1. It first *reads and validates* the link.  When the link is **absent**
       the participant is still advanced but the link is **left absent**
       (issue #3283): some stores legitimately reach this transition without a
       prior link-seeding node — e.g. the CaseActor's store, which tracks every
       participant of the one report — and the pre-#3267 design advanced the
       participant regardless of link presence.  Because the link is
       report-scoped *per store*, latching an absent link to ``RM.VALID`` for
       the first participant would make ``CheckRMStateValid`` short-circuit
       every sibling participant's validate in that shared store, stranding
       them at ``RM.RECEIVED`` (issue #3283 / #3266) — so an absent link is
       never persisted.  An **illegal** source state (``current → RM.VALID``
       not legal, and not already ``VALID``) still fails here, **before** the
       participant is touched, so the participant is never advanced when the
       link cannot follow.
    2. It then advances the case participant through
       :class:`CreateParticipantStatusNode` — the sole ``ParticipantStatus``
       writer (ADR-0089) — reading ``/case_id`` from the blackboard seeded by
       :class:`~vultron.core.behaviors.case.nodes.case_lookup.RequireCaseForReport`.
    3. Only then does it save ``RM.VALID`` on the link (ID-04-005: the
       case-scoped write precedes the link latch).

    The one remaining window — a transient DataLayer error on the final save —
    leaves the participant at ``VALID`` and the link one step behind, but the
    next tick re-runs and the two records reconverge rather than diverging
    permanently: the link save retries.  That re-run does not append a
    second ``RM.VALID`` ``ParticipantStatus`` rung: the node skips the
    case-scoped write when the participant already records ``RM.VALID``
    (RSH-08-002).  The same skip covers a store that holds no link, where
    ``CheckRMStateValid`` can never short-circuit the validate tree.
    """

    def __init__(
        self,
        offer_id: str,
        sender_actor_id: str | None = None,
        name: str | None = None,
        rm_rule: RMRule = RMRule.TRANSITION,
        written_ids: list[str] | None = None,
        record_participant: bool = True,
    ) -> None:
        """Initialize the combined RM.VALID transition node.

        The report whose RM state advances is read from ``/report_id``
        (BTND-01-008).

        Args:
            offer_id: Retained for call-site API compatibility with the other
                report-phase transitions; not read by this node.
            sender_actor_id: Subject actor for the case-scoped RM write.
                When ``None``, the executing actor's blackboard ``actor_id`` is
                used as a fallback (BTND-10-005, ADR-0089).
            name: Optional custom node name (defaults to ``"TransitionRMtoValid"``).
            rm_rule: The RM rule the case-scoped participant write is held to;
                passed to :class:`CreateParticipantStatusNode`.  The received
                side passes ``DECLARATION`` (RSH-06-006).  The report-link
                latch keeps its own adjacency check either way: it is the
                report-phase record, not the sender's participant.
            written_ids: Passed to :class:`CreateParticipantStatusNode`, which
                reports in it the id of the status it writes.
            record_participant: ``False`` checks the report link and the
                sender's move and writes nothing.  The trigger side passes
                it: the CASE_MANAGER latches its link and records the status
                when it accepts the validation, and the sender's replica
                copies that status from the ledger (RSH-08-006, CLP-07-013).
        """
        _name = name or "TransitionRMtoValid"
        self.offer_id = offer_id  # unused; kept for call-site compatibility
        self.sender_actor_id = sender_actor_id
        self._record_participant = record_participant
        # The sole ParticipantStatus writer, a child of this node's subtree
        # (BTND-10-004, ADR-0089).  Its own stop() resets the latched actor
        # id after each tick (issue #3268).
        self._status_node = CreateParticipantStatusNode(
            actor_id=sender_actor_id or "",
            rm_state=RM.VALID,
            vf_state=None,
            d_state=None,
            pxa_state=None,
            name="CreateRMValidStatus",
            rm_rule=rm_rule,
            written_ids=written_ids,
        )
        steps: list[py_trees.behaviour.Behaviour] = [
            ReportLinkMayBecomeValidNode(name="ReportLinkMayBecomeValid")
        ]
        if record_participant:
            steps += [
                py_trees.composites.Selector(
                    name=f"{_name}._AdvanceParticipant",
                    memory=False,
                    children=[
                        ParticipantAlreadyValidNode(
                            self, name="ParticipantAlreadyValid"
                        ),
                        self._status_node,
                    ],
                ),
                LatchReportLinkValidNode(name="LatchReportLinkValid"),
            ]
        else:
            # Trigger side: check the move and write nothing, the link
            # included.  The CASE_MANAGER latches its own link and records
            # the status when it accepts the validation; latching here would
            # make an actor that is its own CASE_MANAGER skip that write
            # (CheckRMStateValid) and a redelivery stop short (RSH-08-006).
            steps.append(
                ParticipantMayBecomeValidNode(
                    self, name="ParticipantMayBecomeValid"
                )
            )
        super().__init__(
            child=py_trees.composites.Sequence(
                name=f"{_name}Steps", memory=False, children=steps
            ),
            name=_name,
        )
