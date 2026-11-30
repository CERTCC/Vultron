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

"""The inbox's proof verification stage (SIG-03).

A delivery is verified on its decoded body, after the JSON-shape check and
before ``parse_activity`` (SIG-03-003): nothing of a forged body reaches
expansion, validation or hydration.  The body is decoded with
:func:`vultron.wire.as2.signing.load_json`, so the verifier reads the same
value the sender signed: a duplicate key is refused, not resolved one way here
and another way by a parser.

:class:`ProfileKeyProofVerifier` implements
:class:`~vultron.core.ports.proof_verification.ProofVerificationPort`.  It
checks the activity's proof against the key its ``actor`` publishes
(SIG-05-005: the actor is the signer), resolved from that actor's profile
(SIG-02-001).  It checks the proof of every act the activity embeds, at
any depth, by the key of that act's own ``actor``, and refuses the whole
delivery when one fails or when an embedded act of another actor carries
none (:func:`embedded_acts`, SIG-03-006): an embedded act travels exactly as
its author sent it (SIG-01-004, ADR-0222).  An ``Add(CaseLedgerEntry)``'s
``payloadSnapshot`` is such an act, and needs its own proof whoever wrote it
(SIG-04-002).  The proofs are read from the body as received: the parser
sets ``proof`` aside, so no parsed copy carries one.

No key is derived from a seed here (SIG-05-002).
"""

import logging
from collections.abc import Mapping
from typing import Any

from starlette.concurrency import run_in_threadpool

from vultron.core.models.verified_proof import VerifiedProof
from vultron.core.ports.actor_profile_fetch import ActorProfileFetchPort
from vultron.core.services.verification_key import (
    key_owner_id,
    resolve_verification_key,
)
from vultron.errors import (
    VultronProofVerificationError,
    VultronVerificationKeyError,
)
from vultron.primitives import normalise_actor_id
from vultron.wire.as2 import signing
from vultron.wire.as2.errors import (
    VultronMultikeyError,
    VultronProofInvalidError,
    VultronRefusedJsonError,
    VultronUnsignableJsonError,
)
from vultron.wire.as2.unknown_keys import normalise

logger = logging.getLogger(__name__)

#: The ``type`` of an inline ledger entry an ``Add`` relays.
_LEDGER_ENTRY_TYPE = "CaseLedgerEntry"


def decode_inbox_body(raw: bytes) -> dict[str, Any]:
    """The JSON object a delivery's *raw* body holds.

    Raises:
        VultronJsonSyntaxError: *raw* is not JSON by RFC 8259's grammar
            (:func:`signing.load_json`).
        VultronRefusedJsonError: *raw* is JSON the receiver refuses: a kind
            :func:`signing.load_json` refuses, or a value that is not an
            object, since an activity is one.
    """
    body = signing.load_json(raw)
    if not isinstance(body, dict):
        raise VultronRefusedJsonError(
            f"an activity is a JSON object, not a JSON {_json_kind(body)}"
        )
    return body


def _json_kind(value: Any) -> str:
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    if isinstance(value, bool):
        return "boolean"
    if value is None:
        return "null"
    return "number"


def _author(document: Mapping[str, Any], what: str) -> str:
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


def _spelled(document: Mapping[str, Any], name: str) -> list[Any]:
    """Every value *document* holds under a spelling of the field *name*.

    The parser reads a field by its alias and by its field name (CS-14-001),
    such as ``object`` and ``object_``, or ``payloadSnapshot`` and
    ``payload_snapshot``, and refuses other near misses (MV-11-002).  So the
    stage reads every key that normalises to *name*, as the near-miss test
    does: a check that read only the alias could be stepped around by the
    field name the parser accepts in its place.
    """
    target = normalise(name)
    return [
        value for key, value in document.items() if normalise(key) == target
    ]


def _has_type(document: Mapping[str, Any], type_name: str) -> bool:
    return type_name in _spelled(document, "type")


def _names_an_actor(document: Mapping[str, Any]) -> bool:
    """Whether *document* is an act: an object naming an ``actor``.

    Only an activity names an ``actor`` (SIG-05-005), under any spelling the
    parser accepts.
    """
    return bool(_spelled(document, "actor"))


class EmbeddedAct:
    """An act a received body embeds, where it sits and whether it needs a proof.

    Attributes:
        act: The embedded act as received, its ``proof`` included if any.
        where: Its path in the body, such as ``object`` or
            ``object.payloadSnapshot``, to name it in a refusal.
        signer: The actor whose proof covers the object that embeds it: the
            activity's ``actor``, or the nearest enclosing act's when that
            act carries its own proof.
        is_snapshot: The act is an ``Add(CaseLedgerEntry)``'s
            ``payloadSnapshot``, which needs its own proof whoever wrote it
            (SIG-04-002).
        proof_required: The act must carry its own proof: it is another
            actor's act than *signer* (SIG-01-004), or a snapshot.
    """

    __slots__ = ("act", "is_snapshot", "proof_required", "signer", "where")

    def __init__(
        self,
        act: Mapping[str, Any],
        where: str,
        signer: str,
        *,
        is_snapshot: bool,
        another_actors: bool,
    ) -> None:
        self.act = act
        self.where = where
        self.signer = signer
        self.is_snapshot = is_snapshot
        self.proof_required = is_snapshot or another_actors

    @property
    def described(self) -> str:
        """How a refusal names this act: by its place and its id."""
        if self.is_snapshot:
            return "the ledger entry's payloadSnapshot"
        return f"the act embedded at {self.where} ({self.act.get('id')!r})"


def embedded_acts(
    document: Mapping[str, Any], signer: str
) -> list[EmbeddedAct]:
    """Every act *document* embeds, at any depth, outermost first.

    An embedded act is a nested JSON object naming an ``actor``.  One of
    another actor than its enclosing *signer* must carry its author's
    proof, since it travels exactly as its author sent it (SIG-01-004), and
    so must an ``Add(CaseLedgerEntry)``'s ``payloadSnapshot`` whoever wrote
    it (SIG-04-002).  An act of the same actor without a proof of its own is
    covered by the enclosing proof (SIG-01-003).  Below an act that carries
    a proof, that act's author is the signer.  A bare id is not an embedded
    act: the receiver resolves it from what it holds or fetches.  Every key
    is walked, so no spelling the parser accepts steps around the check.

    Raises:
        VultronProofInvalidError: An embedded act names no actor, or a ledger
            entry's ``payloadSnapshot`` is not a JSON object, so no author's
            proof on it can be read.
    """
    found: list[EmbeddedAct] = []
    _visit_children(
        document, "", signer, found, is_add=_has_type(document, "Add")
    )
    return found


def _visit_children(
    node: Mapping[str, Any],
    where: str,
    signer: str,
    found: list[EmbeddedAct],
    *,
    is_add: bool = False,
    is_ledger_entry_of_add: bool = False,
) -> None:
    """Visit every content value of the JSON object *node*."""
    for key, value in node.items():
        name = normalise(key)
        if name in _NOT_CONTENT:
            continue
        path = f"{where}.{key}" if where else key
        if is_ledger_entry_of_add and name == _SNAPSHOT:
            if not isinstance(value, Mapping):
                raise VultronProofInvalidError(
                    "the ledger entry's payloadSnapshot is not a JSON"
                    " object, so its author's proof cannot be read"
                    " (SIG-04-002)"
                )
            _record(value, path, signer, found, is_snapshot=True)
            continue
        entry_of_add = (
            is_add
            and name == _OBJECT
            and isinstance(value, Mapping)
            and _has_type(value, _LEDGER_ENTRY_TYPE)
        )
        _visit(value, path, signer, found, is_ledger_entry_of_add=entry_of_add)


def _visit(
    value: Any,
    where: str,
    signer: str,
    found: list[EmbeddedAct],
    *,
    is_ledger_entry_of_add: bool = False,
) -> None:
    """Record *value* if it is an embedded act, and visit what it holds."""
    if isinstance(value, list):
        for item in value:
            _visit(item, where, signer, found)
    elif isinstance(value, Mapping):
        if _names_an_actor(value):
            _record(value, where, signer, found, is_snapshot=False)
        else:
            _visit_children(
                value,
                where,
                signer,
                found,
                is_ledger_entry_of_add=is_ledger_entry_of_add,
            )


def _record(
    act: Mapping[str, Any],
    where: str,
    signer: str,
    found: list[EmbeddedAct],
    *,
    is_snapshot: bool,
) -> None:
    """Record the embedded *act*, then visit what it holds in turn."""
    author = _author(act, "payloadSnapshot" if is_snapshot else where)
    found.append(
        EmbeddedAct(
            act,
            where,
            signer,
            is_snapshot=is_snapshot,
            another_actors=(
                normalise_actor_id(author) != normalise_actor_id(signer)
            ),
        )
    )
    _visit_children(
        act,
        where,
        author if "proof" in act else signer,
        found,
        is_add=_has_type(act, "Add"),
    )


#: Keys that hold no content an embedded act could sit in.
_NOT_CONTENT = frozenset({normalise("proof"), normalise("@context")})
_SNAPSHOT = normalise("payloadSnapshot")
_OBJECT = normalise("object")


class ProfileKeyProofVerifier:
    """Verify a received body by keys fetched from its authors' profiles.

    Args:
        fetcher: Fetches each author's profile from its own URL; no stored
            copy is read (SIG-02-003).
        receiver_id: The receiving actor, named on a fetch.
    """

    def __init__(
        self,
        fetcher: ActorProfileFetchPort,
        receiver_id: str,
    ) -> None:
        self._fetcher = fetcher
        self._receiver_id = receiver_id

    async def verify(
        self, document: Mapping[str, Any]
    ) -> tuple[VerifiedProof, ...]:
        """Return what verified when *document*'s proofs do; raise if not.

        The activity's proof is checked against its ``actor``'s key.  So is
        the proof of every act it embeds, at any depth, against the key of
        that act's own ``actor`` (:func:`embedded_acts`): an embedded act
        travels exactly as its author sent it, proof included (SIG-01-004,
        SIG-03-006).  An embedded act of another actor than the one whose
        proof covers it must carry its own proof, and so must an
        ``Add(CaseLedgerEntry)``'s ``payloadSnapshot``: the CASE_MANAGER's
        for a native entry, the author's for a relayed act (SIG-04-002).
        An embedded act naming no actor is refused.  Every key is walked, so
        the check covers every spelling the parser accepts.

        Returns one :class:`VerifiedProof` per proof checked, the
        activity's first, then each embedded act's, outermost first, naming
        the key each verified against as fetched, for the delivery's
        archived record (SIG-03-004).

        Raises:
            VultronProofVerificationError: A proof is missing or does not
                verify, or its key cannot be read.  An embedded act's
                refusal names where it sits, its id and its author.
            VultronRefusedJsonError: A proof covers a value that cannot be
                canonicalized, such as an integer outside ±(2^53 - 1).
        """
        author = _author(document, "activity")
        verified = [await self._verify_as(document, author)]
        for embedded in embedded_acts(document, author):
            proof = await self._verify_embedded(embedded)
            if proof is not None:
                verified.append(proof)
        return tuple(verified)

    async def _verify_embedded(
        self, embedded: EmbeddedAct
    ) -> VerifiedProof | None:
        """Verify an embedded act's proof by its own ``actor``'s key.

        Every activity names its signer (SIG-05-005), so one check covers
        each embedded act: a relayed participant's act names that author
        and is checked by the author's key, a native ledger entry's
        snapshot names the CASE_MANAGER and is checked by its key
        (SIG-04-002).  An act of the actor whose proof already covers it,
        carrying no proof of its own, needs none and returns ``None``.
        """
        if "proof" not in embedded.act and not embedded.proof_required:
            return None
        act_author = signing.author_of(embedded.act)
        try:
            return await self._verify_as(embedded.act, act_author)
        except VultronProofVerificationError as exc:
            rule = "SIG-04-002" if embedded.is_snapshot else "SIG-03-006"
            raise VultronProofVerificationError(
                f"{embedded.described} is not verified as written by its"
                f" actor {act_author!r}, so the whole delivery is refused"
                f" ({rule}): {exc}"
            ) from exc

    async def _verify_as(
        self, document: Mapping[str, Any], author: str
    ) -> VerifiedProof:
        """Verify *document*'s proof by *author*'s published key.

        Returns the proof's author, its key id and the key as fetched.
        """
        method = signing.proof_verification_method(document)
        key = await resolve_verification_key(
            method,
            author_id=author,
            fetcher=self._fetcher,
            requester_id=self._receiver_id,
        )
        try:
            # Canonicalizing and checking a large body is CPU work: off the
            # event loop, so the server keeps answering (IE-06-002).
            await run_in_threadpool(
                signing.verify, document, key.public_key_multibase
            )
        except VultronMultikeyError as exc:
            # The author published a key no proof can be checked against:
            # the key cannot be read, as when no profile lists it.
            raise VultronVerificationKeyError(
                f"key {method!r} in the profile of {key_owner_id(method)!r}"
                " is not an Ed25519 Multikey, so the proof cannot be checked"
                " (SIG-02-001)"
            ) from exc
        logger.debug(
            "Verified the proof of %s by %s for actor_id=%s",
            document.get("id"),
            author,
            self._receiver_id,
        )
        return VerifiedProof(
            author_id=normalise_actor_id(author),
            verification_method=method,
            public_key_multibase=key.public_key_multibase,
        )


__all__ = ["ProfileKeyProofVerifier", "decode_inbox_body"]
