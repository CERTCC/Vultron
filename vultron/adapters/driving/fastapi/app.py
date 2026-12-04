#!/usr/bin/env python
"""
Vultron API v2 Application
"""

#  Copyright (c) 2025 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

import logging
import threading
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import (
    AbstractAsyncContextManager,
    AbstractContextManager,
    asynccontextmanager,
)
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Path, Request

from vultron.adapters.driven.actor_hosts import (
    CONFIGURED_NODE,
    canonical_actor_uri,
    registry_store,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.http_delivery import HttpDeliveryAdapter
from vultron.adapters.driving.fastapi.app_config_scope import (
    AppConfigScopeMiddleware,
)
from vultron.adapters.driving.fastapi.deps import (
    app_node_deployment,
    get_actor_dl,
    node_base_url,
)
from vultron.adapters.driving.fastapi.inbox_handler import (
    init_dispatcher,
    make_dispatcher,
)
from vultron.adapters.driving.fastapi.inbox_startup_replay import (
    finish_startup_inbox_replay,
    start_startup_inbox_replay,
)
from vultron.adapters.driving.fastapi.ledger_position_statements import (
    finish_ledger_position_statements,
    start_ledger_position_statements,
)
from vultron.adapters.driving.fastapi.ledger_stream import (
    SHUTDOWN_STATE_KEY,
    install_shutdown_signal_hook,
)
from vultron.adapters.driving.fastapi.outbox_handler import (
    configure_default_emitter,
)
from vultron.adapters.driving.fastapi.outbox_monitor import (
    OutboxMonitor,
)
from vultron.adapters.driving.fastapi.routers import demo_triggers, router
from vultron.adapters.driving.fastapi.sender_sequence_holds import (
    finish_sender_sequence_hold_timer,
    start_sender_sequence_hold_timer,
)
from vultron.config import (
    AppConfig,
    RunMode,
    app_config_scope,
    get_config,
    holding_app_config,
)
from vultron.core.ports.dispatcher import ActivityDispatcher
from vultron.errors import VultronWiringError
from vultron.logging_setup import (
    restore_third_party_log_levels,
    suppress_third_party_info_noise,
)

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Configure root logger to use Uvicorn's handlers at server startup.

    Reads ``LOG_LEVEL`` from the environment (default ``INFO``) and applies it
    to the root logger.  HTTP access logs (``uvicorn.access``) are suppressed
    at INFO level to reduce noise; set ``LOG_LEVEL=DEBUG`` to see them.

    Only called inside the lifespan context so importing this module in tests
    does not mutate the root logger.
    """
    log_level_name = get_config().server.log_level
    log_level = getattr(logging, log_level_name, logging.INFO)

    uvicorn_logger = logging.getLogger("uvicorn")
    logging.getLogger().handlers = uvicorn_logger.handlers
    logging.getLogger().setLevel(log_level)
    logging.getLogger("uvicorn.error").propagate = True

    # Suppress HTTP access-log entries at INFO; only surface them at DEBUG so
    # that repeated health-check and API request lines do not drown out
    # application-level log messages.
    #
    # Using NullHandler + propagate=False is more robust than setLevel() alone:
    # uvicorn may reinitialise its dictConfig after the lifespan fires (e.g.
    # with --reload), which would reset a simple setLevel() change.
    uvicorn_access_logger = logging.getLogger("uvicorn.access")
    if log_level > logging.DEBUG:
        # Replace any handlers set by uvicorn's dictConfig with a NullHandler
        # so that access-log records are silently discarded.
        uvicorn_access_logger.handlers = [logging.NullHandler()]
        uvicorn_access_logger.propagate = False
    else:
        uvicorn_access_logger.propagate = True

    # Suppress httpx library internals (request/response lifecycle events)
    # to reduce DEBUG output noise by ~30%.
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    # Drop `transitions` FSM callback chatter from INFO (SL-04-007), and keep
    # the static-wiring loggers (py_trees port registration) at INFO even at
    # DEBUG (#4600).
    suppress_third_party_info_noise(log_level)


def _auto_inject_isolated_datalayer(application: FastAPI) -> None:
    """Auto-inject per-actor in-memory DataLayers if none are registered.

    Called during :func:`_make_lifespan` startup when ``configure_globals``
    is ``False``.  If the caller has already registered an override (e.g. a
    test fixture), it is left untouched.

    Two dimensions of isolation are in play and both must hold:

    - **Per application** (issue #534): several ``create_app()`` instances in
      one process must not share storage.  Each app therefore gets its own
      *named* in-memory deployment, so the resolved URL differs per app.
      Without the name every app would resolve to the same store and
      cross-app leakage would return — along a different axis than the one
      ADR-0073 closed, but the same class of bug.
    - **Per actor** (ADR-0073, CM-01-001): within an app, each actor gets its
      own store.  The override is therefore a *factory* keyed on the requested
      actor, not one shared instance.

    The segment is resolved through ``deps.node_base_url(request)``, the same
    call the real :func:`~vultron.adapters.driving.fastapi.deps.get_actor_dl`
    makes.  Resolving against the process-global config base instead would give
    two apps in one process *different* canonical URIs for the same segment when
    either declares a ``node_base_url``, so a record created through one app
    would be a 404 through the other — the override keyed on one spelling while
    every route handler downstream used the other.
    """
    if get_actor_dl in application.dependency_overrides:
        return

    db_url = (
        f"sqlite:///file:app-{uuid4().hex}?mode=memory&cache=shared&uri=true"
    )
    registry: dict[str, SqliteDataLayer] = {}

    def _isolated_actor_dl(
        actor_id: str = Path(...),
        request: Request = None,  # type: ignore[assignment]
    ) -> SqliteDataLayer:
        canonical = canonical_actor_uri(
            actor_id, base_url=node_base_url(request)
        )
        return registry_store(registry, db_url, canonical)

    application.dependency_overrides[get_actor_dl] = _isolated_actor_dl
    application.state.actor_dls = registry
    application.state.db_url = db_url


def _teardown_per_app_state(application: FastAPI) -> None:
    """Clean up per-app dispatcher and DataLayer state on lifespan shutdown."""
    # Clear dispatcher BEFORE the early return: even when the DataLayers were
    # supplied by a pre-registered override (app.state.actor_dls is None),
    # the per-app dispatcher was still created by this lifespan and must be
    # released so it cannot leak across lifespan restarts on the same app.
    application.state.dispatcher = None
    registry = getattr(application.state, "actor_dls", None)
    if registry is None:
        return
    application.state.actor_dls = None
    if get_actor_dl in application.dependency_overrides:
        del application.dependency_overrides[get_actor_dl]
    # Closing every actor's store drops this app's named in-memory databases:
    # an in-memory database lives only while a connection to it is open.
    for actor_dl in registry.values():
        actor_dl.close()


def _require_declared_node_storage(application: FastAPI) -> None:
    """Refuse an app with its own config whose stores the work cannot find.

    Such an app runs a node's background work on the stores its
    ``app.state.db_url`` names (ADR-0206).  A host that registers its own
    ``get_actor_dl`` override declares no template unless it sets one, and
    the work would then read the configured deployment, which may hold
    another node's stores in the same process (DL-07-011).

    Raises:
        VultronWiringError: the app has a ``get_actor_dl`` override and no
            declared ``app.state.db_url``.
    """
    if get_actor_dl not in application.dependency_overrides:
        return
    if app_node_deployment(application).db_url is not None:
        return
    raise VultronWiringError(
        "an app given its own config with a get_actor_dl override must "
        "declare app.state.db_url, the template its stores are opened "
        "under, so its background work reads its own node's stores "
        "(DL-07-011, ADR-0206)"
    )


async def _finish_outbox_monitor(monitor: OutboxMonitor | None) -> None:
    """Stop the outbox monitor, if one was started, and wait for its task."""
    if monitor is not None:
        await monitor.aclose()


async def _finish_background_work(
    application: FastAPI,
    finishes: tuple[tuple[str, Coroutine[Any, Any, None]], ...],
) -> None:
    """Await each ``(state attribute, finish)`` pair, then raise the first error.

    Every finish is awaited, and its ``app.state`` attribute cleared, even
    when an earlier one raised, a cancellation included: a finish stops its
    own task before it waits for it, so skipping one would leave that task
    running while the teardown closes the stores it reads.  A cancellation
    or other ``BaseException`` is raised in preference to an ordinary error;
    every error not raised is logged, so none is lost.
    """
    errors: list[BaseException] = []
    for attribute, finish in finishes:
        try:
            await finish
        except BaseException as error:  # noqa: BLE001 - re-raised below
            errors.append(error)
        finally:
            setattr(application.state, attribute, None)
    if not errors:
        return
    first = next(
        (found for found in errors if not isinstance(found, Exception)),
        errors[0],
    )
    for other in errors:
        if other is not first:
            logger.error(
                "Background work also ended on an error at shutdown: %s",
                other,
                exc_info=other,
            )
    raise first


def _finish_teardown(
    application: FastAPI,
    undo_global_installs: list[Callable[[], None]],
    configure_globals: bool,
) -> None:
    """Undo the lifespan's startup installs and close the app's own state.

    Run even when awaiting the background work raised, so a failed task does
    not leave a global install or an app's stores behind.  Every background
    task, the outbox monitor's included, has ended by the time this runs.
    """
    # Clear the per-app emitter reference so it cannot leak between
    # TestClient lifetimes on the same app singleton.
    if configure_globals:
        application.state.emitter = None
        # configure_logging() pinned third-party logger levels globally;
        # undo it so a TestClient lifetime does not reconfigure logging
        # for everything that runs after it.
        restore_third_party_log_levels()
    for undo in reversed(undo_global_installs):
        undo()

    if not configure_globals:
        _teardown_per_app_state(application)


def _lifespan_config_scope(
    config: AppConfig | None,
) -> AbstractContextManager[None]:
    """Return the config scope an app's lifespan runs in (ADR-0206).

    An app holding its own *config* is counted as running for the lifespan's
    duration (``holding_app_config``); one with none reads the process-wide
    config.  Either way the scope is a context variable set in the lifespan's
    task, so an ``asyncio`` task the lifespan starts inherits it.
    """
    if config is None:
        return app_config_scope(None)
    return holding_app_config(config)


def _in_config_scope(
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[dict[str, Any]]],
    config: AppConfig | None,
) -> Callable[[FastAPI], AbstractAsyncContextManager[dict[str, Any]]]:
    """Wrap *lifespan* so all of it runs in the app's config scope.

    The scope is a context variable set on entry and reset on exit, so the
    lifespan MUST be entered and exited in one task, as Starlette's router,
    uvicorn and ``TestClient`` do.  Driving it across tasks (an async
    generator fixture closed elsewhere) makes the reset raise ``ValueError``;
    the held-app record is still released (``holding_app_config``).
    """

    @asynccontextmanager
    async def _scoped(application: FastAPI) -> AsyncIterator[dict[str, Any]]:
        with _lifespan_config_scope(config):
            async with lifespan(application) as state:
                yield state

    return _scoped


def _make_lifespan(
    *,
    configure_globals: bool = True,
    config: AppConfig | None = None,
    background_work: bool = True,
) -> Callable[
    [FastAPI], AbstractAsyncContextManager[dict[str, Any], bool | None]
]:
    """Return a lifespan context manager for a FastAPI Vultron application.

    Args:
        configure_globals: When ``True`` (the default for the production
            singleton ``app_v2``), the lifespan installs the
            ``HttpDeliveryAdapter`` as the module-level default emitter,
            configures logging, starts the background ``OutboxMonitor``, and
            starts the startup replay of every hosted actor's inbox queue
            (IE-06-006) and each hosted participant's ledger position
            statements (SYNC-17-007), and the timer that ends each
            sender-sequence hold once its wait has passed (SYNC-21-011).
            When ``False`` (used by :func:`create_app` for isolated test apps),
            these global side-effects are skipped, so that multiple apps
            running in the same process do not contaminate each other's state.
        config: The app's own config, read by ``get_config()`` throughout the
            lifespan and by every task it starts (ADR-0206).  ``None`` reads
            the process-wide config.  When ``configure_globals`` is ``False``
            and *config* is set, the app is a node of its own: it starts the
            outbox monitor, the startup replay, the position statements and
            the hold timer, scoped to its own deployment
            (:func:`~vultron.adapters.driving.fastapi.deps.app_node_deployment`),
            with its own dispatcher, and installs no global.  With neither,
            none of that work starts.
        background_work: When ``False``, an app with its own *config*
            starts none of that node work (see :func:`create_app`).  It has
            no effect on the production singleton, which always runs it.
    """

    @asynccontextmanager
    async def _lifespan(application: FastAPI) -> AsyncIterator[dict[str, Any]]:
        if not configure_globals and config is not None:
            _require_declared_node_storage(application)
        if configure_globals:
            configure_logging()

        # Open demo ledger streams end on this event (ADR-0104).  It reaches
        # routes as lifespan state, which — unlike ``application.state`` —
        # also reaches a sub-application mounted under this one (main.py).
        ledger_stream_shutdown = threading.Event()
        undo_shutdown_hook = install_shutdown_signal_hook(
            ledger_stream_shutdown
        )

        # Startup's process-wide installs, undone at shutdown so they do not
        # outlive this lifespan (#5874).
        undo_global_installs: list[Callable[[], None]] = []
        # The dispatcher the background work replays through: the production
        # app's is the process-wide one (``None``), any other app's its own.
        dispatcher: ActivityDispatcher | None = None
        if configure_globals:
            undo_global_installs.append(init_dispatcher())
        else:
            dispatcher = make_dispatcher()
            application.state.dispatcher = dispatcher

        if not configure_globals:
            _auto_inject_isolated_datalayer(application)

        # An app holding its own config is a node of its own, as a container
        # is: it runs the work a node runs outside a request, on its own
        # deployment's stores and in its own config scope (ADR-0206).  A
        # ``create_app`` app with no config runs none of it, as before.
        runs_node_work = configure_globals or (
            config is not None and background_work
        )
        node = (
            CONFIGURED_NODE
            if configure_globals
            else app_node_deployment(application)
        )

        monitor = None
        if configure_globals:
            emitter = HttpDeliveryAdapter()
            application.state.emitter = emitter
            undo_global_installs.append(configure_default_emitter(emitter))
            monitor = OutboxMonitor()
        elif runs_node_work:
            # Node-scoped, so it never drains another node's outbox in the
            # process (DL-07-011).  The emitter is the one a host set on the
            # app, else the process default, as the app's routes use.
            monitor = OutboxMonitor(
                actor_datalayers_factory=node.stores,
                emitter=getattr(application.state, "emitter", None),
            )
        if monitor is not None:
            monitor.start()
            # Exposed so a host (or a test) can see that the safety-net
            # drain is running, and stop it where inline drains alone are
            # wanted.
            application.state.outbox_monitor = monitor

        emitter_for_work = getattr(application.state, "emitter", None)

        # Replay what a previous run left in any hosted actor's inbox queue;
        # nothing else would until that actor's next delivery (IE-06-006).
        startup_replay = (
            start_startup_inbox_replay(
                emitter_for_work, dispatcher=dispatcher, node=node
            )
            if runs_node_work
            else None
        )

        # State each hosted participant's ledger positions after the restart,
        # once the startup replay has applied what its queue held, and on the
        # configured interval, so a lost last entry before a quiet period is
        # recovered (SYNC-17-007).
        position_statements = (
            start_ledger_position_statements(
                emitter_for_work, after=startup_replay, node=node
            )
            if runs_node_work
            else None
        )

        # End each sender-sequence hold once its wait has passed, whether or
        # not anything else arrives (SYNC-21-011).
        hold_timer = (
            start_sender_sequence_hold_timer(
                emitter_for_work, dispatcher=dispatcher, node=node
            )
            if runs_node_work
            else None
        )
        # Exposed, as the outbox monitor is, so a test harness that serves
        # actors under another base URL than its node's can stop it: the
        # timer works on *node*'s actor ids.
        application.state.sender_sequence_hold_timer = hold_timer
        # Exposed so a harness that keeps this lifespan open across tests can
        # wait for the startup work to end before it closes the stores that
        # work reads (#6148).
        application.state.startup_inbox_replay = startup_replay
        application.state.ledger_position_statements = position_statements

        yield {SHUTDOWN_STATE_KEY: ledger_stream_shutdown}

        ledger_stream_shutdown.set()
        undo_shutdown_hook()
        # Each background task is stopped and awaited in turn, every one even
        # when an earlier one raised, so none is left running while the
        # stores it reads are closed.  The first error, such as a task that
        # lost its config scope (ADR-0206), is raised after the teardown.
        try:
            await _finish_background_work(
                application,
                (
                    (
                        "sender_sequence_hold_timer",
                        finish_sender_sequence_hold_timer(hold_timer),
                    ),
                    (
                        "ledger_position_statements",
                        finish_ledger_position_statements(position_statements),
                    ),
                    (
                        "startup_inbox_replay",
                        finish_startup_inbox_replay(startup_replay),
                    ),
                    ("outbox_monitor", _finish_outbox_monitor(monitor)),
                ),
            )
        finally:
            _finish_teardown(
                application, undo_global_installs, configure_globals
            )

    return _in_config_scope(_lifespan, config)


tags_metadata = [
    {
        "name": "Examples",
        "description": """Vocabulary showcase endpoints. Each object type has a GET endpoint
that returns a sample instance and a POST endpoint that validates a submitted
object through the Pydantic model.

- `GET` to see a sample object.
- `POST` an object to run it through the pydantic model validation.
""",
    },
    {
        "name": "Actors",
        "description": """Actors are the entities that participate in Vultron activities.
They can be individuals, organizations, or software agents.
Each Actor has an inbox where they receive activities and messages.

In a full implementation, Actors would also have outboxes for sending activities, but
for this prototype, we focus on inboxes since most Vultron interactions are done via direct
messages to an Actor's inbox.
""",
    },
]

app_v2 = FastAPI(
    title="Vultron API v2",
    version="0.2.0",
    docs_url="/docs",
    openapi_url="/openapi/v2.json",
    openapi_tags=tags_metadata,
    lifespan=_make_lifespan(configure_globals=True),
)
# The production app holds no config of its own: its requests read the
# process-wide config, as one node per process does (ADR-0206).
app_v2.add_middleware(AppConfigScopeMiddleware, config=None)


def create_app(
    title: str = "Vultron API v2",
    version: str = "0.2.0",
    docs_url: str | None = "/docs",
    openapi_url: str | None = "/openapi/v2.json",
    node_base_url: str | None = None,
    config: AppConfig | None = None,
    *,
    background_work: bool = True,
) -> FastAPI:
    """Factory that creates a fresh, isolated FastAPI application instance.

    Each call produces an independent application with its own lifespan
    context.  During startup the lifespan automatically:

    - Creates a per-app inbox dispatcher (stored on ``app.state.dispatcher``)
      so that multiple ``create_app()`` instances in the same process never
      share the module-level ``_DISPATCHER_SLOT`` (issue #534).
    - Injects per-actor in-memory ``SqliteDataLayer`` instances via
      ``app.dependency_overrides[get_actor_dl]`` when no override has already
      been registered.  Each app gets its own *named* in-memory deployment, so
      instances never share storage (issue #534), and within an app each actor
      gets its own store (ADR-0073, CM-01-001).

    If you need specific DataLayers (e.g. file-backed SQLite, or test-fixture
    instances), register the override *before* the lifespan starts (i.e. before
    calling ``TestClient.__enter__()``).  The override receives the requested
    ``actor_id`` path segment, so it must return that actor's store:

    .. code-block:: python

        app = create_app(docs_url=None, openapi_url=None)
        app.dependency_overrides[get_actor_dl] = (
            lambda actor_id: my_dls[canonical_actor_uri(actor_id)]
        )
        with TestClient(app) as client:
            ...

    Args:
        title: OpenAPI title.
        version: OpenAPI version string.
        docs_url: URL for the Swagger UI (``None`` to disable).
        openapi_url: URL for the OpenAPI schema (``None`` to disable).
        node_base_url: Base URL at which *this* app is reached, used to resolve
            actor path segments to canonical URIs.  Leave ``None`` to use
            ``ServerConfig.base_url``, which is correct whenever one process is
            one node.  Set it when several apps run in one process and each must
            resolve segments into its own namespace — otherwise an actor created
            under one app's base URL is looked up under another's and reported
            missing.  See ``deps.node_base_url``.
        config: This app's own config (ADR-0206).  Inside the app — its
            requests and its lifespan — ``get_config()`` and
            ``load_actor_config()`` return it, so several apps in one process
            each read their own node's settings, as separate containers do.
            While the app's lifespan runs, a ``get_config()`` call in no app
            scope raises ``VultronWiringError`` rather than read the
            process-wide config.  An app given a config also runs the work a
            node runs outside a request (the outbox monitor, the startup
            inbox replay, the ledger position statements and the
            sender-sequence hold timer) on its own deployment's stores and in
            its own scope, as its container would.  An app given a config
            and its own ``get_actor_dl`` override must also set
            ``app.state.db_url``, the template its stores are opened under,
            or its lifespan raises ``VultronWiringError``.  Leave ``None``
            to read the process-wide config, as one node per process does;
            such an app starts none of that work.
        background_work: ``False`` keeps an app given a *config* from
            starting that node work: the outbox monitor, the startup inbox
            replay, the ledger position statements and the sender-sequence
            hold timer.  For a harness node whose test or recording is
            driven by the scenario alone.  The monitor and the hold timer act
            on the clock, not on the scenario, so their drains race the
            scenario's own inline drains and make a recording or an
            assertion depend on timing (the hold timer did, #6085, #6148).
            Each of the four has its own tests, and a scenario about restart
            recovery can leave this ``True``.  Default ``True``: an app with
            its own config is a full node.  No effect when *config* is
            ``None``, since such an app starts none of that work.

    Returns:
        A new :class:`FastAPI` instance with the Vultron router included.
    """
    application = FastAPI(
        title=title,
        version=version,
        docs_url=docs_url,
        openapi_url=openapi_url,
        lifespan=_make_lifespan(
            configure_globals=False,
            config=config,
            background_work=background_work,
        ),
    )
    application.add_middleware(AppConfigScopeMiddleware, config=config)
    application.state.node_base_url = node_base_url
    with app_config_scope(config):
        mode = get_config().mode
    if mode == RunMode.PROTOTYPE:
        application.include_router(demo_triggers.router, prefix="/api/v2")
    application.include_router(router, prefix="/api/v2")
    return application


# The demo router module is always imported, but its endpoints are mounted
# only in prototype mode, so they never appear in production deployments (TRIG-09-002, TRIG-09-003).
if get_config().mode == RunMode.PROTOTYPE:
    app_v2.include_router(demo_triggers.router)
app_v2.include_router(router)
