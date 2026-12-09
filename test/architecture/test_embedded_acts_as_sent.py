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
"""Every factory that embeds an act embeds it exactly as sent (SIG-01-004).

An activity that embeds another act carries the JSON its author sent, the
author's proof included, never a serialization of a parsed copy (ADR-0222).
The factories do it through one helper, ``factories._held``.  This ratchet
builds every embedding factory from an act parsed from its signed body and
checks the embedded JSON is that body, proof included; a factory that
re-dumped the parsed copy would lose the proof and fail.  A new factory
taking an activity parameter, or reaching a ``_held`` helper from its
source, must be added to :data:`_EMBEDDERS`, so none is added unexamined,
and only ``_held`` may make a copy's AS2 form its received body.
"""

import ast
import json
import typing
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from test.architecture import _corpus
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.outbox_sealed_body import OUTBOUND_DUMP_KWARGS
from vultron.core.models.base.core_object import CoreObject
from vultron.core.models.case_reference import (
    CaseReference,
    CaseReferenceVisibility,
)
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.as2 import factories
from vultron.wire.as2.factories.case import create_case_proposal_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Organization
from vultron.wire.as2.vocab.base.objects.base import as_Object
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_FACTORIES_DIR = (
    Path(__file__).resolve().parents[2]
    / "vultron"
    / "wire"
    / "as2"
    / "factories"
)

#: The author of the act a reply embeds, and the actor that replies.
AUTHOR = "https://author.example/actors/author"
REPLIER = "https://replier.example/actors/replier"
CASE_ID = "https://author.example/cases/embedded"
_TAIL = LedgerPosition(log_index=3, entry_hash="ab" * 32)


def _case() -> as_VulnerabilityCase:
    return make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Embedded",
        stub_summary="A case to join",
        attributed_to=AUTHOR,
    )


def _replier() -> as_Organization:
    return make(as_Organization, id_=REPLIER, name="Replier")


def _as_sent(activity: as_Activity) -> as_Activity:
    """*activity* parsed from the signed body its author delivered."""
    return parse_activity(delivered_body(activity))


def _case_invite(author: str) -> as_Activity:
    return factories.rm_invite_to_case_activity(
        invitee=_replier(),
        case=_case(),
        roles=["vendor"],
        actor=author,
        to=[REPLIER],
        at=authored_at(),
    )


def _full_case_invite() -> as_Activity:
    return factories.rm_invite_to_full_case_activity(
        invitee=_replier(),
        case=_case(),
        ledger_tail=_TAIL,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _embargo_invite(author: str) -> as_Activity:
    return factories.em_propose_embargo_activity(
        embargo=make(
            as_EmbargoEvent, context=CASE_ID, end_time=days_from_now(45)
        ),
        context=CASE_ID,
        actor=author,
        invitee=REPLIER,
        to=[REPLIER],
        at=authored_at(),
    )


def _recommendation() -> as_Activity:
    return factories.recommend_actor_activity(
        recommended=make(as_Organization, id_="https://peer.example/a/peer"),
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _participant_offer() -> as_Activity:
    return factories.offer_case_participant_activity(
        recommended="https://peer.example/a/peer",
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _role_offer() -> as_Activity:
    return factories.offer_case_participant_role_activity(
        role=CVDRole.VENDOR,
        target_actor=_replier(),
        case=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _ownership_offer(author: str) -> as_Activity:
    return factories.offer_case_ownership_transfer_activity(
        _case(), target=REPLIER, actor=author, to=[REPLIER], at=authored_at()
    )


def _content_offer() -> as_Activity:
    return factories.offer_vulnerability_item_to_case_activity(
        make(
            VulnerabilityItem,
            name="Overflow",
            ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
        ),
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _product_offer() -> as_Activity:
    return factories.offer_product_to_participant_activity(
        make(Product, name="Widget 2.4.1"),
        f"{CASE_ID}/participants/vendor",
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _report_offer() -> as_Activity:
    return factories.rm_submit_report_activity(
        make(as_VulnerabilityReport, name="Report", attributed_to=AUTHOR),
        to=REPLIER,
        actor=AUTHOR,
        at=authored_at(),
    )


def _reply(name: str, **kwargs: Any) -> Callable[[as_Activity], Any]:
    factory = getattr(factories, name)
    return lambda act: factory(act, actor=REPLIER, at=authored_at(), **kwargs)


#: Every factory that embeds an act: what it answers, and how it is called.
#: An undo answers the replier's own act, parsed from the body its outbox
#: sealed, so it too is embedded as sent.
_EMBEDDERS: dict[
    str,
    tuple[Callable[[], as_Activity], Callable[[as_Activity], Any]],
] = {
    "rm_accept_invite_to_case_activity": (
        lambda: _case_invite(AUTHOR),
        _reply("rm_accept_invite_to_case_activity"),
    ),
    "rm_reject_invite_to_case_activity": (
        lambda: _case_invite(AUTHOR),
        _reply("rm_reject_invite_to_case_activity"),
    ),
    "rm_accept_full_case_invite_activity": (
        _full_case_invite,
        _reply("rm_accept_full_case_invite_activity", ledger_tail=_TAIL),
    ),
    "rm_tentative_reject_full_case_invite_activity": (
        _full_case_invite,
        _reply(
            "rm_tentative_reject_full_case_invite_activity", ledger_tail=_TAIL
        ),
    ),
    "rm_reject_full_case_invite_activity": (
        _full_case_invite,
        _reply("rm_reject_full_case_invite_activity", ledger_tail=_TAIL),
    ),
    "em_accept_embargo_activity": (
        lambda: _embargo_invite(AUTHOR),
        _reply("em_accept_embargo_activity", context=CASE_ID),
    ),
    "em_reject_embargo_activity": (
        lambda: _embargo_invite(AUTHOR),
        _reply("em_reject_embargo_activity", context=CASE_ID),
    ),
    "em_undo_embargo_invite_activity": (
        lambda: _embargo_invite(REPLIER),
        _reply("em_undo_embargo_invite_activity", context=CASE_ID),
    ),
    "accept_actor_recommendation_activity": (
        _recommendation,
        _reply("accept_actor_recommendation_activity", target=CASE_ID),
    ),
    "reject_actor_recommendation_activity": (
        _recommendation,
        _reply("reject_actor_recommendation_activity", target=CASE_ID),
    ),
    "accept_case_participant_offer_activity": (
        _participant_offer,
        _reply("accept_case_participant_offer_activity", target=CASE_ID),
    ),
    "reject_case_participant_offer_activity": (
        _participant_offer,
        _reply("reject_case_participant_offer_activity", target=CASE_ID),
    ),
    "accept_case_participant_role_activity": (
        _role_offer,
        _reply("accept_case_participant_role_activity"),
    ),
    "reject_case_participant_role_activity": (
        _role_offer,
        _reply("reject_case_participant_role_activity"),
    ),
    "accept_case_ownership_transfer_activity": (
        lambda: _ownership_offer(AUTHOR),
        _reply("accept_case_ownership_transfer_activity"),
    ),
    "reject_case_ownership_transfer_activity": (
        lambda: _ownership_offer(AUTHOR),
        _reply("reject_case_ownership_transfer_activity"),
    ),
    "undo_case_ownership_transfer_activity": (
        lambda: _ownership_offer(REPLIER),
        _reply("undo_case_ownership_transfer_activity"),
    ),
    "accept_case_content_offer_activity": (
        _content_offer,
        _reply("accept_case_content_offer_activity"),
    ),
    "reject_case_content_offer_activity": (
        _content_offer,
        _reply("reject_case_content_offer_activity"),
    ),
    "rm_read_report_activity": (
        _report_offer,
        _reply("rm_read_report_activity"),
    ),
    "rm_validate_report_activity": (
        _report_offer,
        _reply("rm_validate_report_activity"),
    ),
    "rm_invalidate_report_activity": (
        _report_offer,
        _reply("rm_invalidate_report_activity"),
    ),
    "rm_close_report_activity": (
        _report_offer,
        _reply("rm_close_report_activity"),
    ),
    "announce_admitted_act_activity": (
        lambda: _case_invite(AUTHOR),
        _reply("announce_admitted_act_activity", case=CASE_ID),
    ),
    "refusal_notice_activity": (
        lambda: _case_invite(AUTHOR),
        lambda act: factories.refusal_notice_activity(
            act.received_evidence or {},
            "refused for the test",
            actor=REPLIER,
            at=authored_at(),
        ),
    ),
}

#: Factories that take an activity but embed nothing: they read it.
_READERS = frozenset(
    {
        "is_ledger_request",
        "ledger_position_case_ids",
        "named_case_ids",
        "object_states_its_own_position",
        "parse_submit_report_offer",
        "sender_sequence_case_ids",
    }
)


def _takes_an_activity(function: Callable[..., Any]) -> bool:
    hints = typing.get_type_hints(function)
    hints.pop("return", None)
    return any(_names_an_activity(hint) for hint in hints.values())


def _names_an_activity(hint: object) -> bool:
    if isinstance(hint, type):
        return issubclass(hint, as_Activity)
    return any(_names_an_activity(arg) for arg in typing.get_args(hint))


def _activity_factories() -> set[str]:
    """Every public factory with a parameter typed as an activity."""
    return {
        name
        for name in factories.__all__
        if callable(function := getattr(factories, name))
        and not isinstance(function, type)
        and _takes_an_activity(function)
    }


#: The ``factories._held`` helpers that embed an act as sent.
_HELD_HELPERS = frozenset({"as_answered", "embedded_as_received"})


def _held_callers() -> set[str]:
    """Every public factory that reaches a ``_held`` helper.

    Read from the source, not from names or signatures: a function calls a
    helper, or calls a function of its own module that does.  So a factory
    that embeds through ``_held`` is found whatever it is called and
    whatever it takes, the refusal notice's received body included.
    """
    found: set[str] = set()
    for path, tree in _corpus.all_trees(_FACTORIES_DIR):
        if path.name == "_held.py":
            continue
        calls = {
            node.name: {
                name
                for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and (name := _corpus.callee_name(call.func))
            }
            for node in ast.iter_child_nodes(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        reaching = set(_HELD_HELPERS)
        while grown := {
            name
            for name, callees in calls.items()
            if name not in reaching and callees & reaching
        }:
            reaching |= grown
        found |= {name for name in calls if name in reaching}
    return found & set(factories.__all__)


@pytest.mark.spec("SIG-01-004")
def test_every_embedding_factory_is_checked() -> None:
    """A factory that takes an activity or embeds through ``_held`` is
    checked below, unless it only reads the activity; and every entry below
    is such a factory, so a renamed or retired one cannot linger."""
    takers = _activity_factories() | _held_callers()
    assert takers >= _READERS, f"stale readers: {sorted(_READERS - takers)}"
    discovered = takers - _READERS
    assert discovered == set(_EMBEDDERS), (
        f"unchecked: {sorted(discovered - set(_EMBEDDERS))}; add each to"
        " _EMBEDDERS, so the ratchet checks it embeds the act as sent"
        f" (SIG-01-004).  Stale: {sorted(set(_EMBEDDERS) - discovered)}"
    )
    assert _held_callers(), "discovery found no factory calling _held"


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize("name", sorted(_EMBEDDERS))
def test_every_embedding_factory_embeds_the_act_as_sent(name: str) -> None:
    build_answered, build_reply = _EMBEDDERS[name]
    received = _as_sent(build_answered())

    reply = build_reply(received)

    embedded = json.loads(reply.model_dump_json(**OUTBOUND_DUMP_KWARGS))[
        "object"
    ]
    assert embedded == received.received_evidence
    assert "proof" in embedded, "the author's proof travels with the act"


@pytest.mark.spec("SIG-01-004")
def test_only_the_shared_helper_embeds_a_copy_as_received() -> None:
    """No factory keeps a way of its own to embed an act (ADR-0222)."""
    elsewhere = {
        str(path.relative_to(_FACTORIES_DIR)): [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "inlined_as_received"
        ]
        for path, tree in _corpus.files_mentioning(
            "inlined_as_received", under=_FACTORIES_DIR
        )
        if path.name != "_held.py"
    }
    calls = {path: lines for path, lines in elsewhere.items() if lines}
    assert not calls, (
        f"{calls} embed a copy as received outside factories._held:"
        " use as_answered or embedded_as_received"
    )


# ---------------------------------------------------------------------------
# Objects another actor wrote (SIG-01-004): embedded as the JSON they had in
# the signed act that carried them, through ``factories._held``.
# ---------------------------------------------------------------------------


def _report_carrier() -> as_Activity:
    return _report_offer()


def _reference_carrier() -> as_Activity:
    return factories.offer_case_reference_to_case_activity(
        make(
            CaseReference,
            url={"href": "https://author.example/advisory"},
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        ),
        target=CASE_ID,
        actor=AUTHOR,
        to=[REPLIER],
        at=authored_at(),
    )


def _proposal_carrier() -> as_Activity:
    proposal = make(
        as_CaseProposal,
        attributed_to=AUTHOR,
        object_=make(as_VulnerabilityReport, attributed_to=AUTHOR),
        target=REPLIER,
    )
    return create_case_proposal_activity(
        actor=make(as_Organization, id_=AUTHOR, name="Author"),
        proposal=proposal,
        to=[REPLIER],
        at=authored_at(),
    )


#: An extension key, which the parser sets aside rather than refuses.
_FOREIGN_KEY = "https://author.example/ns#note"


def _object_reply(name: str, **kwargs: Any) -> Callable[[Any], Any]:
    factory = getattr(factories, name)
    return lambda held: factory(
        held, actor=REPLIER, at=authored_at(), **kwargs
    )


def _proposal_reply(name: str) -> Callable[[Any], Any]:
    factory = getattr(factories, name)
    return lambda held: factory(
        REPLIER,
        held,
        to=[AUTHOR],
        in_reply_to=f"{AUTHOR}/creates/proposal",
        at=authored_at(),
    )


#: Every factory that embeds an object another actor wrote: the act that
#: carries the object, how the object is read off it, and the factory call.
_OBJECT_EMBEDDERS: dict[
    str,
    tuple[Callable[[], as_Activity], tuple[str, ...], Callable[[Any], Any]],
] = {
    "add_report_to_case_activity": (
        _report_carrier,
        ("object",),
        _object_reply("add_report_to_case_activity", target=CASE_ID),
    ),
    "add_vulnerability_item_to_case_activity": (
        _content_offer,
        ("object", "object"),
        _object_reply(
            "add_vulnerability_item_to_case_activity", target=CASE_ID
        ),
    ),
    "add_product_to_participant_activity": (
        _product_offer,
        ("object", "object"),
        _object_reply(
            "add_product_to_participant_activity",
            participant=f"{CASE_ID}/participants/vendor",
            case=CASE_ID,
        ),
    ),
    "add_case_reference_to_case_activity": (
        _reference_carrier,
        ("object", "object"),
        _object_reply("add_case_reference_to_case_activity", target=CASE_ID),
    ),
    "accept_case_proposal_activity": (
        _proposal_carrier,
        ("object",),
        _proposal_reply("accept_case_proposal_activity"),
    ),
    "reject_case_proposal_activity": (
        _proposal_carrier,
        ("object",),
        _proposal_reply("reject_case_proposal_activity"),
    ),
}

#: Factories that embed objects but not, here, another actor's: the
#: embedding actor wrote what they carry (its own case status, note, fault,
#: report, offer or ledger records).
_OWN_OBJECT_FACTORIES = frozenset(
    {
        "add_log_entry_activity",
        "add_note_to_case_activity",
        "add_participant_to_case_activity",
        "add_status_to_case_activity",
        "add_status_to_participant_activity",
        "create_embargo_consent_activity",
        "create_processing_fault_activity",
        "em_propose_embargo_activity",
        "offer_case_reference_to_case_activity",
        # An author's own product status, carried in full (CM-37-007).
        "add_product_status_to_participant_activity",
        "offer_product_to_participant_activity",
        "offer_product_update_activity",
        "offer_vulnerability_item_to_case_activity",
        "offer_vulnerability_item_update_activity",
        "read_ledger_at_entry_activity",
        "reject_log_entry_activity",
        "rm_create_report_activity",
        "rm_submit_report_activity",
        "update_embargo_consent_activity",
        "update_participant_activity",
    }
)

#: Factories whose object is the embedding actor's own version, signed by
#: it (ADR-0222): a CASE_MANAGER's or owner's version of an embargo or an
#: item is its own new object (SIG-01-005).  This table and the profile
#: table below are checked by behaviour in the trigger adapter's sealed-body
#: audit (``test_an_embedded_act_is_sealed_as_its_author_sent_it``): a body
#: that carries another author's report, note or case proposal without that
#: author's proof fails it, whichever table its factory is in.
_OWN_VERSION_FACTORIES = frozenset(
    {
        "activate_embargo_activity",
        "create_embargo_event_activity",
        "reject_embargo_proposal_activity",
        "terminate_embargo_activity",
        "update_product_activity",
        "update_vulnerability_item_activity",
        "withdraw_from_embargo_activity",
    }
)

#: Factories that carry a case, the CASE_MANAGER's own object.  Each report
#: in it is embedded as its reporter signed it when the outbox seals the body
#: (``factories.embed_carried_objects``, SIG-01-006), which the trigger
#: adapter's sealed body audit checks in every body it seals
#: (``test_an_embedded_act_is_sealed_as_its_author_sent_it``).
_CASE_SNAPSHOT_FACTORIES = frozenset(
    {
        "announce_vulnerability_case_activity",
        "create_case_activity",
        "offer_case_ownership_transfer_activity",
        "offer_case_participant_role_activity",
        "reinstate_participant_activity",
        "remove_participant_activity",
        "rm_close_case_activity",
        "rm_defer_case_activity",
        "rm_engage_case_activity",
        "rm_invite_to_case_activity",
        "rm_invite_to_full_case_activity",
        "update_case_activity",
    }
)

#: Factories that carry another actor's profile: the sender's assertion,
#: vouched for by the sender's proof, from which no key is read
#: (SIG-02-003, SIG-02-004, ADR-0222).
_PROFILE_FACTORIES = frozenset(
    {
        "carried_actor",
        "offer_case_participant_activity",
        "recommend_actor_activity",
    }
)


def _names_an_object(hint: object) -> bool:
    if isinstance(hint, type):
        return issubclass(hint, CoreObject | as_Object) and not issubclass(
            hint, as_Activity
        )
    return any(_names_an_object(arg) for arg in typing.get_args(hint))


def _object_factories() -> set[str]:
    """Every public factory with a parameter typed as a non-activity object.

    A factory embedding an act is held to the act rule above, and the act
    carries its objects as it was received, so it is not listed again.
    """
    found: set[str] = set()
    for name in sorted(set(factories.__all__) - set(_EMBEDDERS)):
        function = getattr(factories, name)
        if not callable(function) or isinstance(function, type):
            continue
        hints = typing.get_type_hints(function)
        hints.pop("return", None)
        if any(_names_an_object(hint) for hint in hints.values()):
            found.add(name)
    return found


@pytest.mark.spec("SIG-01-004")
def test_every_object_embedding_factory_is_classified() -> None:
    """A factory taking an object is checked below, embeds only its own
    actor's objects or versions, carries a case whose reports the adapter
    embeds as signed, or carries a profile."""
    tables = (
        set(_OBJECT_EMBEDDERS),
        set(_OWN_OBJECT_FACTORIES),
        set(_OWN_VERSION_FACTORIES),
        set(_CASE_SNAPSHOT_FACTORIES),
        set(_PROFILE_FACTORIES),
    )
    overlaps = {
        name
        for index, table in enumerate(tables)
        for other in tables[index + 1 :]
        for name in table & other
    }
    assert not overlaps, f"in more than one table: {sorted(overlaps)}"
    discovered = _object_factories()
    classified = set().union(*tables)
    assert discovered == classified, (
        f"unclassified: {sorted(discovered - classified)}; stale:"
        f" {sorted(classified - discovered)} (SIG-01-004)"
    )


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize("name", sorted(_OBJECT_EMBEDDERS))
def test_every_object_embedder_embeds_the_object_as_carried(name: str) -> None:
    """Built from another actor's object as a signed act carried it, the
    factory embeds the JSON the object had in its slot, not a re-dump."""
    build_carrier, slot, build = _OBJECT_EMBEDDERS[name]
    body = delivered_body(build_carrier())
    # A key no vocabulary names: the parser sets it aside, so only the
    # JSON as carried still holds it, and a re-dump would lose it.
    _in_slot(body, slot)[_FOREIGN_KEY] = "kept as its author wrote it"
    carrier = parse_activity(body)
    evidence = carrier.received_evidence
    assert evidence is not None
    held = factories.object_as_received(
        _parsed_in_slot(carrier, slot), evidence, slot
    )

    activity = build(held)

    embedded = json.loads(activity.model_dump_json(**OUTBOUND_DUMP_KWARGS))[
        "object"
    ]
    assert embedded == _in_slot(evidence, slot)
    assert embedded[_FOREIGN_KEY] == "kept as its author wrote it"


def _in_slot(body: dict[str, Any], slot: tuple[str, ...]) -> dict[str, Any]:
    """The JSON object at the field path *slot*, read by plain indexing."""
    node: Any = body
    for step in slot:
        node = node[step]
    assert isinstance(node, dict)
    return node


def _parsed_in_slot(activity: object, slot: tuple[str, ...]) -> CoreObject:
    """The parsed object at the field path *slot*."""
    node = activity
    for step in slot:
        node = getattr(node, f"{step}_")
    assert isinstance(node, CoreObject), node
    return node


@pytest.mark.spec("SIG-01-004")
@pytest.mark.parametrize("name", sorted(_OBJECT_EMBEDDERS))
def test_a_decoy_sharing_the_objects_id_is_never_embedded(name: str) -> None:
    """Only the slot the parser validated is read: an extension key holding
    an object with the same id, which the parser set aside, never is."""
    build_carrier, slot, build = _OBJECT_EMBEDDERS[name]
    body = delivered_body(build_carrier())
    real = _in_slot(body, slot)
    # Ahead of every other key, so a search by id would meet it first.
    decoy = {**real, "content": "a decoy the parser never validated"}
    body = {_FOREIGN_KEY: decoy, **body}
    carrier = parse_activity(body)
    evidence = carrier.received_evidence
    assert evidence is not None
    held = factories.object_as_received(
        _parsed_in_slot(carrier, slot), evidence, slot
    )

    embedded = json.loads(build(held).model_dump_json(**OUTBOUND_DUMP_KWARGS))[
        "object"
    ]

    assert embedded == real


@pytest.mark.spec("SIG-01-004")
def test_a_slot_holding_another_object_is_refused() -> None:
    """The slot must hold the very object held: another id is refused."""
    body = delivered_body(_report_carrier())
    carrier = parse_activity(body)
    held = _parsed_in_slot(carrier, ("object",)).model_copy(
        update={"id_": "https://author.example/reports/other"}
    )
    with pytest.raises(VultronValidationError, match="is not"):
        factories.object_as_received(held, body, ("object",))


@pytest.mark.spec("SIG-01-004")
def test_a_held_object_that_differs_from_its_carried_copy_is_refused() -> None:
    """A held copy changed since it was carried is not shipped as carried."""
    body = delivered_body(_report_carrier())
    carrier = parse_activity(body)
    held = _parsed_in_slot(carrier, ("object",)).model_copy(
        update={"name": "changed since"}
    )
    with pytest.raises(VultronValidationError, match="differs"):
        factories.object_as_received(held, body, ("object",))


@pytest.mark.spec("SIG-01-004")
def test_only_the_shared_helper_makes_an_object_dump_json_it_was_given() -> (
    None
):
    """``factories._held`` is the one caller of ``inlined_as_carried``, so
    every object embedded as carried goes through the one helper."""
    calls = {
        str(path.relative_to(_corpus.REPO_ROOT)): lines
        for path, tree in _corpus.files_mentioning(
            "inlined_as_carried", under=_corpus.REPO_ROOT / "vultron"
        )
        if path.name != "_held.py"
        and (
            lines := [
                node.lineno
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and _corpus.callee_name(node.func) == "inlined_as_carried"
            ]
        )
    }
    assert not calls, (
        f"{calls} make an object's AS2 form given JSON outside"
        " factories._held: use object_as_received or object_as_carried"
    )


@pytest.mark.spec("SIG-01-004")
def test_an_object_changed_after_it_was_made_to_embed_is_never_shipped() -> (
    None
):
    """A copy changed after it was made to embed as carried refuses to dump
    the carried JSON, which no longer states it."""
    body = delivered_body(_report_carrier())
    carrier = parse_activity(body)
    held = factories.object_as_received(
        _parsed_in_slot(carrier, ("object",)), body, ("object",)
    )
    held.name = "changed since"

    with pytest.raises(ValueError, match="changed after it was made"):
        held.model_dump_json(**OUTBOUND_DUMP_KWARGS)
