#!/usr/bin/env python

#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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

"""
Demonstrates the workflow for managing an embargo via the Vultron API.

This demo script showcases two embargo management paths:

1. Activate-and-terminate path: coordinator proposes embargo → vendor accepts
   → embargo is activated → vendor terminates the embargo
2. Reject-and-repropose path: coordinator proposes embargo → vendor rejects
   → coordinator proposes a revised embargo → vendor accepts → activated

Each demo starts from a case with two participants (vendor + coordinator)
as a precondition, then exercises the post-establishment management cycle.

This corresponds to the workflow documented in:
    docs/howto/activitypub/activities/manage_embargo.md

When run as a script, this module will:
1. Check if the API server is available
2. Reset the data layer to a clean state
3. Discover actors (reporter, vendor, coordinator) via the API
4. Run both demo workflows
5. Verify side effects in the data layer

Note on direct inbox communication:
This demo uses direct inbox-to-inbox communication between actors, per the
Vultron prototype design. Actors post activities directly to each other's
inboxes.
"""

import logging
from collections.abc import Callable, Sequence

from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    OtherCause,
)
from vultron.core.states.em import is_em_embargo_active
from vultron.demo import wall_clock
from vultron.demo.helpers.embargo import case_minted_at, make_embargo_event
from vultron.demo.helpers.runner import run_exchange_demos
from vultron.demo.helpers.workflow import (
    owner_activates_embargo,
    owner_rejects_embargo_proposal,
    setup_two_participant_case,
)
from vultron.demo.utils import (  # noqa: F401 — BASE_URL needed for test monkeypatching
    BASE_URL,
    DataLayerClient,
    demo_check,
    demo_step,
    log_case_state,
    logfmt,
    post_to_inbox_and_wait,
    setup_demo_logging,
)
from vultron.wire.as2.factories import (
    announce_embargo_activity,
    em_propose_embargo_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor

logger = logging.getLogger(__name__)


def demo_activate_then_terminate(
    client: DataLayerClient,
    reporter: as_Actor,
    vendor: as_Actor,
    coordinator: as_Actor,
) -> None:
    """
    Demonstrates the full activate-then-terminate embargo management cycle.

    Steps:
    1. Setup: initialize case with two participants (vendor + coordinator)
    2. Coordinator proposes embargo (EmProposeEmbargoActivity → vendor inbox)
    3. Vendor, the case owner and CASE_MANAGER, activates the embargo:
       Update(EmbargoEvent{status: ACTIVE}) → vendor inbox (ADR-0199)
    4. Vendor announces embargo to participants
    5. Verify case has active embargo
    6. Vendor terminates the embargo (an Update of its status, ADR-0203)
    7. Verify case has no active embargo

    This follows the activate → terminate branch in
    docs/howto/activitypub/activities/manage_embargo.md.
    """
    logger.info("=" * 80)
    logger.info("DEMO: Manage Embargo — Activate/Terminate Path")
    logger.info("=" * 80)

    case = setup_two_participant_case(client, reporter, vendor, coordinator)

    # Steps 3, 4 and 6 act on the EmbargoEvent step 2 made, so they nest
    # inside it rather than reading a None sentinel after it (ADR-0058,
    # #3038).  Steps 5 and 7 verify their effects and must stay in sequence
    # between and after them, so they nest with them.
    with demo_step("Step 2: Coordinator proposes embargo"):
        embargo = make_embargo_event(
            case, at=case_minted_at(client, case, vendor.id_), days=90, seq=1
        )
        proposal = em_propose_embargo_activity(
            embargo,
            id_=f"{case.id_}/embargo_proposals/activate-1",
            actor=coordinator.id_,
            context=case.id_,
            summary=f"Proposing a 90-day embargo for {case.name}.",
            to=[vendor.id_],
            at=wall_clock.now(),
        )
        logger.info("Sending embargo proposal: %s", logfmt(proposal))
        post_to_inbox_and_wait(client, vendor.id_, proposal)

        with demo_step("Step 3: Vendor, as case owner, activates the embargo"):
            # The owner's decision for the case goes to the CASE_MANAGER —
            # here the vendor itself (ADR-0122).
            owner_activates_embargo(
                client, vendor, vendor.id_, case, embargo, proposal.id_
            )

        with demo_step("Step 4: Vendor announces embargo to participants"):
            announce = announce_embargo_activity(
                embargo,
                actor=vendor.id_,
                context=case.id_,
                # The vendor is addressed too: its own outbox delivers to the
                # recipients named, and this demo's receiver is the vendor.
                to=[f"{case.id_}/participants", vendor.id_],
                summary=f"Embargo for {case.name} is now active.",
                at=wall_clock.now(),
            )
            logger.info("Announcing embargo: %s", logfmt(announce))
            post_to_inbox_and_wait(client, vendor.id_, announce)

        with demo_step("Step 5: Verify case has active embargo"):
            with demo_check("Case has active_embargo set"):
                mid_case = log_case_state(
                    client, case.id_, "after embargo activation"
                )
                if mid_case is None:
                    raise ValueError(
                        "Could not retrieve case after embargo activation"
                    )
                if not is_em_embargo_active(mid_case.em_state):
                    raise ValueError(
                        f"Expected case '{case.id_}' to have an active"
                        " embargo, but active_embargo is None."
                    )

        with demo_step("Step 6: Vendor terminates the active embargo"):
            terminate = terminate_embargo_activity(
                embargo,
                # The summary gives the account of an OTHER cause.
                EmbargoTermination(
                    cause=OtherCause(),
                    summary=f"Terminating embargo for {case.name}.",
                ),
                actor=vendor.id_,
                context=case.id_,
                # The vendor is addressed too: its own outbox delivers to the
                # recipients named, and this demo's receiver is the vendor.
                to=[f"{case.id_}/participants", vendor.id_],
                at=wall_clock.now(),
            )
            logger.info("Ending embargo on case: %s", logfmt(terminate))
            post_to_inbox_and_wait(client, vendor.id_, terminate)

        with demo_step(
            "Step 7: Verify case has no active embargo after termination"
        ):
            with demo_check("Case active_embargo is None after termination"):
                final_case = log_case_state(
                    client, case.id_, "after embargo termination"
                )
                if final_case is None:
                    raise ValueError(
                        "Could not retrieve case after embargo termination"
                    )
                if is_em_embargo_active(final_case.em_state):
                    raise ValueError(
                        f"Expected case '{case.id_}' to have no active embargo"
                        " after termination, but active_embargo ="
                        f" {final_case.active_embargo}"
                    )

    logger.info(
        "✅ DEMO COMPLETE (activate/terminate path): "
        "Embargo activated and terminated successfully."
    )


def demo_reject_then_repropose(
    client: DataLayerClient,
    reporter: as_Actor,
    vendor: as_Actor,
    coordinator: as_Actor,
) -> None:
    """
    Demonstrates the reject-then-repropose embargo management cycle.

    Steps:
    1. Setup: initialize case with two participants (vendor + coordinator)
    2. Coordinator proposes first embargo (45-day)
    3. Vendor, the case owner, rejects the proposal:
       Update(EmbargoEvent{status: REJECTED}) → vendor inbox (ADR-0199)
    4. Verify case has no active embargo after rejection
    5. Coordinator proposes a revised embargo (90-day)
    6. Vendor, the case owner, activates the revised proposal:
       Update(EmbargoEvent{status: ACTIVE}) → vendor inbox
    7. Verify case has active embargo

    This follows the reject → re-propose → accept branch in
    docs/howto/activitypub/activities/manage_embargo.md.
    """
    logger.info("=" * 80)
    logger.info("DEMO: Manage Embargo — Reject/Repropose Path")
    logger.info("=" * 80)

    case = setup_two_participant_case(client, reporter, vendor, coordinator)

    # Each decision acts on the EmbargoEvent its proposal step made, so it
    # nests inside that step rather than reading a None sentinel after it
    # (ADR-0058, #3038); the verification that follows each decision must stay
    # in sequence after it, so it nests with it.
    with demo_step("Step 2: Coordinator proposes first embargo (45-day)"):
        embargo_v1 = make_embargo_event(
            case, at=case_minted_at(client, case, vendor.id_), days=45, seq=1
        )
        proposal_v1 = em_propose_embargo_activity(
            embargo_v1,
            id_=f"{case.id_}/embargo_proposals/reject-1",
            actor=coordinator.id_,
            context=case.id_,
            summary=f"Proposing a 45-day embargo for {case.name}.",
            to=[vendor.id_],
            at=wall_clock.now(),
        )
        logger.info("Sending first embargo proposal: %s", logfmt(proposal_v1))
        post_to_inbox_and_wait(client, vendor.id_, proposal_v1)

        with demo_step("Step 3: Vendor, as case owner, rejects the proposal"):
            owner_rejects_embargo_proposal(
                client, vendor, vendor.id_, case, embargo_v1, proposal_v1.id_
            )

        with demo_step(
            "Step 4: Verify case has no active embargo after rejection"
        ):
            with demo_check("Case active_embargo is None after rejection"):
                mid_case = log_case_state(
                    client, case.id_, "after first embargo rejection"
                )
                if mid_case is None:
                    raise ValueError(
                        "Could not retrieve case after embargo rejection"
                    )
                if is_em_embargo_active(mid_case.em_state):
                    raise ValueError(
                        f"Expected case '{case.id_}' to have no active embargo"
                        " after rejection, but active_embargo ="
                        f" {mid_case.active_embargo}"
                    )

    with demo_step("Step 5: Coordinator proposes revised embargo (90-day)"):
        embargo_v2 = make_embargo_event(
            case, at=case_minted_at(client, case, vendor.id_), days=90, seq=2
        )
        proposal_v2 = em_propose_embargo_activity(
            embargo_v2,
            id_=f"{case.id_}/embargo_proposals/reject-2",
            actor=coordinator.id_,
            context=case.id_,
            summary=f"Re-proposing a 90-day embargo for {case.name}.",
            to=[vendor.id_],
            at=wall_clock.now(),
        )
        logger.info(
            "Sending revised embargo proposal: %s", logfmt(proposal_v2)
        )
        post_to_inbox_and_wait(client, vendor.id_, proposal_v2)

        with demo_step(
            "Step 6: Vendor, as case owner, activates the revision"
        ):
            owner_activates_embargo(
                client, vendor, vendor.id_, case, embargo_v2, proposal_v2.id_
            )

        with demo_step("Step 7: Verify case has active revised embargo"):
            with demo_check("Case has active_embargo set after re-proposal"):
                final_case = log_case_state(
                    client, case.id_, "after revised embargo activation"
                )
                if final_case is None:
                    raise ValueError(
                        "Could not retrieve case after revised embargo"
                        " activation"
                    )
                if not is_em_embargo_active(final_case.em_state):
                    raise ValueError(
                        f"Expected case '{case.id_}' to have an active embargo"
                        " after re-proposal and acceptance, but"
                        " active_embargo is None."
                    )

    logger.info(
        "✅ DEMO COMPLETE (reject/repropose path): "
        "Revised embargo accepted and activated successfully."
    )


_ALL_DEMOS: Sequence[tuple[str, Callable[..., None]]] = [
    (
        "Demo: Manage Embargo — Activate/Terminate Path",
        demo_activate_then_terminate,
    ),
    (
        "Demo: Manage Embargo — Reject/Repropose Path",
        demo_reject_then_repropose,
    ),
]


def main(
    skip_health_check: bool = False,
    demos: Sequence | None = None,
) -> None:
    """Main entry point for the manage_embargo demo script."""
    run_exchange_demos(
        _ALL_DEMOS, skip_health_check=skip_health_check, demos=demos
    )


if __name__ == "__main__":
    setup_demo_logging()
    main()
