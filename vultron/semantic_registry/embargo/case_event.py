"""Registry entries ending a case's embargo and announcing an embargo change."""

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
from vultron.core.models.events.embargo import (
    AnnounceEmbargoActivationReceivedEvent,
    AnnounceEmbargoTerminationReceivedEvent,
    TerminateEmbargoOnCaseReceivedEvent,
)
from vultron.core.states.em import EM_Trigger
from vultron.core.use_cases.received.embargo import (
    AnnounceEmbargoActivationReceivedUseCase,
    AnnounceEmbargoTerminationReceivedUseCase,
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import (
    DeclaredTransition,
    HowToGuide,
    MessagePage,
    Occasion,
    ProtocolShorthand,
    WhoseState,
)
from vultron.wire.as2.extractor import (
    AnnounceEmbargoActivationPattern,
    AnnounceEmbargoTerminationPattern,
    TerminateEmbargoOnCasePattern,
)
from vultron.wire.as2.vocab.activities.embargo import (
    _AnnounceEmbargoActivationActivity,
    _AnnounceEmbargoTerminationActivity,
    _TerminateEmbargoActivity,
)

ENTRIES: list[SemanticEntry] = [
    SemanticEntry(
        semantics=MessageSemantics.TERMINATE_EMBARGO_ON_CASE,
        pattern=TerminateEmbargoOnCasePattern,
        event_class=TerminateEmbargoOnCaseReceivedEvent,
        use_case_class=TerminateEmbargoOnCaseReceivedUseCase,
        phrase="{actor} ended the embargo",
        wire_activity_class=_TerminateEmbargoActivity,
        # The use case reads the act's published time and door fields
        # (HP-01-005, EMB-13-008).
        include_activity=True,
        occasions=(
            # The end is an Update of the embargo setting its status and
            # termination (ADR-0203); the Case Owner's early end is its own
            # act, which the CASE_MANAGER admits or refuses (ADR-0199).
            Occasion(
                when="the Case Owner ends the active embargo early",
                anchor="embargo-termination",
                transitions=(
                    DeclaredTransition(
                        trigger=EM_Trigger.TERMINATE, whose=WhoseState.CASE
                    ),
                ),
                addressee=AddresseeSide.CASE_MANAGER,
                description=(
                    "Ends the embargo with immediate effect, with the cause "
                    "the Case Owner names. The CASE_MANAGER admits it as the "
                    "ledger entry, or refuses it with a refusal notice."
                ),
                example="terminate_embargo",
                howto=HowToGuide.MANAGE_EMBARGO,
                shorthand=ProtocolShorthand.ET,
                notes=(
                    "The CASE_MANAGER's own end, at the end time or on a "
                    "threat signal, has the same form. It is addressed to "
                    "nobody: the CASE_MANAGER commits it as the ledger entry "
                    "and announces it to the participants."
                ),
            ),
        ),
        page=MessagePage.EM,
    ),
    # Each nests a specific act, so both precede the general
    # Announce of an admitted act (SE-03-002).
    SemanticEntry(
        semantics=MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION,
        pattern=AnnounceEmbargoTerminationPattern,
        event_class=AnnounceEmbargoTerminationReceivedEvent,
        use_case_class=AnnounceEmbargoTerminationReceivedUseCase,
        phrase="{actor} announced that the embargo ended",
        wire_activity_class=_AnnounceEmbargoTerminationActivity,
        # The use case's door check reads `to` (HP-01-005, ADR-0118).
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER has committed the Update that ended the "
                    "active embargo"
                ),
                anchor="announce-embargo-termination",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Announce embargo termination",
                description=(
                    "Tells every active participant, and every signatory the "
                    "ledger no longer reaches, that the embargo has ended. It "
                    "carries the ledgered Update inline and names it in "
                    "`inReplyTo`. It proposes nothing."
                ),
                example="announce_embargo_termination",
                howto=HowToGuide.MANAGE_EMBARGO,
                notes=(
                    "It is sent on every termination, the end time included. "
                    "A participant whose ledger stream is paused, because it "
                    "was removed or has closed the case, applies the end from "
                    "it; any other participant takes the end from the ledger "
                    "entry."
                ),
            ),
        ),
        page=MessagePage.EM,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ANNOUNCE_EMBARGO_ACTIVATION,
        pattern=AnnounceEmbargoActivationPattern,
        event_class=AnnounceEmbargoActivationReceivedEvent,
        use_case_class=AnnounceEmbargoActivationReceivedUseCase,
        phrase="{actor} announced a shorter embargo",
        wire_activity_class=_AnnounceEmbargoActivationActivity,
        # The use case's door check reads `to` (HP-01-005, ADR-0118).
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a revision that ends no later than the embargo it "
                    "replaced has gone into force"
                ),
                anchor="announce-embargo-revision",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Announce shorter embargo",
                description=(
                    "Tells each signatory the ledger no longer reaches that "
                    "a shorter revision now binds it. It carries the ledgered "
                    "Update that activated the revision inline and names it "
                    "in `inReplyTo`. It proposes nothing."
                ),
                example="announce_embargo_revision",
                howto=HowToGuide.MANAGE_EMBARGO,
            ),
        ),
        page=MessagePage.EM,
    ),
]
