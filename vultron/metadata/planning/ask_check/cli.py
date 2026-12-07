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
"""``ask-check``: check text before it reaches the maintainer (#6832 decision 11).

::

    ask-check check [--kind question|item|brief] [FILE]   # FILE or stdin
    ask-check hook stop                                   # Stop hook
    ask-check hook ask-user-question                      # PreToolUse hook

The check form prints the findings and exits 1 only when a reader sends the
text back; it exits 0 when the text passes or the check could not run (the
warning goes to stderr), and 2 when there is no text to check (an unreadable
file, or blank text). The hook forms read the
hook payload on stdin, print the JSON Claude Code reads back, and always exit
0: a hook that fails lets the text through with a warning. With
``VULTRON_ASK_CHECK_SKIP`` set, the hooks do nothing (the check's own model
calls set it, so a check never checks itself). The ``Stop`` hook's block
counts live under :func:`~vultron.metadata.text_cache.cache_root`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from functools import partial
from pathlib import Path

from vultron.metadata.base import repo_root
from vultron.metadata.planning.ask_check.checker import (
    EmptyTextError,
    check_text,
)
from vultron.metadata.planning.ask_check.hooks import (
    Checker,
    HookOutput,
    PreToolUsePayload,
    StopPayload,
    ask_user_question_hook,
    stop_hook,
)
from vultron.metadata.planning.ask_check.main_tree import (
    MainTreeSource,
    main_snapshot,
)
from vultron.metadata.planning.ask_check.model_call import (
    SKIP_ENV,
    ClaudeCliModelCall,
    ModelCall,
)
from vultron.metadata.planning.ask_check.models import CheckReport, ItemKind
from vultron.metadata.text_cache import cache_root

#: Where the ``Stop`` hook keeps its per-session block counts: the project's
#: per-user cache, not the shared temporary directory another user could seed.
STATE_DIR = cache_root() / "ask-check"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ask-check",
        description="Check text before it reaches the maintainer.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    hook = sub.add_parser("hook", help="run as a Claude Code hook")
    hook.add_argument("event", choices=("stop", "ask-user-question"))
    check = sub.add_parser("check", help="check text from FILE or stdin")
    check.add_argument(
        "--kind",
        type=ItemKind,
        choices=list(ItemKind),
        default=ItemKind.QUESTION,
        help="what the text is (default: question)",
    )
    check.add_argument(
        "file", nargs="?", help="text to check (default: stdin)"
    )
    return parser


def _checker(model_call: ModelCall, main_tree: MainTreeSource) -> Checker:
    return partial(_check, model_call=model_call, main_tree=main_tree)


def _check(
    text: str,
    kind: ItemKind,
    *,
    model_call: ModelCall,
    main_tree: MainTreeSource,
) -> CheckReport:
    return check_text(text, kind, model_call=model_call, main_tree=main_tree)


def _dispatch(
    event: str, stdin: str, check: Checker, state_dir: Path
) -> HookOutput | None:
    if event == "stop":
        return stop_hook(
            StopPayload.model_validate_json(stdin), check, state_dir
        )
    return ask_user_question_hook(
        PreToolUsePayload.model_validate_json(stdin), check
    )


def run_hook(
    event: str, stdin: str, check: Checker, state_dir: Path = STATE_DIR
) -> HookOutput | None:
    """One hook invocation; any failure becomes a warning, never a block."""
    if os.environ.get(SKIP_ENV):
        return None
    try:
        return _dispatch(event, stdin, check, state_dir)
    # A hook must never stall the agent: whatever went wrong, the text goes
    # through and the failure is shown (#6836 AC-3).
    except Exception as exc:  # noqa: BLE001
        return {
            "systemMessage": f"ask-check hook failed and let the text through: {exc}"
        }


def main(
    argv: Sequence[str] | None = None,
    *,
    model_call: ModelCall | None = None,
    main_tree: MainTreeSource | None = None,
) -> int:
    args = _parser().parse_args(argv)
    # The premise checker reads origin/main from this checkout's git
    # objects, never its working tree, which may be behind main (#6866).
    check = _checker(
        model_call or ClaudeCliModelCall(),
        main_tree or partial(main_snapshot, repo_root()),
    )
    if args.command == "hook":
        output = run_hook(args.event, sys.stdin.read(), check)
        if output:
            print(json.dumps(output))
        return 0
    try:
        text = (
            Path(args.file).read_text(encoding="utf-8")
            if args.file
            else sys.stdin.read()
        )
    except (OSError, UnicodeDecodeError) as exc:
        print(f"ask-check: cannot read the text: {exc}", file=sys.stderr)
        return 2
    try:
        report = check(text, args.kind)
    except EmptyTextError as exc:
        print(exc, file=sys.stderr)
        return 2
    # Exit 1 must mean "sent back" and nothing else, so a caller such as the
    # review queue never reads a crash as a verdict: any other failure lets
    # the text through with a warning (#6836 AC-3).
    except Exception as exc:  # noqa: BLE001
        print(
            f"ask-check: the check failed and let the text through: {exc!r}",
            file=sys.stderr,
        )
        return 0
    for warning in report.warnings:
        print(warning, file=sys.stderr)
    if report.blocked:
        print(report.render_findings())
        return 1
    models = sorted({m for o in report.outcomes for m in o.models})
    print(
        f"ask-check: {args.kind.value} passed"
        + (f" ({', '.join(models)})" if models else "")
    )
    return 0


def cli() -> None:
    sys.exit(main())
