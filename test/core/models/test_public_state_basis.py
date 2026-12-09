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

A ``CaseStatus`` may carry public-state bases: who made the information
public and how (P and X), a ``summary`` and evidence as case references
(SDO-03-011 to SDO-03-017, ADR-0236).  Each basis is its sender's
observation, so the parse edge refuses only a basis it cannot read
(RSH-09-014) and records every other one as stated (RSH-09-016, RSH-09-017,
RSH-09-020); a raised flag with no basis reads as made public by an unknown
party, in a way not known (RSH-09-015, RSH-09-019).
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
    MadePublicHow,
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
    assert [b.participant for b in status.bases_for(ThreatSignal.X)] == [OTHER]


@pytest.mark.spec("SDO-03-011")
def test_a_basis_is_optional() -> None:
    assert _status(CS_pxa.Pxa).public_state_basis == []


@pytest.mark.spec("SDO-03-014")
def test_several_bases_for_one_flag_are_kept_as_stated() -> None:
    """ "I posted it" and "I saw it posted" are both observations."""
    posted = PublicStateBasis(
        signal=ThreatSignal.P, made_public_by=MadePublicBy.SENDER
    )
    seen = PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.OUTSIDE,
        evidence=[_evidence()],
    )

    status = _status(CS_pxa.Pxa, posted, seen, posted)

    assert status.bases_for(ThreatSignal.P) == [posted, seen, posted]


@pytest.mark.spec("SDO-03-014")
@pytest.mark.parametrize(
    ("pxa", "signal"),
    [
        (CS_pxa.pxa, ThreatSignal.P),
        (CS_pxa.Pxa, ThreatSignal.X),
        (CS_pxa.PXa, ThreatSignal.A),
    ],
)
def test_a_basis_for_a_flag_the_status_does_not_raise_is_kept(
    pxa: CS_pxa, signal: ThreatSignal
) -> None:
    basis = PublicStateBasis(signal=signal, evidence=[_evidence()])

    assert _status(pxa, basis).bases_for(signal) == [basis]


@pytest.mark.spec("SDO-03-012")
@pytest.mark.parametrize("signal", [ThreatSignal.P, ThreatSignal.X])
def test_a_basis_for_p_or_x_that_states_no_who_is_kept(
    signal: ThreatSignal,
) -> None:
    """A sender SHOULD state who; a basis that does not is still read."""
    assert PublicStateBasis(signal=signal).made_public_by is None


@pytest.mark.spec("SDO-03-013")
@pytest.mark.parametrize(
    "who", [MadePublicBy.SENDER, MadePublicBy.OUTSIDE, MadePublicBy.UNKNOWN]
)
def test_a_basis_for_a_that_states_a_who_is_kept(who: MadePublicBy) -> None:
    """A sender SHOULD NOT state who for A; a basis that does is recorded."""
    assert (
        PublicStateBasis(signal=ThreatSignal.A, made_public_by=who)
    ).made_public_by is who


@pytest.mark.spec("SDO-03-016")
@pytest.mark.parametrize("how", list(MadePublicHow))
@pytest.mark.parametrize("who", [*MadePublicBy, None])
def test_a_basis_for_p_or_x_states_how_beside_who(
    how: MadePublicHow, who: MadePublicBy | None
) -> None:
    """ "How" is independent of "who": every pair, and none, is a basis."""
    participant = OTHER if who is MadePublicBy.PARTICIPANT else None
    for signal in (ThreatSignal.P, ThreatSignal.X):
        basis = PublicStateBasis(
            signal=signal,
            made_public_by=who,
            participant=participant,
            made_public_how=how,
        )
        assert basis.made_public_how is how
        assert basis.read_made_public_how() is how
        assert basis.made_public_by is who


@pytest.mark.spec("SDO-03-016")
def test_a_basis_states_its_how_on_the_wire_as_made_public_how() -> None:
    basis = PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.SENDER,
        made_public_how=MadePublicHow.UNINTENTIONAL,
    )

    wire = basis.model_dump(mode="json", by_alias=True, exclude_none=True)

    assert wire["madePublicHow"] == "UNINTENTIONAL"
    assert PublicStateBasis.model_validate(wire) == basis


@pytest.mark.spec("SDO-03-017")
@pytest.mark.spec("RSH-09-020")
@pytest.mark.parametrize("how", list(MadePublicHow))
def test_a_basis_for_a_that_states_a_how_is_kept(how: MadePublicHow) -> None:
    """A sender SHOULD NOT state how for A; a basis that does is recorded,
    though A, observed rather than published, reads as having none."""
    basis = PublicStateBasis(signal=ThreatSignal.A, made_public_how=how)

    assert basis.made_public_how is how
    assert basis.read_made_public_how() is None
    assert basis.read_made_public_by() is None


@pytest.mark.spec("RSH-09-019")
@pytest.mark.parametrize("signal", [ThreatSignal.P, ThreatSignal.X])
def test_a_basis_for_p_or_x_that_states_no_how_reads_as_not_known(
    signal: ThreatSignal,
) -> None:
    basis = PublicStateBasis(signal=signal, made_public_by=MadePublicBy.SENDER)

    assert basis.made_public_how is None
    assert basis.read_made_public_how() is MadePublicHow.UNKNOWN


@pytest.mark.spec("RSH-09-015")
@pytest.mark.parametrize("signal", [ThreatSignal.P, ThreatSignal.X])
def test_a_basis_for_p_or_x_that_states_no_who_reads_as_unknown(
    signal: ThreatSignal,
) -> None:
    assert PublicStateBasis(signal=signal).read_made_public_by() is (
        MadePublicBy.UNKNOWN
    )


@pytest.mark.spec("SDO-03-013")
@pytest.mark.parametrize(
    "who", [MadePublicBy.SENDER, MadePublicBy.OUTSIDE, MadePublicBy.UNKNOWN]
)
def test_a_basis_for_a_reads_as_stating_no_who(who: MadePublicBy) -> None:
    """A "who" stated for A is recorded, but A is observed, not published,
    so it reads as none."""
    basis = PublicStateBasis(signal=ThreatSignal.A, made_public_by=who)

    assert basis.made_public_by is who
    assert basis.read_made_public_by() is None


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


@pytest.mark.spec("RSH-09-017")
def test_a_participant_status_basis_may_name_its_own_sender() -> None:
    """Naming yourself as a participant is an observation too."""
    named_self = PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.PARTICIPANT,
        participant=SENDER,
    )
    status = make(
        ParticipantStatus,
        context=CASE,
        attributed_to=SENDER,
        case_status=_status(CS_pxa.Pxa, named_self),
    )

    assert status.case_status is not None
    assert status.case_status.public_state_basis == [named_self]


# --- AC-3: no basis reads as unknown --------------------------------------


@pytest.mark.spec("RSH-09-015")
@pytest.mark.spec("RSH-09-019")
def test_a_raised_flag_with_no_basis_reads_as_unknown() -> None:
    status = _status(
        CS_pxa.PXA,
        PublicStateBasis(
            signal=ThreatSignal.P, made_public_by=MadePublicBy.SENDER
        ),
    )

    assert [b.made_public_by for b in status.bases_for(ThreatSignal.P)] == [
        MadePublicBy.SENDER
    ]
    assert status.bases_for(ThreatSignal.X) == [
        PublicStateBasis(
            signal=ThreatSignal.X,
            made_public_by=MadePublicBy.UNKNOWN,
            made_public_how=MadePublicHow.UNKNOWN,
        )
    ]
    # A states no "who" or "how", so its unknown basis states neither.
    assert status.bases_for(ThreatSignal.A) == [
        PublicStateBasis(signal=ThreatSignal.A)
    ]


@pytest.mark.spec("RSH-09-015")
def test_a_flag_the_status_does_not_raise_reads_only_its_stated_bases() -> (
    None
):
    assert _status(CS_pxa.Pxa).bases_for(ThreatSignal.X) == []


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


@pytest.mark.spec("RSH-09-021")
@pytest.mark.parametrize("how", [*MadePublicHow, None])
def test_naming_the_sender_keeps_the_how_as_stated(
    how: MadePublicHow | None,
) -> None:
    """The reporter's "how" is its own statement, so naming it as a
    participant leaves the "how" as it said, none included."""
    basis = PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.SENDER,
        made_public_how=how,
        summary="We published our advisory.",
    )

    named = basis.naming_sender(SENDER)

    assert named.made_public_by is MadePublicBy.PARTICIPANT
    assert named.participant == SENDER
    assert named.made_public_how is how
    assert named.summary == basis.summary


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
                "madePublicHow": "UNINTENTIONAL",
                "summary": "The finder posted it.",
                "evidence": [evidence],
            },
            {"signal": "A", "evidence": [evidence]},
        ],
    )

    basis = _received_basis(body)

    assert basis[0].made_public_by is MadePublicBy.PARTICIPANT
    assert basis[0].participant == OTHER
    assert basis[0].made_public_how is MadePublicHow.UNINTENTIONAL
    assert basis[0].evidence[0].url.href == "https://example.org/blog/leak"
    assert basis[1].signal is ThreatSignal.A


@pytest.mark.spec("RSH-09-014")
@pytest.mark.parametrize(
    ("basis", "reason"),
    [
        ([{"signal": "Q", "madePublicBy": "OUTSIDE"}], "signal"),
        (
            [{"signal": "P", "madePublicBy": "LEAKER"}],
            "madePublicBy|made_public_by",
        ),
        (
            [{"signal": "P", "madePublicHow": "ACCIDENTAL"}],
            "madePublicHow|made_public_how",
        ),
        (
            [{"signal": "P", "madePublicBy": "PARTICIPANT"}],
            "must name the participant",
        ),
        (
            [{"signal": "P", "madePublicBy": "OUTSIDE", "participant": OTHER}],
            "only a PARTICIPANT basis",
        ),
        (
            {"signal": "P", "madePublicBy": "OUTSIDE"},
            "publicStateBasis|public_state_basis",
        ),
    ],
    ids=[
        "unknown-signal",
        "unknown-who",
        "unknown-how",
        "participant-missing",
        "participant-named-against-its-value",
        "not-a-list",
    ],
)
def test_the_parse_edge_refuses_a_basis_it_cannot_read(
    basis: object, reason: str
) -> None:
    body = _add_body(CS_pxa.Pxa, [])
    body["object"]["caseStatus"]["publicStateBasis"] = basis

    with pytest.raises(VultronParseValidationError, match=reason):
        parse_activity(signed_body(body))


@pytest.mark.spec("RSH-09-016")
@pytest.mark.spec("RSH-09-017")
@pytest.mark.spec("RSH-09-020")
@pytest.mark.parametrize(
    ("pxa", "basis"),
    [
        (
            CS_pxa.Pxa,
            [
                {"signal": "P", "madePublicBy": "SENDER"},
                {"signal": "P", "madePublicBy": "OUTSIDE"},
            ],
        ),
        (CS_pxa.Pxa, [{"signal": "X", "madePublicBy": "OUTSIDE"}]),
        (
            CS_pxa.Pxa,
            [
                {
                    "signal": "P",
                    "madePublicBy": "PARTICIPANT",
                    "participant": SENDER,
                }
            ],
        ),
        (CS_pxa.pxA, [{"signal": "A", "madePublicBy": "OUTSIDE"}]),
        (CS_pxa.Pxa, [{"signal": "P"}]),
        (
            CS_pxa.PXa,
            [
                {
                    "signal": "P",
                    "madePublicBy": "SENDER",
                    "madePublicHow": "DELIBERATE",
                },
                {"signal": "X", "madePublicHow": "UNINTENTIONAL"},
                {
                    "signal": "X",
                    "madePublicBy": "OUTSIDE",
                    "madePublicHow": "UNKNOWN",
                },
            ],
        ),
        (CS_pxa.pxA, [{"signal": "A", "madePublicHow": "DELIBERATE"}]),
    ],
    ids=[
        "two-bases-for-one-flag",
        "flag-not-raised",
        "participant-is-the-sender",
        "who-on-a",
        "p-states-no-who",
        "how-beside-who-or-alone",
        "how-on-a",
    ],
)
def test_the_parse_edge_records_every_observation_as_stated(
    pxa: CS_pxa, basis: list[dict[str, Any]]
) -> None:
    received = _received_basis(_add_body(pxa, basis))

    assert [
        b.model_dump(mode="json", by_alias=True, exclude_defaults=True)
        for b in received
    ] == basis


@pytest.mark.spec("RSH-09-017")
def test_the_parse_edge_admits_a_raised_flag_with_no_basis() -> None:
    body = _add_body(CS_pxa.PXA, [])
    del body["object"]["caseStatus"]["publicStateBasis"]

    assert _received_basis(body) == []
