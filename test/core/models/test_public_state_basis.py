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
"""The basis a case status states for a P, X or A it raises (ADR-0226).

A ``CaseStatus`` may carry one basis per raised flag: who made it public (P
and X only), a ``summary`` and evidence as case references (SDO-03-011 to
SDO-03-016).  The parse edge refuses a malformed basis (RSH-09-014), and a
raised flag with no basis reads as made public by an unknown party
(RSH-09-015, RSH-09-017).
"""

from typing import Any

import pytest
from pydantic import ValidationError

from test.support.objects import authored_at, make
from test.support.signing import signed_body
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceLink,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import PxaDimension
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    PublicStateBasis,
)
from vultron.core.states.cs import CS_pxa
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.parser import parse_activity

CASE = "https://example.org/cases/basis"
SENDER = "https://example.org/users/vendor"
OTHER = "https://example.org/users/finder"
PARTICIPANT_ID = f"{CASE}/participants/vendor"


def _evidence() -> CaseReference:
    return make(
        CaseReference,
        url=CaseReferenceLink(
            href="https://example.org/blog/leak",
            rel=[CVE_REFERENCE_TAG_RELS["media-coverage"]],
        ),
    )


def _status(pxa: CS_pxa, *bases: PublicStateBasis) -> CaseStatus:
    return make(
        CaseStatus,
        context=CASE,
        pxa=PxaDimension(state=pxa),
        public_state_basis=list(bases),
    )


# --- AC-1: the shape of a basis -------------------------------------------


@pytest.mark.spec("SDO-03-011")
def test_a_status_carries_a_basis_for_each_flag_it_raises() -> None:
    status = _status(
        CS_pxa.PXA,
        PublicStateBasis(
            signal=ThreatSignal.P,
            made_public_by=MadePublicBy.OUTSIDE,
            summary="A blog post describes the vul.",
            evidence=[_evidence()],
        ),
        PublicStateBasis(
            signal=ThreatSignal.X,
            made_public_by=MadePublicBy.PARTICIPANT,
            participant=OTHER,
        ),
        PublicStateBasis(signal=ThreatSignal.A, evidence=[_evidence()]),
    )

    assert [b.signal for b in status.public_state_basis] == list(ThreatSignal)
    assert status.basis_for(ThreatSignal.X).participant == OTHER


@pytest.mark.spec("SDO-03-011")
def test_a_basis_is_optional() -> None:
    assert _status(CS_pxa.Pxa).public_state_basis == []


@pytest.mark.spec("SDO-03-014")
def test_a_status_states_one_basis_per_flag() -> None:
    basis = PublicStateBasis(
        signal=ThreatSignal.P, made_public_by=MadePublicBy.OUTSIDE
    )
    with pytest.raises(ValidationError, match="one basis per flag"):
        _status(CS_pxa.Pxa, basis, basis)


@pytest.mark.spec("SDO-03-014")
@pytest.mark.parametrize(
    ("pxa", "signal"),
    [
        (CS_pxa.pxa, ThreatSignal.P),
        (CS_pxa.Pxa, ThreatSignal.X),
        (CS_pxa.PXa, ThreatSignal.A),
    ],
)
def test_a_basis_for_a_flag_the_status_does_not_raise_is_refused(
    pxa: CS_pxa, signal: ThreatSignal
) -> None:
    with pytest.raises(ValidationError, match="does not raise"):
        _status(pxa, PublicStateBasis.unknown(signal))


@pytest.mark.spec("SDO-03-012")
@pytest.mark.parametrize("signal", [ThreatSignal.P, ThreatSignal.X])
def test_a_basis_for_p_or_x_states_who_made_it_public(
    signal: ThreatSignal,
) -> None:
    with pytest.raises(ValidationError, match="must state who"):
        PublicStateBasis(signal=signal)


@pytest.mark.spec("SDO-03-015")
@pytest.mark.parametrize(
    "who",
    [MadePublicBy.SENDER, MadePublicBy.OUTSIDE, MadePublicBy.UNKNOWN],
)
def test_only_a_participant_basis_names_a_participant(
    who: MadePublicBy,
) -> None:
    with pytest.raises(ValidationError, match="only a PARTICIPANT basis"):
        PublicStateBasis(
            signal=ThreatSignal.P, made_public_by=who, participant=OTHER
        )


@pytest.mark.spec("SDO-03-015")
def test_a_participant_basis_names_the_participant() -> None:
    with pytest.raises(ValidationError, match="must name the participant"):
        PublicStateBasis(
            signal=ThreatSignal.P, made_public_by=MadePublicBy.PARTICIPANT
        )


@pytest.mark.spec("SDO-03-015")
def test_a_participant_basis_names_it_by_a_normalised_actor_id() -> None:
    with pytest.raises(ValidationError, match="not normalised"):
        PublicStateBasis(
            signal=ThreatSignal.P,
            made_public_by=MadePublicBy.PARTICIPANT,
            participant=f"{OTHER}/",
        )


@pytest.mark.spec("SDO-03-016")
def test_a_participant_status_basis_never_names_its_sender() -> None:
    case_status = _status(
        CS_pxa.Pxa,
        PublicStateBasis(
            signal=ThreatSignal.P,
            made_public_by=MadePublicBy.PARTICIPANT,
            participant=SENDER,
        ),
    )
    with pytest.raises(ValidationError, match="names its own sender"):
        make(
            ParticipantStatus,
            context=CASE,
            attributed_to=SENDER,
            case_status=case_status,
        )


@pytest.mark.spec("SDO-03-013")
@pytest.mark.parametrize("who", list(MadePublicBy))
def test_a_basis_for_a_states_no_who(who: MadePublicBy) -> None:
    with pytest.raises(ValidationError, match="attacks are observed"):
        PublicStateBasis(
            signal=ThreatSignal.A,
            made_public_by=who,
            participant=OTHER if who is MadePublicBy.PARTICIPANT else None,
        )


# --- AC-3: no basis reads as unknown --------------------------------------


@pytest.mark.spec("RSH-09-015")
def test_a_raised_flag_with_no_basis_reads_as_unknown() -> None:
    status = _status(
        CS_pxa.PXA,
        PublicStateBasis(
            signal=ThreatSignal.P, made_public_by=MadePublicBy.SENDER
        ),
    )

    assert status.basis_for(ThreatSignal.P).made_public_by is (
        MadePublicBy.SENDER
    )
    assert status.basis_for(ThreatSignal.X) == PublicStateBasis(
        signal=ThreatSignal.X, made_public_by=MadePublicBy.UNKNOWN
    )
    # A states no "who", so its unknown basis states none either.
    assert status.basis_for(ThreatSignal.A) == PublicStateBasis(
        signal=ThreatSignal.A
    )


@pytest.mark.spec("RSH-09-015")
def test_a_flag_the_status_does_not_raise_has_no_basis_to_read() -> None:
    with pytest.raises(ValueError, match="does not raise X"):
        _status(CS_pxa.Pxa).basis_for(ThreatSignal.X)


@pytest.mark.spec("RSH-09-018")
def test_naming_the_sender_writes_it_as_a_named_participant() -> None:
    basis = PublicStateBasis(
        signal=ThreatSignal.P, made_public_by=MadePublicBy.SENDER
    )
    outside = PublicStateBasis(
        signal=ThreatSignal.X, made_public_by=MadePublicBy.OUTSIDE
    )

    assert basis.naming_sender(SENDER) == PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.PARTICIPANT,
        participant=SENDER,
    )
    assert outside.naming_sender(SENDER) is outside


@pytest.mark.spec("RSH-09-018")
def test_naming_the_sender_refuses_an_unnormalised_actor_id() -> None:
    basis = PublicStateBasis(
        signal=ThreatSignal.P, made_public_by=MadePublicBy.SENDER
    )
    with pytest.raises(ValidationError, match="not normalised"):
        basis.naming_sender(f"{SENDER}/")


# --- AC-2: the parse edge -------------------------------------------------


def _add_body(pxa: CS_pxa, basis: list[dict[str, Any]]) -> dict[str, Any]:
    """A sender's ``Add(ParticipantStatus)`` at *pxa*, its basis as given."""
    status = make(
        ParticipantStatus,
        context=CASE,
        attributed_to=SENDER,
        case_status=_status(pxa),
    )
    activity = add_status_to_participant_activity(
        status, participant=PARTICIPANT_ID, actor=SENDER, at=authored_at()
    )
    body = activity.model_dump(mode="json", by_alias=True, exclude_none=True)
    body["object"]["caseStatus"]["publicStateBasis"] = basis
    return body


def _received_basis(body: dict[str, Any]) -> list[PublicStateBasis]:
    activity = parse_activity(signed_body(body))
    status = getattr(activity, "object_", None)
    assert isinstance(status, ParticipantStatus)
    assert status.case_status is not None
    return status.case_status.public_state_basis


@pytest.mark.spec("RSH-09-014")
def test_the_parse_edge_reads_a_well_formed_basis() -> None:
    evidence = _evidence().model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    body = _add_body(
        CS_pxa.PxA,
        [
            {
                "signal": "P",
                "madePublicBy": "PARTICIPANT",
                "participant": OTHER,
                "summary": "The finder posted it.",
                "evidence": [evidence],
            },
            {"signal": "A", "evidence": [evidence]},
        ],
    )

    basis = _received_basis(body)

    assert basis[0].made_public_by is MadePublicBy.PARTICIPANT
    assert basis[0].participant == OTHER
    assert basis[0].evidence[0].url.href == "https://example.org/blog/leak"
    assert basis[1].signal is ThreatSignal.A


@pytest.mark.spec("RSH-09-014")
@pytest.mark.parametrize(
    ("pxa", "basis", "reason"),
    [
        (CS_pxa.Pxa, [{"signal": "Q", "madePublicBy": "OUTSIDE"}], "signal"),
        (
            CS_pxa.Pxa,
            [{"signal": "P", "madePublicBy": "LEAKER"}],
            "madePublicBy|made_public_by",
        ),
        (CS_pxa.Pxa, [{"signal": "P"}], "must state who"),
        (
            CS_pxa.Pxa,
            [{"signal": "P", "madePublicBy": "PARTICIPANT"}],
            "must name the participant",
        ),
        (
            CS_pxa.Pxa,
            [{"signal": "P", "madePublicBy": "OUTSIDE", "participant": OTHER}],
            "only a PARTICIPANT basis",
        ),
        (
            CS_pxa.Pxa,
            [
                {
                    "signal": "P",
                    "madePublicBy": "PARTICIPANT",
                    "participant": SENDER,
                }
            ],
            "names its own sender",
        ),
        (
            CS_pxa.Pxa,
            [{"signal": "X", "madePublicBy": "OUTSIDE"}],
            "does not raise",
        ),
        (
            CS_pxa.pxA,
            [{"signal": "A", "madePublicBy": "OUTSIDE"}],
            "attacks are observed",
        ),
        (
            CS_pxa.Pxa,
            [
                {"signal": "P", "madePublicBy": "OUTSIDE"},
                {"signal": "P", "madePublicBy": "SENDER"},
            ],
            "one basis per flag",
        ),
        (
            CS_pxa.Pxa,
            {"signal": "P", "madePublicBy": "OUTSIDE"},
            "publicStateBasis|public_state_basis",
        ),
    ],
    ids=[
        "unknown-signal",
        "unknown-who",
        "p-states-no-who",
        "participant-missing",
        "participant-named-against-its-value",
        "participant-is-the-sender",
        "flag-not-raised",
        "who-on-a",
        "two-bases-for-one-flag",
        "not-a-list",
    ],
)
def test_the_parse_edge_refuses_a_malformed_basis(
    pxa: CS_pxa, basis: object, reason: str
) -> None:
    body = _add_body(pxa, [])
    body["object"]["caseStatus"]["publicStateBasis"] = basis

    with pytest.raises(VultronParseValidationError, match=reason):
        parse_activity(signed_body(body))


@pytest.mark.spec("RSH-09-017")
def test_the_parse_edge_admits_a_raised_flag_with_no_basis() -> None:
    body = _add_body(CS_pxa.PXA, [])
    del body["object"]["caseStatus"]["publicStateBasis"]

    assert _received_basis(body) == []
