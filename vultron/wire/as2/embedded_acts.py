#!/usr/bin/env python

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

"""Find the acts and objects a JSON activity embeds, and whose proof each needs.

Every signed level of a body is vouched for by its own signer, and an
unsigned level by the nearest signed level around it (ADR-0222).  An
activity that embeds an act or an object another actor wrote carries it
exactly as its author sent it, the author's ``proof`` included, or names it
by id only (SIG-01-004).  :func:`embedded_acts` is the one walk over a body
that finds those levels.  The inbox's verification stage verifies each
one's proof (``ProfileKeyProofVerifier``, SIG-03-006), the docs example
renderer signs each one as its author would, and the tests that hold a
sealed body to the rule read it.  :func:`own_objects` is the same rule seen
from the sender: the objects its outbox signs as their author (SIG-01-005).

The walk reads JSON as received, never a parsed object: the parser sets
``proof`` aside, so no parsed copy carries one.
"""

from collections.abc import Iterator, Mapping
from typing import Any

from vultron.primitives import normalise_actor_id
from vultron.wire.as2 import signing
from vultron.wire.as2.errors import (
    VultronProofInvalidError,
    VultronUnsignableJsonError,
)
from vultron.wire.as2.unknown_keys import normalise

#: The ``type`` of an inline ledger entry an ``Add`` relays.
LEDGER_ENTRY_TYPE = "CaseLedgerEntry"

#: Keys whose values hold no content an embedded act could sit in.  Matched
#: exactly: ``normalise`` drops the ``@``, so ``@context`` and the AS2
#: ``context`` would otherwise be one key, and an act under ``context`` would
#: never be checked.
_NOT_CONTENT = frozenset({"@context", "proof"})


def _is_content_key(key: str) -> bool:
    """Whether *key* holds content: neither ``@context`` nor any ``proof``."""
    return key not in _NOT_CONTENT and normalise(key) != "proof"


_SNAPSHOT = normalise("payloadSnapshot")

#: The types whose ``attributedTo`` names the actor that wrote the object
#: (the glossary's **Author**): such an object, when it names an author,
#: is signed by that author, or is unsigned inside a level that author
#: signed.  On every other type ``attributedTo`` names a subject, such as a
#: participant record's participant, or the Case Owner of a case, and is not
#: read as its signer (ADR-0222).
AUTHORED_TYPES = frozenset({"CaseProposal", "Note", "VulnerabilityReport"})

#: The types of an actor profile.  A profile another actor's activity
#: embeds is that sender's assertion, vouched for by the sender's proof, and
#: no key is read from it (SIG-02-003, SIG-02-004), so the outbox never
#: signs one as its own object.
ACTOR_PROFILE_TYPES = frozenset(
    {"Actor", "Application", "Group", "Organization", "Person", "Service"}
)

#: The keys of a typed reference: an object named by its id, with a type
#: to route by (MV-10-011).  It holds nothing to vouch for.
_REFERENCE_KEYS = frozenset({"id", "type"})


def author_of(document: Mapping[str, Any], what: str) -> str:
    """The actor that signed *document*: its ``actor`` (SIG-05-005).

    Raises:
        VultronProofInvalidError: *document* names no actor, so no author's
            key can verify its proof.
    """
    try:
        return signing.author_of(document)
    except VultronUnsignableJsonError as exc:
        raise VultronProofInvalidError(
            f"the {what} names no actor, so no author's key can verify its"
            " proof (SIG-05-005)"
        ) from exc


def spelled(document: Mapping[str, Any], name: str) -> list[Any]:
    """Every value *document* holds under a spelling of the field *name*.

    The parser reads a field by its alias and by its field name (CS-14-001),
    such as ``object`` and ``object_``, or ``payloadSnapshot`` and
    ``payload_snapshot``, and refuses other near misses (MV-11-002).  So this
    reads every key that normalises to *name*, as the near-miss test does: a
    check that read only the alias could be stepped around by the field name
    the parser accepts in its place.
    """
    target = normalise(name)
    return [
        value for key, value in document.items() if normalise(key) == target
    ]


def has_type(document: Mapping[str, Any], type_name: str) -> bool:
    """Whether *document* names *type_name* as its ``type``, or among them.

    AS2 lets ``type`` be one value or a list (``["Refuse", "Reject"]``), and
    the parser accepts both, so a list is read item by item.
    """
    for value in spelled(document, "type"):
        values = value if isinstance(value, list) else [value]
        if type_name in values:
            return True
    return False


def names_an_actor(document: Mapping[str, Any]) -> bool:
    """Whether *document* is an act: a JSON object naming an ``actor``.

    Only an activity names an ``actor`` (SIG-05-005); any spelling the parser
    accepts counts.
    """
    return bool(spelled(document, "actor"))


def is_authored(document: Mapping[str, Any]) -> bool:
    """Whether *document* is of an :data:`AUTHORED_TYPES` type."""
    return any(has_type(document, name) for name in AUTHORED_TYPES)


def is_act(document: Mapping[str, Any]) -> bool:
    """Whether the walk reads *document* as an act, signed by its ``actor``.

    An object of an :data:`AUTHORED_TYPES` type is an object even when it
    names an ``actor``: its signer must be the author it names
    (:func:`named_author`), and an ``actor`` key cannot replace that author.
    """
    return names_an_actor(document) and not is_authored(document)


def named_author(document: Mapping[str, Any]) -> str | None:
    """The author an object of an :data:`AUTHORED_TYPES` type names, if any.

    Its ``attributedTo``, under any spelling the parser accepts: one id, one
    inline object with an id, or a list of exactly one of these.  ``None``
    for any other type, or when the object has no ``attributedTo``.

    Raises:
        VultronProofInvalidError: *document* spells ``attributedTo`` more
            than once, or its ``attributedTo`` names no single author by
            id, so no one author's proof can be checked.
    """
    if not is_authored(document):
        return None
    values = spelled(document, "attributedTo")
    if len(values) > 1:
        raise VultronProofInvalidError(
            f"{document.get('id')!r} names its author more than once, so"
            " no one author's proof can be checked (SIG-03-006)"
        )
    if not values:
        return None
    author = values[0]
    if isinstance(author, list) and len(author) == 1:
        author = author[0]
    if isinstance(author, Mapping):
        author = author.get("id")
    if isinstance(author, str) and author:
        return author
    raise VultronProofInvalidError(
        f"{document.get('id')!r} names no single author by id in its"
        " attributedTo, so no one author's proof can be checked"
        " (SIG-03-006)"
    )


def proof_signer(document: Mapping[str, Any]) -> str:
    """The actor whose key *document*'s proof names: ``<actor id>#<key>``.

    An object names no ``actor``, so the signer of its proof is the actor
    whose profile lists the key the proof names (SIG-02-001); the verifier
    then takes that key only from that actor's profile (SIG-02-003).

    Raises:
        VultronProofInvalidError: The proof names no key, or a key id that
            is not ``<actor id>#<fragment>``.
    """
    method = signing.proof_verification_method(document)
    actor, hash_mark, fragment = method.partition("#")
    if not hash_mark or not actor or not fragment:
        raise VultronProofInvalidError(
            f"the proof on {document.get('id')!r} names the key {method!r},"
            " which names no actor, so no author's key can verify it"
            " (SIG-02-001)"
        )
    return normalise_actor_id(actor)


def _same_actor(one: str, other: str) -> bool:
    return normalise_actor_id(one) == normalise_actor_id(other)


def _is_reference(document: Mapping[str, Any]) -> bool:
    return set(document) <= _REFERENCE_KEYS


def _is_profile(document: Mapping[str, Any]) -> bool:
    return any(has_type(document, name) for name in ACTOR_PROFILE_TYPES)


class EmbeddedAct:
    """An act or object a body embeds: where it sits, whose proof it needs.

    Attributes:
        act: The embedded act or object as it appears in the body, its
            ``proof`` included if it has one.
        where: Its path in the body, such as ``object`` or
            ``object.payloadSnapshot``, to name it in a refusal.
        author: The actor whose key its proof is made with: an act's own
            ``actor``; for an object, the actor its proof's key names, or,
            when it carries no proof, the author it names
            (:func:`named_author`).
        is_snapshot: The act is a ``CaseLedgerEntry``'s
            ``payloadSnapshot``, which needs its own proof whoever wrote it
            (SIG-04-002).
        is_object: It is an object, not an act.
        proof_required: It must carry its own proof: another actor wrote it
            than the one whose proof covers the level embedding it
            (SIG-01-004), or it is a snapshot.
    """

    __slots__ = (
        "act",
        "author",
        "is_object",
        "is_snapshot",
        "proof_required",
        "where",
    )

    def __init__(
        self,
        act: Mapping[str, Any],
        where: str,
        author: str,
        *,
        is_snapshot: bool,
        proof_required: bool,
        is_object: bool = False,
    ) -> None:
        self.act = act
        self.where = where
        self.author = author
        self.is_snapshot = is_snapshot
        self.is_object = is_object
        self.proof_required = proof_required

    @property
    def carries_proof(self) -> bool:
        """Whether the act carries a proof of its own."""
        return "proof" in self.act

    @property
    def described(self) -> str:
        """How a refusal names this act: by its place and its id."""
        if self.is_snapshot:
            return "the ledger entry's payloadSnapshot"
        kind = "object" if self.is_object else "act"
        return f"the {kind} embedded at {self.where} ({self.act.get('id')!r})"


def embedded_acts(document: Mapping[str, Any]) -> list[EmbeddedAct]:
    """Every act and signed object *document* embeds, outermost first.

    An embedded act is a nested JSON object naming an ``actor``.  One that
    another actor wrote than the one whose proof covers it must carry its
    author's proof, since it travels exactly as its author sent it
    (SIG-01-004), and so must a ``CaseLedgerEntry``'s
    ``payloadSnapshot``, wherever the entry sits and whoever wrote it
    (SIG-04-002).  An act of the same actor with no proof of its own is
    covered by the enclosing proof (SIG-01-003).

    An embedded object that carries a proof is recorded too, its signer
    being the actor its proof's key names, which must be the author it
    names (:func:`named_author`).  One that carries none and names another
    author than the signer around it is recorded as needing a proof; any
    other unsigned object is vouched for by the signer around it.

    The outermost signer is *document*'s ``actor``; below an act or object
    that carries a proof, its signer is.  A bare id is not embedded: the
    receiver resolves it from what it holds or fetches.  Every key is
    walked, so no spelling the parser accepts steps around the walk.

    The walk keeps its own stack rather than recursing, so a body as deep as
    the decoder admits is walked whatever the caller's stack depth.

    Raises:
        VultronProofInvalidError: *document* or an embedded act names no
            actor, a ledger entry's ``payloadSnapshot`` is not a JSON
            object, or an embedded object's proof names no actor's key or
            another signer than the author the object names.
    """
    found: list[EmbeddedAct] = []
    signer = author_of(document, "activity")
    pending: list[_Step] = [_Children(document, "", signer)]
    while pending:
        step = pending.pop()
        # Pushed in reverse, so the next step popped is the first in order:
        # the walk visits the body depth first, outermost act first.
        pending.extend(reversed(step.expand(found)))
    return found


#: A field path in a body: a field name, or a list position (an ``int``).
Slot = tuple[str | int, ...]


def carried_at(
    document: Mapping[str, Any], slot: Slot
) -> Mapping[str, Any] | None:
    """The JSON object *document* carries at the field path *slot*, if any.

    Each name step is a field name, read under every spelling the parser
    accepts (:func:`spelled`), so the value is the one the parser validated
    in that field, never a value under some other key that happens to share
    its id; an ``int`` step is a position in the list a field holds.
    ``None`` when a step is absent, names its value by id only, is a list
    where a field was expected, or is spelled twice: then there is no one
    object the parser read there.
    """
    node: Any = document
    for step in slot:
        if isinstance(step, int):
            if not isinstance(node, list) or not 0 <= step < len(node):
                return None
            node = node[step]
            continue
        if not isinstance(node, Mapping):
            return None
        values = spelled(node, step)
        if len(values) != 1:
            return None
        node = values[0]
    return node if isinstance(node, Mapping) else None


def signed_by_its_author(obj: Mapping[str, Any]) -> bool:
    """Whether *obj*, an authored type, is signed by the author it names.

    An object whose proof or author cannot be read is not its author's.
    """
    if not is_authored(obj):
        return False
    try:
        author = named_author(obj)
        signer = proof_signer(obj)
    except VultronProofInvalidError:
        return False
    return author is not None and _same_actor(author, signer)


def signed_authored_objects(
    document: Mapping[str, Any],
) -> list[tuple[Slot, Mapping[str, Any]]]:
    """Every object of an :data:`AUTHORED_TYPES` type signed by its author.

    Each with its field path in *document*, at any depth, document order
    first: the objects another actor can later embed exactly as signed
    (SIG-01-004), which the carried-object index records.  Inside a signed
    object the walk goes on, since an object it holds may be signed too.
    A key the parser reads under no spelling of a field is still walked:
    :func:`carried_at` reads a path back only through fields it spells.
    """
    found: list[tuple[Slot, Mapping[str, Any]]] = []
    pending: list[tuple[Slot, Any]] = [((), document)]
    while pending:
        slot, value = pending.pop()
        if isinstance(value, list):
            pending.extend(
                ((*slot, index), item)
                for index, item in reversed(list(enumerate(value)))
            )
            continue
        if not isinstance(value, Mapping):
            continue
        if (
            slot
            and "proof" in value
            and isinstance(value.get("id"), str)
            and signed_by_its_author(value)
        ):
            found.append((slot, value))
        pending.extend(
            ((*slot, key), item)
            for key, item in reversed(list(value.items()))
            if _is_content_key(key)
        )
    return found


def acts_needing_a_proof(document: Mapping[str, Any]) -> Iterator[EmbeddedAct]:
    """The acts and objects *document* embeds that must carry their own proof."""
    return (act for act in embedded_acts(document) if act.proof_required)


class _Children:
    """Visit every content value of the JSON object *node*.

    *is_ledger_entry*: *node* is a ``CaseLedgerEntry``, so its
    ``payloadSnapshot`` is a snapshot, which needs its own proof whoever
    wrote it and wherever the entry sits (SIG-04-002).
    """

    __slots__ = ("is_ledger_entry", "node", "signer", "where")

    def __init__(
        self,
        node: Mapping[str, Any],
        where: str,
        signer: str,
        *,
        is_ledger_entry: bool = False,
    ) -> None:
        self.node = node
        self.where = where
        self.signer = signer
        self.is_ledger_entry = is_ledger_entry

    def expand(self, found: list[EmbeddedAct]) -> list[_Step]:
        steps: list[_Step] = []
        for key, value in self.node.items():
            if not _is_content_key(key):
                continue
            name = normalise(key)
            path = f"{self.where}.{key}" if self.where else key
            if self.is_ledger_entry and name == _SNAPSHOT:
                if not isinstance(value, Mapping):
                    raise VultronProofInvalidError(
                        "the ledger entry's payloadSnapshot is not a JSON"
                        " object, so its author's proof cannot be read"
                        " (SIG-04-002)"
                    )
                steps.append(
                    _Record(value, path, self.signer, is_snapshot=True)
                )
                continue
            steps.append(_Value(value, path, self.signer))
        return steps


class _Value:
    """Record *value* if it is an embedded act, and visit what it holds."""

    __slots__ = ("signer", "value", "where")

    def __init__(self, value: object, where: str, signer: str) -> None:
        self.value = value
        self.where = where
        self.signer = signer

    def expand(self, found: list[EmbeddedAct]) -> list[_Step]:
        value = self.value
        if isinstance(value, list):
            return [_Value(item, self.where, self.signer) for item in value]
        if not isinstance(value, Mapping):
            return []
        # A ledger entry's snapshot needs its own proof wherever the entry
        # sits: in an Add, a Reject, a Read or nested deeper (SIG-04-002).
        is_ledger_entry = has_type(value, LEDGER_ENTRY_TYPE)
        if is_act(value):
            return [
                _Record(
                    value,
                    self.where,
                    self.signer,
                    is_snapshot=False,
                    is_ledger_entry=is_ledger_entry,
                )
            ]
        if "proof" in value:
            return [
                _SignedObject(
                    value,
                    self.where,
                    self.signer,
                    is_ledger_entry=is_ledger_entry,
                )
            ]
        author = named_author(value)
        if author is not None and not _same_actor(author, self.signer):
            # Another author's object with no proof of its own: nothing
            # vouches for it, so the receiver refuses it (SIG-03-006).
            found.append(
                EmbeddedAct(
                    value,
                    self.where,
                    author,
                    is_snapshot=False,
                    proof_required=True,
                    is_object=True,
                )
            )
        return [
            _Children(
                value,
                self.where,
                self.signer,
                is_ledger_entry=is_ledger_entry,
            )
        ]


class _Record:
    """Record the embedded *act*, then visit what it holds in turn."""

    __slots__ = ("act", "is_ledger_entry", "is_snapshot", "signer", "where")

    def __init__(
        self,
        act: Mapping[str, Any],
        where: str,
        signer: str,
        *,
        is_snapshot: bool,
        is_ledger_entry: bool = False,
    ) -> None:
        self.act = act
        self.where = where
        self.signer = signer
        self.is_snapshot = is_snapshot
        self.is_ledger_entry = is_ledger_entry

    def expand(self, found: list[EmbeddedAct]) -> list[_Step]:
        act = self.act
        author = author_of(
            act, "payloadSnapshot" if self.is_snapshot else self.where
        )
        another = normalise_actor_id(author) != normalise_actor_id(self.signer)
        found.append(
            EmbeddedAct(
                act,
                self.where,
                author,
                is_snapshot=self.is_snapshot,
                proof_required=self.is_snapshot or another,
            )
        )
        return [
            _Children(
                act,
                self.where,
                author if "proof" in act else self.signer,
                is_ledger_entry=self.is_ledger_entry,
            )
        ]


class _SignedObject:
    """Record the embedded object carrying a *proof*, then visit it in turn.

    Its signer is the actor its proof's key names (:func:`proof_signer`),
    who must be the author it names, if it names one (:func:`named_author`).
    Below it, that signer vouches for every unsigned level.
    """

    __slots__ = ("is_ledger_entry", "obj", "signer", "where")

    def __init__(
        self,
        obj: Mapping[str, Any],
        where: str,
        signer: str,
        *,
        is_ledger_entry: bool,
    ) -> None:
        self.obj = obj
        self.where = where
        self.signer = signer
        self.is_ledger_entry = is_ledger_entry

    def expand(self, found: list[EmbeddedAct]) -> list[_Step]:
        obj = self.obj
        author = proof_signer(obj)
        named = named_author(obj)
        if named is not None and not _same_actor(named, author):
            raise VultronProofInvalidError(
                f"the object embedded at {self.where} ({obj.get('id')!r})"
                f" names {named!r} as its author but is signed by"
                f" {author!r}, so the whole delivery is refused (SIG-03-006)"
            )
        found.append(
            EmbeddedAct(
                obj,
                self.where,
                author,
                is_snapshot=False,
                proof_required=not _same_actor(author, self.signer),
                is_object=True,
            )
        )
        return [
            _Children(
                obj, self.where, author, is_ledger_entry=self.is_ledger_entry
            )
        ]


#: One step of the walk: each one records what it finds and returns the
#: steps that visit what it holds, in order.
_Step = _Children | _Value | _Record | _SignedObject


def own_objects(
    document: Mapping[str, Any], owner_id: str
) -> list[dict[str, Any]]:
    """The objects in *document* its author *owner_id* signs as their author.

    The sender's side of :func:`embedded_acts` (SIG-01-005): every object
    at the activity's own level that is not already signed, read in
    document order.  The activity's own level is its content and that of
    any unsigned act of the same actor it embeds.  Not signed:

    - an object that already carries a proof, or anything inside one: its
      bytes are its signer's (SIG-01-004);
    - an act of another actor, or anything inside one;
    - an object of an :data:`AUTHORED_TYPES` type naming another author:
      it travels with that author's proof, or by id;
    - an actor profile, which is the sender's assertion, vouched for by the
      activity's proof (SIG-02-004);
    - a typed reference, which holds only an id and a type.

    An object it signs vouches for every unsigned object inside it, so the
    walk does not descend into one.  The objects returned are the JSON
    objects in *document* itself, for :func:`signing.sign_as_author` to sign
    in place.
    """
    found: list[dict[str, Any]] = []
    pending: list[Any] = [_content(document)]
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(reversed(value))
            continue
        if not isinstance(value, dict) or "proof" in value:
            continue
        if is_act(value):
            if _same_actor(author_of(value, "act"), owner_id):
                pending.append(_content(value))
            continue
        if _is_profile(value) or _is_reference(value):
            continue
        author = named_author(value)
        if author is not None and not _same_actor(author, owner_id):
            continue
        if "id" in value and "type" in value:
            found.append(value)
            continue
        pending.append(_content(value))
    return found


def _content(document: Mapping[str, Any]) -> list[Any]:
    """The values of *document*'s keys that can hold content."""
    return [value for key, value in document.items() if _is_content_key(key)]


__all__ = [
    "ACTOR_PROFILE_TYPES",
    "AUTHORED_TYPES",
    "LEDGER_ENTRY_TYPE",
    "EmbeddedAct",
    "acts_needing_a_proof",
    "author_of",
    "embedded_acts",
    "carried_at",
    "has_type",
    "is_act",
    "is_authored",
    "named_author",
    "names_an_actor",
    "signed_by_its_author",
    "own_objects",
    "proof_signer",
    "Slot",
    "signed_authored_objects",
    "spelled",
]
