"""Case closure, sync and case-ledger semantic registry entries.

``CLOSE_CASE`` appears here because it follows the embargo entries in the
original dispatch order and precedes the case-ledger sync entries.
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
from vultron.core.models.events.case import CloseCaseReceivedEvent
from vultron.core.models.events.sync import (
    AddLogEntryReceivedEvent,
    ReadLedgerReceivedEvent,
    RejectLogEntryReceivedEvent,
)
from vultron.core.states.rm import RM_Trigger
from vultron.core.use_cases.received.case import CloseCaseReceivedUseCase
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
    ReadLedgerReceivedUseCase,
    RejectLedgerEntryReceivedUseCase,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import (
    DeclaredTransition,
    HowToGuide,
    MessagePage,
    Occasion,
    WhoseState,
)
from vultron.wire.as2.extractor import (
    AddLogEntryToLedgerPattern,
    CloseCasePattern,
    ReadLedgerPattern,
    RejectLogEntryPattern,
)
from vultron.wire.as2.vocab.activities.case.rm import _RmCloseCaseActivity
from vultron.wire.as2.vocab.activities.sync import (
    _AddLogEntryActivity,
    _ReadLedgerActivity,
    _RejectLogEntryActivity,
)

ENTRIES: list[SemanticEntry] = [
    # CLOSE_CASE precedes the sync entries in the original dispatch order
    # (after all embargo entries, before case-participant management).
    SemanticEntry(
        semantics=MessageSemantics.CLOSE_CASE,
        pattern=CloseCasePattern,
        event_class=CloseCaseReceivedEvent,
        use_case_class=CloseCaseReceivedUseCase,
        phrase="{actor} closed the case",
        wire_activity_class=_RmCloseCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Participant ends its participation in the case",
                anchor="close-case",
                transitions=(
                    DeclaredTransition(
                        trigger=RM_Trigger.CLOSE, whose=WhoseState.SENDER
                    ),
                ),
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Close case",
                description=(
                    "Leaves the case, moving the sender's RM state to Closed."
                ),
                example="close_case",
                howto=HowToGuide.MANAGE_CASE,
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ADD_CASE_LEDGER_ENTRY_TO_LEDGER,
        pattern=AddLogEntryToLedgerPattern,
        event_class=AddLogEntryReceivedEvent,
        use_case_class=AddLedgerEntryReceivedUseCase,
        phrase="{actor} added an entry to the case ledger",
        wire_activity_class=_AddLogEntryActivity,
        # Its `to` is what the addressee door guard reads (HP-01-005).
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER has committed a case event to the case "
                    "ledger"
                ),
                anchor="add-case-ledger-entry",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Add case ledger entry",
                description=(
                    "Fans out the newly committed ledger entry to each active "
                    "participant, as an Add to the case's ledger that names "
                    "the committed act in inReplyTo: the positive "
                    "acknowledgment of that act."
                ),
                example="add_case_ledger_entry",
            ),
        ),
        page=MessagePage.LEDGER_REPLICATION,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_CASE_LEDGER_ENTRY,
        pattern=RejectLogEntryPattern,
        event_class=RejectLogEntryReceivedEvent,
        use_case_class=RejectLedgerEntryReceivedUseCase,
        phrase="{actor} rejected a ledger entry",
        wire_activity_class=_RejectLogEntryActivity,
        # Its `to` is what the addressee door guard reads (HP-01-005).
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a received ledger entry does not chain onto the "
                    "Participant's own ledger"
                ),
                anchor="reject-case-ledger-entry",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Reject case ledger entry",
                description=(
                    "Tells the CASE_MANAGER that the entry's previous hash "
                    "does not match the sender's ledger tail, and the "
                    "CASE_MANAGER replays every entry after the last accepted"
                    " hash. This negative acknowledgment serves the purpose of"
                    " the formal EK and CK messages."
                ),
                example="reject_case_ledger_entry",
                evolved=True,
            ),
        ),
        page=MessagePage.LEDGER_REPLICATION,
    ),
    SemanticEntry(
        semantics=MessageSemantics.READ_CASE_LEDGER,
        pattern=ReadLedgerPattern,
        event_class=ReadLedgerReceivedEvent,
        use_case_class=ReadLedgerReceivedUseCase,
        phrase="{actor} stated its ledger position",
        wire_activity_class=_ReadLedgerActivity,
        # Its `to` is what the addressee door guard reads (HP-01-005).
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a Participant checks that its ledger is current, such as"
                    " after a restart, or holds a case but none of its entries"
                ),
                anchor="read-case-ledger",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Read case ledger",
                description=(
                    "States the sender's position in the case's ledger: its "
                    "last entry, or index -1 when it holds none. The "
                    "CASE_MANAGER resends every Invite the sender has not "
                    "answered and, for an active participant, records the "
                    "position as the sender's acknowledged position and "
                    "replays every entry after it, the whole ledger for "
                    "index -1."
                ),
                example="read_case_ledger",
            ),
        ),
        page=MessagePage.LEDGER_REPLICATION,
    ),
]
