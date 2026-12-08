"""Unit tests for the shared case-invite chain (DEMOMA-17-001, #4192)."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from test.demo._helpers import mock_actor, mock_case
from test.support.signatures import signature_of
from vultron.demo.actor_session import ActorSession
from vultron.demo.helpers import invite_chain
from vultron.demo.helpers.invite_chain import (
    CaseInviter,
    EmittedBy,
    answer_case_invite,
    chain as invite_runs,
    invite_and_await_delivery,
    links as invite_links,
    run_case_invite_chain,
)
from vultron.demo.helpers.polling import LATE_JOINER_REPLICA_TIMEOUT
from vultron.demo.utils.failures import _demo_failures
from vultron.enums.roles import CVDRole

#: Clear the process-global failure accumulator around every test.
pytestmark = pytest.mark.usefixtures("fresh_demo_failures")


@pytest.fixture(autouse=True)
def stub_summary_seed() -> None:
    """Override the conftest stub: these tests exercise the real seed."""
    return


@pytest.fixture(autouse=True)
def stub_full_case_reply() -> None:
    """Override the conftest stub: these tests exercise the real reply."""
    return


@pytest.fixture
def chain_mocks() -> Iterator[SimpleNamespace]:
    """Stub every collaborator the chain calls; yield them by name."""
    with (
        patch.object(
            ActorSession,
            "invite_actor_to_case",
            return_value=SimpleNamespace(activity=MagicMock(id_="urn:t:inv")),
        ) as invite,
        patch.object(ActorSession, "accept_case_invite") as accept,
        patch.object(ActorSession, "reject_case_invite") as reject,
        patch.object(
            invite_links,
            "find_case_invite_for_actor",
            return_value="urn:t:invite",
        ) as find,
        patch.object(invite_links, "assert_received_from") as received,
        patch.object(invite_links, "wait_for_case_on_container") as replica,
        patch.object(
            invite_links,
            "find_full_case_invite_for_actor",
            return_value="urn:t:full-invite",
        ) as full_invite,
        patch.object(
            invite_links, "wait_for_replica_ledger_coverage"
        ) as coverage,
        patch.object(ActorSession, "accept_full_case_invite") as full_reply,
    ):
        yield SimpleNamespace(
            invite=invite,
            accept=accept,
            reject=reject,
            find=find,
            received=received,
            replica=replica,
            full_invite=full_invite,
            coverage=coverage,
            full_reply=full_reply,
        )


#: The acts of an accepting chain, in the order one copy of the links runs
#: them: the invite trigger, the delivery lookup, the Accept, the case
#: replica, the full-case Invite, the ledger-coverage wait, and the reply.
#: Named once, so the whole chain and the two halves are pinned against the
#: same sequence rather than each against a list of its own (#5533).
_ACCEPT_CHAIN_ORDER = (
    "invite",
    "find",
    "accept",
    "replica",
    "full_invite",
    "coverage",
    "full_reply",
)


def _in_call_order(chain_mocks: SimpleNamespace) -> MagicMock:
    """Attach every chain mock to one parent, which records their order.

    Call before the chain runs: a parent mock records the calls its children
    receive after they are attached, so the returned mock's ``mock_calls``
    is the sequence of acts, by the name ``chain_mocks`` gives each.
    """
    parent = MagicMock()
    for name in _ACCEPT_CHAIN_ORDER:
        parent.attach_mock(getattr(chain_mocks, name), name)
    return parent


def _call_names(parent: MagicMock) -> list[str]:
    """The names of the acts *parent* recorded, in order."""
    return [name for name, _args, _kwargs in parent.mock_calls]


def _run(**overrides: Any) -> None:
    kwargs: dict[str, Any] = dict(
        case=mock_case(),
        invitee_name="Vendor",
        invitee_client=MagicMock(),
        invitee=mock_actor("urn:t:vendor"),
        invitee_in_own_container=mock_actor("urn:t:vendor"),
        inviter=CaseInviter(
            name="Coordinator",
            client=MagicMock(),
            actor=mock_actor("urn:t:coord"),
            role=CVDRole.VENDOR,
        ),
    )
    kwargs.update(overrides)
    run_case_invite_chain(**kwargs)


def test_accept_path_invites_finds_accepts_and_waits_for_replica(
    chain_mocks: SimpleNamespace,
) -> None:
    ran = []
    ordered = _in_call_order(chain_mocks)
    _run(then=lambda: ran.append(True))

    assert _call_names(ordered) == list(_ACCEPT_CHAIN_ORDER)
    chain_mocks.invite.assert_called_once()
    assert chain_mocks.invite.call_args.kwargs == {
        "invitee_id": "urn:t:vendor",
        "roles": [CVDRole.VENDOR],
    }
    chain_mocks.accept.assert_called_once_with(invite_id="urn:t:invite")
    chain_mocks.reject.assert_not_called()
    chain_mocks.replica.assert_called_once()
    chain_mocks.full_invite.assert_called_once()
    assert (
        chain_mocks.full_invite.call_args.kwargs["invitee_id"]
        == "urn:t:vendor"
    )
    chain_mocks.full_reply.assert_called_once_with(
        invite_id="urn:t:full-invite"
    )
    assert ran == [True]
    assert _demo_failures == []


@pytest.mark.spec("CM-11-011")
@pytest.mark.parametrize(
    "role",
    [CVDRole.VENDOR, CVDRole.COORDINATOR, CVDRole.OBSERVER],
)
def test_every_invitee_replies_to_the_full_case_invite(
    chain_mocks: SimpleNamespace, role: CVDRole
) -> None:
    """Whatever its role, a joined invitee judges the case by replying."""
    _run(
        inviter=CaseInviter(
            name="Coordinator",
            client=MagicMock(),
            actor=mock_actor("urn:t:coord"),
            role=role,
        )
    )

    chain_mocks.full_reply.assert_called_once_with(
        invite_id="urn:t:full-invite"
    )
    assert _demo_failures == []


@pytest.mark.spec("SYNC-10-004")
def test_reply_waits_for_ledger_coverage_against_the_inviters_container(
    chain_mocks: SimpleNamespace,
) -> None:
    """The reply trigger fails closed below the floor, so coverage comes first."""
    order: list[str] = []
    chain_mocks.coverage.side_effect = lambda *a, **k: order.append("coverage")
    chain_mocks.full_reply.side_effect = lambda **k: order.append("reply")
    inviter_client = MagicMock()

    _run(
        inviter=CaseInviter(
            name="Coordinator",
            client=inviter_client,
            actor=mock_actor("urn:t:coord"),
            role=CVDRole.COORDINATOR,
        )
    )

    assert order == ["coverage", "reply"]
    assert chain_mocks.coverage.call_args.args[0] is inviter_client


@pytest.mark.spec("SYNC-10-004")
def test_recommend_path_waits_for_coverage_on_the_ledger_client(
    chain_mocks: SimpleNamespace,
) -> None:
    """With no inviter (ADR-0026) the coverage wait still runs, never skipped."""
    ledger_client = MagicMock()

    _run(inviter=None, ledger_client=ledger_client)

    assert chain_mocks.coverage.call_args.args[0] is ledger_client
    chain_mocks.full_reply.assert_called_once()


@pytest.mark.spec("SYNC-10-004")
def test_accepting_chain_without_any_ledger_client_is_refused(
    chain_mocks: SimpleNamespace,
) -> None:
    """A skipped coverage wait would race the fail-closed reply trigger."""
    with pytest.raises(ValueError, match="ledger coverage"):
        _run(inviter=None)

    chain_mocks.accept.assert_not_called()
    chain_mocks.full_reply.assert_not_called()


# ---------------------------------------------------------------------------
# The chain in two halves, for a composed story (#5533)
# ---------------------------------------------------------------------------


def _halves(**overrides: Any) -> dict[str, Any]:
    """The arguments both halves share, as :func:`_run` builds them."""
    kwargs: dict[str, Any] = dict(
        case=mock_case(),
        invitee_name="Vendor",
        invitee_client=MagicMock(),
        invitee=mock_actor("urn:t:vendor"),
    )
    kwargs.update(overrides)
    return kwargs


def test_the_two_halves_invite_then_answer_like_the_whole_chain(
    chain_mocks: SimpleNamespace,
) -> None:
    """The split form reaches the same acts, in the same order.

    Pinned against ``_ACCEPT_CHAIN_ORDER``, the sequence the whole chain is
    pinned against too, rather than against independent per-mock assertions
    that hold for any order.
    """
    shared = _halves()
    ordered = _in_call_order(chain_mocks)
    delivered = invite_and_await_delivery(
        inviter=CaseInviter(
            name="Coordinator",
            client=MagicMock(),
            actor=mock_actor("urn:t:coord"),
            role=CVDRole.VENDOR,
        ),
        **shared,
    )
    assert delivered == "urn:t:invite"

    answer_case_invite(
        invite_id=delivered,
        invitee_in_own_container=mock_actor("urn:t:vendor"),
        authority_client=MagicMock(),
        **shared,
    )

    assert _call_names(ordered) == list(_ACCEPT_CHAIN_ORDER)
    chain_mocks.invite.assert_called_once()
    chain_mocks.find.assert_called_once()
    chain_mocks.accept.assert_called_once_with(invite_id="urn:t:invite")
    chain_mocks.replica.assert_called_once()
    chain_mocks.full_reply.assert_called_once()
    assert _demo_failures == []


def test_an_undelivered_invite_leaves_the_second_half_nothing_to_answer(
    chain_mocks: SimpleNamespace,
) -> None:
    """EDF-06-005: the answer is skipped and recorded, never attempted."""
    chain_mocks.find.side_effect = AssertionError("timed out")
    shared = _halves()

    delivered = invite_and_await_delivery(
        inviter=CaseInviter(
            name="Coordinator",
            client=MagicMock(),
            actor=mock_actor("urn:t:coord"),
            role=CVDRole.VENDOR,
        ),
        **shared,
    )
    assert delivered is None

    answer_case_invite(
        invite_id=delivered,
        invitee_in_own_container=mock_actor("urn:t:vendor"),
        authority_client=MagicMock(),
        **shared,
    )

    chain_mocks.accept.assert_not_called()
    chain_mocks.reject.assert_not_called()
    assert len(_demo_failures) == 2


@pytest.mark.spec("SYNC-10-004")
def test_the_second_half_refuses_an_accept_with_no_ledger_client(
    chain_mocks: SimpleNamespace,
) -> None:
    """The same refusal the whole chain makes, at the other entry point."""
    with pytest.raises(ValueError, match="ledger coverage"):
        answer_case_invite(
            invite_id="urn:t:invite",
            invitee_in_own_container=mock_actor("urn:t:vendor"),
            **_halves(),
        )

    chain_mocks.accept.assert_not_called()


def test_the_second_half_rejects_without_a_ledger_client(
    chain_mocks: SimpleNamespace,
) -> None:
    """A rejecting invitee waits on no coverage, so it needs none."""
    answer_case_invite(
        invite_id="urn:t:invite",
        invitee_in_own_container=mock_actor("urn:t:vendor"),
        respond="reject",
        **_halves(),
    )

    chain_mocks.reject.assert_called_once_with(invite_id="urn:t:invite")
    chain_mocks.accept.assert_not_called()


def test_undelivered_full_case_invite_skips_the_reply(
    chain_mocks: SimpleNamespace,
) -> None:
    chain_mocks.full_invite.side_effect = AssertionError("timed out")

    _run()

    chain_mocks.full_reply.assert_not_called()
    assert len(_demo_failures) == 1


def test_reject_path_rejects_and_awaits_no_replica(
    chain_mocks: SimpleNamespace,
) -> None:
    _run(respond="reject")

    chain_mocks.reject.assert_called_once_with(invite_id="urn:t:invite")
    chain_mocks.accept.assert_not_called()
    chain_mocks.replica.assert_not_called()
    chain_mocks.full_invite.assert_not_called()
    chain_mocks.full_reply.assert_not_called()
    assert _demo_failures == []


def test_recommend_path_has_no_inviter_and_triggers_no_invite(
    chain_mocks: SimpleNamespace,
) -> None:
    _run(inviter=None, ledger_client=MagicMock())

    chain_mocks.invite.assert_not_called()
    chain_mocks.find.assert_called_once()
    chain_mocks.accept.assert_called_once_with(invite_id="urn:t:invite")


def test_timeouts_are_forwarded(chain_mocks: SimpleNamespace) -> None:
    _run(invite_timeout=90.0, replica_timeout=42.0)

    assert chain_mocks.find.call_args.kwargs["timeout_seconds"] == 90.0
    assert chain_mocks.replica.call_args.kwargs["timeout_seconds"] == 42.0


def test_replica_timeout_defaults_to_the_late_joiner_budget(
    chain_mocks: SimpleNamespace,
) -> None:
    """The invitee adopts its first copy only after its whole backfill
    (SYNC-16-007), so the replica wait is a late joiner's catch-up."""
    _run()

    assert (
        chain_mocks.replica.call_args.kwargs["timeout_seconds"]
        == LATE_JOINER_REPLICA_TIMEOUT
    )


def test_a_shorter_replica_timeout_is_raised_to_the_late_joiner_budget(
    chain_mocks: SimpleNamespace,
) -> None:
    _run(replica_timeout=LATE_JOINER_REPLICA_TIMEOUT / 2)

    assert (
        chain_mocks.replica.call_args.kwargs["timeout_seconds"]
        == LATE_JOINER_REPLICA_TIMEOUT
    )


def test_failed_invite_trigger_skips_every_dependent(
    chain_mocks: SimpleNamespace,
) -> None:
    chain_mocks.invite.side_effect = RuntimeError("trigger failed")
    ran = []

    _run(then=lambda: ran.append(True))

    chain_mocks.find.assert_not_called()
    chain_mocks.accept.assert_not_called()
    chain_mocks.replica.assert_not_called()
    assert ran == []
    assert len(_demo_failures) == 1
    assert (
        "Coordinator invites Vendor with CVDRole.VENDOR" in (_demo_failures[0])
    )


def test_undelivered_invite_skips_the_answer_and_what_follows(
    chain_mocks: SimpleNamespace,
) -> None:
    chain_mocks.find.side_effect = AssertionError("timed out")
    ran = []

    _run(then=lambda: ran.append(True))

    chain_mocks.accept.assert_not_called()
    chain_mocks.replica.assert_not_called()
    assert ran == []
    assert len(_demo_failures) == 1
    assert (
        "Vendor invite delivered to Vendor's DataLayer" in (_demo_failures[0])
    )


def test_sender_check_runs_before_the_answer(
    chain_mocks: SimpleNamespace,
) -> None:
    order: list[str] = []
    chain_mocks.received.side_effect = lambda *a, **k: order.append("check")
    chain_mocks.accept.side_effect = lambda *a, **k: order.append("accept")

    _run(
        expect_emitted_by=EmittedBy(
            case_actor_id="urn:t:case-actor", consequence="it would misroute"
        )
    )

    assert order == ["check", "accept"]
    assert chain_mocks.received.call_args.args[1:] == (
        "urn:t:invite",
        "urn:t:case-actor",
        "it would misroute",
    )
    chain_mocks.accept.assert_called_once()


def test_failed_sender_check_is_recorded_but_does_not_block_the_answer(
    chain_mocks: SimpleNamespace,
) -> None:
    chain_mocks.received.side_effect = AssertionError("emitted by participant")

    _run(
        expect_emitted_by=EmittedBy(case_actor_id="x", consequence="y"),
    )

    chain_mocks.accept.assert_called_once()
    assert len(_demo_failures) == 1


def test_failed_replica_wait_is_recorded_and_then_still_runs(
    chain_mocks: SimpleNamespace,
) -> None:
    chain_mocks.replica.side_effect = AssertionError("no replica")
    ran = []

    _run(then=lambda: ran.append(True))

    assert ran == [True]
    assert len(_demo_failures) == 1


def test_then_runs_after_a_reject(chain_mocks: SimpleNamespace) -> None:
    ran = []

    _run(respond="reject", then=lambda: ran.append(True))

    assert ran == [True]
    chain_mocks.replica.assert_not_called()


def test_the_chain_takes_no_hook_between_delivery_and_the_answer() -> None:
    """An invitee's decision is a fragment boundary, not a hook (#5537).

    A story splits the chain into ``invite_and_await_delivery`` and
    ``answer_case_invite`` and places its ``choose(...)`` between them, which
    is what gives the mark the invitee's own role to check (CM-17-003,
    DEMOCI-11-019).  A hook on this function would be a second way to put a
    step there, and the two could disagree about where the decision falls.

    Pinned as the whole parameter set rather than by forbidding the name
    ``before_answer``, which a hook re-added as ``on_decision`` or ``decide``
    would pass.  Both the public entry point and the private step that ran the
    hook are pinned, so moving it one level down does not hide it.
    """
    assert set(signature_of(run_case_invite_chain).parameters) == {
        "case",
        "invitee_name",
        "invitee_client",
        "invitee",
        "invitee_in_own_container",
        "inviter",
        "case_manager_client",
        "ledger_client",
        "respond",
        "invite_timeout",
        "replica_timeout",
        "expect_emitted_by",
        "reply_timeout",
        "then",
    }
    assert set(signature_of(invite_links._await_and_answer).parameters) == {
        "case",
        "invitee_name",
        "invitee_client",
        "invitee",
        "invitee_in_own_container",
        "gate_label",
        "respond",
        "invite_timeout",
        "replica_timeout",
        "expect_emitted_by",
        "reply_timeout",
        "authority_client",
        "then",
    }


def test_step_and_gate_labels_are_pinned(chain_mocks: SimpleNamespace) -> None:
    """Scenario logs and CI triage grep these labels; changing one is visible."""
    labels: list[str] = []
    real_step, real_gate, real_check = (
        invite_links.demo_step,
        invite_links.demo_gate,
        invite_links.demo_check,
    )

    def recording(
        real: Callable[..., AbstractContextManager[None]],
    ) -> Callable[..., AbstractContextManager[None]]:
        def wrapper(
            label: str, *a: Any, **k: Any
        ) -> AbstractContextManager[None]:
            labels.append(label)
            return real(label, *a, **k)

        return wrapper

    with (
        patch.object(invite_links, "demo_step", recording(real_step)),
        patch.object(invite_runs, "demo_step", recording(real_step)),
        patch.object(invite_links, "demo_gate", recording(real_gate)),
        patch.object(invite_runs, "demo_gate", recording(real_gate)),
        patch.object(invite_links, "demo_check", recording(real_check)),
    ):
        _run(
            expect_emitted_by=EmittedBy(case_actor_id="x", consequence="y"),
        )

    assert labels == [
        "Coordinator invites Vendor with CVDRole.VENDOR",
        "Vendor invite delivered to Vendor's DataLayer",
        "Vendor invite was emitted as the CaseActor (PCR-08-008)",
        "Vendor accepts the case invitation",
        "Vendor's DataLayer received case replica",
        "Vendor received the full-case Invite",
        "Vendor accepts the full-case Invite",
    ]


def test_chain_seeds_stub_summary_on_case_manager_before_inviting(
    chain_mocks: SimpleNamespace,
) -> None:
    """The CASE_MANAGER and the inviter build their Invites from their own
    case copies, which have no ``stub_summary`` until seeded (CM-17-010,
    MV-10-001, #4285)."""
    order: list[str] = []
    manager_client = MagicMock()
    chain_mocks.invite.side_effect = lambda *a, **k: (
        order.append("invite"),
        SimpleNamespace(activity=MagicMock(id_="urn:t:inv")),
    )[1]
    with (
        patch.object(
            invite_links,
            "find_case_actor_participant_id",
            return_value="urn:t:case-actor",
        ),
        patch.object(
            invite_links,
            "get_actor_by_id",
            return_value=mock_actor("urn:t:ca"),
        ) as get_actor,
        patch.object(
            ActorSession,
            "set_stub_summary",
            side_effect=lambda *a, **k: order.append("seed"),
        ) as seed,
    ):
        _run(case_manager_client=manager_client)

    get_actor.assert_called_once_with(manager_client, "urn:t:case-actor")
    # The CASE_MANAGER's copy, then the inviter's: the Case Owner's Invite
    # carries its own preview of the case (CM-17-007, CM-17-010).
    assert seed.call_count == 2
    assert order == ["seed", "seed", "invite"]


def test_chain_without_case_manager_client_does_not_seed(
    chain_mocks: SimpleNamespace,
) -> None:
    with patch.object(ActorSession, "set_stub_summary") as seed:
        _run()
    seed.assert_not_called()


def test_every_chain_with_an_inviter_is_ordered_after_a_seed() -> None:
    """The first inviter-triggered chain of a story must seed ``stub_summary``.

    Docker CI is the only place a missing seed shows (the in-process demo
    tests patch ``set_stub_summary`` out), so pin it statically: within each
    module that starts a chain, the first call passing ``inviter=`` must also
    pass ``case_manager_client=`` (#4285).

    Covers every module under ``helpers/`` and ``scenario/``, recursively: a
    family written as composition moves its invite into a shared fragment
    (#5533), which may sit in any helper module or split package, so a scan
    of ``scenario/`` alone, or of a list of family names, would pass over it
    (#5846).
    """
    import ast
    from pathlib import Path

    helpers_dir = Path(invite_chain.__file__).parent.parent
    scenario_dir = helpers_dir.parent / "scenario"
    starters = {"run_case_invite_chain", "invite_and_await_delivery"}
    # Every module of the scenario package, not only the ``*_demo.py``
    # scenarios: a chain started from a module beside them is a chain too.
    scenario_sources = sorted(scenario_dir.rglob("*.py"))
    # Every helper module, recursively: shared fragments live in flat
    # modules and in split packages alike (``coordinated_story/``,
    # ``vendor_story/``, ``owner_decision_story/``; #5592), and a family-name
    # glob passes over any family it does not name (#5846).
    fragment_sources = sorted(helpers_dir.rglob("*.py"))
    # ``fragment_sources`` cannot come back empty: ``helpers_dir`` is found
    # from ``invite_chain``, which lives under it. What keeps the fragment
    # half honest is the pins at the end, which name the modules a narrower
    # read would skip (#5533, #5846).
    assert scenario_sources, "no scenario module starts an invite chain"
    sources = scenario_sources + fragment_sources
    offenders = []
    seen_starters: set[str] = set()
    with_an_inviter: set[Path] = set()
    for path in sources:
        # Sorted by line, not taken in ``ast.walk`` order: walk is breadth
        # first, so "the first chain" read off it is whichever starter sits
        # shallowest in the tree rather than the one the module calls first
        # (#5534).
        calls = sorted(
            (
                node
                for node in ast.walk(ast.parse(path.read_text()))
                if isinstance(node, ast.Call)
                and getattr(node.func, "id", None) in starters
            ),
            key=lambda node: node.lineno,
        )
        seen_starters.update(
            name
            for node in calls
            if (name := getattr(node.func, "id", None)) is not None
        )
        first_invite = next(
            (
                node
                for node in calls
                if "inviter" in {k.arg for k in node.keywords}
            ),
            None,
        )
        if first_invite is not None:
            with_an_inviter.add(path)
        if first_invite is not None and "case_manager_client" not in {
            k.arg for k in first_invite.keywords
        }:
            offenders.append(
                f"{path.relative_to(helpers_dir.parent)}:{first_invite.lineno}"
            )
    assert not offenders, offenders
    # The scan found a call to each starter it looks for, so renaming one of
    # them fails here rather than silently emptying the check.
    assert seen_starters == starters, sorted(starters - seen_starters)
    # The guard on both halves: modules a family-name glob or a flat walk
    # passed over are read (#5846, #5825). rcvcv's own fragments sit inside
    # the scenario's own package, which a ``*_demo.py`` glob would skip, and
    # the handover starts an inviter chain from inside a split package: the
    # scan must not only list it but find that chain, so the check reaches it.
    rcvcv_fragments = scenario_dir / "rcvcv_demo" / "fragments.py"
    assert rcvcv_fragments in sources, sorted(map(str, sources))
    handover = helpers_dir / "owner_decision_story" / "handover.py"
    assert handover in with_an_inviter, sorted(map(str, with_an_inviter))
