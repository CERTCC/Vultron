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
"""The copy of ``main`` the premise checker reads (#6866).

The premise checker answers "what does ``main`` say", so it reads a snapshot
of ``origin/main``, taken after a throttled fetch, and never a working tree:
the launch checkout it used to read could be any number of commits behind,
or on another branch, and its false premises looked like real ones. A
snapshot that cannot be made fails the reader; it never falls back to a
working tree.
"""

from __future__ import annotations

import subprocess  # nosec B404 - runs fixed git commands only
import tarfile
import tempfile
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path

from vultron.metadata.main_checkout import (
    UPSTREAM,
    GitFailed,
    fetch_main,
    run_git,
)


class MainTreeError(RuntimeError):
    """No snapshot of ``origin/main`` could be made."""


@dataclass(frozen=True)
class MainTree:
    """A directory holding ``origin/main`` at ``revision``."""

    path: Path
    revision: str
    warning: str | None = None


#: Makes a :class:`MainTree` for the length of a ``with`` block.
MainTreeSource = Callable[[], AbstractContextManager[MainTree]]


@contextmanager
def main_snapshot(root: Path) -> Iterator[MainTree]:
    """Fetch ``origin/main`` (throttled) and unpack it into a temporary directory.

    ``root`` is any checkout of the repository; only its git objects are
    read, so its branch and working tree do not matter. A failed fetch goes
    on with the ``origin/main`` already known, and says so in
    :attr:`MainTree.warning`.
    """
    try:
        warning = fetch_main(root)
        revision = run_git(
            root, "rev-parse", "--verify", f"{UPSTREAM}^{{commit}}"
        )
    except (GitFailed, OSError) as exc:
        raise MainTreeError(f"cannot find {UPSTREAM}: {exc}") from exc
    with tempfile.TemporaryDirectory(prefix="ask-check-main-") as scratch:
        _unpack(root, revision, Path(scratch))
        yield MainTree(Path(scratch), revision, warning)


def _unpack(root: Path, revision: str, into: Path) -> None:
    archive = into / ".archive.tar"
    try:
        with archive.open("wb") as out:
            proc = subprocess.run(  # nosec B603 B607 - fixed git argv
                ["git", "archive", "--format=tar", revision],
                cwd=root,
                stdout=out,
                stderr=subprocess.PIPE,
                check=False,
            )
        if proc.returncode != 0:
            detail = proc.stderr.decode("utf-8", errors="replace").strip()
            raise MainTreeError(f"git archive {revision}: {detail}")
        with tarfile.open(archive) as tar:
            tar.extractall(into, filter="data")
    except (OSError, tarfile.TarError) as exc:
        raise MainTreeError(f"cannot unpack {revision}: {exc}") from exc
    finally:
        archive.unlink(missing_ok=True)
