"""Shared helper utilities for use-case implementations.

Module-level helpers used across multiple use-case modules.
All helpers are private to the use-cases package (prefix ``_``).
"""

import hashlib
import logging

from vultron.core.models.case import VulnerabilityCase
from vultron.core.participants.authority import (  # noqa: F401  (re-export)
    case_manager_address as _find_case_actor_id,
    resolve_case_manager_id,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.case_persistence import CasePersistence
from vultron.errors import VultronNotFoundError

logger = logging.getLogger(__name__)

# The receiving-actor resolver lives in ``core/services`` so the received-tree
# runner in ``core/behaviors`` shares it (BTND-04-003).  Re-exported here.
# The held-activity readers live in ``core/services`` so BT nodes may use them
# too (BTND-04-003).  Re-exported here for every existing importer.
# The participant readers live in ``core/services`` so the trigger lookup
# nodes share them (BTND-04-003).  Re-exported here for every importer.
from vultron.core.services.participant_rm_state import (  # noqa: E402,F401
    current_participant_rm_state,
    resolve_case_participant_id_for_actor,
)
from vultron.core.services.received_activity import (  # noqa: E402,F401
    holds_activity,
    holds_received_activity,
    read_held_activity,
    read_received_activity,
)
from vultron.core.services.receiving_actor import (  # noqa: E402,F401
    resolve_receiving_actor_id,
)


def resolve_case(case_id: str, dl: CasePersistence) -> VulnerabilityCase:
    """Resolve a VulnerabilityCase by ID; raise domain error if absent or wrong
    type.

    This neutral helper is importable from any layer without triggering the
    ``triggers`` package ``__init__`` (which would cause circular imports when
    called from the BT nodes layer).
    """
    case_raw = dl.read_case(case_id)
    if case_raw is None:
        raise VultronNotFoundError("VulnerabilityCase", case_id)
    return case_raw


def _log_label(uri: str) -> str:
    """Return a deterministic redacted label for IDs used in log messages.

    Do not log raw actor/activity identifiers (or URI segments) because they
    may be sensitive.  Instead, emit a short non-reversible hash token that
    still allows correlation across log lines.
    """
    digest = hashlib.sha256(uri.encode("utf-8")).hexdigest()[:12]
    return f"id:{digest}"


def outbox_ids(actor_id: str, dl: CaseOutboxPersistence) -> set[str]:
    """Return the set of string activity IDs in the actor's outbox queue.

    *actor_id* is retained for call-site readability and logging symmetry only;
    *dl* is already that actor's store, so it does not select the queue.  The
    former ``hasattr(dl, "outbox_list_for_actor")`` branch is gone: both arms
    now resolve to the same call (ADR-0073).

    Args:
        actor_id: The actor whose outbox is being queried. Not used to select
            the queue — *dl* determines that.
        dl: That actor's DataLayer.

    Returns:
        Set of activity IDs queued for delivery.
    """
    del actor_id  # documented above: *dl* selects the queue
    return set(dl.outbox_list())


def add_activity_to_outbox(
    actor_id: str, activity_id: str, dl: CaseOutboxPersistence
) -> bool:
    """Append an activity ID to an actor's outbox and queue it for delivery.

    An id already pending is not queued again (OX-06-002, ADR-0119).

    Appends to *dl*'s own outbox.  This previously used
    ``record_outbox_item(actor_id, …)`` to enqueue against *actor_id*
    explicitly, bypassing any actor-scope on *dl* — necessary when *dl* could
    be a shared, unscoped instance.  Under ADR-0073 it cannot be.

    Args:
        actor_id: The actor whose outbox receives the activity. Used only for
            the debug log; *dl* determines the queue.
        activity_id: The ID of the activity to queue for delivery.
        dl: The DataLayer to use for persistence.

    Returns:
        ``True`` when the activity was queued, ``False`` when it was already
        pending.
    """
    queued = dl.outbox_append(activity_id)
    logger.debug(
        "%s activity '%s' in delivery queue for actor '%s'",
        "Queued" if queued else "Already pending:",
        _log_label(activity_id),
        _log_label(actor_id),
    )
    return queued
