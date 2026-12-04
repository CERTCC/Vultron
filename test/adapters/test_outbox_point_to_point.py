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

"""Every sealed outbound activity is addressed to one actor alone (ADR-0232).

Module under test: ``vultron/adapters/outbox_sealed_body.py``
(:func:`require_point_to_point`, called by ``seal_outbound_body``).
"""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.outbox_sealed_body import (
    SECONDARY_ADDRESSING_FIELDS,
    read_sealed_body,
    require_point_to_point,
    seal_outbound_body,
)
from vultron.errors import VultronOutboundAddressingError
from vultron.wire.as2.factories import rm_invite_to_case_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_ACTOR = "https://example.org/actors/coordinator"
_INVITEE = "https://example.org/actors/vendor"
_OTHER = "https://example.org/actors/finder"
_CASE_ID = "https://example.org/cases/case-p2p"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    _dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR)
    yield _dl
    _dl.clear_all()
    _dl.close()


def _invite(**addressing: Any) -> as_Invite:
    case = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name="CVE-2026-0001",
        stub_summary="RCE in widget for point-to-point test",
        attributed_to=_ACTOR,
    )
    return rm_invite_to_case_activity(
        invitee=_INVITEE,
        case=case,
        actor=_ACTOR,
        at=authored_at(),
        **{"to": [_INVITEE], **addressing},
    )


@pytest.mark.spec("OX-08-005")
def test_one_addressee_is_sealed(dl: SqliteDataLayer) -> None:
    activity = _invite()

    seal_outbound_body(dl, activity)

    assert read_sealed_body(dl, activity.id_) is not None


@pytest.mark.spec("OX-08-005")
@pytest.mark.spec("OX-08-008")
@pytest.mark.parametrize(
    "to",
    [
        pytest.param([_INVITEE, _OTHER], id="two-actors"),
        pytest.param([_INVITEE, _INVITEE], id="one-actor-twice"),
        pytest.param(
            [f"{_CASE_ID}/participants"], id="participants-collection"
        ),
        pytest.param(
            ["https://www.w3.org/ns/activitystreams#Public"], id="as-public"
        ),
        pytest.param(["as:Public"], id="as-public-compact"),
    ],
)
def test_to_naming_other_than_one_actor_is_refused(
    dl: SqliteDataLayer, to: list[str]
) -> None:
    activity = _invite(to=to)

    with pytest.raises(VultronOutboundAddressingError) as exc_info:
        seal_outbound_body(dl, activity)

    assert exc_info.value.activity_id == activity.id_
    assert "ADR-0232" in str(exc_info.value)
    assert read_sealed_body(dl, activity.id_) is None, "nothing was sealed"


@pytest.mark.spec("OX-08-006")
@pytest.mark.spec("OX-08-008")
@pytest.mark.parametrize("field", SECONDARY_ADDRESSING_FIELDS)
def test_any_secondary_addressee_is_refused(
    dl: SqliteDataLayer, field: str
) -> None:
    activity = _invite(**{field: [_OTHER]})

    with pytest.raises(VultronOutboundAddressingError, match=f"`{field}`"):
        seal_outbound_body(dl, activity)

    assert read_sealed_body(dl, activity.id_) is None, "nothing was sealed"


@pytest.mark.spec("OX-08-005")
def test_a_single_to_value_naming_one_actor_is_sealed(
    dl: SqliteDataLayer,
) -> None:
    """``to`` given as one value, not a list, names one actor."""
    activity = _invite().model_copy(update={"to": _INVITEE})

    seal_outbound_body(dl, activity)

    assert read_sealed_body(dl, activity.id_) is not None


@pytest.mark.spec("OX-08-005")
def test_a_collection_named_by_an_object_entry_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """An entry that is an object is read by its id."""
    collection = SimpleNamespace(id_=f"{_CASE_ID}/participants")
    activity = _invite().model_copy(update={"to": [collection]})

    with pytest.raises(VultronOutboundAddressingError, match="collection"):
        require_point_to_point(activity, activity.id_)


@pytest.mark.spec("OX-08-005")
def test_an_entry_that_names_no_id_is_refused(dl: SqliteDataLayer) -> None:
    """An entry the seal cannot read an actor from is not an actor."""
    activity = _invite().model_copy(update={"to": [SimpleNamespace(id_=7)]})

    with pytest.raises(VultronOutboundAddressingError, match="names no actor"):
        require_point_to_point(activity, activity.id_)


def test_the_secondary_fields_are_the_four_as2_names() -> None:
    """The refusal reads every AS2 addressing field except ``to``."""
    assert set(SECONDARY_ADDRESSING_FIELDS) == {"cc", "bto", "bcc", "audience"}


@pytest.mark.spec("OX-08-005")
def test_a_link_entry_is_refused(dl: SqliteDataLayer) -> None:
    """A ``Link`` names no actor: delivery reads an entry's id, not its
    ``href``, so it would go to the link's own id."""
    link = SimpleNamespace(id_="urn:uuid:a-link", href=_INVITEE)
    activity = _invite().model_copy(update={"to": [link]})

    with pytest.raises(VultronOutboundAddressingError, match="names no actor"):
        require_point_to_point(activity, activity.id_)
