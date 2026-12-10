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
"""The ``uv run --group ontology ontology`` command (ADR-0238).

CLI:
    --check   exit 1 if a generated ontology file under ``ontology/`` is
              missing or differs from a fresh generation
    --write   rewrite each stale generated file in place
    --report [PATH]
              write the report of what the implementation does beyond the
              formal protocol to PATH, or to standard output; it never fails
              on what it lists (ADR-0238)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from vultron.metadata.ontology import ONTOLOGY_GROUP

if TYPE_CHECKING:
    from rdflib import Graph


def main(argv: list[str] | None = None) -> None:
    """CLI entry point: ``uv run --group ontology ontology --check|--write|--report``."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 if a generated ontology file is stale or missing.",
    )
    mode.add_argument(
        "--write",
        action="store_true",
        help="Rewrite every stale generated ontology file.",
    )
    mode.add_argument(
        "--report",
        nargs="?",
        const="-",
        metavar="PATH",
        help=(
            "Write the report of what the implementation does beyond the"
            " formal protocol to PATH, or to standard output."
        ),
    )
    args = parser.parse_args(argv)

    try:
        # Imported here, not at the top: a missing rdflib gets the fix
        # below, not a traceback (IMPLTS-06-003).
        from vultron.metadata.ontology import sync  # noqa: PLC0415
    except ModuleNotFoundError as error:
        if error.name != "rdflib":
            raise
        print(
            "[ERROR] rdflib is not installed. It is in the"
            f" '{ONTOLOGY_GROUP}' dependency group, which uv does not"
            f" install by default: run 'uv run --group {ONTOLOGY_GROUP}"
            " ontology ...' or 'uv sync --dev --group"
            f" {ONTOLOGY_GROUP}' (IMPLTS-06-003).",
            file=sys.stderr,
        )
        sys.exit(2)

    if args.report is not None:
        _write_report(sync.build_layer_graphs(), args.report)
        return

    if args.write:
        written = sync.write_ontology()
        if written:
            print("Wrote " + ", ".join(written))
        else:
            print("The generated ontology files are already in sync.")
        return

    if stale := sync.stale_files():
        print(
            f"[ERROR] {', '.join(stale)} differ from a fresh generation —"
            f" run '{sync.WRITE_COMMAND}' (VM-11-011). Code that a"
            " generated layer reads changed without regenerating the"
            " ontology, or a generated file was edited.",
            file=sys.stderr,
        )
        sys.exit(1)
    print("The generated ontology files are in sync.")


def _write_report(graphs: dict[str, Graph], path: str) -> None:
    """Write the formal-coverage report over every layer's graph in
    *graphs* to *path*, ``-`` for standard output."""
    from vultron.metadata.ontology import formal_report  # noqa: PLC0415

    text = formal_report.render_report(formal_report.merged_graph(graphs))
    if path == "-":
        sys.stdout.write(text)
        return
    Path(path).write_text(text, encoding="utf-8")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
