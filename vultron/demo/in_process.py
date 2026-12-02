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

"""In-process multi-node hosting for demo scenarios.

Each container of the Docker demo topology becomes one FastAPI app with its own
in-memory storage deployment, driven through a :class:`TestClient`.  Deliveries
between the apps go through :class:`InProcessRouter`, the only sanctioned
in-process transport (ADR-0042, OX-12-003).

The demo tests (``test/demo/``) and the scenario recorder
(:mod:`vultron.demo.recordings`) share these pieces, so a
recording runs on the same harness the tests trust.
"""

import functools
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import anyio
import anyio.to_thread
import httpx2 as httpx
from fastapi import FastAPI, Path as FastAPIPath
from fastapi.testclient import TestClient

from vultron.adapters.driven.actor_hosts import canonical_actor_uri
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    dispose_actor_engines,
    get_datalayer,
)
from vultron.adapters.driven.http_actor_profile_fetch import (
    HttpActorProfileFetchAdapter,
)
from vultron.adapters.driven.http_delivery import DeliveryError, inbox_url_for
from vultron.adapters.driven.http_object_fetch import (
    REQUESTER_HEADER,
    ObjectFetchResult,
    fetch_url,
)
from vultron.adapters.driving.fastapi.app import create_app
from vultron.adapters.driving.fastapi.deps import (
    ACTOR_PROFILE_FETCHER_STATE,
    get_actor_dl,
)
from vultron.adapters.media_types import AS2_CONTENT_TYPE
from vultron.config import AppConfig
from vultron.config.actor import ActorConfig
from vultron.config.app import ServerConfig
from vultron.core.models.object_fetch import ObjectReference
from vultron.enums.roles import CVDRole

logger = logging.getLogger(__name__)

_NODE_NAME_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def node_app_config(
    base: AppConfig,
    *,
    case_actor_service_url: str | None,
    base_url: str | None = None,
    default_case_roles: Sequence[CVDRole] | None = None,
) -> AppConfig:
    """Return *base* with one in-process node's own settings (ADR-0206).

    The settings a container sets for itself: the CaseActor service it
    proposes to (``None`` when it names none), its server base URL when
    given, and its default case roles when given (else *base*'s).  Each
    section is validated rather than set with ``model_copy(update=...)``,
    which would store the URL and role names as plain strings, and the
    result is a copy of *base*, since ``AppConfig(...)`` keyword arguments
    are no settings source.

    Args:
        base: The config the node's settings are applied to.
        case_actor_service_url: The CaseActor service URL the node holds.
        base_url: The node's server base URL, or ``None`` to keep *base*'s.
        default_case_roles: The node's default case roles, or ``None`` to
            keep *base*'s.
    """
    actor_settings: dict[str, object] = {
        "case_actor_service_url": case_actor_service_url
    }
    if default_case_roles is not None:
        actor_settings["default_case_roles"] = list(default_case_roles)
    update: dict[str, object] = {
        "actor": ActorConfig.model_validate(
            base.actor.model_dump() | actor_settings
        )
    }
    if base_url is not None:
        update["server"] = ServerConfig.model_validate(
            base.server.model_dump() | {"base_url": base_url}
        )
    return base.model_copy(update=update)


def node_db_url(base_url: str) -> str:
    """Return a named in-memory storage deployment private to one node.

    ``actor_db_url`` derives a store from the **final path segment** of an actor
    id, dropping scheme and netloc, so ``http://vendor.test/…/actors/case-actor``
    and ``http://coordinator.test/…/actors/case-actor`` resolve to one store
    (:func:`~vultron.adapters.driven.datalayer_sqlite.engine.actor_slug`).
    Under Docker that is harmless-by-accident: each container has its own volume,
    so the two ``mydb-case-actor.sqlite`` files are different files.
    In this harness every node is an app in one process, so the anonymous
    ``sqlite:///:memory:`` template would put them in the *same* store — and a
    node that wrongly opened a store for a **foreign** actor would find the real
    one sitting there, fully populated, making the defect undetectable locally.
    After ADR-0081 the collision is unreachable in production, but naming the
    deployment per node remains the right discipline for a multi-node harness.

    Naming the deployment per node restores the container boundary: the base
    name is carried through to every per-actor store, so a cross-node slug
    collision resolves to two distinct empty stores exactly as it does in
    Docker (``_memory_base_name``).

    Args:
        base_url: The node's base URL, e.g. ``"http://vendor.test"``.

    Returns:
        A named shared-cache in-memory URL template for that node alone.
    """
    name = _NODE_NAME_UNSAFE_RE.sub("_", base_url.rstrip("/"))
    return f"sqlite:///file:node-{name}?mode=memory&cache=shared&uri=true"


#: Hosts that are intentionally unreachable in tests (known-fictional external URLs).
#: Drops to these hosts are expected and logged at DEBUG.
#: Drops to any other unregistered host are logged at WARNING — almost always
#: a config-cache leak or missing :meth:`InProcessRouter.register` call.
_KNOWN_FICTIONAL_HOSTS: frozenset[str] = frozenset({"vultron.example"})


async def _call_off_loop(call: Callable[[], httpx.Response]) -> httpx.Response:
    """Run one blocking ``TestClient`` call off the loop, on a thread of its own.

    Off the loop because the target app may be the caller's own, served on
    this very loop (co-hosted actors share one ``TestClient`` and its loop): a
    blocking call made on it would wait on itself.

    On a thread of its own, never one borrowed from the loop's shared AnyIO
    pool.  A ``TestClient`` call returns only once the target app's background
    tasks have finished, and those deliver onward with this same hop, so the
    thread is held for the rest of the chain.  A chain deeper than the shared
    pool can therefore run it dry: each borrowed thread waits on a hop that
    needs one more, the loop stops for good, and its ``TestClient`` can never
    close (#6190).  A limiter of one token per call gives every hop a thread
    and leaves the shared pool to the apps' own sync routes.
    """
    return await anyio.to_thread.run_sync(
        call, limiter=anyio.CapacityLimiter(1)
    )


class InProcessRouter:
    """Cross-app delivery adapter for isolated multi-actor test setups.

    Routes outbound activity delivery to the correct actor app based on the
    recipient's base URL, POSTing to that app's :class:`TestClient` inbox
    endpoint.  Install via ``configure_default_emitter`` so that when Actor A
    delivers to a recipient hosted on Actor B's app, the activity is routed
    to Actor B's ``TestClient`` — the only sanctioned in-process transport
    (ADR-0042, ``outbox.yaml`` OX-12-003) — instead of a real HTTP request.

    Use :meth:`register` to map base URLs to their ``TestClient`` instances
    after entering each client's context (the ``TestClient`` must be entered so
    its portal is live before any delivery is routed to it).

    .. note::

       ``emit()`` runs inside a FastAPI ``BackgroundTask`` on the *sending*
       app's ``TestClient`` portal event loop.  The target ``TestClient.post``
       call is blocking and drives the target app on its own portal thread, so
       it runs off the calling event loop on a thread of its own
       (:func:`_call_off_loop`): a delivery between co-hosted actors, which
       share one ``TestClient`` and its loop, would otherwise wait on its own
       loop, and a chain of hops on threads from the loop's shared pool can
       run that pool dry (#6190).
    """

    def __init__(self) -> None:
        self._clients: dict[str, TestClient] = {}
        self._failing_hosts: set[str] = set()

    def register(self, base_url: str, client: TestClient) -> None:
        """Register *client* as the delivery target for *base_url*."""
        self._clients[base_url.rstrip("/")] = client

    def client_for(self, base_url: str) -> TestClient | None:
        """The client registered for *base_url*, if any."""
        return self._clients.get(base_url.rstrip("/"))

    def inject_failure(self, base_url: str) -> None:
        """Cause all subsequent emits to *base_url* to raise ``DeliveryError``.

        The failure persists until the caller removes *base_url* from
        ``_failing_hosts`` directly.  Use this to simulate a temporarily
        unreachable host: inject the failure before a drain pass, assert the
        activity was requeued, then clear the set and drain again to verify
        the retry path.
        """
        self._failing_hosts.add(base_url.rstrip("/"))

    async def emit(
        self,
        activity_id: str,
        json_body: str,
        recipients: list[str],
        inboxes: Mapping[str, str] | None = None,
    ) -> None:
        """Deliver the sealed *json_body* to each recipient's registered client.

        Posts the body exactly as the outbox handler hands it over, as the
        production ``HttpDeliveryAdapter`` does (VM-08-003): a test double
        that re-serialised would mask any divergence between what the ledger
        recorded and what the wire carried.  It posts to the same inbox the
        production adapter would (OX-12-009).
        """
        for recipient_id in recipients:
            parsed = urlparse(inbox_url_for(recipient_id, inboxes))
            base = f"{parsed.scheme}://{parsed.netloc}"
            if base in self._failing_hosts:
                raise DeliveryError([recipient_id], activity_id)
            client = self._clients.get(base)
            if client is None:
                host = parsed.hostname or ""
                level = (
                    logging.DEBUG
                    if host in _KNOWN_FICTIONAL_HOSTS
                    else logging.WARNING
                )
                logger.log(
                    level,
                    "InProcessRouter: no client registered for %s,"
                    " dropping delivery to %s",
                    base,
                    recipient_id,
                )
                continue
            if client.portal is None:
                # The target's `with client` block has exited (a timeout trip
                # or a failed assertion), but a delivery chain is still running
                # in a worker thread.  Posting now would start a one-shot
                # portal whose loop the inbox lock is not bound to, logging
                # `is bound to a different event loop` as if it were the
                # failure's cause (#4882).
                logger.warning(
                    "InProcessRouter: client for %s is not entered,"
                    " dropping delivery to %s",
                    base,
                    recipient_id,
                )
                continue
            inbox_path = parsed.path
            try:
                post = functools.partial(
                    client.post,
                    inbox_path,
                    content=json_body,
                    headers={"Content-Type": "application/json"},
                )
                response = await _call_off_loop(post)
                response.raise_for_status()
                logger.info(
                    "InProcessRouter: delivered to %s (HTTP %s)",
                    inbox_path,
                    response.status_code,
                )
            except Exception as exc:  # noqa: BLE001  # ruff-baseline #3989
                logger.warning(
                    "InProcessRouter: delivery to %s failed: %s",
                    inbox_path,
                    exc,
                )


class InProcessObjectFetcher:
    """:class:`~vultron.adapters.driven.http_object_fetch.ObjectFetcher` over
    an :class:`InProcessRouter`'s apps.

    A fetch is the ``GET`` a container would make, sent to the
    :class:`TestClient` the router holds for the URL's base, so a node reads
    another node's profile from the route that serves it, as in the Docker
    topology.  One attempt, as the verification stage's fetch makes
    (``verification_object_fetcher``); an unregistered host or an error
    status is the failure, never raised.
    """

    def __init__(self, router: InProcessRouter) -> None:
        self._router = router

    async def fetch(
        self, reference: ObjectReference, requester_id: str
    ) -> ObjectFetchResult:
        """``GET`` *reference*'s URL from the app that serves it."""
        url = fetch_url(reference)
        parsed = urlparse(url)
        client = self._router.client_for(f"{parsed.scheme}://{parsed.netloc}")
        if client is None or client.portal is None:
            return ObjectFetchResult(
                None, f"no in-process app serves {url}", 1
            )
        get = functools.partial(
            client.get,
            parsed.path,
            headers={
                REQUESTER_HEADER: requester_id,
                "Accept": AS2_CONTENT_TYPE,
            },
        )
        response = await _call_off_loop(get)
        if response.status_code >= 400:
            return ObjectFetchResult(
                None, f"GET {url} answered HTTP {response.status_code}", 1
            )
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return ObjectFetchResult(
                None, f"GET {url} answered with no JSON object", 1
            )
        return ObjectFetchResult(body, None, 1)


@dataclass
class IsolatedActorApp:
    """Holds a FastAPI app and TestClient pair with isolated per-actor state.

    Each ``IsolatedActorApp`` instance represents a separate logical actor
    container in tests.  The ``app`` has its own ``DataLayer`` injected via
    ``dependency_overrides`` and its own ``HttpDeliveryAdapter`` stored on
    ``app.state.emitter``, so no state leaks between actors.

    Attributes:
        app: The FastAPI application instance for this actor.
        client: A ``TestClient`` wrapping ``app`` with a deterministic
            ``base_url`` (e.g. ``http://actor-name.test``).
        base_url: The base URL used to construct actor IDs.
        actor_id: Canonical URI of this app's own actor — the one ``dl`` belongs
            to. Exposed so a test can address it without rebuilding the URL.
        db_url: This node's storage-deployment template, private to it the way a
            container's volume is (see :func:`node_db_url`).
        config: This node's own config, as its container's would be, or
            ``None`` when the node reads the process-wide config (ADR-0206).
    """

    app: FastAPI
    client: TestClient
    base_url: str
    actor_id: str
    db_url: str = "sqlite:///:memory:"
    config: AppConfig | None = None

    @property
    def dl(self) -> SqliteDataLayer:
        """The isolated in-memory ``SqliteDataLayer`` of this app's own actor.

        Opened on first access, not when the app is built.  An in-memory store
        exists while it is open, and an open store is what makes a node list
        its actor as hosted (DL-07-011).  Opening it eagerly made every node
        host an actor named by ``actor_slug`` — ``primary`` by default — even
        when the test never created that actor there, so ``GET /actors/``,
        ``/info`` and the admin reset all saw a phantom.  A test that seeds or
        asserts through ``dl`` opens it, and gets the same instance the
        routes are handed (:meth:`store_for`).
        """
        return self.store_for(self.actor_id)

    def close(self) -> None:
        """Close every store this node opened, as stopping its container would.

        Disposes the node's whole in-memory deployment (:func:`node_db_url`):
        each actor store it hosts and its scratch stores, which destroys them.
        Closing only ``dl`` left the node's other stores open, and since ``dl``
        opens lazily it would also open the node's own actor store only to
        close it again.
        """
        dispose_actor_engines(self.db_url)

    def store_for(self, actor_id: str) -> SqliteDataLayer:
        """Return the store of *actor_id* as hosted by this app.

        ``dl`` is only ever *one* actor's store — the app's own, named by
        ``actor_slug`` at construction.  A container may host more actors than
        that (a participant plus the CaseActors it self-hosts, CP-08-003), and a
        test that creates its actor under a per-test slug is asking about a
        different store than ``dl``.  Reading ``dl`` in that case reports an empty
        store and the assertion fails for the wrong reason.

        Built through ``get_datalayer`` with the same ``db_url`` the app's
        ``get_actor_dl`` override uses, so it is the *same instance* the routes
        are handed — and, because that template is this node's alone, a store
        this method opens is this node's copy and not a same-slug actor's on
        another node (:func:`node_db_url`).

        Args:
            actor_id: Canonical URI of an actor hosted by this app.
        """
        return get_datalayer(actor_id, db_url=self.db_url)


def create_isolated_actor_app(
    base_url: str,
    router: InProcessRouter,
    actor_slug: str = "primary",
    config: AppConfig | None = None,
    *,
    background_work: bool = True,
) -> IsolatedActorApp:
    """Create an isolated FastAPI app for a single actor in tests.

    Creates a fresh :class:`FastAPI` application via :func:`create_app`,
    injects an in-memory :class:`SqliteDataLayer` via ``dependency_overrides``,
    and registers the app with the shared :class:`InProcessRouter` so that
    deliveries to this actor are routed to its ``TestClient`` inbox instead of
    making real HTTP requests (ADR-0042, OX-12-003).

    The actor's ``TestClient`` is registered with *router* under *base_url*.
    The client reference is stable, but callers MUST enter its context
    (``with iso.client``) before any delivery is routed to it so its portal is
    live.

    Args:
        base_url: Base URL for this actor (e.g. ``"http://reporter.test"``).
            Actor IDs will use this as their URL prefix.
        router: Shared :class:`InProcessRouter` instance that all apps
            register with so cross-app deliveries are routed correctly.
        actor_slug: Final path segment of *this app's own* actor. Determines
            which store ``dl`` addresses, so a test that seeds or asserts through
            ``dl`` MUST pass the slug it creates its actor under. Routing does not
            depend on it — every actor gets its own store via the per-actor
            override below — but ``dl`` has to name one of them.
        config: This node's own config, passed to :func:`create_app`, so the
            node reads its settings as its container would rather than the
            process-wide config every other node reads (ADR-0206).  A node
            given a config also runs its container's background work (the
            outbox monitor, startup inbox replay, ledger position statements
            and sender-sequence hold timer) on its own stores.  ``None``
            keeps the process-wide config and starts none of that work.
        background_work: ``False`` keeps a node given a *config* from
            starting that background work, for a test or recording driven by
            the scenario alone (see :func:`create_app`).

    Returns:
        An :class:`IsolatedActorApp` whose ``client`` context manager has
        *not* been entered yet — callers must use it as a context manager.
    """
    # This app's own node root, declared on the app so every dependency resolves
    # segments into *this* node's namespace rather than the process-global
    # configured one — several of these apps run in one process, so there is no
    # single configured answer that is right for all of them (ISSUE-2238).
    node_root = f"{base_url.rstrip('/')}/api/v2"

    # This node's own storage deployment, so a store opened for a foreign actor
    # is this node's empty copy rather than the owning node's populated one —
    # the container boundary Docker gets from separate volumes (see node_db_url).
    db_url = node_db_url(base_url)

    def _in_memory_actor_dl(
        actor_id: str = FastAPIPath(...),
    ) -> SqliteDataLayer:
        """Route per actor, in memory.

        Overriding with a single fixed DataLayer pinned every actor id to one
        store, which is what made this harness unable to find an actor it had
        just created: ``create_actor`` writes through the per-actor factory
        (correctly), so creation and lookup landed in different stores and the
        actor came back ``404 Actor not found`` (ADR-0073 / ISSUE-2238). Only the
        backing URL is replaced here; which store a segment selects is part of
        what these tests exercise.
        """
        return get_datalayer(
            canonical_actor_uri(actor_id, base_url=node_root),
            db_url=db_url,
        )

    app = create_app(
        docs_url=None,
        openapi_url=None,
        node_base_url=node_root,
        config=config,
        background_work=background_work,
    )
    app.dependency_overrides[get_actor_dl] = _in_memory_actor_dl
    # Declared on the app, not only wired into the override: routes whose subject
    # actor is named in the request body (actor creation) have no path segment to
    # scope on and read this instead (``deps.node_db_url_template``).  Without it
    # they would open the process-global store while every other route reads this
    # node's, so an actor would 404 immediately after being created.
    app.state.db_url = db_url
    # A proof's key is read from its author's profile (SIG-02-001), fetched
    # from the node that serves it through the router, as a container
    # fetches it over HTTP.
    setattr(
        app.state,
        ACTOR_PROFILE_FETCHER_STATE,
        HttpActorProfileFetchAdapter(InProcessObjectFetcher(router)),
    )

    # This app's own actor.  Its store is opened only when a test reads
    # `IsolatedActorApp.dl` (or the actor is created through the routes), so a
    # node never lists as hosted an actor that was never created on it.
    own_actor_id = f"{base_url.rstrip('/')}/api/v2/actors/{actor_slug}"

    # TestClient is not yet entered; the caller drives the lifecycle.
    client = TestClient(app, base_url=base_url)
    router.register(base_url, client)
    return IsolatedActorApp(
        app=app,
        client=client,
        base_url=base_url,
        actor_id=own_actor_id,
        db_url=db_url,
        config=config,
    )


def response_value(response: httpx.Response, method: str, url: str) -> Any:
    """Return what :meth:`DataLayerClient.call` returns for *response*.

    For a :class:`TestClient` standing in for a container.  An error status
    raises :class:`httpx.HTTPStatusError`, as the real client does, **not** a
    bare ``AssertionError``: callers branch on the code, and
    ``ledger_dump._fetch_entries`` reads a 404 as "this container does not
    hold this case".  A body that is not JSON is returned as text.
    """
    if response.status_code >= 400:
        raise httpx.HTTPStatusError(
            f"API call failed: {method.upper()} {url} --> "
            f"{response.status_code} {response.text}",
            request=response.request,
            response=response,
        )
    try:
        return response.json()
    except ValueError:
        return response.text
