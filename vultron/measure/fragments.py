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
"""Generated docs fragments: the ``--write`` / ``--check`` command they share.

A measure whose numbers a docs page prints builds the page's Markdown
fragments from the code (ADR-0128): one command rebuilds them with
``--write``, and ``--check`` exits 1 when a committed fragment differs from
what the command builds, so a test fails on a stale page (SHD-05-009), or
when a file the command owns is one it no longer builds (a leftover).  The
docs build only includes the committed fragments and never computes them.
Nobody edits a fragment by hand.

Each command passes its fragments, by path from the repository root, to
:func:`fragments_main`.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

#: The repository root, which the fragments' paths are relative to.
ROOT = Path(__file__).resolve().parents[2]

type Fragments = Mapping[Path, str]
"""Each fragment's text, by its path from the repository root."""


def stale_fragments(built: Fragments, root: Path = ROOT) -> list[Path]:
    """Each fragment of *built* under *root* that is missing or differs from
    what the command builds (SHD-05-009)."""
    return [
        path
        for path, text in built.items()
        if not (root / path).is_file()
        or (root / path).read_text(encoding="utf-8") != text
    ]


def leftover_fragments(
    built: Fragments, owned: str | None, root: Path = ROOT
) -> list[Path]:
    """Each file under *root* matching the glob *owned* that *built* does not
    hold: a fragment the command once built and no longer does.

    The command owns every file the glob matches, so a leftover is one a
    rename left behind; nothing includes it, and ``--check`` names it.
    """
    if owned is None:
        return []
    return sorted(
        path
        for path in (p.relative_to(root) for p in root.glob(owned))
        if path not in built
    )


def outdated_fragments(
    built: Fragments, owned: str | None, root: Path = ROOT
) -> list[Path]:
    """Each stale fragment of *built* (:func:`stale_fragments`), then each
    leftover the glob *owned* matches (:func:`leftover_fragments`): what
    ``--check`` names."""
    return stale_fragments(built, root) + leftover_fragments(
        built, owned, root
    )


def write_fragments(built: Fragments, root: Path = ROOT) -> list[Path]:
    """Write every fragment of *built* under *root*; return the paths
    written."""
    written = []
    for path, text in built.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def fragments_main(
    argv: list[str] | None,
    *,
    description: str,
    write_command: str,
    build: Callable[[], Fragments],
    owned: str | None = None,
) -> int:
    """``--check | --write [--root DIR]`` over the fragments *build* returns.

    ``--write`` writes them and prints each path; ``--check`` names each
    stale one with *write_command*, the command that rebuilds it, and each
    leftover the glob *owned* matches (:func:`leftover_fragments`), and exits
    1 if there is any.
    """
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if a committed fragment is stale or left over",
    )
    mode.add_argument(
        "--write",
        action="store_true",
        dest="rebuild",
        help="rebuild every fragment",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="the repository root the fragments are under",
    )
    args = parser.parse_args(argv)
    if args.rebuild:
        for path in write_fragments(build(), args.root):
            print(f"wrote {path}")
        return 0
    built = build()
    stale = stale_fragments(built, args.root)
    for path in stale:
        print(f"stale: {path}; run {write_command}", file=sys.stderr)
    leftover = leftover_fragments(built, owned, args.root)
    for path in leftover:
        print(f"leftover: {path}; no longer built, delete it", file=sys.stderr)
    return 1 if stale or leftover else 0


__all__ = [
    "ROOT",
    "Fragments",
    "fragments_main",
    "leftover_fragments",
    "outdated_fragments",
    "stale_fragments",
    "write_fragments",
]
