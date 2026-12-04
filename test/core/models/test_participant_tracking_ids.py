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

"""A participant status carries its tracking IDs as a set (CM-35, #6748)."""

import pytest
from pydantic import ValidationError

from test.support.objects import make
from vultron.core.models.participant_status import (
    ParticipantStatus,
    ParticipantTrackingId,
    carried_tracking_ids,
)
from vultron.core.models.vulnerability_item import VulnerabilityItemId

CASE_ID = "https://example.org/cases/tracking-ids"
ACTOR_ID = "https://example.org/actors/vendor"


def _status(**fields: object) -> ParticipantStatus:
    return make(
        ParticipantStatus, context=CASE_ID, attributed_to=ACTOR_ID, **fields
    )


@pytest.mark.spec("CM-35-001")
def test_a_status_carries_a_list_of_value_and_optional_tracker_entries() -> (
    None
):
    status = _status(
        tracking_ids=[
            {"value": "SEC-1234", "tracker": "PSIRT Jira"},
            {"value": "48812"},
        ]
    )

    wire = status.model_dump(by_alias=True, exclude_none=True, mode="json")

    assert wire["trackingIds"] == [
        {"value": "SEC-1234", "tracker": "PSIRT Jira"},
        {"value": "48812"},
    ]
    assert _status().tracking_ids == []


@pytest.mark.spec("CM-35-002")
def test_a_tracking_id_value_and_tracker_are_kept_as_sent() -> None:
    status = _status(
        tracking_ids=[{"value": "  odd/#value::7  ", "tracker": "Any Name 9"}]
    )

    (entry,) = status.tracking_ids
    assert (entry.value, entry.tracker) == ("  odd/#value::7  ", "Any Name 9")


@pytest.mark.spec("CM-35-003")
def test_a_status_with_two_entries_sharing_a_value_is_refused() -> None:
    # Two distinct values are a valid set, so the refusal below is about the
    # shared value and not about the field being unknown.
    _status(
        tracking_ids=[
            {"value": "SEC-1234", "tracker": "PSIRT Jira"},
            {"value": "48812", "tracker": "Engineering"},
        ]
    )
    with pytest.raises(ValidationError, match="SEC-1234"):
        _status(
            tracking_ids=[
                {"value": "SEC-1234", "tracker": "PSIRT Jira"},
                {"value": "SEC-1234", "tracker": "Engineering"},
            ]
        )


@pytest.mark.spec("CM-35-006")
def test_a_status_keeps_its_tracking_ids_through_the_wire_form() -> None:
    status = _status(tracking_ids=[{"value": "SEC-1234", "tracker": "PSIRT"}])

    received = ParticipantStatus.model_validate(
        status.model_dump(by_alias=True, mode="json")
    )

    assert received.tracking_ids == status.tracking_ids


@pytest.mark.spec("CM-35-007")
def test_a_tracking_id_and_a_vulnerability_id_never_parse_as_each_other() -> (
    None
):
    tracking = ParticipantTrackingId(value="SEC-1234", tracker="PSIRT")
    vul_id = VulnerabilityItemId(system_name="VINCE", identifier="VU#123456")

    with pytest.raises(ValidationError):
        VulnerabilityItemId.model_validate(
            tracking.model_dump(by_alias=True, mode="json")
        )
    with pytest.raises(ValidationError):
        ParticipantTrackingId.model_validate(
            vul_id.model_dump(by_alias=True, mode="json")
        )
    # Each direction above also lacks a required field, so check the unknown
    # key on its own: an entry that holds all it needs and one key of the
    # other type is refused too.
    with pytest.raises(ValidationError, match="systemName"):
        ParticipantTrackingId.model_validate(
            {"value": "SEC-1234", "systemName": "VINCE"}
        )


@pytest.mark.spec("CM-35-004")
@pytest.mark.spec("CM-35-005")
def test_the_one_rule_keeps_or_replaces_the_previous_set() -> None:
    previous = _status(tracking_ids=[{"value": "SEC-1234"}])
    new = [ParticipantTrackingId(value="48812")]

    assert carried_tracking_ids(previous) == previous.tracking_ids
    assert carried_tracking_ids(previous, new) == new
    assert carried_tracking_ids(previous, []) == []
    assert carried_tracking_ids(None) == []
