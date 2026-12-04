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

"""The directory every process of one pytest run shares (#6959).

``tmp_path_factory.getbasetemp()`` is per process under xdist: each worker
gets ``<run>/popen-gwN``, so the run's shared directory is its parent.
Without xdist the base temp directory is the run's own, and its parent is
``pytest-of-<user>``, which outlives the run, so it is never used.  Pytest
prunes old run directories itself (it keeps the last three), so a file kept
here needs no cleanup, version stamp or staleness check of its own.

The root ``conftest.py`` calls :func:`use` in ``pytest_configure``, and a
helper that builds something once per run, such as the ratchet fact record
(``test/architecture/_fact_record.py``), asks :func:`shared_run_directory`.
The directory is resolved on first demand, so a run that asks for nothing
creates nothing.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

#: One resolver per configured session, innermost last, with the config it
#: serves: a session run in-process inside another (``pytester.runpytest``)
#: ends without taking the outer one's directory with it.
_resolvers: list[tuple[pytest.Config, Callable[[], Path]]] = []


def run_directory(basetemp: Path, *, xdist_worker: bool) -> Path:
    """The run's shared directory, given one process's base temp directory."""
    return basetemp.parent if xdist_worker else basetemp


def _base_temp_factory(config: pytest.Config) -> pytest.TempPathFactory:
    """The session's own temp-path factory, which pytest keeps on *config*.

    Private, with no public route before a fixture runs; a pytest upgrade
    that moves it fails here loudly rather than giving each process its
    own directory.
    """
    factory = getattr(config, "_tmp_path_factory", None)
    if not isinstance(factory, pytest.TempPathFactory):
        raise TypeError(
            "pytest no longer keeps its TempPathFactory on the config"
        )
    return factory


def use(config: pytest.Config) -> None:
    """Make *config*'s run the one :func:`shared_run_directory` answers for,
    until :func:`clear` with the same *config*."""

    def resolve() -> Path:
        return run_directory(
            _base_temp_factory(config).getbasetemp(),
            xdist_worker=hasattr(config, "workerinput"),
        )

    _resolvers.append((config, resolve))


def clear(config: pytest.Config) -> None:
    """Forget *config*'s run, for ``pytest_unconfigure``.

    A config that never reached :func:`use`, because an earlier step of
    ``pytest_configure`` raised, forgets nothing, so an outer session's run
    stands.
    """
    _resolvers[:] = [entry for entry in _resolvers if entry[0] is not config]


def shared_run_directory() -> Path | None:
    """The current run's shared directory, or ``None`` outside a session."""
    return _resolvers[-1][1]() if _resolvers else None
