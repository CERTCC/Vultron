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

"""Find the acts a JSON activity embeds, and which of them need a proof.

An activity that embeds another act carries it exactly as its author sent it,
the author's ``proof`` included, or names it by id only (SIG-01-004,
ADR-0222).  :func:`embedded_acts` is the one walk over a body that finds those
acts.  The inbox's verification stage verifies each one's proof
(``ProfileKeyProofVerifier``, SIG-03-006), the docs example renderer signs
each one as its author would, and the tests that hold a sealed body to the
rule read it.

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
_SNAPSHOT = normalise("payloadSnapshot")
_OBJECT = normalise("object")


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


class EmbeddedAct:
    """An act a body embeds: where it sits, and whether it needs a proof.

    Attributes:
        act: The embedded act as it appears in the body, its ``proof``
            included if it has one.
        where: Its path in the body, such as ``object`` or
            ``object.payloadSnapshot``, to name it in a refusal.
        author: Its own ``actor``, whose key its proof is made with.
        is_snapshot: The act is an ``Add(CaseLedgerEntry)``'s
            ``payloadSnapshot``, which needs its own proof whoever wrote it
            (SIG-04-002).
        proof_required: The act must carry its own proof: another actor
            wrote it than the one whose proof covers the object embedding it
            (SIG-01-004), or it is a snapshot.
    """

    __slots__ = ("act", "author", "is_snapshot", "proof_required", "where")

    def __init__(
        self,
        act: Mapping[str, Any],
        where: str,
        author: str,
        *,
        is_snapshot: bool,
        proof_required: bool,
    ) -> None:
        self.act = act
        self.where = where
        self.author = author
        self.is_snapshot = is_snapshot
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
        return f"the act embedded at {self.where} ({self.act.get('id')!r})"


def embedded_acts(document: Mapping[str, Any]) -> list[EmbeddedAct]:
    """Every act the activity *document* embeds, at any depth, outermost first.

    An embedded act is a nested JSON object naming an ``actor``.  One that
    another actor wrote than the one whose proof covers it must carry its
    author's proof, since it travels exactly as its author sent it
    (SIG-01-004), and so must an ``Add(CaseLedgerEntry)``'s
    ``payloadSnapshot`` whoever wrote it (SIG-04-002).  An act of the same
    actor with no proof of its own is covered by the enclosing proof
    (SIG-01-003).  The outermost signer is *document*'s ``actor``; below an
    act that carries a proof, that act's author is the signer.  A bare id is
    not an embedded act: the receiver resolves it from what it holds or
    fetches.  Every key is walked, so no spelling the parser accepts steps
    around the walk.

    The walk keeps its own stack rather than recursing, so a body as deep as
    the decoder admits is walked whatever the caller's stack depth.

    Raises:
        VultronProofInvalidError: *document* or an embedded act names no
            actor, or a ledger entry's ``payloadSnapshot`` is not a JSON
            object, so no author's proof on it can be read.
    """
    found: list[EmbeddedAct] = []
    signer = author_of(document, "activity")
    pending: list[_Step] = [
        _Children(document, "", signer, is_add=has_type(document, "Add"))
    ]
    while pending:
        step = pending.pop()
        # Pushed in reverse, so the next step popped is the first in order:
        # the walk visits the body depth first, outermost act first.
        pending.extend(reversed(step.expand(found)))
    return found


def embedded_object(
    document: Mapping[str, Any], object_id: str
) -> Mapping[str, Any] | None:
    """The JSON object *document* embeds with the id *object_id*, if any.

    The object as it sits in the body, every key as its author wrote it:
    what an activity that embeds the object carries (SIG-01-004).  Read
    depth first, outermost match first, under every key but ``@context`` and
    ``proof``; *document* itself is not a match.  ``None`` when the body
    names the object by id only, or not at all.
    """
    wanted = normalise_actor_id(object_id)
    pending: list[Any] = [
        value
        for key, value in reversed(list(document.items()))
        if key not in _NOT_CONTENT
    ]
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(reversed(value))
            continue
        if not isinstance(value, Mapping):
            continue
        found = value.get("id")
        if isinstance(found, str) and normalise_actor_id(found) == wanted:
            return value
        pending.extend(
            item
            for key, item in reversed(list(value.items()))
            if key not in _NOT_CONTENT
        )
    return None


def without_proofs(value: Any) -> Any:
    """A copy of the JSON *value* with every ``proof`` it holds left out.

    A proof is not a field of any vocabulary class: the parser sets it aside
    (MV-11-003), so a body that embeds signed acts is validated without
    them, and its proofs stay in the JSON it travels as.
    """
    if isinstance(value, list):
        return [without_proofs(item) for item in value]
    if not isinstance(value, Mapping):
        return value
    return {
        key: without_proofs(item)
        for key, item in value.items()
        if normalise(key) != "proof"
    }


def acts_needing_a_proof(document: Mapping[str, Any]) -> Iterator[EmbeddedAct]:
    """The acts *document* embeds that must carry their own proof."""
    return (act for act in embedded_acts(document) if act.proof_required)


class _Children:
    """Visit every content value of the JSON object *node*.

    *is_add*: *node* is an ``Add``, so a ledger entry in its ``object``
    relays a snapshot.  *is_ledger_entry*: *node* is that entry.
    """

    __slots__ = ("is_add", "is_ledger_entry", "node", "signer", "where")

    def __init__(
        self,
        node: Mapping[str, Any],
        where: str,
        signer: str,
        *,
        is_add: bool = False,
        is_ledger_entry: bool = False,
    ) -> None:
        self.node = node
        self.where = where
        self.signer = signer
        self.is_add = is_add
        self.is_ledger_entry = is_ledger_entry

    def expand(self, found: list[EmbeddedAct]) -> list[_Step]:
        steps: list[_Step] = []
        for key, value in self.node.items():
            if key in _NOT_CONTENT or normalise(key) == "proof":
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
            steps.append(
                _Value(
                    value,
                    path,
                    self.signer,
                    in_add_object=self.is_add and name == _OBJECT,
                )
            )
        return steps


class _Value:
    """Record *value* if it is an embedded act, and visit what it holds.

    *in_add_object*: *value* is an ``Add``'s ``object``, or an item of it,
    so a ledger entry here relays a snapshot.
    """

    __slots__ = ("in_add_object", "signer", "value", "where")

    def __init__(
        self, value: Any, where: str, signer: str, *, in_add_object: bool
    ) -> None:
        self.value = value
        self.where = where
        self.signer = signer
        self.in_add_object = in_add_object

    def expand(self, found: list[EmbeddedAct]) -> list[_Step]:
        value = self.value
        if isinstance(value, list):
            return [
                _Value(
                    item,
                    self.where,
                    self.signer,
                    in_add_object=self.in_add_object,
                )
                for item in value
            ]
        if not isinstance(value, Mapping):
            return []
        is_ledger_entry = self.in_add_object and has_type(
            value, LEDGER_ENTRY_TYPE
        )
        if names_an_actor(value):
            return [
                _Record(
                    value,
                    self.where,
                    self.signer,
                    is_snapshot=False,
                    is_ledger_entry=is_ledger_entry,
                )
            ]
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
                is_add=has_type(act, "Add"),
                is_ledger_entry=self.is_ledger_entry,
            )
        ]


#: One step of the walk: each one records what it finds and returns the
#: steps that visit what it holds, in order.
_Step = _Children | _Value | _Record


__all__ = [
    "LEDGER_ENTRY_TYPE",
    "EmbeddedAct",
    "acts_needing_a_proof",
    "author_of",
    "embedded_acts",
    "embedded_object",
    "has_type",
    "names_an_actor",
    "spelled",
    "without_proofs",
]
