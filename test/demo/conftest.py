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

"""Shared fixtures and helpers for demo tests."""

import asyncio
import contextlib
import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

import vultron.demo.utils as demo_utils
from test.demo._helpers import (  # noqa: F401 (re-exported for test modules)
    make_testclient_call,
)
from test.support.app_configs import own_app_config
from test.support.blackboard_registry import registry_snapshot
from test.support.hold_timers import stop_hold_timer_from_another_thread
from test.support.store_sharing import no_store_shared_across_authorities
from vultron.adapters.driven.datalayer_sqlite import reset_datalayer
from vultron.adapters.driven.http_actor_profile_fetch import (
    HttpActorProfileFetchAdapter,
)
from vultron.adapters.driving.fastapi import outbox_handler
from vultron.adapters.driving.fastapi.deps import ACTOR_PROFILE_FETCHER_STATE
from vultron.adapters.driving.fastapi.inbox_startup_replay import (
    finish_startup_inbox_replay,
)
from vultron.adapters.driving.fastapi.ledger_position_statements import (
    finish_ledger_position_statements,
)
from vultron.adapters.driving.fastapi.main import app as api_app
from vultron.adapters.driving.fastapi.outbox_handler import (
    get_default_emitter,
)
from vultron.config import AppConfig
from vultron.demo.helpers.cast import ContainerSlot
from vultron.demo.helpers.invite_chain import (
    chain as invite_runs,
    links as invite_links,
)
from vultron.demo.in_process import (
    InProcessObjectFetcher,
    InProcessRouter,
    node_app_config,
)
from vultron.demo.recordings.runner import (
    ScenarioNodes,
    node_base,
    scenario_nodes,
)
from vultron.demo.recordings.topology import load_topology
from vultron.demo.utils import DataLayerClient
from vultron.wire.as2.factories import parse_submit_report_offer
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

logger = logging.getLogger(__name__)


def submit_report_through_reporter(
    reporter_tc: TestClient,
    reporter_id: str,
    recipient_id: str,
    report_name: str,
    report_content: str,
) -> tuple[as_VulnerabilityReport, as_Offer]:
    """Submit a report from the reporter's own ``submit-report`` trigger.

    The trigger is how the reporter writes its trust anchor: the pending
    ``ReportCaseLink`` naming *recipient_id* (CBT-01-005).  Posting the Offer
    straight to the recipient's inbox leaves the reporter nothing to check
    the recipient's ``Create(VulnerabilityCase)`` against, so it is refused
    (CBT-01-011, #4472).

    Returns:
        ``(report, offer)`` parsed from the trigger response.
    """
    slug = reporter_id.rstrip("/").rsplit("/", 1)[-1]
    resp = reporter_tc.post(
        f"/api/v2/actors/{slug}/trigger/submit-report",
        json={
            "report_name": report_name,
            "report_content": report_content,
            "recipient_id": recipient_id,
        },
    )
    assert resp.status_code == 202, (
        f"submit-report failed ({resp.status_code}): {resp.text}"
    )
    return parse_submit_report_offer(resp.json()["offer"])


def pytest_collection_modifyitems(
    session: pytest.Session,
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """Mark every test collected from test/demo/ as ``integration``.

    Demo tests spin up a full FastAPI ASGI app via ``TestClient`` and exercise
    end-to-end HTTP request / DataLayer workflows.  They are integration tests
    by nature and should be labelled accordingly so callers can include or
    exclude them explicitly::

        # Run only integration tests
        uv run pytest -m integration

        # Run everything
        uv run pytest -m ""

    This hook runs after collection so it applies regardless of how the tests
    are selected (e.g. ``pytest test/demo/`` or ``pytest`` from the root).
    """
    for item in items:
        path = Path(str(item.fspath))
        if any(
            p.name == "demo" and p.parent.name == "test" for p in path.parents
        ):
            item.add_marker(pytest.mark.integration)


#: Where demo tests expect to find a CaseActor service.
#:
#: This is ``TestClient``'s own base, not the configured ``localhost:7999``,
#: because it must name the node that actually *serves* these tests.
#: ``case_actor_identity()`` derives a CaseActor's id from this value, and the
#: inbox route resolves an incoming path segment against the serving app's base
#: URL.  Point the two at different hosts and the case's CASE_MANAGER participant
#: names one CaseActor while the route opens another's store — so
#: ``CheckIsCaseManagerNode`` finds no match, the guarded commit skips silently,
#: no ``Add(CaseLedgerEntry)`` is queued, and the fan-out that carries notes
#: and status to the other participants never happens. Nothing raises.
#:
#: Tests using ``create_isolated_actor_app`` override this with their own host.
_CASE_ACTOR_SERVICE_URL = "http://testserver/api/v2"

#: A CaseActor service no in-process node serves: a node configured with it
#: proposes cases that the router drops, so a test can play the CaseActor's
#: part itself (``trigger/create-case``).  See :func:`node_config`.
UNSERVED_CASE_ACTOR_BASE = _CASE_ACTOR_SERVICE_URL.removesuffix("/api/v2")


@pytest.fixture(scope="session", autouse=True)
def configure_case_actor_url_for_demo() -> Iterator[None]:
    """Set VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL for all demo tests.

    The BT nodes that need the CaseActor identity return FAILURE when
    case_actor_service_url is None (CP-08-005).  Demo tests propose cases
    for the reports they receive, so they need the URL configured to reach
    the case-setup success branch.
    """
    from vultron.config import config_override

    with config_override(
        VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL=_CASE_ACTOR_SERVICE_URL
    ):
        yield


def config_snapshot() -> dict:
    """Return the full currently-cached config as a plain dict.

    Snapshotting every field rather than a hand-picked pair means a fixture
    that leaks something other than the two #2086 URLs (e.g.
    ``VULTRON_ACTOR__DEFAULT_CASE_ROLES``) is still detected.
    """
    from vultron.config import get_config

    return get_config().model_dump(mode="json")


def config_url_snapshot() -> tuple[str, str]:
    """Return the currently cached ``(server.base_url, case_actor_service_url)``.

    These are the two settings demo tests repoint at their own fake hosts, and
    the pair whose leakage caused #2086.  Kept as a narrow, readable accessor
    for tests that assert specifically on those URLs;
    :func:`config_snapshot` is what the leak guard compares.
    """
    from vultron.config import get_config

    cfg = get_config()
    return (
        str(cfg.server.base_url),
        str(cfg.actor.case_actor_service_url),
    )


class ConfigLeakLedger:
    """Session-wide record of config leaks the guard had to repair.

    The guard repairs leaks so that one misordered teardown cannot cascade into
    unrelated failures.  That repair also hides the leak, which would leave the
    ``monkeypatch.undo()``-before-``reload_config()`` fixes in the demo modules
    unenforced by any test.  Recording each detection here keeps the repair
    while still giving :mod:`test.demo.test_config_leak_guard` something that
    fails when a fixture teardown regresses (#2086).
    """

    def __init__(self) -> None:
        self.leaks: list[str] = []

    def record(self, before: dict, after: dict) -> None:
        self.leaks.append(f"{_describe_drift(before, after)}")

    def reset(self) -> None:
        self.leaks.clear()


#: Session-wide ledger; asserted on by ``test_config_leak_guard.py``.
config_leak_ledger = ConfigLeakLedger()


def _describe_drift(before: dict, after: dict) -> str:
    """Summarise which config keys changed, for logs and assertion messages."""
    drifted = sorted(
        f"{key}: {before.get(key)!r} -> {after.get(key)!r}"
        for key in set(before) | set(after)
        if before.get(key) != after.get(key)
    )
    return "; ".join(drifted)


def restore_config_if_leaked(before: dict) -> bool:
    """Reload the module-level config if it drifted from the *before* snapshot.

    The repair is :func:`reload_config`, which re-reads ``os.environ``.  That
    only helps if the offending fixture also undid its env patches, so the
    post-reload state is verified rather than assumed: a reload that fails to
    restore *before* raises instead of reporting a success it did not achieve
    (ARCH-15-001 — a fake success is the same bug as a silent ``None``).

    Args:
        before: Snapshot from :func:`config_snapshot` taken before the code
            under test ran.

    Returns:
        ``True`` if a leak was detected and successfully repaired, ``False``
        if the config never drifted.

    Raises:
        RuntimeError: if the config drifted and the reload did not restore it,
            which means the environment itself is still polluted.
    """
    from vultron.config.app import reload_config

    after = config_snapshot()
    if after == before:
        return False

    drift = _describe_drift(before, after)
    logger.warning(
        "Demo test leaked config (%s); reloading (#2086)",
        drift,
    )
    config_leak_ledger.record(before, after)
    reload_config()

    repaired = config_snapshot()
    if repaired != before:
        raise RuntimeError(
            "Config leak could not be repaired by reload_config(): the "
            "environment is still polluted. A fixture mutated the "
            "environment without undoing it (see #2086). Residual drift: "
            f"{_describe_drift(before, repaired)}"
        )
    return True


@pytest.fixture(autouse=True)
def _no_outbox_row_is_dropped(
    caplog: pytest.LogCaptureFixture,
) -> Iterator[None]:
    """Fail any demo test during which the outbox dropped a row (VM-08-003).

    A queued id with no sealed body is logged at ERROR and dropped; the demo
    runner's own "ERROR SUMMARY" covers only exceptions, so without this guard
    a silently undelivered activity would pass every scenario (#2655 AC-5).
    """
    yield
    dropped = [
        r.getMessage()
        for r in caplog.get_records("call")
        if r.levelno >= logging.ERROR and "No sealed body" in r.getMessage()
    ]
    assert not dropped, (
        "the outbox dropped a row nobody sealed:\n" + "\n".join(dropped)
    )


@pytest.fixture(autouse=True)
def _no_outbox_row_is_dead_lettered(
    caplog: pytest.LogCaptureFixture,
) -> Iterator[None]:
    """Fail any demo test during which the outbox dead-lettered a row.

    A scenario that runs to completion can still have left an activity
    undelivered: the outbox dead-letters it with an ERROR and carries on
    (OX-13-002, OX-13-013).  A recipient-less ``create-case`` ``Create`` went
    unnoticed this way, retried on backoff in every scenario built on
    ``setup_initialized_case``, until this guard.
    """
    yield
    # Keyed on the outbox package's loggers: the inbox dead-letters with the
    # same wording (IE-06-004), and this guard must not blame the outbox for it.
    # A prefix, not one module's name, so moving the dead-letter call to another
    # submodule cannot silence the guard.
    outbox_logger = outbox_handler.__name__
    dead = [
        r.getMessage()
        for r in caplog.get_records("call")
        if (r.name == outbox_logger or r.name.startswith(outbox_logger + "."))
        and r.levelno >= logging.ERROR
        and "moved to dead letter" in r.getMessage().lower()
    ]
    assert not dead, "the outbox dead-lettered a row:\n" + "\n".join(dead)


@pytest.fixture(autouse=True)
def _devlogs_in_a_temp_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Point ``DEVLOGS_DIR`` at a fresh temp directory for every demo test.

    A test that runs a scenario under its harness with a mocked dump still
    gets the harness's step marks written (``step-marks.json``,
    DEMOCI-11-017). Written to the checkout's ``devlogs/<scenario>/``, they
    leave a scenario directory with no ledger, and the
    ``test/ci/invariants/`` suites then fail on it instead of skipping. A
    test that sets ``DEVLOGS_DIR`` itself overrides this.
    """
    monkeypatch.setenv("DEVLOGS_DIR", str(tmp_path_factory.mktemp("devlogs")))


@pytest.fixture(autouse=True)
def restore_case_actor_url_after_each_test() -> Iterator[None]:
    """Restore the session's CaseActor/server config after every demo test.

    Guards against config leakage between demo tests (#2086).  Several demo
    tests point ``VULTRON_SERVER__BASE_URL`` and
    ``VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL`` at their own fake hosts and then
    call ``reload_config()``.  If such a test reloads while its env patches are
    still applied, the polluted values are cached in the module-level config for
    the remainder of the session.  Every later test then addresses its
    ``Create(CaseProposal)`` to a host no ``InProcessRouter`` knows about, the
    delivery is silently dropped, the CaseActor never creates the canonical
    case, and ``validate-report`` fails with "no routable recipients".

    Because that depends on test *order*, it presented as CI flakiness.  This
    fixture snapshots the config before each test and reloads after if it
    drifted.

    **Scope limitation**: this fixture is function-scoped, so it only catches
    *function-scoped* offenders.  A module-, class-, or session-scoped fixture
    pollutes the cache *before* this guard takes its ``before`` snapshot, so
    the drift is invisible here and that fixture's teardown runs after this
    one's finalizer.  Higher-scoped fixtures must therefore still order
    ``monkeypatch.undo()`` before ``reload_config()`` themselves — the guard is
    not a substitute.  Any repair performed here is recorded on
    :data:`config_leak_ledger` so ``test_config_leak_guard.py`` fails rather
    than silently masking the regression.
    """
    before = config_snapshot()
    yield
    restore_config_if_leaked(before)


@pytest.fixture(scope="module", autouse=True)
def reset_datalayer_between_modules() -> Iterator[None]:
    """Reset all cached DataLayer instances before each demo test module.

    Demo tests create actors, reports, and cases via the API.  Without a
    reset between modules, cached SQLite-backed DataLayer instances can retain
    data created by earlier demo modules, which both slows later tests and
    risks unexpected cross-module visibility.

    Resetting here ensures each module starts from a clean DataLayer cache.
    After the reset, the first API call recreates the SQLite DataLayer with a
    fresh in-memory database (``sqlite:///:memory:``), which provides module
    isolation for the demo test suite.
    """
    reset_datalayer()
    yield
    reset_datalayer()


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    """Provides a shared TestClient instance for demo tests in this module.

    Uses the context-manager form so the FastAPI lifespan events (startup and
    shutdown) are triggered, which initialises the inbox dispatcher via
    :func:`vultron.adapters.driving.fastapi.inbox_handler.init_dispatcher`.

    After the lifespan fires, the module-level default emitter is replaced
    with a ``InProcessRouter`` that routes all actor URLs hosted on
    ``api_app`` back to *test_client* (so cc:-to-self loopback deliveries work
    in-process), while silently dropping deliveries to fictional external URLs
    (e.g. ``https://vultron.example/users/...``) that are unreachable in the
    test environment.  Without this, the lifespan's ``HttpDeliveryAdapter``
    would attempt real HTTP POST requests with retries, which caused the
    integration suite to take 17+ min in CI (#527).

    The default emitter is the only path the routes reach: they read
    ``request.app.state.emitter``, and inside a route ``request.app`` is the
    mounted ``app_v2``, whose lifespan never runs, so it is ``None`` and every
    outbox drain falls back to the default emitter.  ``api_app.state.emitter``
    is left as the lifespan set it; no route reads it.

    See also: #530 (actors sharing a single DataLayer in tests).
    """
    from vultron.adapters.driving.fastapi.outbox_handler import (
        configure_default_emitter,
    )

    # The guard spans the lifespan's startup and shutdown and the gaps
    # between tests, which the per-test guard below cannot see (#6085).
    with (
        no_store_shared_across_authorities(),
        TestClient(api_app) as test_client,
    ):
        # The root lifespan now starts the production OutboxMonitor
        # (OX-09-002).  These tests assert on the effect of a trigger right
        # after its 202 and rely on the TestClient running the inline drain
        # before it returns; a monitor draining concurrently would take the
        # rows first and hand the inline drain a "look again" no-op, turning
        # that immediate read into a race.  The monitor's own behaviour is
        # covered by test_outbox_monitor.py, the root-lifespan test and the
        # Docker demo matrix.
        # The app's background work runs on the portal's event loop, so it
        # is stopped there, and waited for: the root conftest disposes the
        # stores after each test, and closing a store while any of this work
        # reads it segfaults the worker (#6148).
        portal = test_client.portal
        assert portal is not None, "TestClient entered without a portal"
        monitor = getattr(api_app.state, "outbox_monitor", None)
        if monitor is not None:
            # stop() cancels the drain task; asyncio's cancel is safe only on
            # the task's own loop.  The task ends at the drain's next await.
            monitor_task = monitor._task
            portal.call(monitor.stop)
            if monitor_task is not None:
                portal.call(asyncio.wait, {monitor_task})
        # The sender-sequence hold timer drains every hosted actor's inbox
        # queue each quarter of the hold wait (SYNC-21-011), under the
        # *configured* node's actor ids (``localhost:7999``), while these
        # tests host actors under ``http://testserver``.  Both ids open one
        # store, so a tick during a module longer than the interval pops an
        # entry the test's own drain was due to replay, and the addressee
        # door refuses it under the wrong id (#6085).  No demo test waits on
        # a hold's expiry; the timer is covered by its own tests.
        hold_timer = getattr(api_app.state, "sender_sequence_hold_timer", None)
        if hold_timer is not None:
            stop_hold_timer_from_another_thread(hold_timer)
        # The startup replay and the position statements are one-shot at
        # startup (no position interval is configured here); end both the
        # way the lifespan's shutdown does.
        portal.call(
            finish_startup_inbox_replay,
            getattr(api_app.state, "startup_inbox_replay", None),
        )
        portal.call(
            finish_ledger_position_statements,
            getattr(api_app.state, "ledger_position_statements", None),
        )
        # Build a router that routes deliveries back to the single app and
        # drops anything sent to external fictional URLs.
        router = InProcessRouter()
        # Register both the TestClient's base_url (http://testserver) and the
        # config's server base_url (e.g. http://localhost:7999) so that all
        # actor IDs hosted on api_app — regardless of which base URL was used
        # to construct them — route back to this TestClient.
        from urllib.parse import urlparse as _urlparse

        from vultron.config import get_config

        tc_base = str(test_client.base_url).rstrip("/")
        router.register(tc_base, test_client)
        cfg_base_url = get_config().server.base_url
        if cfg_base_url:
            parsed = _urlparse(str(cfg_base_url))
            cfg_netloc_base = f"{parsed.scheme}://{parsed.netloc}"
            if cfg_netloc_base != tc_base:
                router.register(cfg_netloc_base, test_client)

        previous_emitter = get_default_emitter()
        configure_default_emitter(router)

        # Tell the serving app which node it is. These tests address actors as
        # `{TestClient base}/api/v2/actors/{slug}` — TestClient's base_url, not
        # the configured one — so without this the routes resolve a segment into
        # the *configured* namespace and open a different (empty) store than the
        # one `POST /actors/` wrote to. `app_v2` is what carries it because
        # `main.app` mounts it, so `request.app` inside a route is the sub-app.
        from vultron.adapters.driving.fastapi.app import app_v2

        previous_node_base_url = getattr(app_v2.state, "node_base_url", None)
        app_v2.state.node_base_url = f"{tc_base}/api/v2"
        # A proof's key is read from its author's profile (SIG-02-001); the
        # inbox fetches it from this same app through the router, as the
        # single-node container fetches it from itself over HTTP.
        previous_fetcher = getattr(
            app_v2.state, ACTOR_PROFILE_FETCHER_STATE, None
        )
        setattr(
            app_v2.state,
            ACTOR_PROFILE_FETCHER_STATE,
            HttpActorProfileFetchAdapter(InProcessObjectFetcher(router)),
        )
        try:
            yield test_client
        finally:
            configure_default_emitter(previous_emitter)
            app_v2.state.node_base_url = previous_node_base_url
            setattr(
                app_v2.state, ACTOR_PROFILE_FETCHER_STATE, previous_fetcher
            )


def node_config(base: str, case_actor_base: str) -> AppConfig:
    """The ``AppConfig`` an ad-hoc in-process node on *base* holds (ADR-0206).

    For a test that runs its own nodes on made-up hosts rather than the
    compose cast (:func:`container_nodes`): the node's server base URL is
    its own ``{base}/api/v2`` and it proposes cases to the CaseActor service
    on *case_actor_base*.  Every other setting is the process-wide config's.
    Pass it as ``config=`` with ``background_work=False`` to
    :func:`~vultron.demo.in_process.create_isolated_actor_app`, and run the
    test body in a driver's :func:`~vultron.config.app_config_scope`: while
    a node holds its config, a read in no app scope is refused
    (DEMOMA-01-007).
    """
    return node_app_config(
        own_app_config(),
        base_url=f"{base.rstrip('/')}/api/v2",
        case_actor_service_url=f"{case_actor_base.rstrip('/')}/api/v2",
    )


#: Starts the named cast containers in process; see :func:`container_nodes`.
StartContainers = Callable[..., ScenarioNodes]


@pytest.fixture
def container_nodes() -> Iterator[StartContainers]:
    """Start cast containers in process, each with its container's config.

    Call the yielded function with the :class:`ContainerSlot` of each
    container to run.  Each node is served at the slot's compose URL and
    holds the ``AppConfig`` its service in
    ``docker/docker-compose-multi-actor.yml`` gives it (ADR-0206,
    :meth:`~vultron.demo.recordings.topology.ContainerTopology.config_for`).
    So the case-actor node's ``default_case_roles`` differ from the report
    receiver's, and a node that reads its own config for another actor's
    fact fails here as it fails in Docker (#1876).

    Built on :func:`~vultron.demo.recordings.runner.scenario_nodes`, as the
    in-process recordings are, so the nodes run no background work and the
    test body runs in the demo runner's own config scope: while a node holds
    its config, a config read in no app's scope is refused (DEMOMA-01-007).
    The nodes stop when the test ends.  Call it once per test: a second
    call would reset the stores of the nodes the first one started, so it is
    refused.
    """
    with contextlib.ExitStack() as stack:
        started: list[ScenarioNodes] = []

        def start(*slots: ContainerSlot) -> ScenarioNodes:
            if started:
                raise RuntimeError(
                    "container_nodes was already started in this test; "
                    "start every container in one call."
                )
            bases = [node_base(slot.compose_url) for slot in slots]
            started.append(
                stack.enter_context(scenario_nodes(bases, load_topology()))
            )
            return started[0]

        yield start


@pytest.fixture(autouse=True)
def single_node_opens_no_store_under_a_second_authority(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """A test on the shared ``client`` node opens each store under one id.

    That app serves every actor under ``http://testserver`` (DL-07-012), so
    a store opened under another authority means some work resolved an
    actor in the configured namespace.  The hold timer's drain did, and the
    addressee door refused the entry it popped (#6085).  Tests that build
    their own apps (``create_isolated_actor_app``) run several nodes that may
    share a slug, so only tests using ``client`` are checked.

    The check keys on the fixture *name*, so a module that overrides
    ``client`` with another fixture is checked too.  ``client`` itself is
    module-scoped and set up before this guard, so it runs its own guard
    over the app's whole life: startup, the gaps between tests, and
    shutdown.  This one names the test whose body opened the store.
    """
    if "client" not in request.fixturenames:
        yield
        return
    with no_store_shared_across_authorities():
        yield


#: The fuzzer's tests build and tick its nodes directly, outside any tree
#: runner, so the clients those nodes attach have no run to release them.
_TICKS_NODES_WITHOUT_A_RUNNER = Path(__file__).parent / "fuzzer"


@pytest.fixture(autouse=True)
def no_blackboard_client_outlives_the_test(
    request: pytest.FixtureRequest,
) -> Iterator[None]:
    """A demo test leaves py_trees' client registry as it found it (#6727).

    py_trees keeps every blackboard ``Client`` in process-global maps until it
    is unregistered; collecting the ``Client`` does not remove it.  Each tree
    run releases its own (BT-25-004), and a run path that does not grows the
    registry by one client per node for the life of the worker.  The
    in-process demo tests ran about 5,000 such clients per test, which grew a
    loaded worker until the kernel killed it.
    """
    if request.path.is_relative_to(_TICKS_NODES_WITHOUT_A_RUNNER):
        yield
        return
    before = registry_snapshot()
    yield
    gained = registry_snapshot().gained_since(before)
    assert not gained, (
        "blackboard clients outlived the test's tree runs: "
        + gained.describe()
    )


@pytest.fixture(autouse=True)
def every_demo_case_rebuilds_from_its_ledger() -> Iterator[None]:
    """No exchange demo leaves a case its ledger cannot rebuild (#4294 AC-5).

    ``route_exchange_demo_at_testclient`` records each case that differs
    when it is rebuilt from its CASE_MANAGER's ledger into an empty store
    (CLP-07-013, CM-23-016), and each entry whose ``semantic_type`` is not
    the registry's label for its payload (ADR-0140, #4724); this fails the
    test that left it.
    """
    from test.demo._helpers import (
        LABELLED_ENTRIES,
        REBUILD_FAILURES,
        REBUILT_CASES,
        assert_no_rebuild_failures,
    )

    REBUILD_FAILURES.clear()
    REBUILT_CASES.clear()
    LABELLED_ENTRIES.clear()
    yield
    assert_no_rebuild_failures()


# The two autouse stubs below skip protocol steps when the client is a mock;
# a test that drives a real in-process app runs both steps for real (#5444).
# The recorder smoke test still lives outside test/demo/
# (test/demo_recordings/, #3901), so no fixture here can touch its recording.
@pytest.fixture(autouse=True)
def stub_summary_seed() -> Iterator[None]:
    """Skip ``stub_summary`` seeding when the case manager's client is a mock.

    Seeding is infrastructure the mock-driven scenario tests do not exercise;
    a real client (in-process app) still seeds, since its Invite needs it
    (#4285).  ``test_invite_chain`` overrides this fixture to test the seed.
    """
    real = invite_links._seed_stub_summary

    def seed(
        client: DataLayerClient,
        case: as_VulnerabilityCase,
        inviter: invite_links.CaseInviter | None = None,
    ) -> None:
        if not isinstance(client, Mock):
            real(client, case, inviter)

    with patch.object(invite_runs, "_seed_stub_summary", seed):
        yield


@pytest.fixture(autouse=True)
def stub_full_case_reply() -> Iterator[None]:
    """Skip the chain's full-case Invite wait and reply when the client is a mock.

    After the join the invite chain waits for the full-case Invite and answers
    it (CM-11-010, CM-11-011).  Mock-driven scenario tests have no container
    to poll and no trigger to post, so the step is a no-op there.  A real
    client (in-process app) runs the real step, so a refused full-case Invite
    fails the run instead of passing silently (#4970, #5444).
    ``test_invite_chain`` overrides this fixture to test the step with mocks.
    """
    real = invite_links.reply_to_full_case_invite

    def reply(**kwargs: Any) -> None:
        if not isinstance(kwargs["invitee_client"], Mock):
            real(**kwargs)

    with patch.object(invite_links, "reply_to_full_case_invite", reply):
        yield


@pytest.fixture
def fresh_demo_failures() -> Iterator[None]:
    """Clear the process-global failure accumulator around one test.

    ``vultron.demo.utils.failures._demo_failures`` is process-global, and a
    fragment that records a failure leaves it there for the next test —
    where it fails that test's ``assert_demo_success()`` and leaks into any
    assertion on ``demo_failures()``.  Opt-in, by ``pytestmark =
    pytest.mark.usefixtures("fresh_demo_failures")``, rather than autouse for
    the directory: a test that asserts on failures a module-scoped run
    recorded must not have them wiped at its own setup.
    """
    demo_utils.reset_demo_failures()
    yield
    demo_utils.reset_demo_failures()
