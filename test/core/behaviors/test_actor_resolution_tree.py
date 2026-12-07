"""The peer-record subtree runs a real discovery backend with its ports wired.

:func:`~vultron.core.behaviors.actor_resolution_tree.create_peer_record_tree`
is composed into each trigger that names a peer, so a backend that reads
``self.datalayer`` in ``update()`` has had ``setup()`` and ``initialise()``
run (#2707).  A source that gives no record, a *no* or an *error*, leaves
the minimal peer (AKM-05-001); any other fault of the backend is an internal
error of the run, and nothing is recorded (BT-18-011, BTND-09-004).
"""

import asyncio
import logging
import threading
from collections.abc import Callable, Iterator
from datetime import timedelta

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.actor_resolution import BodyFetcher, peer_profile
from test.support.objects import make
from vultron.adapters.driven.actor_resolution import (
    HttpActorResolutionAdapter,
    StaticActorResolutionAdapter,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.http_actor_profile_fetch import (
    HttpActorProfileFetchAdapter,
)
from vultron.core.behaviors.actor_resolution_tree import (
    UnresolvedPeerFailsNode,
    create_peer_record_tree,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.call_out.answer import CallOutAnswer
from vultron.core.behaviors.call_out.backend import CallOutBackend
from vultron.core.behaviors.call_out.bundles.actor_resolution import (
    ACTOR_RESOLUTION_DETERMINISTIC,
    ActorResolutionCallOutBundle,
    actor_resolution_bundle,
)
from vultron.core.behaviors.call_out.capabilities.actor_resolution import (
    RESOLVED_ACTOR_KEY,
)
from vultron.core.behaviors.call_out.errors import CallOutBackendError
from vultron.core.behaviors.call_out.guard import TimeBoundedCallOut
from vultron.core.behaviors.helpers.ports_base import (
    DataLayerConditionWithPorts,
)
from vultron.core.models.actor import CoreActor, VultronOrganization
from vultron.core.use_cases.triggers._base.bt import (
    raise_for_failed_trigger_run,
)
from vultron.errors import (
    VultronActorProfileFetchError,
    VultronBTInternalError,
    VultronValidationError,
)

ACTING = "https://example.org/actors/acting"
PEER = "https://example.org/actors/peer"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    datalayer = SqliteDataLayer("sqlite:///:memory:", actor_id=ACTING)
    try:
        datalayer.clear_all()
        yield datalayer
    finally:
        datalayer.close()


def _directory_backend(
    seen: list[tuple[object, str | None]],
) -> Callable[[str], py_trees.behaviour.Behaviour]:
    """A backend class that records what its wired ports gave it."""

    class _DirectoryBackend(CallOutBackend, DataLayerConditionWithPorts):
        def initialise(self) -> None:
            self.datalayer = self.get_input("datalayer")
            self.actor_id = self.get_input("actor_id")

        def answer(self) -> CallOutAnswer:
            assert self.datalayer is not None
            seen.append((self.datalayer.read(PEER), self.actor_id))
            return CallOutAnswer.yes()

    return _DirectoryBackend


def _record_peer(
    dl: SqliteDataLayer,
    peer: str,
    bundle: ActorResolutionCallOutBundle = ACTOR_RESOLUTION_DETERMINISTIC,
) -> BTExecutionResult:
    """Run the subtree as a trigger's tree runs it, raising its refusal.

    The runner seeds ``/peer_actor_id`` and clears ``resolved_actor``
    (``SvcNamedPeerTriggerBase``).
    """
    result_out: dict[str, object] = {}
    tree = create_peer_record_tree(
        bundle.resolve_actor_factory, "peer_id", result_out
    )
    result = run_tree(
        BTBridge(datalayer=dl),
        tree,
        actor_id=ACTING,
        max_iterations=1,
        peer_actor_id=peer,
        resolved_actor=None,
    )
    raise_for_failed_trigger_run("test", tree, result, result_out)
    return result


def _record(dl: SqliteDataLayer, factory: object, peer: str = PEER) -> None:
    bundle = ActorResolutionCallOutBundle(
        resolve_actor_factory=factory  # type: ignore[arg-type]
    )
    _record_peer(dl, peer, bundle)


@pytest.mark.spec("AKM-05-002")
def test_real_backend_has_its_ports_when_the_peer_record_tree_ticks_it(
    dl: SqliteDataLayer,
) -> None:
    seen: list[tuple[object, str | None]] = []

    _record(dl, _directory_backend(seen))

    # The backend read the acting actor's store (no peer record yet) and ran
    # as the acting actor.
    assert seen == [(None, ACTING)]
    assert isinstance(dl.read(PEER), CoreActor)


def _counting_backend(calls: list[str]) -> type[CallOutBackend]:
    """A backend class that counts the times the seam asks it."""

    class _CountingBackend(CallOutBackend):
        def answer(self) -> CallOutAnswer:
            calls.append(self.name)
            return CallOutAnswer.yes()

    return _CountingBackend


@pytest.mark.spec("BT-18-039")
def test_known_peer_is_not_resolved_again(dl: SqliteDataLayer) -> None:
    held = make(
        CoreActor, id_=PEER, name="Held Peer", published=None, updated=None
    )
    dl.create(held)
    calls: list[str] = []

    _record(dl, _counting_backend(calls))

    assert calls == []
    stored = dl.read(PEER)
    assert isinstance(stored, CoreActor)
    assert stored.name == "Held Peer"


@pytest.mark.spec("BT-25-009")
def test_an_undeliverable_unknown_peer_is_refused_unasked(
    dl: SqliteDataLayer,
) -> None:
    """The tree refuses the id before the lookup, and nothing is recorded."""
    calls: list[str] = []

    with pytest.raises(VultronValidationError, match="deliverable actor URI"):
        _record(dl, _counting_backend(calls), peer="urn:uuid:peer")

    assert calls == []
    assert dl.read("urn:uuid:peer") is None


@pytest.mark.spec("BT-18-039")
def test_a_known_peer_is_kept_whatever_its_id(dl: SqliteDataLayer) -> None:
    """The deliverable-URI check is for a peer about to be minted only."""
    held = make(
        CoreActor,
        id_="urn:uuid:held-peer",
        name="Held Peer",
        published=None,
        updated=None,
    )
    dl.create(held)
    calls: list[str] = []

    _record(dl, _counting_backend(calls), peer=held.id_)

    assert calls == []


@pytest.mark.spec("BT-18-039")
def test_unknown_peer_is_resolved_before_it_is_recorded(
    dl: SqliteDataLayer,
) -> None:
    assert dl.read(PEER) is None
    calls: list[str] = []

    _record(dl, _counting_backend(calls))

    assert calls == ["ResolveActorDetails"]
    assert isinstance(dl.read(PEER), CoreActor)


@pytest.mark.spec("BTND-09-004")
def test_a_raising_backend_is_an_internal_error_and_records_nothing(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """A raise that is no *error* answer is the backend's fault, not a
    missing record, so it fails the run as an internal error."""

    class _Broken(CallOutBackend):
        def answer(self) -> CallOutAnswer:
            raise AttributeError("directory client not configured")

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(VultronBTInternalError, match="AttributeError"),
    ):
        _record(dl, _Broken)

    assert dl.read(PEER) is None
    assert "actor resolution returned" not in caplog.text


@pytest.mark.spec("BT-18-011")
def test_a_running_backend_is_an_internal_error_and_records_nothing(
    dl: SqliteDataLayer,
) -> None:
    class _Running(CallOutBackend):
        def update(self) -> Status:
            return Status.RUNNING

    with pytest.raises(VultronBTInternalError, match="BT-18-011"):
        _record(dl, _Running)

    assert dl.read(PEER) is None


class _Stopwatch:
    def __init__(self) -> None:
        self.now = 100.0

    def seconds(self) -> float:
        return self.now


@pytest.mark.spec("BT-18-027")
def test_a_budget_overrun_is_an_internal_error_and_records_nothing(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """An overrun is a ``CallOutBackendError`` but not the source's *error*
    answer: the late answer is discarded and the run fails, so no minimal
    peer stands in for the record the source was still giving."""
    stopwatch = _Stopwatch()

    class _Late(CallOutBackend):
        def answer(self) -> CallOutAnswer:
            stopwatch.now += 1.0
            return CallOutAnswer.yes()

    def _factory(name: str) -> py_trees.behaviour.Behaviour:
        return TimeBoundedCallOut(
            _Late(name),
            budget=timedelta(milliseconds=100),
            stopwatch=stopwatch,
        )

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(VultronBTInternalError, match="over its call-out time"),
    ):
        _record(dl, _factory)

    assert dl.read(PEER) is None
    assert "recording minimal peer" not in caplog.text


@pytest.mark.spec("AKM-05-016")
def test_a_caught_error_answer_closes_the_decorator_as_failed() -> None:
    """The decorator closes itself on the error it catches, as
    ``Decorator.tick`` does after ``update()``, so its ``terminate`` runs."""

    class _Unreachable(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            raise CallOutBackendError(self.name, "profile host unreachable")

    terminated: list[Status] = []

    class _Recording(UnresolvedPeerFailsNode):
        def terminate(self, new_status: Status) -> None:
            terminated.append(new_status)

    node = _Recording(_Unreachable("ResolveActorDetails"), "peer_id")

    for _ in node.tick():
        pass

    assert node.status == Status.FAILURE
    assert terminated == [Status.FAILURE]
    assert "profile host unreachable" in node.feedback_message


# --- ResolveActorDetails through ActorResolutionPort (#6306) -------------


class _Port:
    """An ``ActorResolutionPort`` answering with one record, or raising."""

    def __init__(
        self,
        record: CoreActor | None = None,
        error: Exception | None = None,
    ) -> None:
        self._record = record
        self._error = error
        self.asked: list[tuple[str, str]] = []

    def resolve_actor(
        self, actor_id: str, requester_id: str
    ) -> CoreActor | None:
        self.asked.append((actor_id, requester_id))
        if self._error is not None:
            raise self._error
        return self._record


def _peer_profile(actor_id: str = PEER) -> VultronOrganization:
    return peer_profile(actor_id, inbox=f"{actor_id}/inbox/")


def _record_through(dl: SqliteDataLayer, port: object) -> None:
    _record_peer(
        dl,
        PEER,
        actor_resolution_bundle(port),  # type: ignore[arg-type]
    )


def _is_minimal(stored: object) -> bool:
    return (
        type(stored) is CoreActor
        and stored.id_ == PEER
        and [
            k
            for k in ("published", "updated", "inbox", "outbox", "name")
            if getattr(stored, k, None) is not None
        ]
        == []
    )


@pytest.mark.spec("AKM-05-002")
def test_a_resolved_record_of_the_peer_is_stored(dl: SqliteDataLayer) -> None:
    profile = _peer_profile()
    port = _Port(profile)

    _record_through(dl, port)

    assert port.asked == [(PEER, ACTING)]
    stored = dl.read(PEER)
    assert isinstance(stored, VultronOrganization)
    assert stored.name == "Peer Org"
    assert stored.inbox == f"{PEER}/inbox/"


@pytest.mark.spec("AKM-05-002")
def test_a_static_adapter_profile_is_stored(dl: SqliteDataLayer) -> None:
    _record_through(dl, StaticActorResolutionAdapter([_peer_profile()]))

    stored = dl.read(PEER)
    assert isinstance(stored, VultronOrganization)
    assert stored.name == "Peer Org"


@pytest.mark.spec("AKM-05-001")
def test_a_static_adapter_with_no_profile_records_the_minimal_peer(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    other = _peer_profile(f"{PEER}-other")

    with caplog.at_level(logging.WARNING):
        _record_through(dl, StaticActorResolutionAdapter([other]))

    assert _is_minimal(dl.read(PEER))
    assert "actor resolution returned FAILURE" in caplog.text


@pytest.mark.spec("AKM-02-006")
def test_a_record_of_another_actor_is_never_stored_as_the_peer(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    impostor = _peer_profile(f"{PEER}-impostor")

    with caplog.at_level(logging.INFO):
        _record_through(dl, _Port(impostor))

    assert _is_minimal(dl.read(PEER))
    assert dl.read(impostor.id_) is None
    assert f"record of '{impostor.id_}'" in caplog.text


@pytest.mark.spec("AKM-05-001")
def test_a_source_that_cannot_be_asked_records_the_minimal_peer(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    port = _Port(error=VultronActorProfileFetchError("peer unreachable"))

    with caplog.at_level(logging.WARNING):
        _record_through(dl, port)

    assert _is_minimal(dl.read(PEER))
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any(
        "actor resolution returned FAILURE" in r.getMessage()
        and "peer unreachable" in r.getMessage()
        for r in warnings
    )


@pytest.mark.spec("AKM-05-001")
@pytest.mark.spec("AKM-02-006")
def test_the_deterministic_default_records_the_minimal_peer_quietly(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        _record_peer(dl, PEER)

    assert _is_minimal(dl.read(PEER))
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.spec("BTND-03-021")
def test_a_record_left_by_an_earlier_run_is_never_kept(
    dl: SqliteDataLayer,
) -> None:
    """A *yes* with no record keeps the minimal peer, not a stale one."""
    stale = py_trees.blackboard.Client(name="stale-writer")
    stale.register_key(RESOLVED_ACTOR_KEY, py_trees.common.Access.WRITE)
    stale.set(RESOLVED_ACTOR_KEY, _peer_profile())
    calls: list[str] = []

    _record(dl, _counting_backend(calls))

    assert calls == ["ResolveActorDetails"]
    assert _is_minimal(dl.read(PEER))
    # The run restores what it found, so it neither clears nor leaks the key.
    assert stale.get(RESOLVED_ACTOR_KEY).name == "Peer Org"
    stale.unregister_key(RESOLVED_ACTOR_KEY, clear=True)


def _live(fetcher: object, budget: float = 5.0) -> HttpActorResolutionAdapter:
    return HttpActorResolutionAdapter(
        fetcher,  # type: ignore[arg-type]
        budget=timedelta(seconds=budget),
    )


@pytest.mark.spec("AKM-05-002")
def test_a_live_adapter_profile_is_stored(dl: SqliteDataLayer) -> None:
    fetch = HttpActorProfileFetchAdapter(BodyFetcher.serving(_peer_profile()))

    _record_through(dl, _live(fetch))

    stored = dl.read(PEER)
    assert isinstance(stored, VultronOrganization)
    assert stored.name == "Peer Org"


@pytest.mark.spec("AKM-05-001")
@pytest.mark.spec("BT-18-015")
def test_a_slow_live_peer_is_an_error_answer_not_an_overrun(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """The adapter gives up inside the seam's budget, so the seam sees the
    adapter's *error*, naming the fetch, not a budget overrun (BT-18-027);
    the peer is recorded by its URI."""
    release = threading.Event()

    class _Blocking:
        async def fetch_profile(
            self, actor_id: str, requester_id: str
        ) -> VultronOrganization:
            while not release.is_set():
                await asyncio.sleep(0.01)
            return _peer_profile(actor_id)

    try:
        with caplog.at_level(logging.WARNING):
            _record_through(dl, _live(_Blocking(), budget=0.05))
    finally:
        release.set()

    assert _is_minimal(dl.read(PEER))
    assert "CallOutBudgetExceededError" not in caplog.text
    assert any(
        "actor resolution returned FAILURE" in r.getMessage()
        and "CallOutBackendError" in r.getMessage()
        and "took longer than the resolution budget" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.spec("BTND-09-004")
def test_a_port_that_raises_otherwise_fails_the_run(
    dl: SqliteDataLayer,
) -> None:
    """A raise that is not a fetch error is an adapter fault: the run fails
    as an internal error naming it, and nothing is recorded."""
    port = _Port(error=RuntimeError("adapter bug"))

    with pytest.raises(VultronBTInternalError, match="adapter bug"):
        _record_through(dl, port)

    assert dl.read(PEER) is None


@pytest.mark.spec("BTND-03-021")
def test_a_wrong_typed_resolved_actor_fails_the_whole_run(
    dl: SqliteDataLayer,
) -> None:
    class _WrongTyped(CallOutBackend):
        def answer(self) -> CallOutAnswer:
            return CallOutAnswer.yes()

    bundle = ActorResolutionCallOutBundle(resolve_actor_factory=_WrongTyped)
    result_out: dict[str, object] = {}
    tree = create_peer_record_tree(
        bundle.resolve_actor_factory, "peer_id", result_out
    )

    result = run_tree(
        BTBridge(datalayer=dl),
        tree,
        actor_id=ACTING,
        max_iterations=1,
        peer_actor_id=PEER,
        resolved_actor="not an actor",
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "CoreActor" in (result.feedback_message or "")
    assert dl.read(PEER) is None
