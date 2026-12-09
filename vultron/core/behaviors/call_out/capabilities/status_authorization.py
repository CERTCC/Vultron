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
"""Core capability declarations for ``status_authorization``.

Each class declares one named capability's blackboard contract as typed
ports (BT-18-012).  Its simulation node, in
``vultron.demo.fuzzer.status_authorization``,
subclasses the declaration rather than restating it (BT-18-021).
"""

from __future__ import annotations

from py_trees.ports import PortInformation

from vultron.core.behaviors.act_keys import CASE_ID, OBJECT_ID
from vultron.core.behaviors.call_out.capabilities.case_management import (
    AdmitToCaseCapability,
)


class VerifyPublicStateEvidenceCapability(AdmitToCaseCapability):
    """Decide whether a received status's public-state evidence supports it.

    The CASE_MANAGER asks it for a non-owner's status whose every newly
    claimed P, X or A links at least one evidence reference (RSH-07-010),
    before the Case Owner's authorization is asked.  *Yes* says the
    evidence is verified to support each claim; *no* declines the claim,
    because a link alone does not show it is true (RSH-07-009).  A
    declined claim is still recorded as received: only its adoption, and
    so the embargo teardown, is withheld.  It is an admit-to-case decision
    (:class:`AdmitToCaseCapability`): the claim it admits is what the case
    status adopts.  It is asked for every status
    that reaches the Case Owner's authorization, so a status that newly
    claims no P, X or A has nothing to verify and is answered *yes*.  A
    backend that cannot read the evidence, for example because the linked
    site is unreachable, answers *error*, never *no*, so the status stays in
    holding for a re-run (BT-18-038, BT-18-034).  The
    prototype's default answers *yes*, a placeholder for a real check of
    the evidence.

    Blackboard contract (BT-18-001):
      Input keys:  case_id: str  (the case the claim is about)
                   object_id: str  (the received ParticipantStatus's id)
                   (the backend reads its evidence from the caller's DataLayer)
      Output keys: (none — the verdict is the decision)
      Refusal keys: call_out_refusal_reason: str  (no only)
    """

    INPUT_PORTS = {
        CASE_ID.name: PortInformation(data_type=str, required=True),
        OBJECT_ID.name: PortInformation(data_type=str, required=True),
    }


__all__ = ["VerifyPublicStateEvidenceCapability"]
