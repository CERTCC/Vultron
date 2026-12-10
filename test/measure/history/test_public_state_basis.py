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
"""The public-state basis in the case event history (ADR-0226).

A case-level P, X or A event carries the bases its case status stated
(CEH-04-021); every basis a status states, and every flag a status newly
raises with none, is kept as an observation (CEH-04-022).
"""

from datetime import datetime

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    CM,
    EMBARGO,
    OWNER,
    VENDOR,
    Ledger,
    basis,
    case_status,
    exit_embargo,
    publish,
    seat_vendor,
    stamp,
    status,
)
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    MadePublicHow,
    PublicStateBasis,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEvent,
    EventKind,
    PublicStateObservation,
)


def _case_with_vendor() -> Ledger:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    return ledger


def _report(
    ledger: Ledger,
    pxa: str,
    bases: list[dict[str, object]] | None = None,
    *,
    actor: str = VENDOR,
    number: int = 1,
) -> int:
    """*actor*'s status reporting *pxa*, stating *bases*."""
    return ledger.add_status(
        actor,
        status(
            f"{actor}-{pxa}-{number}",
            actor,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(
                f"{actor}-cs-{pxa}-{number}", pxa, bases=bases
            ),
        ),
    )


# ---------------------------------------------------------------------------
# The event carries its bases (CEH-04-021)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-021")
def test_a_public_state_event_carries_the_bases_its_status_stated() -> None:
    """Two bases with different "who" values are both carried, as stated;
    the X event carries only X's basis."""
    ledger = _case_with_vendor()
    adoption = publish(
        ledger,
        "PXa",
        bases=[
            basis("P", "PARTICIPANT", participant=VENDOR),
            basis("P", "OUTSIDE", evidence=("https://news.example/a",)),
            basis("X", "UNKNOWN"),
        ],
    )
    events = ledger.history().events
    (p,) = [e for e in events if e.kind is CSEvent.P]
    (x,) = [e for e in events if e.kind is CSEvent.X]
    assert p.log_index == x.log_index == adoption
    assert [(b.made_public_by, b.participant) for b in p.bases] == [
        (MadePublicBy.PARTICIPANT, VENDOR),
        (MadePublicBy.OUTSIDE, None),
    ]
    assert p.bases[1].evidence[0].url.href == "https://news.example/a"
    assert [b.made_public_by for b in x.bases] == [MadePublicBy.UNKNOWN]


@pytest.mark.spec("CEH-04-021")
@pytest.mark.spec("CEH-04-022")
@pytest.mark.spec("RSH-09-019")
def test_the_how_a_basis_states_is_carried_as_stated() -> None:
    """The vendor says it published on purpose; the adoption relays that
    with the vendor named, beside an outsider's leak and a P with no "how".
    Events and observations carry each "how" as stated, none read as not
    known, and none judged (ADR-0236)."""
    ledger = _case_with_vendor()
    own = _report(ledger, "Pxa", [basis("P", "SENDER", how="DELIBERATE")])
    adoption = publish(
        ledger,
        "PXa",
        bases=[
            basis("P", "PARTICIPANT", participant=VENDOR, how="DELIBERATE"),
            basis("P", "OUTSIDE", how="UNINTENTIONAL"),
            basis("X"),
        ],
    )
    history = ledger.history()
    (p,) = history.of_kind(CSEvent.P)
    (x,) = history.of_kind(CSEvent.X)
    assert [b.made_public_how for b in p.bases] == [
        MadePublicHow.DELIBERATE,
        MadePublicHow.UNINTENTIONAL,
    ]
    assert [b.made_public_how for b in x.bases] == [None]
    assert [
        (o.log_index, o.signal, o.made_public_by, o.made_public_how)
        for o in history.observations
    ] == [
        (own, CSEvent.P, MadePublicBy.SENDER, MadePublicHow.DELIBERATE),
        (
            adoption,
            CSEvent.P,
            MadePublicBy.PARTICIPANT,
            MadePublicHow.DELIBERATE,
        ),
        (
            adoption,
            CSEvent.P,
            MadePublicBy.OUTSIDE,
            MadePublicHow.UNINTENTIONAL,
        ),
        (adoption, CSEvent.X, MadePublicBy.UNKNOWN, MadePublicHow.UNKNOWN),
    ]


@pytest.mark.spec("CEH-04-022")
@pytest.mark.spec("RSH-09-019")
def test_a_flag_raised_with_no_basis_reads_as_made_public_in_a_way_not_known() -> (
    None
):
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    (observation,) = ledger.history().observations
    assert observation.basis is None
    assert observation.made_public_how is MadePublicHow.UNKNOWN


@pytest.mark.spec("CEH-04-021")
def test_a_public_state_event_whose_status_stated_none_records_none() -> None:
    ledger = _case_with_vendor()
    publish(ledger, "pxA")
    (a,) = ledger.history().of_kind(CSEvent.A)
    assert a.bases == []


@pytest.mark.spec("CEH-04-021")
@pytest.mark.spec("CEH-03-001")
def test_only_a_public_state_event_carries_a_basis_for_its_own_flag() -> None:
    fields = {
        "semantic_type": MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        "log_index": 1,
        "committed_at": datetime.fromisoformat(stamp(1)),
    }
    p_basis = PublicStateBasis(
        signal=ThreatSignal.P, made_public_by=MadePublicBy.OUTSIDE
    )
    assert CaseEvent(kind=CSEvent.P, bases=[p_basis], **fields).bases
    with pytest.raises(ValidationError, match="another flag"):
        CaseEvent(kind=CSEvent.X, bases=[p_basis], **fields)
    with pytest.raises(ValidationError, match="carries no public-state"):
        CaseEvent(
            kind=EventKind.CASE_CLOSED,
            bases=[p_basis],
            **fields,
        )


# ---------------------------------------------------------------------------
# Every observation is kept (CEH-04-022)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-022")
def test_every_basis_and_every_flag_raised_with_none_is_an_observation() -> (
    None
):
    """The vendor says it published, the Case Owner saw it, and the
    adoption carries the vendor's basis named by actor id: all three are
    kept, side by side, with the embargo in force, and only the adoption is
    not its reporter's own account (ADR-0236)."""
    ledger = _case_with_vendor()
    own = _report(ledger, "Pxa", [basis("P", "SENDER")])
    seen = _report(ledger, "Pxa", None, actor=OWNER)
    adoption = publish(
        ledger,
        "Pxa",
        bases=[basis("P", "PARTICIPANT", participant=VENDOR)],
    )
    observations = ledger.history().observations
    assert [
        (o.log_index, o.reporter, o.made_public_by, o.own_account)
        for o in observations
    ] == [
        (own, VENDOR, MadePublicBy.SENDER, True),
        (seen, OWNER, MadePublicBy.UNKNOWN, True),
        (adoption, CM, MadePublicBy.PARTICIPANT, False),
    ]
    assert observations[1].basis is None
    assert {o.embargo_id for o in observations} == {EMBARGO}
    assert {o.signal for o in observations} == {CSEvent.P}


@pytest.mark.spec("CEH-04-022")
def test_a_case_status_basis_does_not_hide_its_authors_own_account() -> None:
    """The CASE_MANAGER's case status states a basis, then its own
    participant status states the same one: both are kept, since only the
    second is its own account (ADR-0236)."""
    ledger = _case_with_vendor()
    stated = [basis("P", "SENDER", how="DELIBERATE")]
    adoption = publish(ledger, "Pxa", bases=stated)
    own = ledger.add_status(
        CM,
        status(
            "cm-own",
            CM,
            "ACCEPTED",
            case_status=case_status("cm-own-cs", "Pxa", bases=stated),
        ),
    )
    assert [
        (o.log_index, o.reporter, o.own_account)
        for o in ledger.history().observations
    ] == [(adoption, CM, False), (own, CM, True)]


@pytest.mark.spec("CEH-04-022")
def test_a_flag_already_raised_adds_no_observation_without_a_basis() -> None:
    """A later status of the same author still carrying P states nothing
    new, while a basis for a flag it does not raise is still kept."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", number=1)
    _report(ledger, "Pxa", number=2)
    extra = _report(ledger, "Pxa", [basis("X", "OUTSIDE")], number=3)
    observations = ledger.history().observations
    assert len(observations) == 2
    assert (observations[1].signal, observations[1].log_index) == (
        CSEvent.X,
        extra,
    )


@pytest.mark.spec("CEH-04-022")
def test_an_observation_names_the_embargo_in_force_before_its_entry() -> None:
    """After the exit no embargo is in force, and the genesis entry that
    seats the default embargo found none in force before it."""
    ledger = Ledger()
    ledger.genesis([], pxa="Pxa")
    exit_embargo(ledger)
    _report(ledger, "pXa", [basis("X", "SENDER")])
    first, later = ledger.history().observations
    assert (first.signal, first.embargo_id) == (CSEvent.P, None)
    assert (later.signal, later.embargo_id) == (CSEvent.X, None)


@pytest.mark.spec("CEH-04-022")
def test_an_attacks_observation_states_no_who() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "pxA", [basis("A", evidence=("https://ids.example",))])
    (observation,) = ledger.history().observations
    assert observation.made_public_by is None
    assert observation.made_public_how is None
    assert observation.basis is not None
    assert observation.basis.evidence[0].url.href == "https://ids.example"


@pytest.mark.spec("CEH-04-022")
def test_an_observation_refuses_a_basis_for_another_flag() -> None:
    with pytest.raises(ValidationError, match="another basis"):
        PublicStateObservation(
            signal=CSEvent.X,
            own_account=False,
            basis=PublicStateBasis(signal=ThreatSignal.P),
            semantic_type=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
            log_index=1,
            committed_at=datetime.fromisoformat(stamp(1)),
        )
    with pytest.raises(ValidationError, match="not a public-state signal"):
        PublicStateObservation(
            signal=CSEvent.F,
            own_account=False,
            semantic_type=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
            log_index=1,
            committed_at=datetime.fromisoformat(stamp(1)),
        )


# ---------------------------------------------------------------------------
# An unreadable basis (CEH-04-023)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-023")
def test_an_unreadable_basis_is_reported_and_the_others_kept() -> None:
    ledger = _case_with_vendor()
    adoption = publish(
        ledger,
        "Pxa",
        bases=[
            {"signal": "P", "madePublicBy": "SOMEONE"},
            basis("P", "OUTSIDE"),
        ],
    )
    history = ledger.history()
    (p,) = history.of_kind(CSEvent.P)
    assert [b.made_public_by for b in p.bases] == [MadePublicBy.OUTSIDE]
    (unreadable,) = history.unreadable_entries
    assert unreadable.log_index == adoption
    assert "public-state basis" in unreadable.reason


@pytest.mark.spec("CEH-04-023")
def test_a_basis_that_is_not_a_list_is_reported() -> None:
    ledger = _case_with_vendor()
    status_ = case_status("cs-odd", "Pxa")
    status_["publicStateBasis"] = {"signal": "P"}
    index = ledger.add("add_case_status_to_case", "Add", CM, status_)
    history = ledger.history()
    assert [u.log_index for u in history.unreadable_entries] == [index]
    (p,) = history.of_kind(CSEvent.P)
    assert p.bases == []


@pytest.mark.spec("CEH-04-022")
def test_a_p_basis_that_states_no_who_reads_as_unknown() -> None:
    """RSH-09-015: a basis for P with no "who" is made public by an
    unknown party, and keeps its evidence."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", evidence=("https://e.example",))])
    (observation,) = ledger.history().observations
    assert observation.basis is not None
    assert observation.basis.made_public_by is None
    assert observation.made_public_by is MadePublicBy.UNKNOWN


@pytest.mark.spec("CEH-04-022")
def test_a_basis_restated_by_its_reporter_is_one_observation() -> None:
    """Two vendor statuses stating the same basis, and the CASE_MANAGER
    relaying the same basis on its P then X adoptions, keep one each."""
    ledger = _case_with_vendor()
    own = _report(ledger, "Pxa", [basis("P", "SENDER")], number=1)
    _report(ledger, "Pxa", [basis("P", "SENDER")], number=2)
    relayed = basis("P", "PARTICIPANT", participant=VENDOR)
    adoption = publish(ledger, "Pxa", bases=[relayed])
    ledger.add(
        "add_case_status_to_case",
        "Add",
        CM,
        case_status("cs-PXa", "PXa", bases=[relayed]),
    )
    p_observations = [
        (o.reporter, o.log_index)
        for o in ledger.history().observations
        if o.signal is CSEvent.P
    ]
    assert p_observations == [(VENDOR, own), (CM, adoption)]


@pytest.mark.spec("CEH-04-023")
def test_an_unreadable_basis_in_a_participant_status_is_reported() -> None:
    """Every problem of the basis is named, with its place in the list."""
    ledger = _case_with_vendor()
    index = _report(
        ledger,
        "Pxa",
        [basis("P", "OUTSIDE"), {"signal": "Q", "madePublicBy": "NOBODY"}],
    )
    history = ledger.history()
    (unreadable,) = history.unreadable_entries
    assert unreadable.log_index == index
    assert "public-state basis 1" in unreadable.reason
    assert "signal" in unreadable.reason
    assert "madePublicBy" in unreadable.reason
    assert [o.made_public_by for o in history.observations] == [
        MadePublicBy.OUTSIDE
    ]
