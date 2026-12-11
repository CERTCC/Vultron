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
"""A reference states one claim and agrees with its sender's status.

A ``public_disclosing`` reference implies public awareness (P), and one
tagged ``exploit`` a public exploit (X) too; a ``public_not_disclosing``
reference tagged ``exploit`` states no single claim, so it fails to
construct (CM-34-015).  The offerer's trigger refuses to send an ambiguous
reference or one its own status does not support (CM-34-016), and the
CASE_MANAGER refuses whole an offer its sender's status does not support,
recording nothing and answering only with the refusal notice that names the
missing state (CM-34-017).  The 422s for an ambiguous one are tested in
``test/adapters/driving/fastapi/routers/test_actors.py`` (the inbox) and
``test_trigger_content_offer.py`` beside it (the trigger).  An admitted
reference changes no case state: the case becomes public only through an
authorized status claim (RSH-07-001, ADR-0228).
"""

import pytest
from pydantic import ValidationError

from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    KINDS,
    OFFERER_ID,
    answers,
    decide,
    deliver,
    listed,
    offer_of,
    record_reported_pxa,
    run_offer_trigger,
    semantic_types,
    store,
)
from test.support.embargo_register import (
    activate,
    agree_to_active_embargo,
    write_consent_rows,
)
from test.support.objects import make
from test.support.refusal_notice import assert_refusal_notice
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.use_case_result import (
    ActivityResult,
    HandlerDisposition,
)
from vultron.core.services.case_content import attach_case_content
from vultron.core.services.reference_public_state import (
    asserted_public_signals,
    implied_public_signals,
    reference_status_conflict,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.errors import VultronValidationError, VultronWiringError

(REFERENCE,) = [kind for kind in KINDS if kind.name == "reference"]

_EXPLOIT = CVE_REFERENCE_TAG_RELS["exploit"]
_PATCH = CVE_REFERENCE_TAG_RELS["patch"]
_MITIGATION = CVE_REFERENCE_TAG_RELS["mitigation"]
_SIGNATURE = CVE_REFERENCE_TAG_RELS["signature"]

_PRIVATE = CaseReferenceVisibility.PRIVATE
_NOT_DISCLOSING = CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING
_DISCLOSING = CaseReferenceVisibility.PUBLIC_DISCLOSING

#: The actor that published each reference's resource (CM-05-030): a
#: public mitigation or detection states one (CM-05-031).
_PUBLISHER = "https://vendor.example/actors/vendor"

#: The wording each missing state takes in a refusal's reason.
_MISSING = {"P": "public awareness (P)", "X": "a public exploit (X)"}

#: (visibility, rel, the offerer's reported P/X/A or None, missing states):
#: each reference that implies a state its sender's status does not assert.
_CONFLICTS = [
    pytest.param(_DISCLOSING, [], None, ["P"], id="disclosing-no-status"),
    pytest.param(_DISCLOSING, [], CS_pxa.pxa, ["P"], id="disclosing-at-pxa"),
    pytest.param(_DISCLOSING, [], CS_pxa.pxA, ["P"], id="disclosing-at-pxA"),
    pytest.param(
        _DISCLOSING, [_EXPLOIT], None, ["P", "X"], id="disclosing-exploit"
    ),
    pytest.param(
        _DISCLOSING,
        [_EXPLOIT],
        CS_pxa.Pxa,
        ["X"],
        id="disclosing-exploit-at-Pxa",
    ),
]

#: (visibility, rel, the offerer's reported P/X/A or None): each reference
#: its sender's status supports, or that implies no state at all.
_AGREEMENTS = [
    pytest.param(_DISCLOSING, [], CS_pxa.Pxa, id="disclosing-at-Pxa"),
    # A status asserting X asserts P too (SM-09-003).
    pytest.param(_DISCLOSING, [], CS_pxa.pXa, id="disclosing-at-pXa"),
    pytest.param(
        _DISCLOSING, [_EXPLOIT], CS_pxa.pXa, id="disclosing-exploit-at-pXa"
    ),
    pytest.param(
        _DISCLOSING, [_EXPLOIT], CS_pxa.PXA, id="disclosing-exploit-at-PXA"
    ),
    # A private exploit is held by the participants, not public.
    pytest.param(_PRIVATE, [_EXPLOIT], None, id="private-exploit"),
    pytest.param(_NOT_DISCLOSING, [_PATCH], None, id="silent-patch"),
    pytest.param(
        _NOT_DISCLOSING, [_MITIGATION], None, id="hardening-advisory"
    ),
    pytest.param(_NOT_DISCLOSING, [_SIGNATURE], None, id="behavior-signature"),
]

#: The words the refusal of an ambiguous reference names: the two explicit
#: forms its sender may state instead.
_AMBIGUITY_REMEDIES = ("mark it 'public_disclosing'", "drop the 'exploit' tag")

#: The offerer's reported P/X/A when it tries to offer an ambiguous
#: reference: no status, one asserting nothing, and one asserting every
#: public state, so the refusal is shown not to depend on the status.
_ANY_STATUS = pytest.mark.parametrize(
    "pxa", [None, CS_pxa.pxa, CS_pxa.PXA], ids=str
)


def _stores(pxa: CS_pxa | None) -> tuple[SqliteDataLayer, SqliteDataLayer]:
    """The offerer's and the CASE_MANAGER's stores, each recording the
    offerer's reported *pxa* when one is given."""
    offerer, manager = store(OFFERER_ID), store(CASE_MANAGER_ID)
    if pxa is not None:
        for dl in (offerer, manager):
            record_reported_pxa(dl, pxa)
    return offerer, manager


def _trigger(
    dl: SqliteDataLayer,
    visibility: CaseReferenceVisibility,
    rel: list[str],
) -> ActivityResult:
    return run_offer_trigger(
        dl,
        REFERENCE,
        OFFERER_ID,
        visibility=visibility,
        url=CaseReferenceLink(href="https://example.org/posts/w", rel=rel),
        attributed_to=_PUBLISHER,
    )


def _reference(
    visibility: CaseReferenceVisibility, rel: list[str]
) -> CaseReference:
    return make(
        CaseReference,
        id_=f"{CASE_ID}/references/offered",
        url=CaseReferenceLink(href="https://example.org/posts/w", rel=rel),
        visibility=visibility,
        context=CASE_ID,
        attributed_to=_PUBLISHER,
    )


@pytest.mark.spec("CM-34-016")
@pytest.mark.parametrize(("visibility", "rel", "pxa", "missing"), _CONFLICTS)
def test_the_trigger_refuses_a_reference_its_senders_status_does_not_support(
    visibility: CaseReferenceVisibility,
    rel: list[str],
    pxa: CS_pxa | None,
    missing: list[str],
) -> None:
    """Refused before anything is built or queued, naming each missing
    state."""
    offerer, _ = _stores(pxa)

    with pytest.raises(VultronValidationError) as exc_info:
        _trigger(offerer, visibility, rel)

    message = str(exc_info.value)
    for state in ("P", "X"):
        assert (_MISSING[state] in message) is (state in missing), message
    assert offerer.outbox_list() == []


@pytest.mark.spec("CM-34-016")
@pytest.mark.parametrize(("visibility", "rel", "pxa"), _AGREEMENTS)
def test_the_trigger_sends_a_reference_its_senders_status_supports(
    visibility: CaseReferenceVisibility, rel: list[str], pxa: CS_pxa | None
) -> None:
    offerer, _ = _stores(pxa)

    _trigger(offerer, visibility, rel)

    (sent,) = [
        body
        for body in answers(offerer)
        if body["type"] == "Offer"
        and body["object"]["object"]["type"] == "CaseReference"
    ]
    assert sent["object"]["object"]["visibility"] == visibility.value


@pytest.mark.spec("CM-34-017")
@pytest.mark.parametrize(("visibility", "rel", "pxa", "missing"), _CONFLICTS)
def test_the_case_manager_refuses_whole_an_offer_contradicting_its_sender(
    visibility: CaseReferenceVisibility,
    rel: list[str],
    pxa: CS_pxa | None,
    missing: list[str],
) -> None:
    """No ledger entry, no ``Accept`` or ``Reject``, the case unchanged, and
    one refusal notice naming each missing state."""
    _, manager = _stores(pxa)
    offer = offer_of(REFERENCE, record=_reference(visibility, rel))

    result = deliver(manager, REFERENCE, offer)

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(manager) == []
    assert listed(manager, REFERENCE) == []
    (notice,) = answers(manager)
    assert_refusal_notice(
        manager,
        manager=CASE_MANAGER_ID,
        refused_id=offer.id_,
        asserter=OFFERER_ID,
        reason=" and ".join(_MISSING[state] for state in missing),
        case_id=CASE_ID,
    )
    for state in {"P", "X"} - set(missing):
        assert _MISSING[state] not in notice["summary"]


@pytest.mark.spec("CM-34-017")
def test_a_redelivered_conflicting_offer_queues_one_refusal_notice() -> None:
    """The notice's id is derived from the refused offer (CLP-05-004), so a
    second delivery of the same offer queues no second notice and still
    records nothing."""
    _, manager = _stores(None)
    offer = offer_of(REFERENCE, record=_reference(_DISCLOSING, []))

    first = deliver(manager, REFERENCE, offer)
    second = deliver(manager, REFERENCE, offer)

    assert first.disposition is HandlerDisposition.REFUSED
    assert second.disposition is not HandlerDisposition.APPLIED
    assert semantic_types(manager) == []
    assert listed(manager, REFERENCE) == []
    assert len(answers(manager)) == 1
    assert_refusal_notice(
        manager,
        manager=CASE_MANAGER_ID,
        refused_id=offer.id_,
        asserter=OFFERER_ID,
        reason=_MISSING["P"],
        case_id=CASE_ID,
    )


@pytest.mark.spec("CM-34-017")
def test_a_conflicting_offer_of_a_listed_reference_is_refused_not_rejected() -> (
    None
):
    """The guard runs before the commit, so an offer the case would decline
    as already listed (CM-34-004) is refused instead when it contradicts its
    sender's status: no entry, no ``Reject``, only the refusal notice."""
    _, manager = _stores(None)
    reference = _reference(_DISCLOSING, [])
    case = manager.read_case(CASE_ID)
    assert case is not None
    attach_case_content(manager, case, "case_references", reference)
    offer = offer_of(REFERENCE, record=reference)

    result = deliver(manager, REFERENCE, offer)

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(manager) == []
    (notice,) = answers(manager)
    assert notice["type"] != "Reject"
    assert_refusal_notice(
        manager,
        manager=CASE_MANAGER_ID,
        refused_id=offer.id_,
        asserter=OFFERER_ID,
        reason=_MISSING["P"],
        case_id=CASE_ID,
    )


@pytest.mark.spec("CM-34-016")
def test_a_missing_participant_record_is_a_wiring_fault() -> None:
    """Both callers check the sender's standing first, so no record is a
    composition fault, never a status that asserts nothing."""
    with pytest.raises(VultronWiringError, match="no participant record"):
        reference_status_conflict(
            _reference(_DISCLOSING, []), None, OFFERER_ID
        )


@pytest.mark.spec("CM-34-017")
@pytest.mark.parametrize(("visibility", "rel", "pxa"), _AGREEMENTS)
def test_the_case_manager_holds_an_offer_its_senders_status_supports(
    visibility: CaseReferenceVisibility, rel: list[str], pxa: CS_pxa | None
) -> None:
    _, manager = _stores(pxa)

    result = deliver(
        manager,
        REFERENCE,
        offer_of(REFERENCE, record=_reference(visibility, rel)),
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(manager) == [REFERENCE.offer_type]
    assert answers(manager) == []


@pytest.mark.spec("CM-34-015")
@pytest.mark.parametrize(
    "rel", [[_EXPLOIT], [_EXPLOIT, _PATCH]], ids=["exploit", "exploit-patch"]
)
def test_an_ambiguous_reference_fails_to_construct(rel: list[str]) -> None:
    """A ``public_not_disclosing`` reference tagged ``exploit`` is invalid
    at construction, and the reason names the two explicit forms."""
    with pytest.raises(ValidationError) as exc_info:
        _reference(_NOT_DISCLOSING, rel)

    message = str(exc_info.value)
    for remedy in _AMBIGUITY_REMEDIES:
        assert remedy in message, message


@pytest.mark.spec("CM-34-015")
def test_assigning_the_ambiguous_form_is_refused() -> None:
    """Assignment re-validates, so a valid reference cannot be turned into
    the ambiguous form after construction (CM-27-001)."""
    reference = _reference(_DISCLOSING, [_EXPLOIT])

    with pytest.raises(ValidationError, match="no single claim"):
        reference.visibility = _NOT_DISCLOSING


@pytest.mark.spec("CM-34-016")
@_ANY_STATUS
def test_the_trigger_refuses_an_ambiguous_reference(
    pxa: CS_pxa | None,
) -> None:
    """The trigger cannot build the reference, whatever its sender's
    status, so it refuses before anything is queued, with the reason the
    model gives (CM-34-015)."""
    offerer, _ = _stores(pxa)

    with pytest.raises(VultronValidationError) as exc_info:
        _trigger(offerer, _NOT_DISCLOSING, [_EXPLOIT])

    message = str(exc_info.value)
    for remedy in _AMBIGUITY_REMEDIES:
        assert remedy in message, message
    assert offerer.outbox_list() == []


@pytest.mark.spec("CM-34-018")
def test_admitting_a_disclosing_reference_changes_no_case_state() -> None:
    """The sender's status asserts P, but the case's public state and its
    embargo stay as they were: only the Case Owner's authorization of a P
    claim makes the case public (RSH-07-001)."""
    _, manager = _stores(CS_pxa.Pxa)
    case = manager.read_case(CASE_ID)
    assert case is not None
    activate(case, f"{CASE_ID}/embargoes/active")
    manager.save(case)
    write_consent_rows(manager, case)
    agree_to_active_embargo(manager, case, OFFERER_ID)
    before = manager.read_case(CASE_ID)
    assert before is not None
    assert before.current_status.em.state is EM.ACTIVE
    offer = offer_of(
        REFERENCE, record=_reference(_DISCLOSING, [_EXPLOIT, _PATCH])
    )
    record_reported_pxa(manager, CS_pxa.PXa)

    deliver(manager, REFERENCE, offer)
    before_admit = semantic_types(manager)
    decide(manager, offer.id_, admit=True)

    after = manager.read_case(CASE_ID)
    assert after is not None
    # The admission commits its own entries and no status or embargo one.
    admitted = semantic_types(manager)[len(before_admit) :]
    assert admitted
    assert not [
        entry
        for entry in admitted
        if "status" in entry.lower() or "embargo" in entry.lower()
    ], admitted
    assert listed(manager, REFERENCE) == [f"{CASE_ID}/references/offered"]
    assert after.current_status.pxa.state is before.current_status.pxa.state
    assert after.current_status.pxa.state is CS_pxa.pxa
    assert after.current_status.em.state is before.current_status.em.state
    assert after.embargo_register == before.embargo_register


@pytest.mark.spec("CM-34-015")
@pytest.mark.parametrize(
    ("visibility", "rel", "implied"),
    [
        (_PRIVATE, [], []),
        (_PRIVATE, [_EXPLOIT], []),
        (_NOT_DISCLOSING, [], []),
        (_NOT_DISCLOSING, [_PATCH], []),
        (_NOT_DISCLOSING, [_MITIGATION], []),
        (_NOT_DISCLOSING, [_SIGNATURE], []),
        (_DISCLOSING, [], [ThreatSignal.P]),
        (_DISCLOSING, [_MITIGATION], [ThreatSignal.P]),
        (_DISCLOSING, [_EXPLOIT], [ThreatSignal.P, ThreatSignal.X]),
    ],
    ids=str,
)
def test_what_a_reference_implies(
    visibility: CaseReferenceVisibility,
    rel: list[str],
    implied: list[ThreatSignal],
) -> None:
    assert implied_public_signals(_reference(visibility, rel)) == implied


@pytest.mark.spec("CM-34-016")
def test_a_status_omitting_its_case_status_keeps_the_last_reported_value() -> (
    None
):
    """A later status that reports no P/X/A does not reset the one before
    (RSH-09-003), so the sender still asserts P."""
    manager = store(CASE_MANAGER_ID)
    record_reported_pxa(manager, CS_pxa.Pxa)
    case = manager.read_case(CASE_ID)
    assert case is not None
    record = manager.read(case.actor_participant_index[OFFERER_ID])
    assert isinstance(record, CaseParticipant)
    latest = record.participant_statuses[-1].model_copy(
        update={"id_": f"{record.id_}/statuses/later", "case_status": None}
    )
    record.add_participant_status(latest)

    assert asserted_public_signals(record) == {ThreatSignal.P}
