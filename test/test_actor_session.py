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

"""Unit tests for :class:`vultron.demo.actor_session.ActorSession`."""

import dataclasses
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import FAR_FUTURE
from test.support.objects import authored_at, make
from vultron.demo.actor_session import (
    ActorSession,
    WireNoteResult,
    WireSyncLogEntryResult,
    WireTriggerResult,
)
from vultron.demo.utils import DataLayerClient
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_BASE = "http://vendor:7999/api/v2"
_ACTOR_ID = "http://vendor:7999/api/v2/actors/vendor"
_CASE_ID = "http://case-actor:7999/api/v2/VulnerabilityCases/abc"
#: The author's time a trigger's answered activity carries (ADR-0176).
_AT = authored_at().isoformat()


def _session(base_url: str = _BASE, actor_id: str = _ACTOR_ID) -> ActorSession:
    return ActorSession(
        client=DataLayerClient(base_url=base_url),
        actor=make(as_Actor, id_=actor_id),
    )


def _case() -> as_VulnerabilityCase:
    return make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_ID
    )


# -- construction / authority (DEMOMA-26-002, DEMOMA-26-008) -------------


def test_is_frozen() -> None:
    session = _session()
    with pytest.raises(dataclasses.FrozenInstanceError):
        session.narrate = False  # type: ignore[misc]


def test_post_init_rejects_client_that_does_not_host_actor() -> None:
    with pytest.raises(ValueError, match="not hosted by"):
        ActorSession(
            client=DataLayerClient(base_url="http://coordinator:7999/api/v2"),
            actor=make(as_Actor, id_=_ACTOR_ID),
        )


def test_post_init_accepts_the_actors_own_container() -> None:
    # Same authority (scheme+netloc): constructs without raising.
    _session()


def test_post_init_skips_check_for_non_absolute_uris() -> None:
    # A bare-slug actor id and a MagicMock client cannot mis-address a
    # container, so the check is skipped rather than raising.
    ActorSession(client=MagicMock(), actor=make(as_Actor, id_="vendor"))


# -- immutable copies (DEMOMA-26-003, DEMOMA-26-009) ---------------------


def test_with_case_returns_new_instance_and_leaves_receiver_unchanged() -> (
    None
):
    session = _session()
    case = _case()
    bound = session.with_case(case)
    assert bound is not session
    assert session.case_id is None
    assert bound.case_id == case.id_


def test_with_case_accepts_a_bare_case_id() -> None:
    """A caller holding only the case ID binds it without building a case."""
    case_id = _case().id_
    assert _session().with_case(case_id).case_id == case_id


@pytest.mark.parametrize("blank", ["", "   "], ids=["empty", "whitespace"])
def test_with_case_refuses_a_blank_case_id(blank: str) -> None:
    """A bound case ID is non-empty, so no trigger URL names no case."""
    with pytest.raises(ValueError, match="case_id"):
        _session().with_case(blank)


def test_quiet_returns_new_silent_instance() -> None:
    session = _session()
    quiet = session.quiet()
    assert quiet is not session
    assert session.narrate is True
    assert quiet.narrate is False


# -- case-scoped guard (DEMOMA-26-010) -----------------------------------


def test_case_scoped_method_raises_without_a_bound_case() -> None:
    session = _session()
    with pytest.raises(ValueError, match="case-scoped"):
        session.engage_case()


# -- posting / result typing --------------------------------------------


def test_verb_posts_expected_behavior_body_and_prefix() -> None:
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.quiet().notify_fix_ready()
    post.assert_called_once()
    kwargs = post.call_args.kwargs
    assert kwargs["behavior"] == "notify-fix-ready"
    assert kwargs["path_prefix"] == "demo"
    assert kwargs["body"] == {"case_id": _CASE_ID}
    assert kwargs["actor_id"] == _ACTOR_ID


def test_invite_actor_to_case_returns_the_owners_invite() -> None:
    """The Owner's Invite comes back as its wire dict (ADR-0199)."""
    import json
    from pathlib import Path

    session = _session().with_case(_case())
    owner_invite = json.loads(
        Path(
            "docs/reference/examples/owner_invite_actor_to_case.json"
        ).read_text()
    )
    raw = {"activity": owner_invite, "emitting_actor_id": _ACTOR_ID}
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value=raw
    ) as post:
        result = session.quiet().invite_actor_to_case(
            invitee_id="http://v2:7999/api/v2/actors/v2",
            roles=[CVDRole.VENDOR],
        )
    assert isinstance(result, WireTriggerResult)
    assert result.activity == owner_invite
    # roles serialize to their string values in the posted body.
    assert post.call_args.kwargs["body"]["roles"] == ["vendor"]
    # No summary named, none posted: the preview shows the case's own.
    assert "stub_summary" not in post.call_args.kwargs["body"]


@pytest.mark.spec("CM-17-020")
def test_invite_actor_to_case_posts_the_owners_chosen_summary() -> None:
    """The Owner names its Invite's summary in the request, since it does
    not write its own copy of the case (PCR-03-002)."""
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.quiet().invite_actor_to_case(
            invitee_id="http://v2:7999/api/v2/actors/v2",
            roles=[CVDRole.VENDOR],
            stub_summary="A flaw in a widget",
        )
    assert post.call_args.kwargs["body"]["stub_summary"] == (
        "A flaw in a widget"
    )


def test_sync_log_entry_returns_entry_hash() -> None:
    session = _session(
        base_url="http://case-actor:7999/api/v2",
        actor_id="http://case-actor:7999/api/v2/actors/case-actor",
    ).with_case(_case())
    raw = {"entry_hash": "abcd1234", "log_index": 3}
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value=raw
    ):
        result = session.quiet().sync_log_entry(object_id=_CASE_ID)
    assert isinstance(result, WireSyncLogEntryResult)
    assert result.entry_hash == "abcd1234"
    assert result.log_index == 3


def test_add_note_to_case_returns_note_payload() -> None:
    session = _session().with_case(_case())
    raw = {"note": {"id": "http://vendor:7999/api/v2/Notes/1"}}
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value=raw
    ):
        result = session.quiet().add_note_to_case(
            note_name="n", note_content="c"
        )
    assert isinstance(result, WireNoteResult)
    assert result.note == {"id": "http://vendor:7999/api/v2/Notes/1"}


def test_optional_note_omitted_from_body_when_absent() -> None:
    session = _session()
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.quiet().validate_report(offer_id="offer-1")
    assert post.call_args.kwargs["body"] == {"offer_id": "offer-1"}


# -- embargo verbs -------------------------------------------------------

_END = FAR_FUTURE  # far-future; tests that end_time flows to the trigger, not a specific date
_EMBARGO_ID = f"{_CASE_ID}/embargo_events/90d"
#: What a proposal trigger answers: the proposer's own Invite(EmbargoEvent).
_PROPOSAL = {
    "activity": {
        "type": "Invite",
        "id": "http://vendor:7999/api/v2/Invites/9",
        "actor": _ACTOR_ID,
        "object": _EMBARGO_ID,
        "published": _AT,
        "updated": _AT,
    }
}


@pytest.mark.parametrize(
    ("verb", "behavior"),
    [
        ("propose_embargo", "propose-embargo"),
        ("propose_embargo_revision", "propose-embargo-revision"),
    ],
)
def test_embargo_proposal_verbs_post_the_end_time_and_note(
    verb: str, behavior: str
) -> None:
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger",
        return_value=_PROPOSAL,
    ) as post:
        result = getattr(session, verb)(end_time=_END, note="why")
    assert result.activity.object_ == _EMBARGO_ID
    assert post.call_args.kwargs["behavior"] == behavior
    assert post.call_args.kwargs["body"] == {
        "case_id": _CASE_ID,
        "end_time": _END.isoformat(),
        "note": "why",
    }


def test_embargo_proposal_omits_an_absent_note() -> None:
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger",
        return_value=_PROPOSAL,
    ) as post:
        session.propose_embargo(end_time=_END)
    assert "note" not in post.call_args.kwargs["body"]


def test_accept_embargo_names_the_proposal_only_when_given() -> None:
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.accept_embargo()
        assert post.call_args.kwargs["body"] == {"case_id": _CASE_ID}
        session.accept_embargo(proposal_id="urn:p")
        assert post.call_args.kwargs["body"] == {
            "case_id": _CASE_ID,
            "proposal_id": "urn:p",
        }


def test_terminate_embargo_posts_the_case() -> None:
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.terminate_embargo()
    assert post.call_args.kwargs["behavior"] == "terminate-embargo"
    assert post.call_args.kwargs["body"] == {"case_id": _CASE_ID}


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.propose_embargo(end_time=_END),
        lambda s: s.propose_embargo_revision(end_time=_END),
        lambda s: s.accept_embargo(),
        lambda s: s.terminate_embargo(),
    ],
)
def test_embargo_verbs_are_case_scoped(call: Callable[..., Any]) -> None:
    with pytest.raises(ValueError, match="case-scoped"):
        call(_session())


# -- notify-published carries its evidence (RSH-07-008) ------------------


@pytest.mark.spec("RSH-07-008")
def test_notify_published_states_the_actors_own_publication_by_default() -> (
    None
):
    """Omitted bases send one: the actor made P public, linking its advisory."""
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.quiet().notify_published()
    body = post.call_args.kwargs["body"]
    assert body["case_id"] == _CASE_ID
    (basis,) = body["public_state_basis"]
    assert basis["signal"] == "P"
    assert basis["madePublicBy"] == "SENDER"
    (evidence,) = basis["evidence"]
    assert evidence["url"]["href"] == f"{_ACTOR_ID}/advisories/abc"


def test_notify_published_sends_the_bases_given() -> None:
    """``[]`` states no basis, which a non-owner's claim is declined for."""
    session = _session().with_case(_case())
    with patch(
        "vultron.demo.actor_session.binding.post_to_trigger", return_value={}
    ) as post:
        session.quiet().notify_published(public_state_basis=[])
    assert post.call_args.kwargs["body"] == {
        "case_id": _CASE_ID,
        "public_state_basis": [],
    }


def test_own_publication_basis_names_the_advisory_for_a_urn_case() -> None:
    from vultron.demo.actor_session.progress_triggers import (
        own_publication_basis,
    )

    basis = own_publication_basis(_ACTOR_ID, "urn:uuid:1234", authored_at())
    (evidence,) = basis.evidence
    assert evidence.url.href == f"{_ACTOR_ID}/advisories/1234"
