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
"""The triggers a joined participant answers the full-case Invite with (CM-11-011).

Each of Accept / TentativeReject / Reject carries the participant's own ledger
position, and fails closed until its ledger copy reaches the Invite's floor
(SYNC-10-004, CM-11-012).
"""

from collections.abc import Iterator
from typing import Never, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.received import archive_received, case_stub
from test.support.trigger_results import activity_of
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.received_archive import read_received_as_received
from vultron.core.behaviors.act_inputs import KeySource, tree_inputs
from vultron.core.behaviors.act_keys import CASE_ID, INVITE_FLOOR, INVITE_ID
from vultron.core.behaviors.case.nodes.reply_position_lookup import (
    FindHeldFullCaseInviteNode,
)
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.received_activity_view import ReceivedActivityView
from vultron.core.models.use_case_result import ActivityResult
from vultron.core.ports.received_activity_loader import ReceivedActivityLoader
from vultron.core.use_cases.triggers.full_case_invite import (
    SvcAcceptFullCaseInviteUseCase,
    SvcRejectFullCaseInviteUseCase,
    SvcTentativeRejectFullCaseInviteUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptFullCaseInviteTriggerRequest,
    RejectFullCaseInviteTriggerRequest,
    TentativeRejectFullCaseInviteTriggerRequest,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.semantic_registry import extract_received_activity
from vultron.wire.as2.factories import (
    rm_invite_to_case_activity,
    rm_invite_to_full_case_activity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_MANAGER = "https://example.org/actors/manager-full-invite"

_CASES = [
    pytest.param(
        SvcAcceptFullCaseInviteUseCase,
        AcceptFullCaseInviteTriggerRequest,
        "Accept",
        id="accept",
    ),
    pytest.param(
        SvcTentativeRejectFullCaseInviteUseCase,
        TentativeRejectFullCaseInviteTriggerRequest,
        "TentativeReject",
        id="tentative-reject",
    ),
    pytest.param(
        SvcRejectFullCaseInviteUseCase,
        RejectFullCaseInviteTriggerRequest,
        "Reject",
        id="reject",
    ),
]


@pytest.fixture
def participant() -> Iterator[tuple[as_Service, SqliteDataLayer, str, str]]:
    """A participant store holding the case (empty ledger) and its genesis."""
    actor = make(as_Service, name="Participant")
    reset_datalayer(actor.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.clear_all()
    dl.create(actor)
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/full-invite-trigger",
        name="FULL-INVITE",
        attributed_to=_MANAGER,
    )
    dl.create(case)
    yield actor, dl, case.id_, case.genesis_hash
    dl.clear_all()
    dl.close()
    reset_datalayer(actor.id_)


def _hold_invite(
    dl: SqliteDataLayer, actor: as_Service, case_id: str, floor: LedgerPosition
) -> str:
    invite = rm_invite_to_full_case_activity(
        actor,
        case_stub(case_id),
        floor,
        actor=_MANAGER,
        to=[actor.id_],
        id_=f"{case_id}/invitations/full-{floor.log_index}",
        at=authored_at(),
    )
    archive_received(dl, invite)
    return invite.id_


def _run(
    use_case: type[
        SvcAcceptFullCaseInviteUseCase
        | SvcRejectFullCaseInviteUseCase
        | SvcTentativeRejectFullCaseInviteUseCase
    ],
    request: AcceptFullCaseInviteTriggerRequest
    | RejectFullCaseInviteTriggerRequest
    | TentativeRejectFullCaseInviteTriggerRequest,
    dl: SqliteDataLayer,
) -> ActivityResult:
    return run_in_act(
        use_case(
            dl,
            request,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )


@pytest.mark.spec("CM-11-034")
@pytest.mark.parametrize(("use_case", "request_class", "kind"), _CASES)
def test_reply_carries_the_participants_own_position(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    use_case: type[
        SvcAcceptFullCaseInviteUseCase
        | SvcRejectFullCaseInviteUseCase
        | SvcTentativeRejectFullCaseInviteUseCase
    ],
    request_class: type[
        AcceptFullCaseInviteTriggerRequest
        | RejectFullCaseInviteTriggerRequest
        | TentativeRejectFullCaseInviteTriggerRequest
    ],
    kind: str,
) -> None:
    """An empty ledger is at its floor, so the reply is sent at (-1, genesis)."""
    actor, dl, case_id, genesis = participant
    floor = LedgerPosition(log_index=-1, entry_hash=genesis)
    invite_id = _hold_invite(dl, actor, case_id, floor)

    result = _run(
        use_case,
        request_class(actor_id=actor.id_, invite_id=invite_id),
        dl,
    )

    activity = activity_of(result)
    assert activity["type"] == kind
    assert activity["to"] == [_MANAGER]
    assert LedgerPosition.model_validate(
        activity["ledgerPosition"]
    ) == LedgerPosition(log_index=-1, entry_hash=genesis)
    assert activity["ledgerPosition"] == {
        "logIndex": -1,
        "entryHash": genesis,
    }
    assert "content" not in activity


@pytest.mark.spec("SYNC-10-004")
@pytest.mark.parametrize(("use_case", "request_class", "kind"), _CASES)
def test_reply_fails_closed_until_the_ledger_reaches_the_floor(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    use_case: type[
        SvcAcceptFullCaseInviteUseCase
        | SvcRejectFullCaseInviteUseCase
        | SvcTentativeRejectFullCaseInviteUseCase
    ],
    request_class: type[
        AcceptFullCaseInviteTriggerRequest
        | RejectFullCaseInviteTriggerRequest
        | TentativeRejectFullCaseInviteTriggerRequest
    ],
    kind: str,
) -> None:
    actor, dl, case_id, _genesis = participant
    invite_id = _hold_invite(
        dl, actor, case_id, LedgerPosition(log_index=4, entry_hash="ab" * 32)
    )

    with pytest.raises(VultronInvalidStateTransitionError, match="caught up"):
        _run(
            use_case,
            request_class(actor_id=actor.id_, invite_id=invite_id),
            dl,
        )
    assert dl.outbox_list() == []


@pytest.mark.spec("CM-11-011")
@pytest.mark.parametrize(("use_case", "request_class", "kind"), _CASES)
def test_reply_to_something_that_is_not_a_full_case_invite_is_refused(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    use_case: type[
        SvcAcceptFullCaseInviteUseCase
        | SvcRejectFullCaseInviteUseCase
        | SvcTentativeRejectFullCaseInviteUseCase
    ],
    request_class: type[
        AcceptFullCaseInviteTriggerRequest
        | RejectFullCaseInviteTriggerRequest
        | TentativeRejectFullCaseInviteTriggerRequest
    ],
    kind: str,
) -> None:
    actor, dl, case_id, _genesis = participant
    # A stub Invite names the case through its stub, so it is no full-case
    # Invite and sets no floor, though it states its sender's ledger
    # position like every case activity (SYNC-18-001).
    stub_like = rm_invite_to_case_activity(
        actor,
        case=case_stub(case_id),
        actor=_MANAGER,
        to=[actor.id_],
        at=authored_at(),
    )
    archive_received(dl, stub_like)

    with pytest.raises(VultronValidationError, match="sets no ledger floor"):
        _run(
            use_case,
            request_class(actor_id=actor.id_, invite_id=stub_like.id_),
            dl,
        )
    assert dl.outbox_list() == []


@pytest.mark.spec("CM-11-031")
def test_reply_to_an_invite_naming_no_case_is_refused(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An Invite that sets a floor but names no case is no full-case Invite
    (CM-11-031): refused with a 422, nothing sent."""
    from vultron.core.behaviors.case.nodes import (
        reply_position_lookup as module,
    )

    actor, dl, case_id, genesis = participant
    invite_id = _hold_invite(
        dl, actor, case_id, LedgerPosition(log_index=-1, entry_hash=genesis)
    )

    def _caseless(
        dl_: ReceivedActivityLoader, activity_id: str, label: str
    ) -> ReceivedActivityView:
        held = extract_received_activity(
            read_received_as_received(dl, activity_id)
        )
        return ReceivedActivityView(held.model_copy(update={"object_": None}))

    monkeypatch.setattr(module, "read_received_activity", _caseless)

    with pytest.raises(VultronValidationError, match="names no case"):
        _run(
            SvcAcceptFullCaseInviteUseCase,
            AcceptFullCaseInviteTriggerRequest(
                actor_id=actor.id_, invite_id=invite_id
            ),
            dl,
        )
    assert dl.outbox_list() == []


@pytest.mark.spec("SYNC-10-004")
def test_reply_fails_closed_with_409_when_the_ledger_has_a_gap(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A copy not contiguous from genesis has not caught up, whatever its
    tail (SYNC-10-004): the reply is refused before anything is sent."""
    from vultron.core.behaviors.case.nodes import (
        reply_position_lookup as module,
    )

    actor, dl, case_id, genesis = participant
    invite_id = _hold_invite(
        dl, actor, case_id, LedgerPosition(log_index=-1, entry_hash=genesis)
    )

    def _gapped(*_args: object, **_kwargs: object) -> tuple[bool, str]:
        return False, "not contiguous from genesis"

    monkeypatch.setattr(module, "is_ledger_fresh_for_case", _gapped)

    with pytest.raises(
        VultronInvalidStateTransitionError, match="not contiguous"
    ):
        _run(
            SvcAcceptFullCaseInviteUseCase,
            AcceptFullCaseInviteTriggerRequest(
                actor_id=actor.id_, invite_id=invite_id
            ),
            dl,
        )
    assert dl.outbox_list() == []


@pytest.mark.spec("SYNC-10-004")
def test_reply_fails_closed_with_409_when_the_tail_cannot_be_read(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreadable ledger position is a retryable refusal, never a 422."""
    from vultron.core.behaviors.case.nodes import (
        reply_position_lookup as module,
    )

    actor, dl, case_id, genesis = participant
    invite_id = _hold_invite(
        dl, actor, case_id, LedgerPosition(log_index=-1, entry_hash=genesis)
    )

    def _unreadable(*_args: object, **_kwargs: object) -> Never:
        raise VultronValidationError("genesis hash unavailable")

    monkeypatch.setattr(module, "stated_ledger_position", _unreadable)

    with pytest.raises(VultronInvalidStateTransitionError, match="caught up"):
        _run(
            SvcAcceptFullCaseInviteUseCase,
            AcceptFullCaseInviteTriggerRequest(
                actor_id=actor.id_, invite_id=invite_id
            ),
            dl,
        )
    assert dl.outbox_list() == []


@pytest.mark.spec("CM-11-011")
def test_reply_names_the_case_by_uri_when_the_held_invite_carries_it_inline(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An Invite held with its case as a mapping still names the case by URI.

    The full-case Invite carries its case in ``object`` (ADR-0205); reading
    the case id off a mapping as ``str(<mapping>)`` made the ledger look
    empty and the reply failed closed with a 409 (#4051).
    """
    from vultron.core.behaviors.case.nodes import (
        reply_position_lookup as module,
    )

    actor, dl, case_id, genesis = participant
    floor = LedgerPosition(log_index=-1, entry_hash=genesis)
    invite_id = _hold_invite(dl, actor, case_id, floor)

    def _inline(
        dl_: ReceivedActivityLoader, activity_id: str, label: str
    ) -> ReceivedActivityView:
        # The archived Invite's view, with its case carried inline.
        held = extract_received_activity(
            read_received_as_received(dl, activity_id)
        )
        return ReceivedActivityView(
            held.model_copy(
                update={
                    "object_": {"id": case_id, "type": "VulnerabilityCase"}
                }
            )
        )

    monkeypatch.setattr(module, "read_received_activity", _inline)

    result = _run(
        SvcAcceptFullCaseInviteUseCase,
        AcceptFullCaseInviteTriggerRequest(
            actor_id=actor.id_, invite_id=invite_id
        ),
        dl,
    )

    assert activity_of(result)["type"] == "Accept"


@pytest.mark.spec("BT-25-009")
@pytest.mark.parametrize(("use_case", "request_class", "kind"), _CASES)
def test_reply_to_an_invite_never_received_is_not_found(
    participant: tuple[as_Service, SqliteDataLayer, str, str],
    use_case: type[
        SvcAcceptFullCaseInviteUseCase
        | SvcRejectFullCaseInviteUseCase
        | SvcTentativeRejectFullCaseInviteUseCase
    ],
    request_class: type[
        AcceptFullCaseInviteTriggerRequest
        | RejectFullCaseInviteTriggerRequest
        | TentativeRejectFullCaseInviteTriggerRequest
    ],
    kind: str,
) -> None:
    """The tree's Invite lookup refuses an Invite this actor does not hold
    with a 404 naming it, and nothing is sent."""
    actor, dl, case_id, _genesis = participant
    missing = f"{case_id}/invitations/never-sent"

    with pytest.raises(VultronNotFoundError, match="full-case Invite"):
        _run(
            use_case,
            request_class(actor_id=actor.id_, invite_id=missing),
            dl,
        )
    assert dl.outbox_list() == []


class _UntouchableStore:
    """A store any use of which fails the test: ``_prepare()`` reads none."""

    def __getattr__(self, name: str) -> Never:
        raise AssertionError(f"_prepare() used the store: .{name}")


@pytest.mark.spec("BT-25-009")
def test_prepare_copies_the_request_and_reads_nothing() -> None:
    """The Invite is the tree's to load (BT-25-009): ``_prepare()`` runs
    with no trigger port to load it through and a store that fails on any
    use."""
    actor_id = "https://example.org/actors/participant"
    invite_id = "https://example.org/cases/c/invitations/full-0"
    store = cast(SqliteDataLayer, _UntouchableStore())
    use_case = SvcAcceptFullCaseInviteUseCase(
        store,
        AcceptFullCaseInviteTriggerRequest(
            actor_id=actor_id, invite_id=invite_id
        ),
        trigger_activity=None,
        clock=SystemClock(),
        **use_case_ports(store),
    )

    use_case._prepare()

    assert use_case._actor_id == actor_id
    assert use_case._invite_id == invite_id


@pytest.mark.spec("BT-25-011")
def test_the_invite_lookup_is_the_one_source_of_the_case_and_the_floor() -> (
    None
):
    """The runner seeds ``/invite_id`` from the request; the case and the
    floor come from the Invite the lookup loads, never from a seed."""
    sources = tree_inputs(FindHeldFullCaseInviteNode({})).sources
    assert sources == {
        INVITE_ID: KeySource.SEEDED,
        CASE_ID: KeySource.PUBLISHED,
        INVITE_FLOOR: KeySource.PUBLISHED,
    }
