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

"""Load a received activity from the body the receiver archived (ADR-0149).

A receiver holds a received activity as the body that arrived, as the parser
sealed it, and nothing derived from it (CLP-10-036, VM-08-002): one
``ReceivedActivityRecord``, recorded by intake (and archived once applied or
skipped) or still held while the inbox waits on its case, keyed by the receiver
(DL-06-006).  Every reader loads that body, through one of two loads:

- :func:`load_received_view` is core's.  It runs the body through what the
  inbox ran at delivery: the parse, the staged rebuild that resolves its
  references, and the semantic extraction.  Core gets the extracted activity
  as a read-only view (``ReceivedActivityView``), through
  the ``ReceivedActivityLoader`` port.
- :func:`read_received_as_received` and :func:`read_held_as_received` are the
  reply seam's (DL-06-004).  They parse the body and return the parsed AS2
  activity, sealed with that body as its received evidence, so a reply
  embeds the activity as its sender sent it, its author's proof included
  (``as_answered``, SIG-01-004).  An activity this actor sent is parsed the
  same way from the body its outbox sealed, its own proof included, so it
  too is embedded exactly as it went out.

Nothing here writes: the staged rebuild happens in a throwaway store, as at
delivery, and the archive is left as it was.
"""

from typing import cast

from vultron.adapters.inbox_staging import (
    InlineObjectStaging,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.received_activity_view import ReceivedActivityView
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.services.received_activity import (
    held_received_record,
    sealed_body_of,
)
from vultron.errors import VultronNotFoundError
from vultron.semantic_registry import extract_received_activity
from vultron.wire.as2.parser import parse_received_body
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

__all__ = [
    "load_received_view",
    "read_held_as_received",
    "read_received_as_received",
]


def _parsed(dl: CasePersistence, activity_id: str) -> as_Activity | None:
    """The held received *activity_id* as its body parses, if held."""
    record = held_received_record(dl, activity_id)
    if record is None or record.is_receipt_stub:
        # A receipt stub is all a refusal left, and it keeps no body to
        # parse: this receiver holds no such activity any more (CLP-10-018).
        return None
    return parse_received_body(sealed_body_of(record))


def load_received_view(
    dl: CasePersistence, activity_id: str
) -> ReceivedActivityView | None:
    """Core's read-only view of the received *activity_id*, or ``None``.

    The held body is parsed, rebuilt with its inline objects staged in a
    throwaway store that reads through to *dl*, and extracted, as the inbox
    did at delivery (ADR-0149).  The view is built fresh on every call, so
    nothing a reader does to one reaches the next.
    """
    record = held_received_record(dl, activity_id)
    if record is None or record.is_receipt_stub:
        return None
    staging = InlineObjectStaging(cast(DataLayer, dl))
    parsed = parse_received_body(sealed_body_of(record))
    routed = staging.rehydrate_parsed(parsed) or parsed
    return ReceivedActivityView(extract_received_activity(routed))


def read_received_as_received(
    dl: CasePersistence, activity_id: str, resource_type: str = "Activity"
) -> as_Activity:
    """The received *activity_id*, parsed from the body this receiver holds.

    For a reply that answers an activity the actor received (DL-06-004).

    Raises:
        VultronNotFoundError: When this store holds no such activity.
    """
    parsed = _parsed(dl, activity_id)
    if parsed is None:
        raise VultronNotFoundError(resource_type, activity_id)
    return parsed


def read_held_as_received(
    dl: CasePersistence, activity_id: str, resource_type: str = "Activity"
) -> as_Activity | PersistableModel:
    """The activity *activity_id* as this actor holds it, received or sent.

    A received activity is parsed from its body
    (:func:`read_received_as_received`).  An activity this actor sent is
    parsed from the body its outbox sealed, so it carries that body, its own
    proof included, as its evidence, and a reply embeds it exactly as it was
    sent (SIG-01-004), never a dump of the stored record.  Anything else is
    read under its own id (DL-06-006): a record this actor holds that no
    outbox sealed.

    Raises:
        VultronNotFoundError: When this store holds no such activity.
        VultronParseError: When a held body no longer parses.  A body the
            outbox sealed is the one its receivers parse, so this is a
            defect in this actor's own store, raised rather than answered
            with the stored record in its place.
    """
    parsed = _parsed(dl, activity_id)
    if parsed is not None:
        return parsed
    sealed = read_sealed_body(dl, activity_id)
    if sealed is not None:
        return parse_received_body(sealed.body)
    held = dl.read(activity_id)
    if held is None:
        raise VultronNotFoundError(resource_type, activity_id)
    return held
