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

"""Reading a received body's validation error into the refusal it names.

Pydantic reports a nested object's fault as a ``ValidationError`` whose
cause and position the sender cannot read as given.  These readers turn it
into the refusal the parse edge and the fetch edge give: a missing
``published`` at every position (CLP-15-011), and a typed reference in a
slot it cannot fill (MV-10-011).
"""

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from vultron.core.models._helpers import MissingClaimedTimeError
from vultron.wire.as2.errors import VultronParseMissingPublishedError
from vultron.wire.as2.typed_reference import as_TypedReference


def refuse_missing_claimed_time(
    exc: Exception, path: str, prefix: str = ""
) -> None:
    """Re-raise a nested object's missing ``published`` as that refusal.

    A received whole object must carry its author's time at any depth
    (CLP-15-011), and its class's inbound validator says so with
    :class:`MissingClaimedTimeError`.  Pydantic buries that cause in a
    ``ValidationError``; finding it here lets the sender read the same
    refusal CLP-15-008 gives a top-level activity, with the position of every
    untimed object.  The fetch edge reads a fetched body's the same way.  Any
    other fault in the same error is named too, so the sender learns of every
    violation at once (EH-07-001).  Returns when *exc* holds no such cause,
    leaving the caller's schema-fault refusal to run.

    Args:
        exc: The exception validation raised.
        path: Dotted position of the object that was being validated, or
            ``""`` for the activity itself.
        prefix: Leading text naming the activity, as the parser gives it.

    Raises:
        VultronParseMissingPublishedError: When *exc* carries the cause.
    """
    if not isinstance(exc, ValidationError):
        return
    missing: list[str] = []
    rule = ""
    others: list[str] = []
    for error in exc.errors():
        where = _join_location(path, error["loc"])
        cause = error.get("ctx", {}).get("error")
        if isinstance(cause, MissingClaimedTimeError):
            missing.append(where)
            rule = str(cause)
        elif not _is_union_alternative(error):
            others.append(f"{where or 'the activity'}: {error['msg']}")
    if not missing:
        return
    # Each union member a value failed reports the same position; name it once.
    named = [repr(where) for where in dict.fromkeys(missing) if where]
    location = f" at {', '.join(named)}" if named else ""
    also = f"; also refused: {'; '.join(others)}" if others else ""
    raise VultronParseMissingPublishedError(
        f"{prefix}Missing 'published'{location}: {rule}{also}"
    ) from exc


def reference_hint(exc: Exception, path: str) -> str:
    """A lead naming each slot a typed reference cannot fill, or ``""``.

    A typed reference names an object and is never the object (MV-10-011), so
    a slot that admits only a whole object refuses it, and a slot that admits
    only a URI wants the reference's ``id``.  Pydantic says only that the
    value is not the slot's type; this says why.
    """
    if not isinstance(exc, ValidationError):
        return ""
    whole: set[str] = set()
    uri: set[str] = set()
    for error in exc.errors():
        if not isinstance(error.get("input"), as_TypedReference):
            continue
        slot = _join_location(path, error["loc"])
        (uri if error["type"] == "string_type" else whole).add(slot)
    leads = []
    if whole:
        leads.append(
            f"a typed reference at {_slots(whole)} names an object, but the"
            " slot needs the whole object (MV-10-011); "
        )
    if uri:
        leads.append(
            f"a typed reference at {_slots(uri)} names an object, but the"
            " slot takes only a URI: send the reference's 'id' (MV-10-011); "
        )
    return "".join(leads)


def _slots(slots: set[str]) -> str:
    """*slots* as a sorted, quoted, comma-separated list."""
    return ", ".join(repr(slot) for slot in sorted(slots))


def _is_union_alternative(error: ErrorDetails) -> bool:
    """Whether *error* only says a value is not one member of a union.

    Pydantic reports each union member a value failed, so a status in a
    ``CaseStatus | str`` slot also fails as "not a valid string".  Such an
    error ends on the member's schema tag; it restates the real fault rather
    than adding one.
    """
    loc = error["loc"]
    return (
        error["type"].endswith("_type")
        and bool(loc)
        and isinstance(loc[-1], str)
        and ("[" in loc[-1] or "(" in loc[-1])
    )


def _join_location(path: str, loc: tuple[int | str, ...]) -> str:
    """*path* extended by a pydantic error ``loc``, in the parser's dotted form.

    An index becomes ``[n]``.  A step holding ``[`` or ``(`` is a schema tag
    pydantic adds for a validator-wrapped member (``function-after[...]``),
    not a position in the body, so it is left out.
    """
    where = path
    for step in loc:
        if isinstance(step, int):
            where += f"[{step}]"
        elif "[" not in step and "(" not in step:
            where = f"{where}.{step}" if where else step
    return where


__all__ = ["reference_hint", "refuse_missing_claimed_time"]
