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

"""Cap how many glibc malloc arenas a test process keeps (#6727).

glibc gives a thread that finds the main heap busy an arena of its own, up to
eight per core, and keeps every page a freed allocation leaves in an arena for
that arena's next allocation rather than handing it back to the kernel.  An
in-process demo test runs its deliveries on many short-lived threads (the
``TestClient`` portals, AnyIO's worker threads, one thread per delivery hop),
so each test grows a few arenas by what its threads allocated and freed.  The
pages stay resident after the objects are gone: ``test/demo/`` grew a worker's
resident set by tens of MiB per test while the live Python objects stayed
flat, and a loaded gate's memory killer took the largest worker.

Capping the arenas makes threads share them, so pages one test freed are the
pages the next test allocates.  It changes nothing the code under test can
observe: only where glibc places an allocation.

Only glibc has arenas.  On another libc (macOS, musl) the cap is skipped, and
``MALLOC_ARENA_MAX`` set in the environment wins, since glibc has already
read it.
"""

import ctypes
import os
import platform
import tempfile
from pathlib import Path

#: How many arenas a test process may keep: the main heap and one that every
#: other thread shares.  The threads seldom contend for it, because the
#: interpreter lock already serializes most of their allocations.
ARENA_LIMIT = 2

#: ``mallopt`` parameter number of ``M_ARENA_MAX`` in glibc's ``malloc.h``.
_M_ARENA_MAX = -8

#: The environment variable glibc reads for the same limit at startup.
ARENA_ENV = "MALLOC_ARENA_MAX"


def cap_malloc_arenas(limit: int = ARENA_LIMIT) -> bool:
    """Cap this process's glibc malloc arenas at *limit*.

    Arenas made before the call stay; new threads then share the capped set.
    Call it before the test run starts its threads.

    Args:
        limit: The most arenas glibc may keep, at least 1.

    Returns:
        ``True`` when the cap was set; ``False`` on a libc other than glibc,
        or when ``MALLOC_ARENA_MAX`` in the environment already sets one.

    Raises:
        ValueError: *limit* is below 1.
        OSError: glibc refused the cap.
    """
    if limit < 1:
        raise ValueError(f"an arena limit must be at least 1, not {limit}")
    if platform.libc_ver()[0] != "glibc" or os.environ.get(ARENA_ENV):
        return False
    libc = ctypes.CDLL(None)
    if libc.mallopt(_M_ARENA_MAX, limit) != 1:
        raise OSError(f"glibc refused mallopt(M_ARENA_MAX, {limit})")
    return True


def malloc_arena_count() -> int:
    """How many malloc arenas this glibc process holds, main heap included.

    Read from ``malloc_info``'s report, which lists one ``<heap>`` per arena.

    Raises:
        OSError: on a libc other than glibc, or when the report cannot be
            written.
    """
    if platform.libc_ver()[0] != "glibc":
        raise OSError("malloc arenas are a glibc feature")
    libc = ctypes.CDLL(None)
    libc.fopen.restype = ctypes.c_void_p
    libc.fopen.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    libc.malloc_info.argtypes = [ctypes.c_int, ctypes.c_void_p]
    libc.fclose.argtypes = [ctypes.c_void_p]
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "malloc_info.xml"
        stream = libc.fopen(os.fsencode(report), b"w")
        if not stream:
            raise OSError(f"could not open {report} for malloc_info")
        try:
            if libc.malloc_info(0, stream) != 0:
                raise OSError("malloc_info failed")
        finally:
            libc.fclose(stream)
        return report.read_text(encoding="utf-8").count("<heap nr=")
