#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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

from collections.abc import Sequence
from datetime import timedelta

from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.dimensions import (
    DDimension,
    EmDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    MadePublicHow,
    PublicStateBasis,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_status_to_case_activity,
    add_status_to_participant_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Add,
)
from vultron.wire.as2.vocab.examples._base import (
    EXAMPLE_TIMESTAMP,
    _example_stamp,
    case,
    case_actor,
    finder,
    vendor,
)
from vultron.wire.as2.vocab.objects.case_reference import as_CaseReference
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)


def case_status(
    pxa: CS_pxa = CS_pxa.pxa,
    number: int = 1,
    basis: Sequence[PublicStateBasis] = (),
) -> as_CaseStatus:
    """A case status for the example case, with *pxa* as its public state.

    Status *number* is the *number*-th the CASE_MANAGER appended, so its
    ``published`` is a minute after the one before it (CM-29-005).  An
    authored status carries no ``updated`` (CM-29-006).  *basis* says why
    it raises P, X or A (SDO-03-011).
    """
    status = as_CaseStatus(
        id_=f"https://vultron.example/cases/1/status/{number}",
        # The example case, which its status Add names in context (ADR-0204).
        context=case().id_,
        em=EmDimension(state=EM.EMBARGO_MANAGEMENT_NONE),
        pxa=PxaDimension(state=pxa),
        public_state_basis=list(basis),
        published=EXAMPLE_TIMESTAMP + timedelta(minutes=number - 1),
    )
    return status


def _evidence(
    number: int,
    href: str,
    tag: str,
    *,
    visibility: CaseReferenceVisibility = (
        CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING
    ),
) -> as_CaseReference:
    """Evidence for a public-state basis, in the case reference format.

    Each example's evidence is a published resource, and *visibility* says
    whether it would let an adversary reproduce the vul (CM-05-022).
    """
    return as_CaseReference(
        id_=f"https://vultron.example/cases/1/evidence/{number}",
        url=CaseReferenceLink(href=href, rel=[CVE_REFERENCE_TAG_RELS[tag]]),
        visibility=visibility,
        **_example_stamp(),
    )


def _public_awareness_basis() -> list[PublicStateBasis]:
    """The public learned of the vul from a news story outside the case.

    The story reports that a researcher outside the case pushed the details
    to a public repository by mistake, so the "who" is ``OUTSIDE`` and the
    "how" ``UNINTENTIONAL``, two separate statements (SDO-03-016, ADR-0236).
    """
    return [
        PublicStateBasis(
            signal=ThreatSignal.P,
            made_public_by=MadePublicBy.OUTSIDE,
            made_public_how=MadePublicHow.UNINTENTIONAL,
            summary="A news site reported details that a researcher outside the case pushed to a public repository by mistake.",
            evidence=[
                _evidence(
                    1,
                    "https://news.example.org/widget-flaw",
                    "media-coverage",
                )
            ],
        )
    ]


def _exploit_public_basis() -> list[PublicStateBasis]:
    """The sender published a proof-of-concept exploit itself.

    As the sender states it, the "who" is ``SENDER`` (SDO-03-012) and the
    "how" ``DELIBERATE`` (SDO-03-016); on the case status the CASE_MANAGER
    adopts from it, the sender is named by actor id and the "how" kept
    (RSH-09-018, RSH-09-021, :meth:`PublicStateBasis.naming_sender`).  The P
    basis states no "how", so it reads as not known (RSH-09-019).
    """
    return [
        PublicStateBasis(
            signal=ThreatSignal.P, made_public_by=MadePublicBy.UNKNOWN
        ),
        PublicStateBasis(
            signal=ThreatSignal.X,
            made_public_by=MadePublicBy.SENDER,
            made_public_how=MadePublicHow.DELIBERATE,
            summary="We published a proof-of-concept exploit.",
            evidence=[
                # A published proof of concept discloses the vul.
                _evidence(
                    2,
                    "https://finder.example.org/poc/widget",
                    "exploit",
                    visibility=CaseReferenceVisibility.PUBLIC_DISCLOSING,
                )
            ],
        ),
    ]


def _attacks_observed_basis() -> list[PublicStateBasis]:
    """Attacks were seen; A carries evidence, and no "who" or "how"
    (SDO-03-013, SDO-03-017)."""
    return [
        PublicStateBasis(
            signal=ThreatSignal.A,
            summary="An intrusion report describes attacks on the flaw.",
            evidence=[
                _evidence(
                    3,
                    "https://cert.example.org/reports/widget-attacks",
                    "third-party-advisory",
                )
            ],
        )
    ]


def add_status_to_case() -> as_Add:
    """The CASE_MANAGER's ``Add(CaseStatus)`` to a participant, the one
    sender and addressee a receiver admits it from (RSH-04-005)."""
    return add_status_to_case_activity(
        case_status(),
        actor=case_actor().id_,
        case=case().id_,
        to=[finder().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def _add_case_status(
    pxa: CS_pxa, number: int, basis: Sequence[PublicStateBasis]
) -> as_Add:
    """The CASE_MANAGER's ``Add(CaseStatus)`` recording *pxa* as the case's
    adopted public state, sent to a participant (RSH-04-001, RSH-04-005).
    *basis* is the basis of the report it adopted (RSH-09-018)."""
    return add_status_to_case_activity(
        case_status(pxa, number, basis),
        actor=case_actor().id_,
        case=case().id_,
        to=[finder().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def add_public_awareness_to_case() -> as_Add:
    """Public awareness (CP): the case's public state moves to ``Pxa``."""
    return _add_case_status(CS_pxa.Pxa, 2, _public_awareness_basis())


def add_exploit_public_to_case() -> as_Add:
    """Exploit public (CX): the case's public state moves to ``PXa``.

    An exploit made public makes the public aware too (the pX → PX
    invariant), so the state is ``PXa`` rather than ``pXa``.
    """
    # The Finder's own report (add_exploit_public_to_participant), adopted.
    adopted = [
        b.naming_sender(_organization_id("finder"))
        for b in _exploit_public_basis()
    ]
    return _add_case_status(CS_pxa.PXa, 3, adopted)


def add_attacks_observed_to_case() -> as_Add:
    """Attacks observed (CA): the case's public state moves to ``pxA``."""
    return _add_case_status(CS_pxa.pxA, 4, _attacks_observed_basis())


def participant_status() -> as_ParticipantStatus:
    status = as_ParticipantStatus(
        id_="https://vultron.example/cases/1/participants/vendor/status/1",
        # A status names its case, never the participant (HP-08-008).
        context=case().id_,
        attributed_to="https://vultron.example/organizations/vendor",
        rm=RmDimension(state=RM.RECEIVED),
        vf=VfDimension(state=CS_vf.Vf),
        case_status=case_status(),
        **_example_stamp(),
    )
    return status


def _organization_id(slug: str) -> str:
    """The actor id of the example organization *slug*."""
    return f"https://vultron.example/organizations/{slug}"


def _add_participant_status(
    number: int,
    slug: str,
    role: CVDRole,
    vf: CS_vf | None = None,
    d: CS_d | None = None,
    pxa: CS_pxa = CS_pxa.pxa,
    basis: Sequence[PublicStateBasis] = (),
) -> as_Add:
    """``Add(ParticipantStatus)`` sent by the participant whose state changed.

    *slug* names both the example organization and its participant record,
    so the vendor path is sent by the example Vendor and the deployer path by
    an example Deployer.  *pxa* is the public state of the case as the
    participant sees it, carried in the status's embedded case status,
    with *basis* saying why it raises P, X or A (SDO-03-011).
    """
    sender_id = _organization_id(slug)
    participant_id = f"https://vultron.example/cases/1/participants/{slug}"
    pstatus = as_ParticipantStatus(
        id_=f"{participant_id}/status/{number}",
        context=case().id_,
        attributed_to=sender_id,
        rm=RmDimension(state=RM.ACCEPTED),
        vf=None if vf is None else VfDimension(state=vf),
        d=None if d is None else DDimension(state=d),
        cvd_role=[role],
        # A changed public state gets a case status of its own, numbered
        # apart from the unchanged one every other example embeds.
        case_status=(
            case_status()
            if pxa is CS_pxa.pxa
            else case_status(pxa, number, basis)
        ),
        **_example_stamp(),
    )
    return add_status_to_participant_activity(
        pstatus,
        actor=sender_id,
        participant=participant_id,
        at=EXAMPLE_TIMESTAMP,
    )


def add_vendor_awareness_to_participant() -> as_Add:
    """Vendor awareness (CV): the Vendor's ``vfState`` moves to ``Vf``."""
    return _add_participant_status(2, "vendor", CVDRole.VENDOR, vf=CS_vf.Vf)


def add_fix_readiness_to_participant() -> as_Add:
    """Fix readiness (CF): the Vendor's ``vfState`` moves to ``VF``."""
    return _add_participant_status(3, "vendor", CVDRole.VENDOR, vf=CS_vf.VF)


def add_fix_deployment_to_participant() -> as_Add:
    """Fix deployed (CD): the Deployer's ``dState`` moves to ``D``."""
    return _add_participant_status(4, "deployer", CVDRole.DEPLOYER, d=CS_d.D)


def add_public_awareness_to_participant() -> as_Add:
    """Public awareness (CP) in the Finder's own participant status: its
    embedded case status carries ``pxaState`` ``Pxa``."""
    return _add_participant_status(
        5,
        "finder",
        CVDRole.REPORTER,
        pxa=CS_pxa.Pxa,
        basis=_public_awareness_basis(),
    )


def add_exploit_public_to_participant() -> as_Add:
    """Exploit public (CX) in the Finder's own participant status: its
    embedded case status carries ``pxaState`` ``PXa`` (the pX → PX
    invariant)."""
    return _add_participant_status(
        6,
        "finder",
        CVDRole.REPORTER,
        pxa=CS_pxa.PXa,
        basis=_exploit_public_basis(),
    )


def add_attacks_observed_to_participant() -> as_Add:
    """Attacks observed (CA) in the Finder's own participant status: its
    embedded case status carries ``pxaState`` ``pxA``."""
    return _add_participant_status(
        7,
        "finder",
        CVDRole.REPORTER,
        pxa=CS_pxa.pxA,
        basis=_attacks_observed_basis(),
    )


def add_status_to_participant() -> as_Add:
    _vendor = vendor()
    pstatus = participant_status()

    activity = add_status_to_participant_activity(
        pstatus,
        actor=_vendor.id_,
        participant="https://vultron.example/cases/1/participants/vendor",
        at=EXAMPLE_TIMESTAMP,
    )
    return activity
