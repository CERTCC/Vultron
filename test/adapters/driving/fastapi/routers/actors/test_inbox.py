#!/usr/bin/env python
"""
Unit tests for vultron.adapters.driving.fastapi.routers.actors._inbox.

Tests inbox processing helpers in isolation from the HTTP layer.  Ingress
writes nothing to the receiver's store (DL-06-006); the tests of routing
a delivery as received are in ``test/adapters/driving/fastapi/test_inbox_holding.py``.
"""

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

import pytest
from fastapi import HTTPException

from test.support.objects import make
from test.support.signing import signed_body
from vultron.adapters.driving.fastapi.routers.actors._inbox import (
    _activity_addressed_to,
    _collect_addresses,
    _names_an_individual_actor,
    _public_addressing_fields,
    parse_activity,
)
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_ACTOR_URI = "https://example.org/actors/alice"


# ---------------------------------------------------------------------------
# parse_activity
# ---------------------------------------------------------------------------


def test_parse_activity_returns_typed_activity_for_valid_body() -> None:
    note = make(as_Note, content="hello")
    create = make(
        as_Create,
        actor=_ACTOR_URI,
        object_=note,
    )
    body = signed_body(
        create.model_dump(mode="json", by_alias=True, exclude_none=True)
    )
    result = parse_activity(body)
    assert isinstance(result, as_Create)


@pytest.mark.spec("IE-07-001")
@pytest.mark.spec("HTTP-03-004")
def test_parse_activity_raises_400_when_type_missing() -> None:
    with pytest.raises(HTTPException) as exc_info:
        parse_activity({"actor": _ACTOR_URI, "object": {}})
    assert exc_info.value.status_code == 400


@pytest.mark.spec("IE-07-001")
@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_parse_activity_raises_400_when_type_blank(blank: str) -> None:
    """A blank ``type`` is an omitted ``type``, so it gets the same 400.

    Routing it through the vocabulary lookup answered ``UnknownTypeError`` and
    so a 422, meaning two spellings of "I did not say what this is" drew two
    different status codes (ISSUE-3217).
    """
    with pytest.raises(HTTPException) as exc_info:
        parse_activity({"type": blank, "actor": _ACTOR_URI})
    assert exc_info.value.status_code == 400


def test_parse_activity_raises_422_for_unknown_type() -> None:
    with pytest.raises(HTTPException) as exc_info:
        parse_activity(
            {"type": "NonExistentActivityType", "actor": _ACTOR_URI}
        )
    assert exc_info.value.status_code == 422


# ---------------------------------------------------------------------------
# _collect_addresses
# ---------------------------------------------------------------------------

_OTHER_ACTOR_URI = "https://example.org/actors/bob"


def test_collect_addresses_returns_empty_when_all_fields_absent() -> None:
    activity = make(
        as_Create, actor=_ACTOR_URI, object_=make(as_Note, content="hi")
    )
    assert _collect_addresses(activity) == []


def test_collect_addresses_returns_uri_from_to_string() -> None:
    activity = make(
        as_Create, actor=_ACTOR_URI, object_=make(as_Note, content="hi")
    )
    object.__setattr__(activity, "to", _ACTOR_URI)
    assert _ACTOR_URI in _collect_addresses(activity)


def test_collect_addresses_returns_uris_from_list() -> None:
    activity = make(
        as_Create, actor=_ACTOR_URI, object_=make(as_Note, content="hi")
    )
    object.__setattr__(activity, "to", [_ACTOR_URI, _OTHER_ACTOR_URI])
    addrs = _collect_addresses(activity)
    assert _ACTOR_URI in addrs
    assert _OTHER_ACTOR_URI in addrs


def test_collect_addresses_extracts_id_from_object() -> None:
    from vultron.wire.as2.vocab.base.objects.actors import as_Organization

    actor_obj = make(as_Organization, id_=_ACTOR_URI, name="Alice")
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", actor_obj)
    assert _ACTOR_URI in _collect_addresses(activity)


def test_collect_addresses_covers_all_four_fields() -> None:
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", "https://example.org/actors/to")
    object.__setattr__(activity, "cc", "https://example.org/actors/cc")
    object.__setattr__(activity, "bto", "https://example.org/actors/bto")
    object.__setattr__(activity, "bcc", "https://example.org/actors/bcc")
    addrs = _collect_addresses(activity)
    assert len(addrs) == 4


# ---------------------------------------------------------------------------
# _activity_addressed_to  (AC-1 through AC-4)
# ---------------------------------------------------------------------------


def test_activity_addressed_to_returns_true_when_absent_addressing() -> None:
    """AC-3: absent addressing → Liberal Accept."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


@pytest.mark.spec("IE-11-003")
def test_activity_addressed_to_returns_true_when_in_to() -> None:
    """AC-2: actor named in to → accepted."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", _ACTOR_URI)
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


@pytest.mark.spec("IE-11-003")
def test_activity_addressed_to_returns_true_when_in_cc() -> None:
    """AC-2: actor named in cc → accepted."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "cc", _ACTOR_URI)
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


@pytest.mark.spec("IE-11-003")
def test_activity_addressed_to_returns_true_when_in_bto() -> None:
    """AC-2: actor named in bto → accepted."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "bto", _ACTOR_URI)
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


@pytest.mark.spec("IE-11-003")
def test_activity_addressed_to_returns_true_when_in_bcc() -> None:
    """AC-2: actor named in bcc → accepted."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "bcc", _ACTOR_URI)
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


def test_activity_addressed_to_returns_false_when_addressed_exclusively_to_other() -> (
    None
):
    """AC-1: Activity addressed only to another actor → refused."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", _OTHER_ACTOR_URI)
    assert _activity_addressed_to(activity, _ACTOR_URI) is False


def test_activity_addressed_to_returns_false_when_list_has_only_other_actors() -> (
    None
):
    """AC-1: list-form addressing that excludes actor → refused."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(
        activity,
        "to",
        [_OTHER_ACTOR_URI, "https://example.org/actors/charlie"],
    )
    assert _activity_addressed_to(activity, _ACTOR_URI) is False


def test_activity_addressed_to_returns_true_with_canonical_uri_in_list() -> (
    None
):
    """AC-2: canonical actor URI in a list is accepted."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", [_OTHER_ACTOR_URI, _ACTOR_URI])
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


def test_activity_addressed_to_returns_true_when_short_id_matches() -> None:
    """AC-4: short-ID form of actor URI is treated as a match."""
    # _ACTOR_URI = "https://example.org/actors/alice"
    # strip_id_prefix("alice") == strip_id_prefix(_ACTOR_URI) == "alice"
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", "alice")
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


def test_activity_addressed_to_short_id_of_other_actor_does_not_match() -> (
    None
):
    """AC-4 negative: short ID of a different actor does not satisfy the check."""
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(
        activity, "to", "bob"
    )  # strip_id_prefix(_OTHER_ACTOR_URI) == "bob"
    assert _activity_addressed_to(activity, _ACTOR_URI) is False


def test_activity_addressed_to_returns_true_for_collection_uri() -> None:
    """IE-11-002: collection URI (unresolvable) → Liberal Accept.

    No DataLayer is involved.  This used to seed the receiving actor and pass a
    ``dl``, which read as though store contents mattered to the outcome; they
    never did for this case, and the parameter is gone.
    """
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    # Collection URI — the last segment "participants" won't resolve to any actor
    object.__setattr__(
        activity, "to", "https://example.org/cases/case-001/participants"
    )
    assert _activity_addressed_to(activity, _ACTOR_URI) is True


def test_activity_addressed_to_refuses_when_every_address_names_another_actor() -> (
    None
):
    """IE-11-001: every address names some other individual actor → refuse.

    "Known" is no longer part of the question — the predicate reads the address's
    shape, not any store's contents.
    """
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(
        activity, "to", _OTHER_ACTOR_URI
    )  # addressed exclusively to bob
    assert _activity_addressed_to(activity, _ACTOR_URI) is False


def test_activity_addressed_to_refuses_peer_absent_from_the_receivers_store() -> (
    None
):
    """IE-11-001: a peer the receiver's store has never heard of is still a peer.

    Regression for the ADR-0073 interaction: resolvability used to be probed
    with ``dl.find_actor_by_short_id``, which asks the *receiving actor's own*
    store whether it knows the addressee.  Under per-actor isolation the answer
    is structurally "no" for every peer — a store holds its owner's knowledge,
    not the node's roster — so every misaddressed Activity naming a real peer
    fell through to Liberal Accept and IE-11-001 refused nothing at all.

    Nothing is seeded, because nothing can be: the predicate no longer takes a
    store.  Bob being absent from alice's store is the normal state of affairs,
    not an edge case, which is precisely why the lookup had to go.
    """
    activity = make(
        as_Create, actor=_OTHER_ACTOR_URI, object_=make(as_Note, content="x")
    )
    object.__setattr__(activity, "to", _OTHER_ACTOR_URI)
    assert _activity_addressed_to(activity, _ACTOR_URI) is False


# ---------------------------------------------------------------------------
# _names_an_individual_actor — the address-shape predicate behind IE-11-002
# ---------------------------------------------------------------------------


class TestNamesAnIndividualActor:
    """IE-11-002 asks about the *address*, so each recognised shape is pinned.

    The predicate consults no store, which is what fixed the ADR-0073
    interaction: a store holds its owner's knowledge, not the node's roster, so
    "do I know this addressee?" answered "no" for every peer and IE-11-001
    refused nothing. Since the answer now comes entirely from the string, the
    string shapes are the contract.

    False means "unresolvable", which means Liberal Accept — so a bug here does
    not reject good traffic, it *accepts* misaddressed traffic. That asymmetry is
    why the negative cases below matter more than the positive ones.
    """

    @pytest.mark.parametrize(
        "addr",
        [
            "https://example.org/actors/alice",
            "http://vendor:7999/api/v2/actors/vendor",
            "https://example.org/actors/case-actor-abc123",
            "bob",
        ],
    )
    def test_recognises_an_individual_actor(self, addr: str) -> None:
        assert _names_an_individual_actor(addr) is True

    def test_a_sub_collection_of_an_actor_is_not_the_actor(self) -> None:
        """``{actor_id}/followers`` addresses a set, not the actor.

        The second-to-last segment is the actor slug, not ``actors``, so this is
        unresolvable and falls through to Liberal Accept. Treating it as
        individual would make IE-11-001 refuse an Activity addressed to alice's
        followers when alice is the receiver — a broadcast rejected as
        misaddressed.
        """
        assert (
            _names_an_individual_actor(
                "https://example.org/actors/alice/followers"
            )
            is False
        )

    @pytest.mark.parametrize(
        "sub", ["followers", "following", "inbox", "liked"]
    )
    def test_no_actor_sub_collection_is_treated_as_individual(
        self, sub: str
    ) -> None:
        assert (
            _names_an_individual_actor(
                f"https://example.org/actors/alice/{sub}"
            )
            is False
        )

    def test_the_public_addressing_constant_is_not_an_individual(self) -> None:
        """The public collection names a set, not one actor.

        Its path is ``/ns/activitystreams``, so the shape test reads it as
        unresolvable.  The inbox route never asks this about it: it refuses
        an activity addressed to the public collection first (IE-11-005).
        """
        assert (
            _names_an_individual_actor(
                "https://www.w3.org/ns/activitystreams#Public"
            )
            is False
        )

    @pytest.mark.parametrize(
        "addr",
        [
            "https://example.org/cases/case-001/participants",
            "https://example.org/cases/case-001",
            "https://remote.example/users/alice",
            "https://remote.example/u/alice",
        ],
    )
    def test_a_collection_or_unfamiliar_layout_is_unresolvable(
        self, addr: str
    ) -> None:
        """A remote node's layout is not this node's to interpret."""
        assert _names_an_individual_actor(addr) is False

    @pytest.mark.parametrize("empty", ["", None])
    def test_an_absent_address_names_nobody(self, empty: str | None) -> None:
        # ``None`` is outside the signature: the refusal under test.
        assert (
            _names_an_individual_actor(
                empty  # pyright: ignore[reportArgumentType]
            )
            is False
        )

    def test_an_activity_addressed_to_another_actors_followers_is_accepted(
        self,
    ) -> None:
        """Unresolvable, so Liberal Accept — not a refusal."""
        activity = make(
            as_Create,
            actor=_OTHER_ACTOR_URI,
            object_=make(as_Note, content="x"),
        )
        object.__setattr__(activity, "to", f"{_OTHER_ACTOR_URI}/followers")
        assert _activity_addressed_to(activity, _ACTOR_URI) is True

    @pytest.mark.spec("IE-11-002")
    def test_an_unresolvable_cc_makes_an_otherwise_refused_activity_acceptable(
        self,
    ) -> None:
        """Refusal requires *provable* exclusion of every address.

        ``to: bob`` alone is refused, but adding a case's participants
        collection in ``cc`` makes the same Activity acceptable: one
        unresolvable address is enough uncertainty to accept the whole thing
        (IE-11-002).  Pinned as a pair so the contrast is the assertion.
        """
        aimed_at_bob = make(
            as_Create,
            actor=_OTHER_ACTOR_URI,
            object_=make(as_Note, content="x"),
        )
        object.__setattr__(aimed_at_bob, "to", _OTHER_ACTOR_URI)
        assert _activity_addressed_to(aimed_at_bob, _ACTOR_URI) is False

        also_collection = make(
            as_Create,
            actor=_OTHER_ACTOR_URI,
            object_=make(as_Note, content="x"),
        )
        object.__setattr__(also_collection, "to", _OTHER_ACTOR_URI)
        object.__setattr__(
            also_collection,
            "cc",
            "https://example.org/cases/case-001/participants",
        )
        assert _activity_addressed_to(also_collection, _ACTOR_URI) is True

    def test_two_named_peers_are_still_refused(self) -> None:
        """Every address resolvable and none of them me → refuse (IE-11-001).

        The guard against reading the test above as "any extra address
        accepts".
        """
        activity = make(
            as_Create,
            actor=_OTHER_ACTOR_URI,
            object_=make(as_Note, content="x"),
        )
        object.__setattr__(activity, "to", _OTHER_ACTOR_URI)
        object.__setattr__(activity, "cc", "https://example.org/actors/carol")
        assert _activity_addressed_to(activity, _ACTOR_URI) is False


class TestPublicAddressingFields:
    """Which addressing fields name the public collection (IE-11-005)."""

    _PUBLIC = "https://www.w3.org/ns/activitystreams#Public"

    def _activity(self, **fields: object) -> as_Create:
        activity = make(
            as_Create,
            actor=_OTHER_ACTOR_URI,
            object_=make(as_Note, content="x"),
        )
        for name, value in fields.items():
            object.__setattr__(activity, name, value)
        return activity

    @pytest.mark.spec("IE-11-005")
    def test_an_object_or_link_naming_the_collection_counts(self) -> None:
        """The collection as an object's id or a Link's href is the same
        address as its IRI string."""
        activity = self._activity(
            to=[_ACTOR_URI],
            cc=[make(as_Note, id_=self._PUBLIC, content="x")],
            audience=[make(as_Link, href=self._PUBLIC)],
        )

        assert _public_addressing_fields(activity) == ["cc", "audience"]

    @pytest.mark.spec("IE-11-005")
    @pytest.mark.parametrize("field", ["cc", "audience"])
    @pytest.mark.parametrize(
        "entry",
        [
            {"type": "Link", "href": _PUBLIC},
            {"type": "Collection", "id": _PUBLIC},
        ],
        ids=["link-href", "collection-id"],
    )
    def test_a_parsed_link_or_collection_naming_the_collection_counts(
        self, field: str, entry: dict[str, str]
    ) -> None:
        """The parse edge turns a Link or a Collection entry into an object
        the check reads, so a received body is refused as the hand-built
        activity above is."""
        create = make(
            as_Create,
            actor=_OTHER_ACTOR_URI,
            object_=make(as_Note, content="x"),
            to=[_ACTOR_URI],
        )
        body = create.model_dump(mode="json", by_alias=True, exclude_none=True)
        body[field] = [entry]

        activity = parse_activity(signed_body(body))

        assert _public_addressing_fields(activity) == [field]

    def test_an_activity_naming_only_actors_names_no_public_field(
        self,
    ) -> None:
        activity = self._activity(
            to=[_ACTOR_URI],
            cc=[f"{_OTHER_ACTOR_URI}/followers"],
            audience=[make(as_Link, href=_OTHER_ACTOR_URI)],
        )

        assert _public_addressing_fields(activity) == []


@pytest.mark.parametrize("bad_type", [0, 123, [], {}, ["Create"]])
def test_parse_activity_raises_422_when_type_is_not_a_string(
    bad_type: object,
) -> None:
    """A non-string ``type`` gets a 422, not an unhandled 500.

    An unhashable ``type`` such as ``[]`` raised ``TypeError`` out of
    ``find_in_vocabulary``'s dict lookup.  Neither the parser's ``except
    KeyError`` nor this adapter maps that, so FastAPI answered 500 — the
    unhandled-exception symptom ISSUE-3217 was filed about (ISSUE-3217).
    """
    with pytest.raises(HTTPException) as exc_info:
        parse_activity({"type": bad_type, "actor": _ACTOR_URI})
    assert exc_info.value.status_code == 422
