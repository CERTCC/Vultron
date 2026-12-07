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
(SIG-02-001).  It checks the proof of every act and object the activity
embeds, at any depth, by the key of its own signer, and refuses the whole
delivery when one fails or when an embedded act or object of another actor
carries none (:func:`embedded_acts`, SIG-03-006): an embedded act or object
travels exactly as its author sent it (SIG-01-004, ADR-0222).  An
``Add(CaseLedgerEntry)``'s ``payloadSnapshot`` is such an act, and needs its
own proof whoever wrote it (SIG-04-002).  The proofs are read from the body
as received: the parser sets ``proof`` aside, so no parsed copy carries one.

No key is derived from a seed here (SIG-05-002).
"""

import logging
from collections.abc import Mapping
from typing import Any

from starlette.concurrency import run_in_threadpool

from vultron.core.models.multikey import Multikey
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
from vultron.wire.as2.embedded_acts import (
    EmbeddedAct,
    author_of,
    embedded_acts,
)
from vultron.wire.as2.errors import (
    VultronMultikeyError,
    VultronRefusedJsonError,
)

logger = logging.getLogger(__name__)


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


def _json_kind(value: object) -> str:
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    if isinstance(value, bool):
        return "boolean"
    if value is None:
        return "null"
    return "number"


#: The keys one delivery's verification fetched, by author and key id.
_KeyMemo = dict[tuple[str, str], Multikey]

#: The most embedded proofs one delivery may ask a receiver to check, and
#: the most distinct authors whose keys it may make the receiver fetch
#: (SIG-03-006).  A reply, a relay or a ledger entry embeds a handful; the
#: caps keep one delivery from making the receiver fetch and verify without
#: bound.
MAX_EMBEDDED_PROOFS = 64
MAX_PROOF_AUTHORS = 16


def _refuse_beyond_the_caps(author: str, to_check: list[EmbeddedAct]) -> None:
    """Refuse a delivery past either cap, before any key is fetched.

    Raises:
        VultronProofVerificationError: The delivery embeds more acts and
            objects to verify than :data:`MAX_EMBEDDED_PROOFS`, or names more distinct
            authors than :data:`MAX_PROOF_AUTHORS`.
    """
    if len(to_check) > MAX_EMBEDDED_PROOFS:
        raise VultronProofVerificationError(
            f"the activity embeds {len(to_check)} acts and objects whose"
            " proofs must be"
            f" verified, more than the {MAX_EMBEDDED_PROOFS} a delivery may"
            " carry, so the whole delivery is refused (SIG-03-006)"
        )
    authors = {normalise_actor_id(author)} | {
        normalise_actor_id(embedded.author) for embedded in to_check
    }
    if len(authors) > MAX_PROOF_AUTHORS:
        raise VultronProofVerificationError(
            f"the activity's proofs name {len(authors)} authors, more than"
            f" the {MAX_PROOF_AUTHORS} whose keys a delivery may make this"
            " receiver fetch, so the whole delivery is refused (SIG-03-006)"
        )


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
        the proof of every act and object it embeds, at any depth, against
        the key of its own signer: an act's ``actor``, an object's proof's
        key, which must be the author a report, note or case proposal names
        (:func:`embedded_acts`).  An embedded act or object travels exactly
        as its author signed it, proof included (SIG-01-004, SIG-03-006).
        An embedded act or object of another actor than the one whose proof
        covers it must carry its own proof, and so must an
        ``Add(CaseLedgerEntry)``'s ``payloadSnapshot``: the CASE_MANAGER's
        for a native entry, the author's for a relayed act (SIG-04-002).
        An embedded act naming no actor is refused.  Every key is walked, so
        the check covers every spelling the parser accepts.

        Returns one :class:`VerifiedProof` per proof checked, the
        activity's first, then each embedded act's or object's, outermost
        first, naming the key each verified against as fetched, for the
        delivery's archived record (SIG-03-004).

        Raises:
            VultronProofVerificationError: A proof is missing or does not
                verify, or its key cannot be read.  An embedded act's
                refusal names where it sits, its id and its author.
            VultronRefusedJsonError: A proof covers a value that cannot be
                canonicalized, such as an integer outside ±(2^53 - 1).
        """
        author = author_of(document, "activity")
        to_check = [
            embedded
            for embedded in embedded_acts(document)
            if embedded.carries_proof or embedded.proof_required
        ]
        _refuse_beyond_the_caps(author, to_check)
        # One fetch per key in a delivery: an author whose acts are embedded
        # several times is fetched once (SIG-02-003 allows a fetch's copy).
        keys: _KeyMemo = {}
        verified = [await self._verify_as(document, author, keys)]
        # A list, not a generator: an await inside a generator expression
        # makes it an async generator, which extend() cannot consume.
        verified.extend(
            [
                await self._verify_embedded(embedded, keys)
                for embedded in to_check
            ]
        )
        return tuple(verified)

    async def _verify_embedded(
        self, embedded: EmbeddedAct, keys: _KeyMemo
    ) -> VerifiedProof:
        """Verify an embedded act's or object's proof by its author's key.

        Every activity names its signer (SIG-05-005), and an object's proof
        names its signer's key, which must be the author the object names
        (:func:`embedded_acts`), so one check covers each: a relayed
        participant's act names that author and is checked by the author's
        key, a native ledger entry's snapshot names the CASE_MANAGER and is
        checked by its key (SIG-04-002).
        """
        act_author = embedded.author
        try:
            return await self._verify_as(embedded.act, act_author, keys)
        except VultronProofVerificationError as exc:
            rule = "SIG-04-002" if embedded.is_snapshot else "SIG-03-006"
            role = "author" if embedded.is_object else "actor"
            raise VultronProofVerificationError(
                f"{embedded.described} is not verified as written by its"
                f" {role} {act_author!r}, so the whole delivery is refused"
                f" ({rule}): {exc}"
            ) from exc

    async def _verify_as(
        self, document: Mapping[str, Any], author: str, keys: _KeyMemo
    ) -> VerifiedProof:
        """Verify *document*'s proof by *author*'s published key.

        *keys* holds the keys this delivery already fetched, by author and
        key id.  Returns the proof's author, its key id and the key as
        fetched.
        """
        method = signing.proof_verification_method(document)
        memo = (normalise_actor_id(author), method)
        key = keys.get(memo)
        if key is None:
            key = await resolve_verification_key(
                method,
                author_id=author,
                fetcher=self._fetcher,
                requester_id=self._receiver_id,
            )
            keys[memo] = key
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
