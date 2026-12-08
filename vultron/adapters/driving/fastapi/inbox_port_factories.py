#!/usr/bin/env python
"""Port factory functions for Vultron inbox dispatch wiring.

Defines the per-semantic port factories and the disjoint semantics
sets used by
:func:`~vultron.adapters.driving.fastapi.inbox_handler.make_dispatcher`
to inject adapter ports into use cases at dispatch time.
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
from typing import Any, cast

from vultron.adapters.driven.inbox_replay_adapter import InboxReplayAdapter
from vultron.adapters.driven.sync_activity_adapter import (
    SyncActivityAdapter,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.config.actor import ActorConfig
from vultron.config.app import load_actor_config
from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_DETERMINISTIC,
)
from vultron.core.behaviors.call_out.bundles.case_proposal import (
    CASE_PROPOSAL_DETERMINISTIC,
)
from vultron.core.behaviors.call_out.bundles.status_authorization import (
    STATUS_AUTHORIZATION_PERMISSIVE,
)
from vultron.core.behaviors.sync.nodes.replay_held import INBOX_REPLAY_KEY
from vultron.core.models.events import MessageSemantics
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.errors import VultronWiringError

logger = logging.getLogger(__name__)


def _resolve_actor_config() -> ActorConfig | None:
    """Load the local actor's ``ActorConfig`` via :func:`load_actor_config`.

    Reads actor policy from ``VULTRON_SEED_CONFIG`` YAML or
    ``VULTRON_ACTOR__*`` env vars (CFG-07-005).  Returns ``None`` on any
    load error so callers fall through to the always-create default
    (CM-15-001).

    Raises:
        VultronWiringError: the read lost its app's config scope while an app
            holding its own config runs.  That is a wiring fault, not a load
            error, so it is never answered with the default (ADR-0206).
    """
    try:
        return load_actor_config()
    except VultronWiringError:
        raise
    except Exception:
        logger.debug(
            "_resolve_actor_config: load_actor_config failed — "
            "defaulting to auto_create_case=True",
            exc_info=True,
        )
        return None


PortFactory = Callable[[DataLayer], dict[str, Any]]


def _wire_render_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Create the ``WireRenderPort`` every received use case is given.

    A received entry records the received body itself (CLP-07-011), but a
    received tree may also write and commit records the CASE_MANAGER authors,
    whose snapshots are AS2 renderings core cannot produce itself
    (ARCH-20-001, CLP-07-020, CLP-07-013).  So every use case is given the
    port.  The adapter is stateless, so *dl* is unused.
    """
    return {"wire_render_port": As2WireRenderAdapter()}


def _sync_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Create a ``SyncActivityAdapter`` for the given DataLayer.

    ``dl`` at runtime is an ``DataLayer`` (satisfies
    ``CaseOutboxPersistence``) — the cast is safe (DL-07-002).
    """
    return {"sync_port": SyncActivityAdapter(cast(CaseOutboxPersistence, dl))}


def with_received_baseline_ports(factory: PortFactory) -> PortFactory:
    """Return *factory* extended with the ports every received use case gets.

    Every received tree that names a case runs a guarded ledger commit
    (CLP-10-006).  The commit snapshots the activity as an AS2 rendering, which
    needs the ``WireRenderPort`` (ARCH-20-001, CLP-07-020), and the
    CASE_MANAGER announces the entry to every active participant, which needs
    the ``SyncActivityPort`` (SYNC-02-003).  Every received tree with a case
    and a sender guard also takes the case-wide clock decisions, and the
    embargo end-time termination builds its ``Update``, ``Add(CaseStatus)``
    and re-issued stub ``Invite`` through the ``TriggerActivityPort``
    (EMB-13-003, CLP-10-025).  All three are given to every use case rather
    than to a hand-kept list of those whose trees need them: a list that
    falls behind is how the snapshot path ran portless before #3930, and how
    ``OFFER_ACTOR_TO_CASE``, ``VALIDATE_REPORT`` and
    ``REJECT_INVITE_ACTOR_TO_CASE`` committed without fan-out until #4113.

    This is the **only** source of the sync and wire-render ports: no
    per-semantic factory below names either one.  A per-semantic factory may
    still name the trigger port beside the configuration it adds; its own
    value wins.  Some semantics use the sync port for more than their
    commit, and still take it from here:

    - ``ADD_CASE_LEDGER_ENTRY_TO_LEDGER`` sends a ``Reject(CaseLedgerEntry)`` on a
      hash-chain mismatch or a pre-genesis arrival (SYNC-03-001, SYNC-15-001).
    - ``CREATE_CASE_PROPOSAL``'s accept path commits the genesis entries
      natively and fans them out (``CommitNativeLedgerEntriesNode``, ADR-0041
      AC-4); the port is that fan-out's only channel (ARCH-04-004), and its
      outbox order relative to ``Create(VulnerabilityCase)`` is CP-09-009's.
    - ``CLOSE_CASE`` renders each RM closure status, the leaver's and the
      CASE_MANAGER's own, into the snapshots CM-23-022/033 require, and fans
      each entry out (``CommitRMClosureEntriesNode``, CM-23-002).
    """

    def _factory(dl: DataLayer) -> dict[str, Any]:
        return {
            **_trigger_activity_port_factory(dl),
            **factory(dl),
            **_sync_port_factory(dl),
            **_wire_render_port_factory(dl),
        }

    return _factory


def _trigger_activity_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Create a ``TriggerActivityAdapter`` from the current DataLayer.

    ``dl`` at runtime is an ``DataLayer`` (satisfies
    ``CaseOutboxPersistence``) — the cast is safe (DL-07-002).
    """
    return {
        "trigger_activity": TriggerActivityAdapter(
            cast(CaseOutboxPersistence, dl)
        )
    }


def _trigger_activity_with_actor_config_port_factory(
    dl: DataLayer,
) -> dict[str, Any]:
    """Create the trigger port and resolve the local ``ActorConfig``.

    Registered for the semantic sets that need the receiver's own
    configuration:

    - ``SUBMIT_REPORT``, so that ``SubmitReportReceivedUseCase`` can honour
      ``auto_create_case=False`` at runtime (CM-15-001, issue #1319).
    - ``INVITE_TO_EMBARGO_ON_CASE`` and ``ACCEPT_INVITE_TO_EMBARGO_ON_CASE``,
      whose CASE_MANAGER stamps every Invite it relays, and the EMB-17-003
      re-invite, with an RSVP deadline measured against its configured
      ``min_rsvp_window`` and ``default_rsvp_window`` (CM-28-012, EP-07-002).
    - ``CLOSE_CASE``, whose CASE_MANAGER answers a Leave that arrives after
      the case is fully closed per ``post_close_reply`` (CM-23-017, ADR-0131).

    Falls back to ``actor_config=None`` when ``SeedConfig`` is unavailable:
    report submission keeps the always-create default and the embargo use
    cases stay on ``ActorConfig()``'s defaults.  The sync and wire-render
    ports come from :func:`with_received_baseline_ports`.
    """
    return _with_actor_config(_trigger_activity_port_factory(dl))


def _with_actor_config(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Add the local ``ActorConfig`` to *kwargs* when one resolves."""
    actor_config = _resolve_actor_config()
    if actor_config is not None:
        kwargs["actor_config"] = actor_config
    return kwargs


def _case_proposal_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Resolve the local ``ActorConfig`` for ``CREATE_CASE_PROPOSAL``.

    ``CreateCaseProposalReceivedUseCase`` reads the CaseActor's *own* settings
    from it, such as the protocol default embargo (EP-04-005).  The proposing
    actor's CVD roles are not among them: the proposer states those on the
    proposal (CP-09-007, ADR-0133), because this configuration belongs to the
    CaseActor's container and says nothing about the proposer.

    Falls back to omitting ``actor_config`` when config load fails, leaving the
    ``ActorConfig`` defaults in force.

    The trigger-activity port is needed only on the decline path, where
    ``_EmitRejectCaseProposalNode`` builds ``Reject(CaseProposal)`` through
    the shared emit seam (CP-05-002, CP-05-004).  The accept path never reads it.
    The accept path's sync port comes from
    :func:`with_received_baseline_ports`, as a constructor argument, so the
    fan-out stays part of the use case's declared contract.

    ``call_out`` is the admission-policy injection point (CP-05-002).  This
    adapter wires the core DETERMINISTIC bundle, which admits every well-formed
    proposal — the behaviour the service had before the seam existed
    (BT-23-001, BT-23-011).  A deployment with an admission policy substitutes
    its own bundle here, the same way this module wires
    ``STATUS_AUTHORIZATION_PERMISSIVE`` for the received-side status adoption
    gate.
    """
    return _with_actor_config(
        {
            "call_out": CASE_PROPOSAL_DETERMINISTIC,
            **_trigger_activity_port_factory(dl),
        }
    )


# SUBMIT_REPORT needs the trigger port AND the local actor's ActorConfig so
# that SubmitReportReceivedUseCase can honour auto_create_case=False at
# runtime (CM-15-001, issue #1319).  Kept in a separate set so the disjoint
# guard in make_dispatcher() does not need special-casing.
_SUBMIT_REPORT_SEMANTICS = frozenset({MessageSemantics.SUBMIT_REPORT})

# CLOSE_CASE sends the refusal notice that answers an owner close refused
# during a live embargo (CM-23-011), and reads ActorConfig.post_close_reply,
# the one policy point that decides whether a Leave after full closure is
# answered with Refuse(Leave(VulnerabilityCase)) or dropped (CM-23-017,
# ADR-0131, ADR-0196).  See
# _trigger_activity_with_actor_config_port_factory.
_CLOSE_CASE_SEMANTICS = frozenset({MessageSemantics.CLOSE_CASE})

# CREATE_CASE_PROPOSAL needs the local actor's ActorConfig so the CaseActor can
# assign the proposing actor its configured CVD roles (CFG-07-002, CFG-07-004),
# and — since the admission gate landed — the trigger-activity port plus a
# CaseProposalCallOutBundle for the decline path (CP-05-002, CP-05-004).  See
# _case_proposal_port_factory.  Separate set for the same reason as above.
_CASE_PROPOSAL_SEMANTICS = frozenset({MessageSemantics.CREATE_CASE_PROPOSAL})

# INVITE_TO_EMBARGO_ON_CASE and ACCEPT_INVITE_TO_EMBARGO_ON_CASE emit a Reject
# of the Invite when P/X/A is set (EMB-01-002, EMB-02-004), so they need the
# trigger port; the CASE_MANAGER's relay and EMB-17-003 re-invite also stamp
# the RSVP deadline from the local ActorConfig (CM-28-012).  See
# _trigger_activity_with_actor_config_port_factory.
_EMBARGO_INVITE_SEMANTICS = frozenset(
    {
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE,
        MessageSemantics.INVITE_TO_EMBARGO_ON_CASE,
        # INVITE_ACTOR_TO_CASE: at the CASE_MANAGER, the Case Owner's
        # Invite makes the CASE_MANAGER's stub Invite, first or re-invite,
        # stamped with the same RSVP window (CM-11-014, CM-17-007).
        MessageSemantics.INVITE_ACTOR_TO_CASE,
        # The case owner's decision for the case (ADR-0122): activating a
        # revision re-issues the CASE_MANAGER's outstanding stub Invites
        # (CM-11-016), each stamped with the same RSVP window (CM-11-014), and
        # sends the embargo-ending notices to the bound signatories the ledger
        # no longer reaches (CM-31-009); the owner's reject after disclosure
        # ends the embargo the same way and its CM-31-009 notices follow the ET
        # (EMB-19-001).
        MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE,
        # TERMINATE_EMBARGO_ON_CASE: the teardown announces itself (EMB-19-001).
        MessageSemantics.TERMINATE_EMBARGO_ON_CASE,
    }
)

# Status-authorization call-out seam (ADR-0076, RSH-07-003):
# ADD_PARTICIPANT_STATUS_TO_PARTICIPANT carries a
# StatusAuthorizationCallOutBundle injection point.  ADD_CASE_STATUS_TO_CASE
# carries none: it is admitted only at a participant replica, from the
# CASE_MANAGER, and gates nothing (RSH-04-005).  The adapter
# wires STATUS_AUTHORIZATION_PERMISSIVE (explicit trusted/demo configuration)
# so the StatusAdoptionGate's call-out succeeds without a live Case Owner
# approval round-trip; the adoption also authorizes the embargo teardown
# (ADR-0166).  A non-owner's claim with no supporting evidence is still
# declined, ahead of the call-out (RSH-07-010).
# Production deployments that implement the full Offer/Accept/Reject
# round-trip would inject a different bundle here.
_STATUS_AUTH_TRIGGER_SEMANTICS = frozenset(
    {
        # ADD_PARTICIPANT_STATUS_TO_PARTICIPANT triggers the downstream
        # participant-status activity.
        MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
    }
)


# ADD_CASE_LEDGER_ENTRY_TO_LEDGER commits a replica entry, and ANNOUNCE_VULNERABILITY_CASE
# and CREATE_CASE seed the case (anchoring its genesis hash); any of them can
# make a held Add(CaseLedgerEntry) appliable.  That Add, as it was
# received, is replayed through the receiving actor's own inbox as a delivery of its own,
# through the InboxReplayPort (SYNC-14-009, SYNC-15-005, ADR-0135).  See
# _inbox_replay_port_factory.
_LEDGER_REPLAY_SEMANTICS = frozenset(
    {
        MessageSemantics.ADD_CASE_LEDGER_ENTRY_TO_LEDGER,
        MessageSemantics.ANNOUNCE_VULNERABILITY_CASE,
        MessageSemantics.CREATE_CASE,
    }
)


def _inbox_replay_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Inject the ``InboxReplayPort`` that queues to *dl*'s own inbox.

    *dl* is the receiving actor's store (ADR-0073), so the replayed
    ``Add(CaseLedgerEntry)`` lands in the queue the same inbox loop
    drains after the current delivery (SYNC-14-009).
    """
    return {INBOX_REPLAY_KEY: InboxReplayAdapter(dl)}


def _status_auth_trigger_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Inject trigger_activity + STATUS_AUTHORIZATION_PERMISSIVE.

    Used for ``ADD_PARTICIPANT_STATUS_TO_PARTICIPANT``.  Wires the permissive
    authorization bundle (RSH-07-003, ADR-0076) so the StatusAdoptionGate's
    call-out succeeds in this adapter's trusted/demo deployment context; the
    adoption also authorizes the embargo teardown (ADR-0166).  The gate
    still declines a non-owner's claim with no evidence (RSH-07-010).
    """
    return {
        **_trigger_activity_port_factory(dl),
        "call_out": STATUS_AUTHORIZATION_PERMISSIVE,
    }


# The content offers a participant sends its CASE_MANAGER (CM-34-001 to
# CM-34-003, CM-36-005) share one auto-admit call-out point (CM-34-010), injected
# as a CaseContentOfferCallOutBundle.  See _content_offer_port_factory.
_CONTENT_OFFER_SEMANTICS = frozenset(
    {
        MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE,
        MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE,
        MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE,
        MessageSemantics.OFFER_PRODUCT_TO_PARTICIPANT,
        MessageSemantics.OFFER_PRODUCT_UPDATE,
    }
)


def _content_offer_port_factory(dl: DataLayer) -> dict[str, Any]:
    """Inject the content offers' admission policy, the ``call_out`` bundle.

    ``call_out`` is the injection point of the auto-admit call-out point
    (CM-34-010).  This adapter wires the core DETERMINISTIC bundle, which
    holds every offer for the CASE_MANAGER to decide: admission is a
    deployment's choice, and the default asks (ADR-0187).  A deployment
    that trusts its participants' offers substitutes
    ``CASE_CONTENT_OFFER_AUTO_ADMIT`` here, the same way this module wires
    ``STATUS_AUTHORIZATION_PERMISSIVE``; the trigger port and the other
    baseline ports come from :func:`with_received_baseline_ports`.
    """
    return {"call_out": CASE_CONTENT_OFFER_DETERMINISTIC}
