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

"""Check that "emit EK" is discharged by the commit, with no EK message.

The EMB requirements say a receiver "emits EK" for an embargo activity.  The
CASE_MANAGER's commit of the received activity, fanned out as
``Add(CaseLedgerEntry)``, is that acknowledgement, and no EK message exists
(EP-09-009, MSM-02-009).  So the checks here read what the receiver queued:
the ledger ``Add`` of the received activity's entry, the relays and
announcements the test names explicitly, and nothing else.
"""

from collections import Counter
from collections.abc import Collection, Mapping

from test.support.ledger import ledger_entries
from vultron.core.models._helpers import _as_id
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.ports.datalayer import DataLayer
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add


def queued_since(
    dl: DataLayer, before: Collection[str] = ()
) -> list[as_Activity]:
    """The activities *dl*'s outbox holds that are not in *before*."""
    queued = []
    for activity_id in dl.outbox_list():
        if activity_id in before:
            continue
        activity = dl.read(activity_id)
        assert isinstance(activity, as_Activity), activity_id
        queued.append(activity)
    return queued


def _announced_entry_id(dl: DataLayer, activity: as_Activity) -> str | None:
    """The ledger entry *activity* adds, or ``None`` if it adds no entry."""
    if not isinstance(activity, as_Add) or activity.object_ is None:
        return None
    object_id = _as_id(activity.object_)
    if object_id is not None and isinstance(
        dl.read(object_id), CaseLedgerEntry
    ):
        return object_id
    return None


def assert_ek_discharged_by_commit(
    dl: DataLayer,
    case_id: str,
    received_id: str,
    *,
    before: Collection[str] = (),
    also_queued: Mapping[str, int] | None = None,
) -> CaseLedgerEntry:
    """*received_id* is committed once and announced; no ack is queued.

    *dl* is the CASE_MANAGER's store and *before* its outbox before the
    delivery.  Every activity queued since is an ``Add`` of a ledger entry,
    or one of *also_queued*: the relays and announcements the act sends to
    the other participants, named by the caller with how many of each
    type.  An extra activity of a named type fails the check as surely as
    one of an unnamed type, so an acknowledgement cannot hide among them.
    Returns the committed entry.
    """
    committed = [
        entry
        for entry in ledger_entries(dl, case_id)
        if entry.log_object_id == received_id
    ]
    assert len(committed) == 1, "the received activity is committed once"
    queued = queued_since(dl, before)
    announced = {_announced_entry_id(dl, a) for a in queued} - {None}
    assert committed[0].id_ in announced, "its ledger entry is announced"
    others = [
        (a.type_, a.to) for a in queued if _announced_entry_id(dl, a) is None
    ]
    assert Counter(type_ for type_, _to in others) == Counter(
        also_queued or {}
    ), f"no acknowledgement message is queued, but {others} were"
    return committed[0]


def assert_nothing_queued(dl: DataLayer, before: Collection[str] = ()) -> None:
    """A participant's store queued nothing since *before*: a replica that
    copies the ledger entry sends no acknowledgement of it."""
    queued = [(a.type_, a.to) for a in queued_since(dl, before)]
    assert queued == [], f"no acknowledgement message is queued: {queued}"
