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
"""
Public construction API for outbound Vultron protocol activities.

Factory functions in this package are the sole public API for building
outbound Vultron activities.  Internal activity subclasses in
``vultron/wire/as2/vocab/activities/`` are implementation details used
only inside factory functions — callers MUST NOT import them directly.
See ``specs/activity-factories.yaml`` AF-01-001, AF-02-001 through
AF-02-003 and AF-04-002.
"""

from vultron.wire.as2.factories._actor import carried_actor
from vultron.wire.as2.factories._held import (
    CarriedObjectFinder,
    carried_version,
    embed_carried_objects,
    embedded_as_received,
    object_as_carried,
    object_as_received,
    object_version,
)
from vultron.wire.as2.factories._ledger_position import (
    ledger_position_case_ids,
    named_case_ids,
    object_states_its_own_position,
    stamp_ledger_position,
)
from vultron.wire.as2.factories._sender_sequence import (
    is_ledger_request,
    sender_sequence_case_ids,
    stamp_sender_sequence,
)
from vultron.wire.as2.factories.actor import (
    accept_actor_recommendation_activity,
    accept_case_participant_offer_activity,
    offer_case_participant_activity,
    recommend_actor_activity,
    reject_actor_recommendation_activity,
    reject_case_participant_offer_activity,
)
from vultron.wire.as2.factories.case import (
    accept_case_content_offer_activity,
    accept_case_ownership_transfer_activity,
    accept_case_participant_role_activity,
    accept_case_proposal_activity,
    add_case_reference_to_case_activity,
    add_note_to_case_activity,
    add_product_status_to_participant_activity,
    add_product_to_participant_activity,
    add_report_to_case_activity,
    add_status_to_case_activity,
    add_vulnerability_item_to_case_activity,
    announce_vulnerability_case_activity,
    create_case_activity,
    offer_case_ownership_transfer_activity,
    offer_case_participant_role_activity,
    offer_case_reference_to_case_activity,
    offer_product_to_participant_activity,
    offer_product_update_activity,
    offer_vulnerability_item_to_case_activity,
    offer_vulnerability_item_update_activity,
    reject_case_content_offer_activity,
    reject_case_ownership_transfer_activity,
    reject_case_participant_role_activity,
    reject_case_proposal_activity,
    rm_accept_full_case_invite_activity,
    rm_accept_invite_to_case_activity,
    rm_close_case_activity,
    rm_defer_case_activity,
    rm_engage_case_activity,
    rm_invite_to_case_activity,
    rm_invite_to_full_case_activity,
    rm_reject_full_case_invite_activity,
    rm_reject_invite_to_case_activity,
    rm_tentative_reject_full_case_invite_activity,
    undo_case_ownership_transfer_activity,
    update_case_activity,
    update_product_activity,
    update_vulnerability_item_activity,
)
from vultron.wire.as2.factories.case_participant import (
    add_participant_to_case_activity,
    add_status_to_participant_activity,
    announce_admitted_act_activity,
    reinstate_participant_activity,
    remove_participant_activity,
    update_participant_activity,
)
from vultron.wire.as2.factories.embargo import (
    activate_embargo_activity,
    announce_embargo_activity,
    create_embargo_consent_activity,
    create_embargo_event_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    em_reject_embargo_activity,
    em_undo_embargo_invite_activity,
    reject_embargo_proposal_activity,
    remove_embargo_from_case_activity,
    update_embargo_consent_activity,
    withdraw_from_embargo_activity,
)
from vultron.wire.as2.factories.errors import VultronActivityConstructionError
from vultron.wire.as2.factories.fault import (
    create_processing_fault_activity,
    refusal_notice_activity,
)
from vultron.wire.as2.factories.report import (
    parse_submit_report_offer,
    rm_close_report_activity,
    rm_create_report_activity,
    rm_invalidate_report_activity,
    rm_read_report_activity,
    rm_submit_report_activity,
    rm_validate_report_activity,
)
from vultron.wire.as2.factories.sync import (
    add_log_entry_activity,
    read_ledger_at_entry_activity,
    read_ledger_position_activity,
    reject_log_entry_activity,
)

__all__ = [
    # errors
    "VultronActivityConstructionError",
    # fault
    "create_processing_fault_activity",
    "refusal_notice_activity",
    # actor
    "accept_actor_recommendation_activity",
    "accept_case_participant_offer_activity",
    "carried_actor",
    "offer_case_participant_activity",
    "recommend_actor_activity",
    "reject_actor_recommendation_activity",
    "reject_case_participant_offer_activity",
    # ledger position (SYNC-18-001, SYNC-18-017)
    "ledger_position_case_ids",
    "named_case_ids",
    "object_states_its_own_position",
    "stamp_ledger_position",
    # sender sequence (SYNC-21-001, SYNC-21-004)
    "is_ledger_request",
    "sender_sequence_case_ids",
    "stamp_sender_sequence",
    # case
    "accept_case_participant_role_activity",
    "accept_case_ownership_transfer_activity",
    "accept_case_proposal_activity",
    "add_case_reference_to_case_activity",
    "add_note_to_case_activity",
    "add_product_status_to_participant_activity",
    "add_product_to_participant_activity",
    "add_vulnerability_item_to_case_activity",
    "add_report_to_case_activity",
    "add_status_to_case_activity",
    "announce_vulnerability_case_activity",
    "create_case_activity",
    "offer_case_participant_role_activity",
    "offer_case_ownership_transfer_activity",
    "reject_case_participant_role_activity",
    "reject_case_ownership_transfer_activity",
    "undo_case_ownership_transfer_activity",
    "reject_case_proposal_activity",
    "rm_accept_full_case_invite_activity",
    "rm_accept_invite_to_case_activity",
    "rm_close_case_activity",
    "rm_defer_case_activity",
    "rm_engage_case_activity",
    "rm_invite_to_case_activity",
    "rm_invite_to_full_case_activity",
    "rm_reject_full_case_invite_activity",
    "rm_reject_invite_to_case_activity",
    "rm_tentative_reject_full_case_invite_activity",
    "update_case_activity",
    "update_vulnerability_item_activity",
    "update_product_activity",
    # case_participant
    "add_status_to_participant_activity",
    "announce_admitted_act_activity",
    "add_participant_to_case_activity",
    "reinstate_participant_activity",
    "remove_participant_activity",
    "update_participant_activity",
    # embargo
    "activate_embargo_activity",
    "announce_embargo_activity",
    "create_embargo_consent_activity",
    "create_embargo_event_activity",
    "em_accept_embargo_activity",
    "em_propose_embargo_activity",
    "em_reject_embargo_activity",
    "em_undo_embargo_invite_activity",
    "reject_embargo_proposal_activity",
    "remove_embargo_from_case_activity",
    "update_embargo_consent_activity",
    "withdraw_from_embargo_activity",
    # report
    "parse_submit_report_offer",
    "embedded_as_received",
    "CarriedObjectFinder",
    "object_as_carried",
    "carried_version",
    "embed_carried_objects",
    "object_as_received",
    "object_version",
    "rm_close_report_activity",
    "rm_create_report_activity",
    "rm_invalidate_report_activity",
    "rm_read_report_activity",
    "rm_submit_report_activity",
    "rm_validate_report_activity",
    # sync
    "add_log_entry_activity",
    "read_ledger_at_entry_activity",
    "read_ledger_position_activity",
    "reject_log_entry_activity",
    "accept_case_content_offer_activity",
    "offer_vulnerability_item_update_activity",
    "offer_product_to_participant_activity",
    "offer_product_update_activity",
    "offer_case_reference_to_case_activity",
    "offer_vulnerability_item_to_case_activity",
    "reject_case_content_offer_activity",
]
