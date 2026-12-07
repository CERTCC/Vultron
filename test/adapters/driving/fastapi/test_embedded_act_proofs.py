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
"""Every act a delivery embeds is verified by its own author's key (SIG-03-006).

An embedded act travels exactly as its author sent it, proof included
(SIG-01-004), so "I accepted the thing that you offered" is provable on both
sides: the ``Accept``'s proof shows the invitee answered, and the embedded
``Invite``'s proof shows the Owner offered exactly that.  These tests drive
:class:`ProfileKeyProofVerifier`; ``test_inbox_verification.py`` covers the
ledger snapshot, the case SIG-04-002 names.
"""

import asyncio
import copy
import re
import sys
from collections.abc import Callable
from typing import Any

import pytest

from test.support.objects import authored_at, make
from test.support.received import delivered_body
from test.support.signing import PublishedProfileFetcher, signed_body
from vultron.adapters.driving.fastapi.inbox_verification import (
    MAX_EMBEDDED_PROOFS,
    MAX_PROOF_AUTHORS,
    ProfileKeyProofVerifier,
)
from vultron.core.models.verified_proof import VerifiedProof
from vultron.errors import VultronProofVerificationError
from vultron.wire.as2 import signing
from vultron.wire.as2.embedded_acts import embedded_acts
from vultron.wire.as2.factories import (
    rm_accept_invite_to_case_activity,
    rm_invite_to_case_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.base.objects.actors import as_Organization
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

RECEIVER = "https://receiver.example/actors/manager"
OWNER = "https://owner.example/actors/owner"
INVITEE = "https://invitee.example/actors/invitee"
CASE_ID = "https://owner.example/cases/embedded"


def _verify(document: dict[str, Any]) -> tuple[VerifiedProof, ...]:
    verifier = ProfileKeyProofVerifier(PublishedProfileFetcher(), RECEIVER)
    return asyncio.run(verifier.verify(document))


def _invite_as_received() -> as_Invite:
    """The Owner's case ``Invite`` as the invitee parsed it from its body."""
    invite = rm_invite_to_case_activity(
        invitee=make(as_Organization, id_=INVITEE, name="Invitee"),
        actor=OWNER,
        case=make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="Embedded",
            stub_summary="A case to join",
            attributed_to=OWNER,
        ),
        roles=["vendor"],
        to=[INVITEE],
        at=authored_at(),
    )
    received = parse_activity(delivered_body(invite))
    assert isinstance(received, as_Invite)
    return received


def _accept_body() -> dict[str, Any]:
    """The invitee's ``Accept`` of the received ``Invite``, as delivered."""
    accept = rm_accept_invite_to_case_activity(
        invite=_invite_as_received(),
        actor=INVITEE,
        to=[OWNER],
        at=authored_at(),
    )
    return delivered_body(accept)


def _resigned_by_invitee(body: dict[str, Any]) -> dict[str, Any]:
    unsigned = {k: v for k, v in body.items() if k != "proof"}
    return signed_body(unsigned, author=INVITEE)


def _proof_authors(proofs: tuple[VerifiedProof, ...]) -> list[str]:
    return [proof.author_id for proof in proofs]


@pytest.mark.spec("SIG-03-006")
@pytest.mark.spec("SIG-01-004")
def test_a_reply_embedding_the_act_as_received_is_verified() -> None:
    """Both sides of the exchange verify, each by its own author's key."""
    body = _accept_body()
    assert body["object"]["proof"]["verificationMethod"] == (
        signing.key_id_for(OWNER)
    )

    proofs = _verify(body)

    # The Owner signed the case its Invite carries too (SIG-01-005).
    assert _proof_authors(proofs) == [INVITEE, OWNER, OWNER]


@pytest.mark.spec("SIG-03-006")
def test_a_forged_embedded_invite_is_refused() -> None:
    """``Accept(Invite{id: X, object: B, context: C2})``, signed only by the
    invitee, is refused: the Owner never offered that ``Invite``."""
    body = _accept_body()
    forged = copy.deepcopy(body["object"])
    del forged["proof"]
    forged["object"] = {"type": "VulnerabilityCase", "id": f"{CASE_ID}-b"}
    forged["context"] = f"{CASE_ID}-c2"
    body["object"] = forged

    with pytest.raises(VultronProofVerificationError) as refused:
        _verify(_resigned_by_invitee(body))

    message = str(refused.value)
    assert forged["id"] in message
    assert OWNER in message


@pytest.mark.spec("SIG-03-006")
def test_an_embedded_act_without_its_authors_proof_is_refused() -> None:
    body = _accept_body()
    del body["object"]["proof"]

    with pytest.raises(VultronProofVerificationError, match="no proof"):
        _verify(_resigned_by_invitee(body))


@pytest.mark.spec("SIG-03-006")
def test_an_altered_embedded_act_is_refused() -> None:
    """The embedded act keeps its author's proof but no longer the JSON it
    covers: a re-serialization would differ the same way."""
    body = _accept_body()
    body["object"]["content"] = "an offer the Owner never made"

    with pytest.raises(VultronProofVerificationError, match="embedded"):
        _verify(_resigned_by_invitee(body))


@pytest.mark.spec("SIG-03-006")
def test_an_embedded_act_signed_by_another_key_is_refused() -> None:
    body = _accept_body()
    invite = {k: v for k, v in body["object"].items() if k != "proof"}
    body["object"] = signed_body(invite, author=INVITEE)

    with pytest.raises(VultronProofVerificationError, match=re.escape(OWNER)):
        _verify(_resigned_by_invitee(body))


def _undo(embedded: object) -> dict[str, Any]:
    return {
        "type": "Undo",
        "id": "https://owner.example/activities/undo",
        "published": "2026-01-01T00:00:00+00:00",
        "actor": OWNER,
        "object": embedded,
    }


def _owners_offer() -> dict[str, Any]:
    return {
        "type": "Offer",
        "id": "https://owner.example/activities/offer",
        "published": "2026-01-01T00:00:00+00:00",
        "actor": OWNER,
        "object": CASE_ID,
    }


@pytest.mark.spec("SIG-03-006")
def test_an_own_act_is_covered_by_the_enclosing_proof() -> None:
    """An embedded act of the actor whose proof covers it needs none."""
    proofs = _verify(signed_body(_undo(_owners_offer())))

    assert _proof_authors(proofs) == [OWNER]


@pytest.mark.spec("SIG-03-006")
def test_an_own_act_carrying_its_proof_is_verified_too() -> None:
    proofs = _verify(signed_body(_undo(signed_body(_owners_offer()))))

    assert _proof_authors(proofs) == [OWNER, OWNER]


@pytest.mark.spec("SIG-03-006")
def test_a_bare_id_is_not_refused() -> None:
    proofs = _verify(signed_body(_undo(_owners_offer()["id"]), author=OWNER))

    assert _proof_authors(proofs) == [OWNER]


@pytest.mark.spec("SIG-03-006")
def test_an_act_embedded_in_a_list_is_checked() -> None:
    body = _undo(_owners_offer())
    body["actor"] = INVITEE
    body["object"] = [_owners_offer()]

    with pytest.raises(VultronProofVerificationError, match="no proof"):
        _verify(signed_body(body))


@pytest.mark.spec("SIG-03-006")
def test_an_act_nested_in_an_embedded_act_is_checked_by_its_own_author() -> (
    None
):
    """Below an embedded act carrying a proof, that act's author is the
    signer, so the Owner's act inside the invitee's act needs its own."""
    inner = _owners_offer()
    middle = signed_body(
        {
            "type": "Accept",
            "id": "https://invitee.example/activities/accept",
            "published": "2026-01-01T00:00:00+00:00",
            "actor": INVITEE,
            "object": inner,
        }
    )
    outer = signed_body(_undo(middle))

    with pytest.raises(
        VultronProofVerificationError, match=re.escape("object.object")
    ):
        _verify(outer)


def _foreign(**extra: Any) -> dict[str, Any]:
    """An act of the invitee the Owner embeds, carrying no proof."""
    return {
        "type": "Offer",
        "id": "https://invitee.example/activities/offer",
        "published": "2026-01-01T00:00:00+00:00",
        "actor": INVITEE,
        "object": CASE_ID,
        **extra,
    }


@pytest.mark.spec("SIG-03-006")
@pytest.mark.parametrize(
    "slot", ["object", "object_", "context", "target", "inReplyTo"]
)
def test_another_actors_act_in_any_slot_is_checked(slot: str) -> None:
    """Every key is walked: the AS2 ``context`` is not ``@context``, and the
    field-name spelling the parser accepts is no way around the check."""
    body = _undo(CASE_ID)
    body[slot] = _foreign()

    with pytest.raises(VultronProofVerificationError, match="no proof"):
        _verify(signed_body(body))


@pytest.mark.spec("SIG-03-006")
def test_an_act_whose_actor_is_an_inline_object_is_checked() -> None:
    body = _undo(_foreign(actor={"type": "Organization", "id": INVITEE}))

    with pytest.raises(
        VultronProofVerificationError, match=re.escape(INVITEE)
    ):
        _verify(signed_body(body))


@pytest.mark.spec("SIG-03-006")
def test_an_act_naming_its_author_with_a_trailing_slash_is_the_same_actor() -> (
    None
):
    """Ids are compared normalised (OID-01-006): the Owner's own act is
    covered by the Owner's proof however its id is spelled."""
    proofs = _verify(
        signed_body(_undo({**_owners_offer(), "actor": f"{OWNER}/"}))
    )

    assert _proof_authors(proofs) == [OWNER]


@pytest.mark.spec("SIG-03-006")
def test_a_null_proof_is_refused() -> None:
    body = _undo(signed_body(_owners_offer()))
    body["object"]["proof"] = None

    with pytest.raises(VultronProofVerificationError, match="no proof"):
        _verify(signed_body(body))


def _ledger_add(entry: object, actor: str = OWNER) -> dict[str, Any]:
    return {
        "type": "Add",
        "id": "https://owner.example/activities/add",
        "published": "2026-01-01T00:00:00+00:00",
        "actor": actor,
        "object": entry,
    }


def _entry(snapshot: object, **extra: Any) -> dict[str, Any]:
    return {
        "type": "CaseLedgerEntry",
        "id": "https://owner.example/entries/0",
        "payloadSnapshot": snapshot,
        **extra,
    }


@pytest.mark.spec("SIG-04-002")
@pytest.mark.parametrize(
    "entry",
    [
        pytest.param(
            _entry(_owners_offer(), actor=OWNER), id="entry-names-actor"
        ),
        pytest.param(
            {**_entry(_owners_offer()), "type": ["CaseLedgerEntry"]},
            id="entry-type-list",
        ),
        pytest.param([_entry(_owners_offer())], id="object-is-a-list"),
    ],
)
def test_a_snapshot_needs_its_own_proof_however_the_entry_is_written(
    entry: object,
) -> None:
    """The Owner's own snapshot still needs its proof (SIG-04-002): an entry
    that names an actor, a ``type`` list or an ``object`` list does not
    hide it."""
    with pytest.raises(VultronProofVerificationError, match="payloadSnapshot"):
        _verify(signed_body(_ledger_add(entry)))


@pytest.mark.spec("SIG-04-002")
def test_a_ledger_add_named_by_a_type_list_is_checked() -> None:
    body = {**_ledger_add(_entry(_owners_offer())), "type": ["Add"]}

    with pytest.raises(VultronProofVerificationError, match="payloadSnapshot"):
        _verify(signed_body(body))


@pytest.mark.spec("SIG-04-002")
def test_a_ledger_add_embedded_in_an_act_keeps_its_snapshot_rule() -> None:
    """An ``Add(CaseLedgerEntry)`` relayed inside another act still needs
    its snapshot's own proof."""
    inner = signed_body(_ledger_add(_entry(_owners_offer())))
    body = _undo(inner)
    body["actor"] = INVITEE

    with pytest.raises(VultronProofVerificationError, match="payloadSnapshot"):
        _verify(signed_body(body))


@pytest.mark.spec("SIG-02-003")
def test_one_delivery_fetches_each_authors_key_once() -> None:
    """An author whose acts are embedded several times is fetched once."""
    fetcher = PublishedProfileFetcher()
    body = _undo([signed_body(_owners_offer()), signed_body(_owners_offer())])
    verifier = ProfileKeyProofVerifier(fetcher, RECEIVER)

    proofs = asyncio.run(verifier.verify(signed_body(body)))

    assert _proof_authors(proofs) == [OWNER, OWNER, OWNER]
    assert fetcher.asked == [OWNER]


def _at_stack_depth[T](depth: int, call: Callable[[], T]) -> T:
    """*call*'s result, called *depth* frames below this one."""
    if depth == 0:
        return call()
    return _at_stack_depth(depth - 1, call)


@pytest.mark.spec("SIG-03-006")
def test_a_body_as_deep_as_the_decoder_admits_is_walked_on_a_deep_stack() -> (
    None
):
    """The walk keeps its own stack, so a body the decoder admits is walked
    however deep the caller's stack already is, never a RecursionError."""
    body: dict[str, Any] = _owners_offer()
    # Each act nests one JSON level; the decoder admits MAX_JSON_DEPTH.
    for _ in range(signing.MAX_JSON_DEPTH - 2):
        body = _undo(body)
    caller_depth = sys.getrecursionlimit() - 50

    found = _at_stack_depth(caller_depth, lambda: embedded_acts(body))

    assert len(found) == signing.MAX_JSON_DEPTH - 2
    assert not any(act.proof_required for act in found)


@pytest.mark.spec("SIG-04-002")
@pytest.mark.parametrize("verb", ["Reject", "Read", "Announce"])
def test_a_snapshot_needs_its_own_proof_wherever_its_entry_sits(
    verb: str,
) -> None:
    """Not only an ``Add``: an entry in any act keeps its snapshot rule, so
    the Owner's own snapshot still needs its proof."""
    body = {**_ledger_add(_entry(_owners_offer())), "type": verb}

    with pytest.raises(VultronProofVerificationError, match="payloadSnapshot"):
        _verify(signed_body(body))


@pytest.mark.spec("SIG-03-006")
def test_a_delivery_embedding_more_proofs_than_the_cap_is_refused_unfetched() -> (
    None
):
    fetcher = PublishedProfileFetcher()
    offers = [signed_body(_owners_offer())] * (MAX_EMBEDDED_PROOFS + 1)
    verifier = ProfileKeyProofVerifier(fetcher, RECEIVER)

    with pytest.raises(VultronProofVerificationError, match="more than"):
        asyncio.run(verifier.verify(signed_body(_undo(offers))))
    assert fetcher.asked == []


@pytest.mark.spec("SIG-03-006")
def test_a_delivery_naming_more_authors_than_the_cap_is_refused_unfetched() -> (
    None
):
    fetcher = PublishedProfileFetcher()
    acts = [
        signed_body(
            {
                **_owners_offer(),
                "id": f"https://peer{n}.example/activities/offer",
                "actor": f"https://peer{n}.example/actors/peer",
            }
        )
        for n in range(MAX_PROOF_AUTHORS)
    ]
    verifier = ProfileKeyProofVerifier(fetcher, RECEIVER)

    with pytest.raises(VultronProofVerificationError, match="authors"):
        asyncio.run(verifier.verify(signed_body(_undo(acts))))
    assert fetcher.asked == []


@pytest.mark.spec("SIG-03-006")
def test_a_delivery_at_the_caps_is_verified() -> None:
    acts = [
        signed_body(
            {
                **_owners_offer(),
                "id": f"https://peer{n}.example/activities/offer",
                "actor": f"https://peer{n}.example/actors/peer",
            }
        )
        for n in range(MAX_PROOF_AUTHORS - 1)
    ]

    proofs = _verify(signed_body(_undo(acts)))

    assert len(proofs) == MAX_PROOF_AUTHORS


# ---------------------------------------------------------------------------
# Embedded objects: each signed object is vouched for by its own signer, and
# another author's object needs that author's proof (SIG-03-006).
# ---------------------------------------------------------------------------

REPORTER = "https://reporter.example/actors/reporter"


def _report(**extra: Any) -> dict[str, Any]:
    return {
        "type": "VulnerabilityReport",
        "id": "https://reporter.example/reports/r1",
        "published": "2026-01-01T00:00:00+00:00",
        "attributedTo": REPORTER,
        "content": "what the reporter wrote",
        **extra,
    }


def _snapshot(report: dict[str, Any]) -> dict[str, Any]:
    """The Owner's ``Announce`` of a case snapshot carrying *report*."""
    return {
        "type": "Announce",
        "id": "https://owner.example/activities/announce",
        "published": "2026-01-01T00:00:00+00:00",
        "actor": OWNER,
        "object": {
            "type": "VulnerabilityCase",
            "id": CASE_ID,
            "attributedTo": OWNER,
            "vulnerabilityReports": [report],
        },
    }


def _signed_report() -> dict[str, Any]:
    return signed_body(_report(), author=REPORTER)


@pytest.mark.spec("SIG-03-006")
@pytest.mark.spec("SIG-01-004")
def test_a_case_snapshot_carrying_the_reporters_signed_report_is_verified() -> (
    None
):
    proofs = _verify(signed_body(_snapshot(_signed_report())))

    assert REPORTER in _proof_authors(proofs)


@pytest.mark.spec("SIG-03-006")
def test_a_forged_report_in_a_case_snapshot_is_refused() -> None:
    forged = {**_signed_report(), "content": "what the reporter never wrote"}

    with pytest.raises(VultronProofVerificationError, match="object"):
        _verify(signed_body(_snapshot(forged)))


@pytest.mark.spec("SIG-03-006")
def test_another_authors_unsigned_report_is_refused() -> None:
    """Only the reporter's own proof vouches for its report: the Owner's
    proof on the case does not."""
    with pytest.raises(VultronProofVerificationError, match=REPORTER):
        _verify(signed_body(_snapshot(_report())))


@pytest.mark.spec("SIG-03-006")
def test_a_report_signed_by_another_than_its_author_is_refused() -> None:
    """A report the Owner signed as its own still names the reporter."""
    resigned_report = signed_body(_report(), author=OWNER)

    with pytest.raises(VultronProofVerificationError, match="author"):
        _verify(signed_body(_snapshot(resigned_report)))


@pytest.mark.spec("SIG-03-006")
def test_an_own_unsigned_object_is_vouched_for_by_the_level_around_it() -> (
    None
):
    """The Owner's own case status needs no proof inside the Owner's case."""
    body = _snapshot(_signed_report())
    body["object"]["caseStatuses"] = [
        {"type": "CaseStatus", "id": f"{CASE_ID}/statuses/1"}
    ]

    proofs = _verify(signed_body(body))

    # The activity, the case and the report: the case status is not checked.
    assert _proof_authors(proofs) == [OWNER, OWNER, REPORTER]


@pytest.mark.spec("SIG-03-006")
def test_an_actor_key_on_a_report_does_not_make_it_an_act() -> None:
    """A report naming an ``actor`` is still the reporter's object: the
    Owner's proof on the case does not vouch for it."""
    with pytest.raises(VultronProofVerificationError, match=REPORTER):
        _verify(signed_body(_snapshot(_report(actor=OWNER))))


@pytest.mark.spec("SIG-03-006")
def test_an_actor_key_does_not_stand_in_for_the_reports_author() -> None:
    """A report the Owner signed, naming the Owner as its ``actor``, still
    names the reporter as its author and is refused."""
    resigned_report = signed_body(_report(actor=OWNER), author=OWNER)

    with pytest.raises(VultronProofVerificationError, match="author"):
        _verify(signed_body(_snapshot(resigned_report)))


@pytest.mark.spec("SIG-03-006")
@pytest.mark.parametrize(
    "attributed_to",
    [
        [REPORTER, OWNER],
        [],
        {"type": "Person", "name": "No id"},
        "",
    ],
    ids=["two-authors", "empty-list", "object-without-id", "empty-string"],
)
def test_a_report_naming_no_single_author_is_refused(
    attributed_to: object,
) -> None:
    """A report whose ``attributedTo`` names no one author by id cannot be
    checked against an author's proof, so the delivery is refused."""
    with pytest.raises(VultronProofVerificationError, match="single author"):
        _verify(signed_body(_snapshot(_report(attributedTo=attributed_to))))


@pytest.mark.spec("SIG-03-006")
def test_a_one_item_author_list_names_that_author() -> None:
    report = signed_body(_report(attributedTo=[REPORTER]), author=REPORTER)

    proofs = _verify(signed_body(_snapshot(report)))

    assert REPORTER in _proof_authors(proofs)
