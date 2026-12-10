"""Status-domain semantic registry entries.

Covers both case-level and participant-level status entries.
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

from collections.abc import Mapping
from dataclasses import dataclass

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.status import (
    AddCaseStatusToCaseReceivedEvent,
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import (
    CS_d,
    CS_pxa,
    CS_vf,
    D_Trigger,
    PXA_Trigger,
    VF_Trigger,
)
from vultron.core.use_cases.received.status import (
    AddCaseStatusToCaseReceivedUseCase,
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import (
    DeclaredTransition,
    FieldValue,
    HowToGuide,
    MessagePage,
    Occasion,
    ProtocolShorthand,
    WhoseState,
)
from vultron.wire.as2.extractor import (
    AddCaseStatusToCasePattern,
    AddParticipantStatusToParticipantPattern,
)
from vultron.wire.as2.vocab.activities.case.content import (
    _AddStatusToCaseActivity,
)
from vultron.wire.as2.vocab.activities.case_participant import (
    _AddStatusToParticipantActivity,
)

#: When a participant reports each P/X/A in its own participant status.
_PXA_WHEN: dict[CS_pxa, str] = {
    CS_pxa.Pxa: (
        "a Participant learns that the public knows of the vulnerability"
    ),
    CS_pxa.PXa: (
        "a Participant learns that an exploit for the vulnerability is public"
    ),
    CS_pxa.pxA: (
        "a Participant observes attacks that exploit the vulnerability"
    ),
}

#: What every participant P/X/A occasion says about the wire form.
_PARTICIPANT_PXA_NOTES = (
    "A participant status is a snapshot of every dimension the sender "
    "holds, so it can also carry an unchanged `vfState` or `dState`; the "
    "dimension that changed makes the occasion. The report is the "
    "sender's view of the case status, not a change to it. The "
    "CASE_MANAGER adds the status to the sender's status history "
    "`<participant>/statuses` (ADR-0204) and "
    "chooses whether to adopt the reported `pxaState` for the case, by "
    "default only with the Case Owner's authorization. Only an adopted "
    "value changes the case status, and while an embargo is active or "
    "proposed, it ends or abandons the embargo. The embedded case status "
    "may state a `publicStateBasis`, the sender's observations of why P, X "
    "or A holds, several for one flag if it has them: for P and X, who made "
    "it public (`madePublicBy`: `SENDER`, `PARTICIPANT` with its "
    "`participant` id, `OUTSIDE` or `UNKNOWN`) and how (`madePublicHow`: "
    "`DELIBERATE`, `UNINTENTIONAL` or `UNKNOWN`), and for each a `summary` "
    "and `evidence` as case references. Each is recorded as received, and a "
    "raised flag with no basis reads as made public by an unknown party, in "
    "a way not known (SDO-03-011, SDO-03-014, SDO-03-016, RSH-09-015, "
    "RSH-09-019). A sender other than the Case "
    "Owner should link evidence for each flag it raises: the Case Owner "
    "declines to adopt a claim with none, or whose evidence is not "
    "verified to support it (RSH-07-008 to RSH-07-010)."
)


#: When the CASE_MANAGER records each adopted P/X/A in ``Add(CaseStatus)``.
_CASE_PXA_WHEN: dict[CS_pxa, str] = {
    CS_pxa.Pxa: (
        "the CASE_MANAGER records that the public knows of the vulnerability"
    ),
    CS_pxa.PXa: (
        "the CASE_MANAGER records that an exploit for the vulnerability is "
        "public"
    ),
    CS_pxa.pxA: (
        "the CASE_MANAGER records that attackers are exploiting the "
        "vulnerability"
    ),
}

#: What every case P/X/A occasion says about who sends it.
_CASE_PXA_NOTES = (
    "Only the CASE_MANAGER sends a case status, as its record of the "
    "`pxaState` it adopted, added to the case's status history "
    "`<case>/statuses` (ADR-0204), and a receiver refuses one from any other "
    "sender. A participant reports public awareness, a public exploit or "
    "observed attacks in its own participant status instead. The case "
    "status carries the `publicStateBasis` of the report it adopted, as "
    "received, except that a basis whose `madePublicBy` is `SENDER` names "
    "the reporter as a `PARTICIPANT` by actor id, its `madePublicHow` kept "
    "as stated (RSH-09-018, RSH-09-021)."
)


#: The public-state trigger each P/X/A message is named for.
_PXA_TRIGGER: dict[CS_pxa, PXA_Trigger] = {
    CS_pxa.Pxa: PXA_Trigger.P,
    CS_pxa.PXa: PXA_Trigger.X,
    CS_pxa.pxA: PXA_Trigger.A,
}


@dataclass(frozen=True)
class _PxaForm:
    """What tells one wire form of the P/X/A messages apart from the other:
    who sends it, to whom, and where the ``pxa`` it carries sits."""

    when: Mapping[CS_pxa, str]
    addressee: AddresseeSide
    object_type: type[CaseStatus | ParticipantStatus]
    within: str | None
    howto: HowToGuide | None
    notes: str


#: A participant's own report, in the case status its participant status
#: embeds (RSH-04-007); the CASE_MANAGER chooses whether to adopt it.
_PARTICIPANT_PXA = _PxaForm(
    when=_PXA_WHEN,
    addressee=AddresseeSide.CASE_MANAGER,
    object_type=ParticipantStatus,
    within="case_status",
    howto=HowToGuide.STATUS_UPDATES,
    notes=_PARTICIPANT_PXA_NOTES,
)

#: The CASE_MANAGER's record of what it adopted, which it alone sends, to a
#: participant (RSH-04-001, RSH-04-005).
_CASE_PXA = _PxaForm(
    when=_CASE_PXA_WHEN,
    addressee=AddresseeSide.PARTICIPANT,
    object_type=CaseStatus,
    within=None,
    howto=None,
    notes=_CASE_PXA_NOTES,
)


def _pxa_occasion(
    form: _PxaForm,
    *,
    anchor: str,
    heading: str,
    description: str,
    example: str,
    pxa: CS_pxa,
    shorthand: ProtocolShorthand,
) -> Occasion:
    """An occasion for the P/X/A message *pxa* in the wire form *form*.

    Either form moves the case's public state under the trigger *pxa* is
    named for (ADR-0162): the CASE_MANAGER's case status records the move,
    and a participant's observation is adopted into the case's state.
    """
    return Occasion(
        when=form.when[pxa],
        anchor=anchor,
        addressee=form.addressee,
        heading=heading,
        description=description,
        example=example,
        distinguisher=FieldValue(
            object_type=form.object_type,
            within=form.within,
            field="pxa",
            value=pxa,
        ),
        howto=form.howto,
        shorthand=shorthand,
        notes=form.notes,
        transitions=(
            DeclaredTransition(
                trigger=_PXA_TRIGGER[pxa], whose=WhoseState.CASE
            ),
        ),
    )


ENTRIES: list[SemanticEntry] = [
    # Case status
    SemanticEntry(
        semantics=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        pattern=AddCaseStatusToCasePattern,
        event_class=AddCaseStatusToCaseReceivedEvent,
        use_case_class=AddCaseStatusToCaseReceivedUseCase,
        phrase="{actor} updated the case status",
        wire_activity_class=_AddStatusToCaseActivity,
        include_activity=True,
        occasions=(
            _pxa_occasion(
                _CASE_PXA,
                anchor="public-awareness",
                heading="Public awareness in a case status",
                description=(
                    "Tells a participant that the case status now records "
                    "that the public knows of the vulnerability."
                ),
                example="add_public_awareness_to_case",
                pxa=CS_pxa.Pxa,
                shorthand=ProtocolShorthand.CP,
            ),
            _pxa_occasion(
                _CASE_PXA,
                anchor="exploit-public",
                heading="Exploit public in a case status",
                description=(
                    "Tells a participant that the case status now records "
                    "that an exploit is publicly available."
                ),
                example="add_exploit_public_to_case",
                pxa=CS_pxa.PXa,
                shorthand=ProtocolShorthand.CX,
            ),
            _pxa_occasion(
                _CASE_PXA,
                anchor="attacks-observed",
                heading="Attacks observed in a case status",
                description=(
                    "Tells a participant that the case status now records "
                    "that attackers are exploiting the vulnerability."
                ),
                example="add_attacks_observed_to_case",
                pxa=CS_pxa.pxA,
                shorthand=ProtocolShorthand.CA,
            ),
        ),
        page=MessagePage.CS,
    ),
    # Participant status
    SemanticEntry(
        semantics=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        pattern=AddParticipantStatusToParticipantPattern,
        event_class=AddParticipantStatusToParticipantReceivedEvent,
        use_case_class=AddParticipantStatusToParticipantReceivedUseCase,
        phrase="{actor} updated {target}'s participant status",
        wire_activity_class=_AddStatusToParticipantActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Vendor becomes aware of the vulnerability",
                anchor="vendor-awareness",
                transitions=(
                    DeclaredTransition(
                        trigger=VF_Trigger.V, whose=WhoseState.SENDER
                    ),
                ),
                addressee=AddresseeSide.CASE_MANAGER,
                description=(
                    "Announces that the report has reached the Vendor whose "
                    "status history is the target."
                ),
                example="add_vendor_awareness_to_participant",
                distinguisher=FieldValue(
                    object_type=ParticipantStatus,
                    field="vf",
                    value=CS_vf.Vf,
                ),
                howto=HowToGuide.STATUS_UPDATES,
                shorthand=ProtocolShorthand.CV,
                usual_senders=(CVDRole.VENDOR,),
            ),
            Occasion(
                when="a Vendor has a fix ready",
                anchor="fix-readiness",
                transitions=(
                    DeclaredTransition(
                        trigger=VF_Trigger.F, whose=WhoseState.SENDER
                    ),
                ),
                addressee=AddresseeSide.CASE_MANAGER,
                description=(
                    "Announces that the Vendor whose status history is the"
                    " target has a fix ready."
                ),
                example="add_fix_readiness_to_participant",
                distinguisher=FieldValue(
                    object_type=ParticipantStatus,
                    field="vf",
                    value=CS_vf.VF,
                ),
                howto=HowToGuide.STATUS_UPDATES,
                shorthand=ProtocolShorthand.CF,
                usual_senders=(CVDRole.VENDOR,),
            ),
            Occasion(
                when="a Deployer has deployed the fix",
                anchor="fix-deployed",
                transitions=(
                    DeclaredTransition(
                        trigger=D_Trigger.D, whose=WhoseState.SENDER
                    ),
                ),
                addressee=AddresseeSide.CASE_MANAGER,
                description=(
                    "Announces that the Deployer whose status history is "
                    "the target has deployed the fix."
                ),
                example="add_fix_deployment_to_participant",
                distinguisher=FieldValue(
                    object_type=ParticipantStatus,
                    field="d",
                    value=CS_d.D,
                ),
                howto=HowToGuide.STATUS_UPDATES,
                shorthand=ProtocolShorthand.CD,
                usual_senders=(CVDRole.DEPLOYER,),
            ),
            # A participant's own view of the public state travels in the
            # case status its participant status embeds (CSB-15-003).  It is
            # a suggestion: the CASE_MANAGER judges it with the rest of the
            # status (RSH-09-003), adopts it only through StatusAdoptionGate
            # (RSH-07-001), and an adopted P, X or A ends or abandons the
            # embargo (RSH-03-001), so each is an occasion of this entry
            # (#4569).
            _pxa_occasion(
                _PARTICIPANT_PXA,
                anchor="participant-public-awareness",
                heading="Public awareness in a participant status",
                description=(
                    "Announces, in the sender's own participant status, "
                    "evidence that the vulnerability is known to the public."
                ),
                example="add_public_awareness_to_participant",
                pxa=CS_pxa.Pxa,
                shorthand=ProtocolShorthand.CP,
            ),
            _pxa_occasion(
                _PARTICIPANT_PXA,
                anchor="participant-exploit-public",
                heading="Exploit public in a participant status",
                description=(
                    "Announces, in the sender's own participant status, "
                    "evidence that an exploit is publicly available."
                ),
                example="add_exploit_public_to_participant",
                pxa=CS_pxa.PXa,
                shorthand=ProtocolShorthand.CX,
            ),
            _pxa_occasion(
                _PARTICIPANT_PXA,
                anchor="participant-attacks-observed",
                heading="Attacks observed in a participant status",
                description=(
                    "Announces, in the sender's own participant status, "
                    "evidence that attackers are exploiting the "
                    "vulnerability."
                ),
                example="add_attacks_observed_to_participant",
                pxa=CS_pxa.pxA,
                shorthand=ProtocolShorthand.CA,
            ),
        ),
        page=MessagePage.CS,
    ),
]
