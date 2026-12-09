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
"""The CASE_MANAGER's answers to a ``Create(CaseProposal)`` (CP-05).

Each answer carries the proposal inline as its ``object`` (CP-05-009).  The
proposal is an object, not the activity answered, so the answer cannot take
``inReplyTo`` from its ``object`` as the ``RepliesToObject`` responses do:
the sender states the received ``Create(CaseProposal)`` and the class
refuses an answer without it (RF-08-001, RF-08-002, RF-08-003).
"""

from pydantic import Field

from vultron.primitives import NonEmptyString
from vultron.wire.as2.vocab.activities.base import DeferredBuild
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Reject,
)
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal


class _AcceptCaseProposalActivity(DeferredBuild, as_Accept):
    """The CASE_MANAGER accepts a proposal: ``Accept(CaseProposal)`` (CP-05-003).

    object_: the ``as_CaseProposal`` accepted, inline (CP-05-009).
    in_reply_to: the id of the ``Create(CaseProposal)`` that carried it,
        required (RF-08-001, RF-08-003).
    result: the case the acceptance ties to, when given (CP-05-006).
    """

    object_: as_CaseProposal = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    in_reply_to: NonEmptyString = Field(default=...)


class _RejectCaseProposalActivity(DeferredBuild, as_Reject):
    """The CASE_MANAGER declines a proposal: ``Reject(CaseProposal)`` (CP-05-004).

    object_: the ``as_CaseProposal`` declined, inline (CP-05-009).
    in_reply_to: the id of the ``Create(CaseProposal)`` that carried it,
        required (RF-08-001, RF-08-003).
    summary: the reason, when the CASE_MANAGER gives one (CP-06-004).
    """

    object_: as_CaseProposal = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    in_reply_to: NonEmptyString = Field(default=...)
