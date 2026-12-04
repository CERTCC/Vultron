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

"""SQLite/SQLModel-backed activity store (driven adapter).

Concrete implementation of the ``vultron.core.ports.datalayer.DataLayer``
port for persisting and fetching ActivityStreams objects using SQLite via
SQLModel and SQLAlchemy.

The database URL is read from :func:`vultron.config.get_config` so that it
respects the unified configuration system (``VULTRON_DATABASE__DB_URL`` env
var or ``database.db_url`` in ``config.yaml``).  Pass an explicit ``db_url``
argument to :func:`get_datalayer` to override the config value, e.g. for
``"sqlite:///:memory:"`` in tests.
"""

import logging
import threading

from vultron.config import get_config

from .datalayer import SqliteDataLayer
from .engine import (
    dispose_actor_engines,
    fresh_memory_url,
    get_actor_engine,
    reset_store_claimants,
)
from .schema import QueueEntry, VultronObjectRecord
from .transaction import open_transaction

__all__ = [
    "SqliteDataLayer",
    "VultronObjectRecord",
    "QueueEntry",
    "dispose_actor_engines",
    "fresh_memory_url",
    "get_datalayer",
    "get_all_actor_datalayers",
    "reset_datalayer",
    "reset_store_claimants",
]


# ---------------------------------------------------------------------------
# Module-level factory / instance management
# ---------------------------------------------------------------------------

logger = logging.getLogger(__name__)

#: Cached instances keyed by ``(actor_id, resolved db_url)``.
#:
#: The URL is part of the key because it selects a *different store*.  Keyed on
#: ``actor_id`` alone, a test that asked for ``db_url="sqlite:///:memory:"``
#: after any earlier call for the same actor got the previously-cached on-disk
#: instance back, silently, and then wrote its fixtures into the real database.
_actor_instances: dict[tuple[str, str], SqliteDataLayer] = {}

#: Guards ``_actor_instances`` and ``_open_locks``: every read that iterates
#: the cache and every insert or removal takes it.  Held only for the dict
#: operation itself, never while a store opens.
_instances_lock = threading.Lock()

#: One lock per ``_actor_instances`` key, held while that store opens, so a
#: request thread and a background timer that open one new store at once
#: open it once (#5999, #6761).  Per key, not one lock for all stores: a
#: thread inside one store's transaction may open another's store while a
#: second thread waits on the first store's session lock to open it.
#: :func:`reset_datalayer` keeps these locks (one small lock per key ever
#: opened), so an opener still running across a reset and a caller after it
#: wait on the same lock rather than open the store twice.
_open_locks: dict[tuple[str, str], threading.Lock] = {}


def get_datalayer(actor_id: str, db_url: str | None = None) -> SqliteDataLayer:
    """Factory that returns (or creates) the DataLayer for *actor_id*.

    Every actor gets its own store (ADR-0073).  There is no shared or
    "admin" DataLayer: an unscoped view would be able to read across actors,
    which CM-01-001 forbids.  Code that needs a node-wide picture must
    enumerate hosted actors and fan out.

    In tests, use dependency injection to override this function, or pass an
    explicit ``db_url="sqlite:///:memory:"`` argument.

    Args:
        actor_id: The canonical URI of the actor whose DataLayer to return.
        db_url: SQLAlchemy connection URL **template**.  Defaults to
            ``get_config().database.db_url`` (``"sqlite:///vultron.db"``
            unless overridden via ``VULTRON_DATABASE__DB_URL`` or
            ``config.yaml``).  The per-actor store is derived from it.

    Returns:
        :class:`SqliteDataLayer` for *actor_id*.

    Raises:
        ValueError: If *actor_id* is empty.
    """
    if not actor_id:
        raise ValueError(
            "get_datalayer requires a canonical actor URI; there is no "
            "unscoped DataLayer (ADR-0073, CM-01-001)"
        )
    _url = db_url if db_url is not None else get_config().database.db_url
    key = (actor_id, _url)
    with _instances_lock:
        found = _actor_instances.get(key)
        if found is not None:
            return found
        open_lock = _open_locks.setdefault(key, threading.Lock())
    if open_transaction(get_actor_engine(_url, actor_id)) is not None:
        # This thread holds a transaction on the store, so its open skips
        # the schema step and needs no open lock.  Waiting on one could
        # deadlock: another opener holding it may be waiting on the session
        # lock this thread's transaction holds.
        return _cache_first(
            key, SqliteDataLayer(db_url=_url, actor_id=actor_id)
        )
    with open_lock:
        with _instances_lock:
            found = _actor_instances.get(key)
        if found is not None:
            return found
        return _cache_first(
            key, SqliteDataLayer(db_url=_url, actor_id=actor_id)
        )


def _cache_first(
    key: tuple[str, str], opened: SqliteDataLayer
) -> SqliteDataLayer:
    """Cache *opened* under *key* unless another opener cached one first.

    Returns the cached instance, so every caller gets the one store instance
    for *key* (DL-07-015).  A discarded *opened* shares the engine of the one
    kept, so it is not closed: closing it would dispose that engine.
    """
    with _instances_lock:
        return _actor_instances.setdefault(key, opened)


def get_all_actor_datalayers() -> dict[str, SqliteDataLayer]:
    """Return a snapshot of all registered actor-scoped DataLayer instances.

    Used by :class:`~vultron.adapters.driving.fastapi.outbox_monitor.OutboxMonitor`
    to iterate over all actors' outboxes without exposing the mutable
    module-level cache directly.

    Returns:
        An ``actor_id → SqliteDataLayer`` mapping for every actor that has
        called :func:`get_datalayer` with an ``actor_id``.

    The cache is keyed by ``(actor_id, db_url)``, so an actor can appear
    under two URLs.  In a single-node production process it does not: every
    call resolves the one configured URL, and two stores for one actor would
    contradict ADR-0073.  It can happen when several nodes run in
    one process, each under its own in-memory deployment (``create_app``
    apps, the multi-node demo test harness), and any of them opens a store for
    the same actor id.  This snapshot is process-wide, so it is not a view of
    one node: node-scoped enumeration goes through
    :func:`~vultron.adapters.driven.actor_hosts.hosted_actor_ids` with the
    node's own template (DL-07-011).  The last one registered wins and the
    collision is logged rather than passed over.
    """
    with _instances_lock:
        cached = list(_actor_instances.items())
    collapsed: dict[str, SqliteDataLayer] = {}
    for (actor_id, url), instance in cached:
        if actor_id in collapsed:
            logger.warning(
                "Actor %r has cached DataLayers under more than one db_url;"
                " using %r. Two stores for one actor contradicts ADR-0073.",
                actor_id,
                url,
            )
        collapsed[actor_id] = instance
    return collapsed


def reset_datalayer(actor_id: str | None = None) -> None:
    """Reset one or all cached DataLayer instances.

    Disposes the underlying SQLAlchemy engine for each cached instance that
    is being cleared, then removes it from the module-level cache.  The next
    call to :func:`get_datalayer` will create a new instance with a fresh,
    empty in-memory database.

    Engines are disposed *before* their references are dropped so that
    ``sqlite3.Connection`` objects are closed explicitly.  Without this,
    Python's cyclic GC may finalise the connection objects in an order that
    emits ``ResourceWarning`` during a later, unrelated test.

    .. note::
        Callers that created a ``SqliteDataLayer`` instance *directly* (not via
        :func:`get_datalayer`) are responsible for calling :meth:`close` on
        those instances themselves; ``reset_datalayer`` cannot track them.

    Args:
        actor_id: If provided, resets only the instance for that actor.
            If ``None``, resets every per-actor instance.
    """
    instances_to_close: list[SqliteDataLayer] = []

    with _instances_lock:
        if actor_id is None:
            instances_to_close.extend(_actor_instances.values())
            _actor_instances.clear()
        else:
            # Every ``db_url`` this actor was cached under, not just the
            # configured one: a reset that left one behind would hand the
            # stale store back.
            instances_to_close.extend(
                _actor_instances.pop(key)
                for key in [k for k in _actor_instances if k[0] == actor_id]
            )

    for inst in instances_to_close:
        inst.close()

    if actor_id is None:
        # Engines are cached independently of the instance registry (a
        # DataLayer built directly, not via get_datalayer, still caches one),
        # so a full reset must clear the engine cache too or an in-memory
        # store would survive into the next test.
        dispose_actor_engines()
