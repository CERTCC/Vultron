"""Registry entries for a case proposal and the CASE_MANAGER's answers (CP-03).

A report receiver asks a case actor service to open a case with a
``Create(CaseProposal)`` (CP-03-001); the service answers with an
``Accept(CaseProposal)`` or a ``Reject(CaseProposal)`` that names that
``Create`` in ``inReplyTo`` (CP-03-002, CP-03-003, RF-08-001).  The entries
join the case group first, through :data:`vultron.semantic_registry.case.ENTRIES`,
because they must precede any more-general ``Create``/``Accept``/``Reject``
pattern (CP-03-004, SE-03-002).
"""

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

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.case_proposal import (
    AcceptCaseProposalReceivedEvent,
    CreateCaseProposalReceivedEvent,
    RejectCaseProposalReceivedEvent,
)
from vultron.core.use_cases.received.case_proposal import (
    AcceptCaseProposalReceivedUseCase,
    CreateCaseProposalReceivedUseCase,
    RejectCaseProposalReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import MessagePage, Occasion
from vultron.wire.as2.extractor import (
    AcceptCaseProposalPattern,
    CreateCaseProposalPattern,
    RejectCaseProposalPattern,
)
from vultron.wire.as2.vocab.activities.case_proposal import (
    _AcceptCaseProposalActivity,
    _RejectCaseProposalActivity,
)

ENTRIES: list[SemanticEntry] = [
    SemanticEntry(
        semantics=MessageSemantics.CREATE_CASE_PROPOSAL,
        pattern=CreateCaseProposalPattern,
        event_class=CreateCaseProposalReceivedEvent,
        use_case_class=CreateCaseProposalReceivedUseCase,
        phrase="{actor} proposed a new case",
        wire_activity_class=None,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a report receiver asks a Case Actor Service to open a "
                    "case for a report"
                ),
                anchor="create-case-proposal",
                addressee=AddresseeSide.OUTSIDE_CASE,
                heading="Create case proposal",
                description=(
                    "Submits a case proposal for the attached report to the "
                    "service's inbox. No case exists yet."
                ),
                example="create_case_proposal",
                usual_senders=(
                    CVDRole.VENDOR,
                    CVDRole.COORDINATOR,
                ),
            ),
        ),
        page=MessagePage.CASE_PROPOSAL,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_CASE_PROPOSAL,
        pattern=AcceptCaseProposalPattern,
        event_class=AcceptCaseProposalReceivedEvent,
        use_case_class=AcceptCaseProposalReceivedUseCase,
        phrase="{actor} accepted the case proposal",
        wire_activity_class=_AcceptCaseProposalActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Case Actor Service agrees to open the proposed case",
                anchor="accept-case-proposal",
                addressee=AddresseeSide.OUTSIDE_CASE,
                heading="Accept case proposal",
                description=(
                    "Accepts the case proposal and tells the proposing actor "
                    "that a case will be opened for its report."
                ),
                example="accept_case_proposal",
            ),
        ),
        page=MessagePage.CASE_PROPOSAL,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_CASE_PROPOSAL,
        pattern=RejectCaseProposalPattern,
        event_class=RejectCaseProposalReceivedEvent,
        use_case_class=RejectCaseProposalReceivedUseCase,
        phrase="{actor} declined the case proposal",
        wire_activity_class=_RejectCaseProposalActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Case Actor Service declines to open the proposed case",
                anchor="reject-case-proposal",
                addressee=AddresseeSide.OUTSIDE_CASE,
                heading="Reject case proposal",
                description="Rejects the case proposal. No case is opened.",
                example="reject_case_proposal",
            ),
        ),
        page=MessagePage.CASE_PROPOSAL,
    ),
]
