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

"""Shared helpers for demo test fixtures."""

import ast
import contextlib
import importlib
import inspect
import logging
import pkgutil
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from _pytest.monkeypatch import MonkeyPatch
from fastapi.testclient import TestClient

import vultron.core.behaviors.case.received_run.runner as received_runner
import vultron.core.behaviors.sync.nodes.chain as chain_nodes
import vultron.demo.utils.environment as utils_environment
from test.support.ledger import (
    case_position_mismatch,
    checking_each_commit,
    ledger_entries,
)
from test.support.ledger_labels import label_mismatches
from test.support.ledger_rebuild import (
    assert_rebuilds_from_ledger,
    replica_actor,
)
from test.support.ledger_status_repeats import (
    STATUS_SEMANTIC_TYPES,
    status_entry_faults,
)
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    get_all_actor_datalayers,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.ports.datalayer import DataLayer
from vultron.demo.actor_session import ActorSession
from vultron.demo.helpers import runner
from vultron.demo.helpers.invite_chain import links as invite_links
from vultron.demo.helpers.story import StoryState, UnseatedContainer
from vultron.demo.helpers.story_cast import CASE_ACTOR_NAME
from vultron.demo.helpers.workflow import report as workflow_report
from vultron.demo.in_process import response_value
from vultron.demo.utils import DataLayerClient
from vultron.demo.utils.check_tree import CheckKind, recording_checks, walk
from vultron.demo.utils.failures import _demo_failures
from vultron.errors import VultronError

# Names the invite chain (``vultron.demo.helpers.invite_chain``) calls itself.
_CHAIN_OWNED = frozenset({"find_case_invite_for_actor"})
# Names both a scenario and the invite chain call, so both are stubbed.
_CHAIN_SHARED = frozenset({"wait_for_case_on_container"})


@contextlib.contextmanager
def patch_chain_shared(
    demo: ModuleType, name: str, **kwargs: Any
) -> Iterator[MagicMock]:
    """Stub *name* on *demo* and on the invite chain with one shared mock.

    Both call it (:data:`_CHAIN_SHARED`), so a test asserting on the mock sees
    the scenario's calls and the chain's alike.
    """
    with patch.object(demo, name, **kwargs) as mock:
        with patch.object(invite_links, name, new=mock):
            yield mock


def mock_actor(id_: str = "urn:test:actor") -> MagicMock:
    """A stand-in actor whose only observed attribute is ``id_``."""
    actor = MagicMock()
    actor.id_ = id_
    return actor


def mock_case(id_: str = "urn:test:case") -> MagicMock:
    """A stand-in ``as_VulnerabilityCase`` whose only observed attribute is ``id_``."""
    case = MagicMock()
    case.id_ = id_
    return case


def mock_client() -> MagicMock:
    """A stand-in container client whose reads return an empty record."""
    client = MagicMock()
    client.get.return_value = {}
    return client


def story_state(
    *names: str,
    case: MagicMock | None = None,
    unseated: Sequence[str] = (),
) -> StoryState:
    """A :class:`StoryState` whose cast is one stand-in session per name.

    For the call-shape tests of a story fragment (#5533): each name gets its
    own client and an actor whose id is ``urn:test:<name>``, and the harness is
    a mock, so a test observes what the fragment calls rather than driving a
    real run.

    Args:
        names: The cast names the fragment under test reads, e.g. ``"reporter"``.
        case: When given, the state is opened on it so ``state.case`` resolves.
        unseated: Cast names whose container is waiting for a character actor
            the fragment under test seeds and seats (#5534); each gets its own
            client and the deterministic id ``urn:test:<name>``.

    Returns:
        The state, with ``state.client(name)`` and ``state.actor(name)`` live.
    """
    state = StoryState(
        cast={
            name: ActorSession(
                client=mock_client(), actor=mock_actor(f"urn:test:{name}")
            )
            for name in names
        },
        case_actor_client=mock_client(),
        harness=MagicMock(),
        dump=lambda _state: None,
        unseated={
            name: UnseatedContainer(
                label=name,
                client=mock_client(),
                actor_id=f"urn:test:{name}",
            )
            for name in unseated
        },
    )
    if case is not None:
        state.open_case(case=case, report=MagicMock(), offer=MagicMock())
    return state


def sessions_of(mock_method: MagicMock) -> list[str]:
    """The actor id of each session an ``autospec``-ed verb was called on."""
    return [call.args[0].actor.id_ for call in mock_method.call_args_list]


def _failures_marked(marker: str) -> list[str]:
    """Every recorded failure carrying *marker*, in order."""
    return [f for f in _demo_failures if marker in f]


def gate_failures() -> list[str]:
    """Every recorded gate failure, in order."""
    return _failures_marked("GATE FAILED")


def step_failures() -> list[str]:
    """Every recorded step failure, in order."""
    return _failures_marked("STEP FAILED")


def bind_container_actors(state: StoryState, *names: str) -> None:
    """Bind each named client's ``actor_id``, and the case actor's, as seeding does.

    ``replica_route_key`` reads a dump target's route key off the client's own
    actor id (ADR-0073), and ``seeding._own_actor`` binds it as each
    container's actor is created.  A ``MagicMock`` client carries a truthy
    ``actor_id`` that is not a URI, so without this the real helper would key
    the dump on a mock's repr and a mis-paired client would still look right.

    Args:
        state: A :func:`story_state` whose cast holds every name.
        names: The cast names to bind; the case actor is always bound.
    """
    for name in (*names, CASE_ACTOR_NAME):
        client = (
            state.case_actor_client
            if name == CASE_ACTOR_NAME
            else state.client(name)
        )
        client.actor_id = f"http://{name}:7999/api/v2/actors/{name}"


@contextlib.contextmanager
def no_demo_banners(*modules: ModuleType) -> Iterator[None]:
    """Make every demo context manager in *modules* a pass-through.

    For the tests that observe call parameters and ordering rather than gate
    control flow.  A composed scenario's fragment reaches several modules —
    its own, its family's, and a shared continuation's — and each opens its
    own ``demo_step`` / ``demo_check`` / ``demo_gate``, so every one a
    fragment reaches is patched or the banner it opens stays real.  A module
    imports only the names it uses, so a name it never opens is skipped
    rather than patched into existence.

    Never use it in a test about control flow: patching a gate out makes its
    assertion propagate and the test pass while proving nothing
    (``vultron/demo/AGENTS.md`` § "Test gates against the real context
    manager").
    """
    with contextlib.ExitStack() as stack:
        for module in modules:
            null_demo_contexts(stack, module)
        yield


@contextlib.contextmanager
def recorded_labels(kind: CheckKind) -> Iterator[list[str]]:
    """Record the labels of every *kind* node the block enters.

    Through the real context managers, read off the check tree
    :func:`~vultron.demo.utils.check_tree.recording_checks` captures, rather
    than stubbed with a ``nullcontext``: that stub lets an assertion inside
    the block propagate, so the test passes while proving nothing
    (``vultron/demo/AGENTS.md`` § "Gate Each Step on Its Cause" rule 8).  The
    recorder keeps the real accumulate-and-continue behaviour (DEMOCI-01-003,
    DEMOCI-01-010) and reports the same labels (DEMOCI-11-056).

    The list fills as the block leaves, so read it after the ``with``.
    """
    labels: list[str] = []
    with recording_checks() as recorder:
        yield labels
    labels.extend(
        node.label for node in walk(recorder.tree()) if node.kind is kind
    )


def devlogs_name_of(
    state: StoryState,
    client: object,
    replicas: Sequence[tuple[str, str]],
) -> str:
    """The devlogs name of the seated cast member *client* belongs to.

    For a test that reads an ordering through the names the invariant harness
    loads, which in the two-coordinator pair deliberately cross the parts
    (``vendor`` is C1, ``vendor2`` is the Vendor), so reading an order through
    them also holds the dump mapping honest.

    Args:
        state: The running story's state.
        client: The container client to name.
        replicas: The scenario's ``(devlogs name, cast name)`` pairs.

    Returns:
        The devlogs name, or ``"unknown"`` when no seated member holds that
        client — an unseated member has no replica, so naming it would raise
        instead of reporting the order the test is about.
    """
    for devlogs_name, member in replicas:
        if member in state.cast and state.client(member) is client:
            return devlogs_name
    return "unknown"


def functions_referencing(module: ModuleType, name: str) -> list[str]:
    """The names of *module*'s functions whose body mentions *name*.

    For a sole-caller assertion: a scenario's own ``seed_containers_*`` must be
    called by the one step that brings its character actors into the case, and
    by nothing earlier, because every record written before the case exists is
    one more read of the recording clock (DEMOCI-11-018, #5532).  Read from the
    source rather than by patching, so the claim holds for the code as written
    and not only for the path a test happens to drive.  A package is read
    across every submodule, so a split leaves no fragment unscanned.
    """
    return [
        node.name
        for source in modules_resolving_names(module)
        for node in ast.walk(ast.parse(inspect.getsource(source)))
        if isinstance(node, ast.FunctionDef)
        and any(
            isinstance(child, ast.Name) and child.id == name
            for child in ast.walk(node)
        )
    ]


def make_testclient_call(client: TestClient, base: str) -> Callable[..., Any]:
    """Returns a DataLayerClient.call method that routes through TestClient.

    Translates full-URL paths used by demo scripts into relative paths accepted
    by the TestClient, stripping the base URL prefix and ensuring the /api/v2
    prefix is present.

    The response becomes a return value through
    :func:`vultron.demo.in_process.response_value`, so an HTTP error raises
    :class:`httpx.HTTPStatusError` as the real client does.
    """

    def testclient_call(
        self: DataLayerClient, method: str, path: object, **kwargs: Any
    ) -> object:
        url = str(path)
        if url.startswith(base):
            url = url[len(base) :]
        if not url.startswith("/"):
            url = "/" + url
        if not url.startswith("/api/v2"):
            url = "/api/v2" + url
        resp = client.request(method.upper(), url, **kwargs)
        return response_value(resp, method, url)

    return testclient_call


def make_client(base: str, actor_id: str | None = None) -> DataLayerClient:
    """Return a DataLayerClient pointing at *base*.

    Shared by demo test modules that patch ``DataLayerClient.call`` with
    ``make_testclient_call`` to route requests through a FastAPI TestClient.

    *actor_id* names the actor whose store this client's DataLayer reads address.
    It is optional because many callers only use non-DataLayer endpoints, and
    ``dl_path`` raises rather than guessing (ADR-0073) — so a client that needs it
    and lacks it fails loudly at the read instead of silently reporting another
    replica's state.
    """
    return DataLayerClient(base_url=base, actor_id=actor_id)


@contextlib.contextmanager
def stub_closure_gate() -> Iterator[MagicMock]:
    """Satisfy the owner-last gate in ``close_case_owner_last`` without a store.

    A mocked closure-phase test has no CASE_MANAGER store to read, so the
    gate's ``RM.CLOSED`` wait would poll a ``MagicMock`` until it timed out and
    then skip the owner's ``Leave``.  Patching the wait to return at once, and
    the owner's replica-EM wait, and the closure checks the helper runs after
    the owner leaves (the ledger
    order, every record ``RM.CLOSED`` in the CASE_MANAGER's store, and each
    leaver's own replica), lets such a test check what it is about (call
    order, which milestones run).  The CASE_MANAGER's client is the authority
    client itself.
    Yields the patched wait so a test can assert which departures it waited on.
    """
    with (
        patch(
            "vultron.demo.helpers.closure._case_manager_reader",
            side_effect=lambda client, _case_id: client,
        ),
        patch(
            "vultron.demo.helpers.closure.wait_for_participant_rm_state"
        ) as wait,
        patch("vultron.demo.helpers.closure.verify_case_closure_recorded"),
        patch("vultron.demo.helpers.closure.verify_case_closed"),
        patch(
            "vultron.demo.helpers.closure.case_manager_ledger",
            return_value=[],
        ),
        patch("vultron.demo.helpers.closure._verify_own_closure"),
        patch("vultron.demo.helpers.closure._wait_for_owner_replica_em"),
    ):
        yield wait


#: Each case an exchange demo left behind that did not rebuild from its
#: ledger, as a message; checked after every demo test (``conftest``).
REBUILD_FAILURES: list[str] = []

#: Each case the check rebuilt, with its ledger's semantic types, so a test can
#: see what it covered.
REBUILT_CASES: list[tuple[str, list[str]]] = []

#: How many ledger entries the label check read, so a test can see it ran.
LABELLED_ENTRIES: list[int] = []


def _hosted_ledger_entries() -> Iterator[
    tuple[SqliteDataLayer, list[CaseLedgerEntry]]
]:
    """``(store, entries)`` for every hosted store, the replicas' included."""
    for dl in get_all_actor_datalayers().values():
        yield (
            dl,
            [
                entry
                for entry in dl.list_objects("CaseLedgerEntry")
                if isinstance(entry, CaseLedgerEntry)
            ],
        )


def _case_manager_stores() -> dict[str, SqliteDataLayer]:
    """``{case id: store}`` for every case whose CASE_MANAGER is hosted."""
    stores: dict[str, SqliteDataLayer] = {}
    for actor_id, dl in get_all_actor_datalayers().items():
        for case in dl.list_objects("VulnerabilityCase"):
            if not isinstance(case, VulnerabilityCase):
                continue
            try:
                manager_id = resolve_case_manager_id(case, dl)
            except VultronError:
                continue  # a case this store names no CASE_MANAGER for
            if manager_id == actor_id:
                stores[case.id_] = dl
    return stores


def check_entries_carry_registry_labels() -> None:
    """Every hosted ledger entry is labelled by the registry (#4724 AC-3).

    An entry's ``semantic_type`` must equal the semantic registry's match for
    its ``payload_snapshot`` (ADR-0140).  A mismatch is recorded in
    :data:`REBUILD_FAILURES`, alongside the rebuild differences, for the same
    reason they are: a raise would be logged as a failed demo and hidden.
    Each payload is rehydrated against its case's CASE_MANAGER store, which
    assigned the label, replica copies included (SE-01-006); an entry whose
    CASE_MANAGER is not hosted here is read against the store holding it.
    """
    managers = _case_manager_stores()
    count = 0
    for dl, entries in _hosted_ledger_entries():
        count += len(entries)
        for entry in entries:
            REBUILD_FAILURES.extend(
                label_mismatches([entry], managers.get(entry.context, dl))
            )
    LABELLED_ENTRIES.append(count)


def _managed_cases() -> Iterator[tuple[SqliteDataLayer, str]]:
    """``(store, case id)`` for every case a hosted actor manages."""
    for case_id, dl in _case_manager_stores().items():
        if (
            ledger_entries(dl, case_id)
            and replica_actor(dl, case_id) is not None
        ):
            yield dl, case_id


def _status_entry_faults(dl: DataLayer, case_id: str) -> list[str]:
    """Each status entry of *case_id*'s ledger that changes nothing or whose
    label contradicts its states (CLP-07-013; #5123, #5124, #5125).

    ``ParticipantStatus`` repeats are checked too: no exchange demo confirms
    a state it already holds, though the protocol allows it (BTND-10-001).
    """
    triples = (
        (e.log_index, str(e.semantic_type), e.payload_snapshot)
        for e in ledger_entries(dl, case_id)
    )
    return [
        f"'{case_id}': {fault}"
        for fault in status_entry_faults(
            triples, repeat_types=STATUS_SEMANTIC_TYPES
        )
    ]


def _multi_party_cases() -> set[str]:
    """The id of every case a hosted store holds seating more than one actor.

    Each such case has a replica, so its ledger must rebuild it: one the
    check passes over is a gap, not a case with nothing to replicate.
    """
    return {
        case.id_
        for dl in get_all_actor_datalayers().values()
        for case in dl.list_objects("VulnerabilityCase")
        if isinstance(case, VulnerabilityCase)
        and len(case.actor_participant_index) > 1
    }


def _replica_position_mismatches(
    manager_dl: DataLayer, case_id: str
) -> list[str]:
    """Each hosted replica of *case_id* whose case does not name its chain tail.

    A replica stores every entry it applies and moves its case's position
    with it, so once a demo ends its case names its own chain's tail
    (SYNC-16-005).  A store holding the case but no entry for it is a case
    copy the demo seeded by hand, which no entry has reached yet; it is left
    out.
    """
    found: list[str] = []
    for dl in get_all_actor_datalayers().values():
        if dl is manager_dl or dl.read_case(case_id) is None:
            continue
        if not ledger_entries(dl, case_id):
            continue
        mismatch = case_position_mismatch(dl, case_id)
        if mismatch is not None:
            found.append(f"'{case_id}': {mismatch}")
    return found


def check_cases_rebuild_from_their_ledgers() -> None:
    """Rebuild every managed case from its ledger alone (#4294 AC-5).

    Run each time the demo clears the node, before it does.  It first checks
    that every hosted entry carries the registry's label for its payload
    (:func:`check_entries_carry_registry_labels`, #4724 AC-3), and each
    rebuilt case's ledger is checked for a status entry that changes nothing
    or is mislabelled (:func:`_status_entry_faults`).  A case whose
    rebuild differs from its CASE_MANAGER's, or fails in any other way, is
    recorded in :data:`REBUILD_FAILURES` rather than raised, because the demo
    runner would log a raise as a failed demo and hide the difference.  So
    is each multi-party case held on the node that is not rebuilt
    (:func:`_multi_party_cases`): one :func:`_managed_cases` passed over
    would otherwise pass unchecked.
    Logging is silenced while it runs: the rebuild's own log lines are not
    the demo's, and the demo tests fail on any ERROR they capture.
    """
    previous_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        check_entries_carry_registry_labels()
        managed = list(_managed_cases())
        rebuilt = {case_id for _dl, case_id in managed}
        REBUILD_FAILURES.extend(
            f"'{case_id}': a multi-party case is held, but not rebuilt: no"
            " hosted CASE_MANAGER holds it with a ledger and a replica"
            for case_id in sorted(_multi_party_cases() - rebuilt)
        )
        for dl, case_id in managed:
            REBUILT_CASES.append(
                (
                    case_id,
                    [
                        str(e.semantic_type)
                        for e in ledger_entries(dl, case_id)
                    ],
                )
            )
            try:
                assert_rebuilds_from_ledger(dl, case_id)
            except Exception as exc:  # noqa: BLE001 — recorded, then failed
                REBUILD_FAILURES.append(
                    f"'{case_id}': {type(exc).__name__}: {exc}"
                )
            REBUILD_FAILURES.extend(_replica_position_mismatches(dl, case_id))
            REBUILD_FAILURES.extend(_status_entry_faults(dl, case_id))
    finally:
        logging.disable(previous_level)


def assert_no_rebuild_failures() -> None:
    """Fail with every recorded rebuild failure, and clear the record."""
    failures = list(REBUILD_FAILURES)
    REBUILD_FAILURES.clear()
    assert not failures, "\n\n".join(failures)


@contextlib.contextmanager
def route_exchange_demo_at_testclient(
    client: TestClient, demo: ModuleType, *also: ModuleType
) -> Iterator[str]:
    """Route an exchange demo's clients at the in-process *client*; yield the base.

    Patches ``demo.BASE_URL`` and ``demo.DataLayerClient.call`` so requests go
    through the TestClient.  The runner (``run_exchange_demos``) builds its own
    ``DataLayerClient()`` at ``localhost:7999``, but the in-process node hosts
    actors under ``http://testserver``, and ``ActorSession`` refuses a client
    whose base URL is not the authority that hosts the actor (DEMOMA-26-008).
    So the runner's client is also *built* at the test server's base.

    *also* names further demo modules (e.g. ``initialize_case_demo``) whose
    ``BASE_URL`` must point at the same server; each is patched like *demo* and
    reloaded on exit.

    Each time the demo clears the node, at its setup as well as its teardown,
    every case a hosted actor manages is first rebuilt from its ledger alone
    and compared with the CASE_MANAGER's
    (:func:`check_cases_rebuild_from_their_ledgers`, #4294 AC-5).

    Every patch is undone on exit and *demo* and each of *also* is reloaded, so
    nothing leaks into later modules.
    """
    mp = MonkeyPatch()
    base = str(client.base_url).rstrip("/") + "/api/v2"
    try:
        for module in (demo, *also):
            mp.setattr(module, "BASE_URL", base, raising=False)
        mp.setattr(
            demo.DataLayerClient, "call", make_testclient_call(client, base)
        )
        mp.setattr(runner, "DataLayerClient", lambda: make_client(base))
        reset = utils_environment.reset_datalayer

        def _check_then_reset(client: DataLayerClient) -> dict:
            try:
                check_cases_rebuild_from_their_ledgers()
            finally:
                result = reset(client=client)
            return result

        # Every exchange demo sets up and tears down through
        # ``demo_environment``, which clears the node with this function:
        # check the cases first.
        mp.setattr(utils_environment, "reset_datalayer", _check_then_reset)
        # Each CASE_MANAGER commit finds its case at the chain tail the last
        # one left (SYNC-16-005); a miss fails the test like a rebuild does.
        mp.setattr(
            chain_nodes,
            "store_ledger_entry",
            checking_each_commit(
                chain_nodes.store_ledger_entry, REBUILD_FAILURES
            ),
        )
        yield base
    finally:
        mp.undo()
        for module in (demo, *also):
            importlib.reload(module)


def seed_case_replica_for_actor[DL: DataLayer](
    source_dl: DataLayer, target_dl: DL, case_id: str
) -> DL:
    """Copy *case_id* from *source_dl* into *target_dl*, replica and participants.

    Stands in for the ``Create(VulnerabilityCase)`` the CaseActor would deliver to
    each participant.

    Note on why that delivery does not happen: *not* because nested delivery is
    blocked.  Several comments in this suite claim loopback delivery is "blocked
    at depth > 0 to prevent deadlocks", but nothing implements such a guard —
    ``InProcessRouter`` posts each delivery off the loop on a thread of its own
    so nested sends do not deadlock (#6190), and multi-hop deliveries are
    observably completing with 202s.  The seeding here compensates for the
    *sender* never queueing the message, not for the transport dropping it.

    Copies the participant rows as well as the case.  ``resolve_case_manager_id``
    walks ``actor_participant_index`` and does ``dl.read(participant_id)`` on each,
    so a replica holding only the case object resolves no CASE_MANAGER and any
    participant-originated outbound activity fails with "No CASE_MANAGER
    participant found" (PCR-08-001).

    Both stores are passed in rather than derived here via ``clone_for_actor``:
    only ``get_datalayer`` registers an instance, and for an in-memory ``db_url``
    that registry *is* the hosted-actor list, so a cloned store can be the right
    database while leaving the node not hosting that actor.  Callers therefore
    hand over the same instances the routes will be given.

    Returns:
        The target actor's store, so callers can seed further objects into it.
    """
    target = target_dl
    case = source_dl.read(case_id)
    if case is None:
        raise AssertionError(
            f"cannot replicate case {case_id!r}: absent from the source store"
            f" ({getattr(source_dl, 'actor_id', '<unknown>')})"
        )

    # Overwrite an existing replica rather than leaving it alone.  The target
    # often *does* already hold a case row — an earlier `Create(VulnerabilityCase)`
    # delivery can seed a skeleton whose `actor_participant_index` is empty — and
    # "create only if absent" then silently keeps the empty one, which is
    # indistinguishable from this helper never having run.
    if target.read(case_id) is None:
        target.create(case)
    else:
        target.save(case)

    for participant_id in getattr(
        case, "actor_participant_index", {}
    ).values():
        participant = source_dl.read(participant_id)
        if participant is None:
            continue
        if target.read(participant_id) is None:
            target.create(participant)
        else:
            target.save(participant)
    return target


def seed_replicas_for_case_participants(
    source_dl: DataLayer, case_id: str, db_url: str | None = None
) -> dict[str, SqliteDataLayer]:
    """Replicate *case_id* into the store of every actor participating in it.

    Stands in for the CaseActor's ``Create(VulnerabilityCase)`` /
    ``Add(CaseLedgerEntry)`` fan-out, which seeds each participant's replica
    in a real deployment.

    The CaseActor's own replica matters as much as the participants':
    ``CheckIsCaseManagerNode`` reads the case from the store of the actor
    executing the tree, so a CaseActor with no case fails the role gate with
    "case not found in DataLayer" — which reads like a *role* problem and is
    really a *replica* problem. The gate then skips silently, no ledger entry is
    committed, and nothing is announced onward.

    Args:
        source_dl: Store holding the authoritative case (usually the owner's).
        case_id: Case to replicate.
        db_url: Storage-deployment template for the target stores. Defaults to
            *source_dl*'s own, which is nearly always what a caller wants: the
            replicas belong beside the case they are replicated from. It must
            match the template the app's ``get_actor_dl`` override uses, and a
            mismatch does not raise — ``get_datalayer`` caches on
            ``(actor_id, db_url)``, so the wrong template seeds a real but
            *separate* database and the routes go on reading an empty one. This
            defaulted to a bare ``sqlite:///:memory:`` while every node shared
            that anonymous template; now that each node gets its own named
            deployment (``test/demo/conftest.py::node_db_url``) a hardcoded
            default would silently seed nothing any node can see.

    Returns:
        Mapping of actor id to the store seeded for it, source actor excluded.
    """
    from vultron.adapters.driven.datalayer_sqlite import get_datalayer

    if db_url is None:
        db_url = getattr(source_dl, "db_url", None)

    case = source_dl.read(case_id)
    if case is None:
        raise AssertionError(
            f"cannot replicate case {case_id!r}: absent from the source store"
            f" ({getattr(source_dl, 'actor_id', '<unknown>')})"
        )

    seeded: dict[str, SqliteDataLayer] = {}
    own = getattr(source_dl, "actor_id", None)
    for actor_id in getattr(case, "actor_participant_index", {}):
        if actor_id == own:
            continue
        target = get_datalayer(actor_id, db_url=db_url)
        seed_case_replica_for_actor(source_dl, target, case_id)
        seeded[actor_id] = target
    return seeded


def null_demo_contexts(stack: contextlib.ExitStack, demo: ModuleType) -> None:
    """Make *demo*'s ``demo_gate``/``demo_check``/``demo_step`` transparent.

    For call-shape tests that observe which client a scenario hands a helper,
    never gate control flow (``test_demo_context_managers.py`` covers that).
    A module imports only the names it uses, so a name it never opens is
    skipped rather than patched into existence.  :func:`no_demo_banners` is
    this over several modules, as its own context manager.

    A package stands for every submodule in it: a split module's fragments
    resolve the banners in the submodule that holds them, and its
    ``__init__`` only re-exports names, so patching the package itself would
    leave every banner real (CS-18-003, #5592).
    """
    for module in modules_resolving_names(demo):
        for name in ("demo_gate", "demo_check", "demo_step"):
            if not hasattr(module, name):
                continue
            stack.enter_context(
                patch.object(
                    module,
                    name,
                    side_effect=lambda _: contextlib.nullcontext(),
                )
            )


def modules_resolving_names(module: ModuleType) -> list[ModuleType]:
    """*module* itself, or every module below it when it is a package.

    The modules whose globals a fragment of *module* reads a name from: a
    split package's ``__init__`` only re-exports, so its submodules are where
    a patch or a source scan has to look (CS-18-003, #5592).  The walk is
    recursive, so a submodule later split into a package of its own is read
    too; a package found on the way is itself an ``__init__`` and is left out.
    """
    if not hasattr(module, "__path__"):
        return [module]
    return [
        importlib.import_module(info.name)
        for info in pkgutil.walk_packages(
            module.__path__, f"{module.__name__}."
        )
        if not info.ispkg
    ]


def _reporter_links(
    reporter_id: str, report_id: str
) -> list[tuple[str | None, str | None]]:
    """``(case_creator_id, case_id)`` of each of the reporter's links for a report.

    Read from the reporter's own store, where the links are written.
    """
    from vultron.adapters.driven.datalayer_sqlite import get_datalayer
    from vultron.core.models.report_case_link import VultronReportCaseLink

    return [
        (link.case_creator_id, link.case_id)
        for link in get_datalayer(reporter_id).list_objects("ReportCaseLink")
        if isinstance(link, VultronReportCaseLink)
        and link.report_id == report_id
    ]


def _logged_refusals(
    caplog: pytest.LogCaptureFixture,
    pattern: str,
    *,
    logger_name: str | None = None,
) -> list[str]:
    """Every captured log message matching the refusal regex *pattern*.

    With *logger_name*, only that logger's records are read.
    """
    marker = re.compile(pattern)
    return [
        record.getMessage()
        for record in caplog.records
        if (logger_name is None or record.name == logger_name)
        and marker.search(record.getMessage())
    ]


@contextlib.contextmanager
def expect_trusted_introductions(
    caplog: pytest.LogCaptureFixture,
) -> Iterator[None]:
    """Assert every reporter took its receiver's case introduction as trusted.

    Wrap a demo run in this.  It records each call the demo makes to
    ``wait_for_reporter_introduction`` and, while the reporter's store still
    holds the result (the exchange runner resets it on teardown), reads the
    reporter's own ``ReportCaseLink`` for the report.  A wait that fails is
    recorded too, then re-raised for the demo's ``demo_check`` to record.
    On exit it asserts that at least one introduction was checked, that each
    link names the receiver as ``case_creator_id`` and is bound to the case
    the wait found (the case the demo expected, when it passed one;
    CBT-01-001, CBT-01-005), and that nothing logged a ``CBT-01-011``
    refusal.  The refusal is logged at WARNING, so the caller's ``caplog``
    level must let WARNING records through; entering at a higher level fails
    at once (#4675).
    """
    assert caplog.handler.level <= logging.WARNING, (
        "expect_trusted_introductions needs caplog at WARNING or lower, or a"
        " CBT-01-011 refusal could not be seen"
    )
    checked: list[tuple[str, str | None, list[tuple[str | None, str | None]]]]
    checked = []
    real_wait = workflow_report.wait_for_reporter_introduction

    def _recording_wait(
        client: DataLayerClient,
        reporter_id: str,
        receiver_id: str,
        report_id: str,
        **kwargs: Any,
    ) -> str:
        try:
            case_id = real_wait(
                client, reporter_id, receiver_id, report_id, **kwargs
            )
        except AssertionError:
            checked.append(
                (receiver_id, None, _reporter_links(reporter_id, report_id))
            )
            raise
        checked.append(
            (receiver_id, case_id, _reporter_links(reporter_id, report_id))
        )
        return case_id

    with patch.object(
        workflow_report,
        "wait_for_reporter_introduction",
        side_effect=_recording_wait,
    ):
        yield

    refusals = _logged_refusals(caplog, r"\(CBT-01-011\)")
    assert not refusals, (
        "a reporter refused its receiver's case introduction:\n"
        + "\n".join(refusals)
    )
    assert checked, "the demo never checked the reporter's introduction"
    for receiver_id, case_id, links in checked:
        assert case_id is not None, (
            f"the reporter's ReportCaseLink was never bound by {receiver_id!r}'s"
            f" introduction; it holds {links!r}"
        )
        assert links == [(receiver_id, case_id)], (
            f"the reporter's ReportCaseLink should name {receiver_id!r} and be"
            f" bound to {case_id!r}; it holds {links!r}"
        )


#: The logger the received runner writes each refused delivery's one
#: ``REFUSED`` line to (SL-03-002, #6477).
RECEIVED_RUNNER_LOGGER = received_runner.logger.name


@contextlib.contextmanager
def expect_no_sender_refusals(
    caplog: pytest.LogCaptureFixture,
) -> Iterator[None]:
    """Assert no received delivery was refused for its sender (HP-01-006).

    Wrap a demo run in this.  On exit it asserts that no line the received
    runner logged for a refused delivery carries a ``REFUSED (...)`` group
    citing HP-01-006, alone or beside another gate's ID: ``REFUSED
    (HP-01-006)``, the refusal of a sender check such as the anchored
    CASE_MANAGER check, ``REFUSED (HP-01-006, PCR-03-004)``, the anchored
    check finding no trusted CASE_MANAGER, or ``REFUSED (HP-01-006,
    HP-01-024)``, no sender being entitled at all.  A receiver refusing the
    full-case Invite from its real CASE_MANAGER passed the demo while it
    logged the first (#4970); the suggest-actor demo's own-inbox Accept
    logged the last (#5438).

    Keyed on the runner's line, the one record per refused delivery that
    knows the verdict, so a sender check a later arm overruled, or a run
    reported ``SKIPPED``, can never trip it (#6477).  The caller's
    ``caplog`` level must let WARNING records through; entering at a higher
    level fails at once.
    """
    assert caplog.handler.level <= logging.WARNING, (
        "expect_no_sender_refusals needs caplog at WARNING or lower, or an"
        " HP-01-006 sender refusal could not be seen"
    )
    yield
    refusals = _logged_refusals(
        caplog,
        r"REFUSED \([^)]*\bHP-01-006\b[^)]*\)",
        logger_name=RECEIVED_RUNNER_LOGGER,
    )
    assert not refusals, (
        "a received delivery was refused for its sender (HP-01-006):\n"
        + "\n".join(refusals)
    )


@contextlib.contextmanager
def expect_no_inbox_refusals(
    caplog: pytest.LogCaptureFixture,
) -> Iterator[None]:
    """Assert no actor's inbox refused an activity in the wrapped run (#5438).

    Wrap a demo run in this.  On exit it asserts that no log message is the
    queue drain's ``Inbox activity rejected (...)`` line, which every refused
    inbound activity logs at WARNING whatever the refusal's cause.  A demo
    that puppeteers its actors through their triggers provokes none: the
    exchange demos posted the vendor's Report Valid into its own inbox, which
    refused it as not the CASE_MANAGER, and passed (#5438).  The caller's
    ``caplog`` level must let WARNING records through; entering at a higher
    level fails at once.
    """
    assert caplog.handler.level <= logging.WARNING, (
        "expect_no_inbox_refusals needs caplog at WARNING or lower, or an"
        " inbox refusal could not be seen"
    )
    yield
    refusals = _logged_refusals(caplog, r"^Inbox activity rejected \(")
    assert not refusals, "an actor's inbox refused an activity:\n" + (
        "\n".join(refusals)
    )


#: What one milestone read: the helper, the cast member whose container was
#: read, and the actor the read was about.
MilestoneRead = tuple[str, str, str]


def cast_name_of(state: StoryState, client: object) -> str:
    """Return the cast member whose container *client* is.

    Args:
        state: The running story's state.
        client: The client a recorded call was handed.

    Returns:
        The cast name, or ``"unknown"`` when no seat holds that client — which
        is itself a finding, so it is reported rather than raised.
    """
    for member in state.cast:
        if state.client(member) is client:
            return member
    return "unknown"


@contextlib.contextmanager
def recorded_milestone_reads(
    state: StoryState,
    module: ModuleType,
    helpers: Mapping[str, tuple[str, str]],
) -> Iterator[list[MilestoneRead]]:
    """Record what the continuations in *module* read, by helper and subject.

    Each entry names the helper, the cast member whose container was read and
    the actor the read was about, which is the whole of what a milestone
    asserts: two milestones that record the same set assert the same thing
    whatever their labels say, and one whose set is a **subset** of the
    other's adds nothing (#5602).

    One recorder for both story families rather than a copy per family
    (CS-22-001): the coordinator-first copy discarded its keyword arguments,
    so a rewrite that read the Coordinator's own participant record instead
    of the Vendor's passed (#6186).  Each helper is replaced with
    :func:`unittest.mock.patch.object`, so renaming one raises
    ``AttributeError`` here rather than silently emptying the recorded set
    (#5535).

    Args:
        state: The running story's state, used to name each container.
        module: The continuations module whose helpers to replace.
        helpers: Each helper's name on *module*, mapped to the keyword
            arguments naming the container read and the actor read about.

    Yields:
        The reads, in call order, appended to as the continuation runs.
    """
    reads: list[MilestoneRead] = []

    def _named(
        helper: str, client_key: str, actor_key: str
    ) -> Callable[..., None]:
        def record(**kwargs: object) -> None:
            reads.append(
                (
                    helper,
                    cast_name_of(state, kwargs[client_key]),
                    str(kwargs[actor_key]),
                )
            )

        return record

    with contextlib.ExitStack() as stack:
        for helper, (client_key, actor_key) in helpers.items():
            stack.enter_context(
                patch.object(
                    module,
                    helper,
                    side_effect=_named(helper, client_key, actor_key),
                )
            )
        yield reads
