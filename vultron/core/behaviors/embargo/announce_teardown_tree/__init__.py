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

"""
Embargo lifecycle behavior tree compositions.

Provides factory functions for the received-side embargo BTs:

``invite_to_embargo_on_case_tree`` — handles receipt of an ``Invite(EmbargoEvent)``
activity (protocol EP / EV message).  Two role-gated arms behind the shared
intake and guarded commit (ADR-0113, EP-09): the CASE_MANAGER adjudicates the
proposal (``ProposeEmbargoLifecycleNode``) and relays it to every participant
except the proposer (``RelayEmbargoInviteToEachNode``, ``nodes/relay.py``); the
addressee's store answers the Invite to the CASE_MANAGER and writes no state
(EP-09-003).  The tree's docstring draws it.

``terminate_embargo_on_case_tree`` — handles the CASE_MANAGER's receipt of
the Case Owner's termination ``Update(EmbargoEvent)`` (protocol ET).  The type
declares the manager path alone; the CASE_MANAGER tears its case down when the
embargo is in force and announces the ``Update`` (ADR-0203):

    TerminateEmbargoOnCaseBT (Sequence)
    ├─ ClockDecisionsIfCaseManager        # end time, overdue invites (CM-28-015)
    ├─ ValidateCaseExistsNode             # case must exist as VulnerabilityCase
    ├─ OwnerUpdateKeepsEmbargoTermsNode   # status and termination only (ADR-0199)
    ├─ TerminationCauseIsAdmissibleNode   # THREAT_SIGNAL: the CASE_MANAGER's only
    ├─ TerminationIsTimelyNode            # no END_TIME_REACHED before the end time
    └─ TerminateEmbargoOnCaseBTAct (ActTransaction)  # one act (ADR-0151)
       ├─ GuardedCommitCaseLedgerEntryBT     # record receipt before effects (CLP-10-006)
       └─ TeardownAndAnnounceIfCaseManager (CaseManagerGate, from the factory)
          └─ TeardownIfActive (Selector)
             ├─ EmbargoWasNotActive / EmbargoAlreadyExited   # nothing to tear down
             └─ ActiveTeardown (Sequence)    # its FAILURE is the tree's FAILURE
                ├─ CaptureActiveEmbargoNode     # the embargo in force before the write
                ├─ ClearActiveEmbargoNode       # TERMINATE + CANCEL every proposal → EXITED
                ├─ AnnounceEmbargoChangeNode    # Announce(<the Update>) (EMB-19, CM-31-009)
                ├─ BackfillAdmittedParticipantsNode  # backfill paused peers (CM-10-006)
                └─ ReissueStubInvitesNode       # re-issue stale stub Invites (CM-11-016)

A replica never receives the ``Update`` itself: an active one takes the end
from the ledger entry (EmbargoTeardown slot, RSH-08-003), and a signatory whose
ledger stream is paused (removed, or at RM ``CLOSED``) takes it from the
CASE_MANAGER's ``Announce(<the Update>)``, its only channel (CM-31-010,
:mod:`~vultron.core.behaviors.embargo.announce_termination_tree`).

Per specs/behavior-tree-integration.yaml BT-06-001.
"""

from vultron.core.behaviors.embargo.announce_teardown_tree.invite import (
    invite_to_embargo_on_case_tree,
)
from vultron.core.behaviors.embargo.announce_teardown_tree.teardown import (
    terminate_embargo_on_case_tree,
)

__all__ = [
    "invite_to_embargo_on_case_tree",
    "terminate_embargo_on_case_tree",
]
