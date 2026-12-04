#!/usr/bin/env python
"""Vultron Actor Inbox Handler.

Dispatcher management, dispatch-prep helpers, and the processing-fault
emitter.  The production inbox loop, with its bounded retry and dead letter
(IE-06-004), is
:func:`~vultron.adapters.driving.fastapi.inbox_orchestration.run_inbox_pipeline`.
Port-factory wiring and pending-queue management are provided by the
focused submodules:

- :mod:`~vultron.adapters.driving.fastapi.inbox_port_factories` —
  port factory functions and semantics-set constants
- :mod:`~vultron.adapters.driving.fastapi.inbox_pending_queue` —
  pre-bootstrap pending case queue helpers
"""

#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can
#    Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol
#  Prototype is licensed under a MIT (SEI)-style license, please see
#  LICENSE.md distributed with this Software or contact
#  permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States
#  Government (see Acknowledgments file). This program may include
#  and/or can make use of certain third party source code, object code,
#  documentation and other files ("Third Party Software"). See
#  LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered
#  in the U.S. Patent and Trademark Office by Carnegie Mellon University

import logging
from collections.abc import Callable
from datetime import datetime
from typing import cast

from vultron.adapters.driven.inbox_replay_adapter import InboxReplayAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)

# Re-export port factories and semantics sets so existing callers that
# import them from this module continue to work (backward compat).
from vultron.adapters.driving.fastapi import inbox_port_factories
from vultron.adapters.driving.fastapi.inbox_port_factories import (
    _CASE_PROPOSAL_SEMANTICS,
    _CLOSE_CASE_SEMANTICS,
    _CONTENT_OFFER_SEMANTICS,
    _EMBARGO_INVITE_SEMANTICS,
    _LEDGER_REPLAY_SEMANTICS,
    _STATUS_AUTH_TRIGGER_SEMANTICS,
    _SUBMIT_REPORT_SEMANTICS,
    _case_proposal_port_factory,
    _content_offer_port_factory,
    _inbox_replay_port_factory,
    _status_auth_trigger_port_factory,
    _trigger_activity_with_actor_config_port_factory,
)
from vultron.adapters.driving.fastapi.startup_slot import StartupSlot
from vultron.core.behaviors.bridge.act_instant import (
    act_instant_in_tree_run,
    open_received_act,
    stamp_arrival,
)
from vultron.core.dispatcher import get_dispatcher
from vultron.core.models.events import VultronEvent
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.clock import ClockPort
from vultron.core.ports.datalayer import DataLayer
from vultron.core.ports.dispatcher import ActivityDispatcher
from vultron.core.services.sender_sequence_order import (
    queue_due_sender_sequence_replays,
)
from vultron.semantic_registry import (
    extract_event,
    use_case_map as _use_case_map,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

logger = logging.getLogger(__name__)


def prepare_for_dispatch(activity: as_Activity) -> VultronEvent:
    """Extract domain event from an AS2 activity, ready for dispatch.

    The local actor's configured RSVP windows govern an inbound embargo
    invite (EP-07-001, EP-07-002); when no ``ActorConfig`` loads, the
    protocol defaults apply.
    """
    logger.debug(
        "Preparing activity '%s' of type '%s' for dispatch.",
        activity.id_,
        activity.type_,
    )
    actor_config = inbox_port_factories._resolve_actor_config()
    event = extract_event(
        activity,
        min_rsvp_window=(
            actor_config.min_rsvp_window if actor_config else None
        ),
        default_rsvp_window=(
            actor_config.default_rsvp_window if actor_config else None
        ),
    )
    logger.debug(
        "Prepared event with semantics '%s' for activity '%s'",
        event.semantic_type,
        event.activity_id,
    )
    return event


#: The module-level dispatcher, installed by :func:`init_dispatcher`.
_DISPATCHER_SLOT: StartupSlot[ActivityDispatcher] = StartupSlot()


def make_dispatcher() -> ActivityDispatcher:
    """Create and return a new inbox dispatcher without mutating any global.

    Use this in :func:`create_app` lifespans to build a per-app dispatcher
    that is stored on ``app.state.dispatcher`` instead of the module-level
    ``_DISPATCHER_SLOT``.  Production code (``app_v2``) continues to call
    :func:`init_dispatcher` so the global is set for backward-compatible
    callers such as the CLI.
    """
    # Guard: all semantics sets must be mutually disjoint.  An overlap
    # would cause a silent dict.update() overwrite — exactly the class of bug
    # that #628 introduced — so fail fast with an actionable message.
    _all_sets = (
        _SUBMIT_REPORT_SEMANTICS,
        _CASE_PROPOSAL_SEMANTICS,
        _EMBARGO_INVITE_SEMANTICS,
        _CLOSE_CASE_SEMANTICS,
        _STATUS_AUTH_TRIGGER_SEMANTICS,
        _LEDGER_REPLAY_SEMANTICS,
        _CONTENT_OFFER_SEMANTICS,
    )
    for i, left in enumerate(_all_sets):
        for right in _all_sets[i + 1 :]:
            overlap = left & right
            if overlap:
                raise AssertionError(
                    f"Port-semantics sets overlap: {overlap!r}. "
                    "Each semantic must appear in exactly one set. "
                    "For semantics that need extra ports (e.g. actor_config) "
                    "create a dedicated set+factory pair like _SUBMIT_REPORT_SEMANTICS."
                )

    port_factories: dict = {
        sem: _trigger_activity_with_actor_config_port_factory
        for sem in _SUBMIT_REPORT_SEMANTICS
        | _EMBARGO_INVITE_SEMANTICS
        | _CLOSE_CASE_SEMANTICS
    }
    port_factories.update(
        {sem: _case_proposal_port_factory for sem in _CASE_PROPOSAL_SEMANTICS}
    )
    port_factories.update(
        {
            sem: _status_auth_trigger_port_factory
            for sem in _STATUS_AUTH_TRIGGER_SEMANTICS
        }
    )
    port_factories.update(
        {sem: _inbox_replay_port_factory for sem in _LEDGER_REPLAY_SEMANTICS}
    )
    port_factories.update(
        {sem: _content_offer_port_factory for sem in _CONTENT_OFFER_SEMANTICS}
    )
    # Every received use case gets a TriggerActivityPort, a WireRenderPort and
    # a SyncActivityPort, on top of whatever else its semantics needs: a
    # received tree's guarded ledger commit snapshots the activity as an AS2
    # rendering core cannot produce itself (ARCH-20-001, CLP-07-020), the
    # CASE_MANAGER fans the entry out to the participants (SYNC-02-003), and
    # its case-wide clock decisions build their activities (EMB-13-003).  See
    # with_received_baseline_ports for why this is not a hand-kept list
    # (#3930, #4113); a use case that runs no tree accepts all three ports
    # and has nothing to pass them to.
    use_cases = _use_case_map()
    port_factories = {
        sem: inbox_port_factories.with_received_baseline_ports(
            port_factories.get(sem, lambda dl: {})
        )
        for sem in use_cases
    }
    d = get_dispatcher(
        use_case_map=use_cases,
        port_factories=port_factories,
    )
    logger.debug("Created inbox dispatcher: %s", type(d).__name__)
    return d


def init_dispatcher() -> Callable[[], None]:
    """Initialise the module-level dispatcher.

    Must be called once during application startup (e.g. from the FastAPI
    lifespan event) before any inbox items are processed.  Calling it more
    than once (e.g. in tests) is allowed — the dispatcher is simply replaced.

    The vestigial ``dl`` parameter is gone.  It had already been unused for
    some time (the DataLayer is passed at dispatch time via :func:`dispatch`),
    and its one remaining caller reached for the unscoped ``get_datalayer()``
    to satisfy it — which ADR-0073 removes.

    Returns:
        A callable that puts back the dispatcher held before this call; the
        application lifespan calls it at shutdown (#5874).
    """
    dispatcher = make_dispatcher()
    undo = _DISPATCHER_SLOT.install(dispatcher)
    logger.info("Initialised inbox dispatcher: %s", type(dispatcher).__name__)
    return undo


def dispatch(
    event: VultronEvent,
    dl: DataLayer,
    dispatcher: ActivityDispatcher | None = None,
) -> HandlerResult:
    """Dispatch the given domain event and return the handler's verdict.

    Uses *dispatcher* when provided; otherwise falls back to the module-level
    ``_DISPATCHER_SLOT`` (set by :func:`init_dispatcher`).  Passing an explicit
    dispatcher enables per-app isolation when multiple :func:`create_app`
    instances coexist in the same process (issue #534).

    Args:
        event: The domain event to dispatch.
        dl: The DataLayer instance scoped to the current actor.
        dispatcher: Optional per-app dispatcher.  When ``None`` the
            module-level ``_DISPATCHER_SLOT`` is used (backward-compatible).

    Returns:
        The ``HandlerResult`` of the routed use case (UCORG-05-010).

    Raises:
        RuntimeError: If no dispatcher is available (neither *dispatcher*
            nor the module-level ``_DISPATCHER_SLOT`` has been initialised).
    """
    _d = dispatcher or _DISPATCHER_SLOT.value
    if _d is None:
        raise RuntimeError(
            "Inbox dispatcher not initialised. "
            "Call init_dispatcher() during application startup."
        )
    logger.debug(
        "Dispatching activity '%s' with semantics '%s'",
        event.activity_id,
        event.semantic_type,
    )
    verdict = _d.dispatch(event, dl)
    queue_due_held_activities(dl)
    return verdict


def queue_due_held_activities(dl: DataLayer) -> int:
    """Queue every activity the CASE_MANAGER holds that is now due (SYNC-21).

    A dispatch can make a held activity due: judging a sender's next number
    makes the one after it due, and a hold that reached its cap, or a
    CASE_MANAGER role about to pass, ends the hold (SYNC-21-012,
    SYNC-21-013, SYNC-21-025).  Each due activity is queued on this actor's
    inbox, the body that arrived, and the inbox loop replays it as a
    delivery of its own after this one (IO-03-009, SYNC-14-009).

    The dispatch's verdict is already decided, so a failure to queue is
    logged, never raised into it: what stays held is queued after the next
    dispatch, or by the hold timer (SYNC-21-011).  Returns how many were
    queued.
    """
    try:
        return queue_due_sender_sequence_replays(
            cast(CasePersistence, dl), InboxReplayAdapter(dl)
        )
    except Exception:
        logger.exception(
            "Queueing held activities due for their replay raised for actor"
            " '%s'; they stay held for the next dispatch or the hold timer"
            " (SYNC-21-011)",
            getattr(dl, "actor_id", None),
        )
        return 0


def handle_inbox_item(
    actor_id: str,
    obj: as_Activity,
    dl: DataLayer,
    dispatcher: ActivityDispatcher | None = None,
    *,
    clock: ClockPort,
) -> None:
    """Handle a single item in the Actor's inbox.

    Processing the item is one act (ADR-0176): *clock* is read once, as the
    item's arrival stamp, before the act takes the tree lock, and the
    dispatch's tree runs carry that stamp as ``/at``.

    Args:
        actor_id: The canonical URI of the Actor whose inbox is being processed.
        obj: The Activity item to process.
        dl: The DataLayer instance used for reads and dispatch.
        dispatcher: Optional per-app dispatcher.  When ``None`` the
            module-level ``_DISPATCHER_SLOT`` is used (backward-compatible).
        clock: The act clock, supplied by the caller's composition root.
    """
    logger.info("Processing item '%s' for actor '%s'", obj.name, actor_id)
    logger.debug(
        "Validated object:\n%s",
        obj.model_dump_json(indent=2, exclude_none=True),
    )
    event = prepare_for_dispatch(activity=obj)
    event = event.model_copy(update={"receiving_actor_id": actor_id})
    arrived_at = stamp_arrival(clock)
    with open_received_act(arrived_at) as at, act_instant_in_tree_run(at):
        dispatch(event=event, dl=dl, dispatcher=dispatcher)


def emit_processing_fault(
    dl: DataLayer,
    receiver_id: str,
    failed_activity_id: str,
    sender_id: str,
    failure_class: str,
    *,
    at: datetime,
) -> str:
    """Queue ``Create(ProcessingFault)`` from *receiver_id* to *sender_id*.

    *at* is the instant of the act that processed the failed activity, which
    the fault is authored at (ADR-0176).

    The fault names *failed_activity_id* and *failure_class* and nothing
    else (ASK-07-006).  Its id is derived from the failed activity and the
    class, so a second failure of the same activity builds no second fault
    (ASK-07-018, ID-04-004).  *dl* is the receiver's own store, whose outbox
    delivers it.

    Returns:
        The fault activity's id.
    """
    return TriggerActivityAdapter(
        cast(CaseOutboxPersistence, dl)
    ).emit_processing_fault(
        actor=receiver_id,
        failed_activity_id=failed_activity_id,
        failure_class=failure_class,
        to=[sender_id],
        at=at,
    )
