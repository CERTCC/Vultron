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
"""``review-queue``: the maintainer's review queue on the shared volume (#6838).

::

    review-queue enqueue --skill S --topic T --stakes high --choice TEXT
                         [--holds-pr] [--pr N] [--slot NAME] [FILE]
    review-queue answer ID --answer TEXT --outcome kept|changed|reframed|added
                        [--reason TEXT]
    review-queue show ID [--json]
    review-queue search TERM... [--json]
    review-queue miss --topic T --description TEXT [--pr N] [--slot NAME]
    review-queue report [--since YYYY-MM-DD] [--until YYYY-MM-DD]

``enqueue`` reads the item's text from FILE or stdin and runs it through
``ask-check`` as an ``item`` first. It prints the new id and exits 0, or
prints the findings and exits 1 when a reader sends the item back, in which
case nothing is stored. A check that cannot run lets the item through with a
warning on stderr. ``show`` prints an item with the answer in force, so the
agent that queued it can pick the answer up; ``search`` finds answered items
and their reasons for the past-answer rule. Every command exits 2 on a usage
error, an unknown id or a store it cannot read. The store is
:func:`~vultron.metadata.planning.review_queue.store.store_dir`.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import ValidationError

from vultron.metadata.base import repo_root
from vultron.metadata.planning.ask_check.cli import make_checker
from vultron.metadata.planning.ask_check.hooks import Checker
from vultron.metadata.planning.ask_check.model_call import ClaudeCliModelCall
from vultron.metadata.planning.review_queue.enqueue import (
    SentBack,
    enqueue_checked,
)
from vultron.metadata.planning.review_queue.models import (
    Answer,
    AnswerOutcome,
    DateRange,
    ItemView,
    Miss,
    QueuedItem,
    Stakes,
)
from vultron.metadata.planning.review_queue.report import queue_report
from vultron.metadata.planning.review_queue.store import (
    ITEM_PREFIX,
    MISS_PREFIX,
    ReviewQueueStore,
    StoreError,
    new_id,
    store_dir,
)

#: The clock, injected so a test fixes the time.
Clock = Callable[[], datetime]

SENT_BACK = 1
USAGE_ERROR = 2


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="review-queue",
        description="The maintainer's review queue on the shared volume.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    enqueue = sub.add_parser("enqueue", help="check an item, then queue it")
    enqueue.add_argument("--skill", required=True)
    enqueue.add_argument("--topic", required=True)
    enqueue.add_argument(
        "--stakes", type=Stakes, choices=list(Stakes), required=True
    )
    enqueue.add_argument(
        "--choice", required=True, help="what you chose and built"
    )
    enqueue.add_argument(
        "--holds-pr",
        action="store_true",
        help="the item holds its PR in draft until answered",
    )
    enqueue.add_argument("--pr", type=int)
    enqueue.add_argument("--slot", help="default: this container's host name")
    enqueue.add_argument("file", nargs="?", help="the item (default: stdin)")

    answer = sub.add_parser(
        "answer", help="write the maintainer's answer back"
    )
    answer.add_argument("item_id")
    answer.add_argument("--answer", required=True)
    answer.add_argument(
        "--outcome",
        type=AnswerOutcome,
        choices=list(AnswerOutcome),
        required=True,
    )
    answer.add_argument(
        "--reason", help="the maintainer's reason, their words"
    )

    show = sub.add_parser("show", help="one item and the answer in force")
    show.add_argument("item_id")
    show.add_argument("--json", action="store_true")

    search = sub.add_parser("search", help="answered items and their reasons")
    search.add_argument("terms", nargs="+")
    search.add_argument("--json", action="store_true")

    miss = sub.add_parser(
        "miss", help="log a choice that never reached the queue"
    )
    miss.add_argument("--topic", required=True)
    miss.add_argument("--description", required=True)
    miss.add_argument("--pr", type=int)
    miss.add_argument("--slot", help="default: this container's host name")

    report = sub.add_parser("report", help="queue yield and misses")
    report.add_argument("--since", type=date.fromisoformat)
    report.add_argument("--until", type=date.fromisoformat)
    return parser


def render_view(view: ItemView) -> str:
    """An item as the agent that queued it reads it back."""
    item = view.item
    holds = ", holds its PR" if item.holds_pr else ""
    pr = f", PR #{item.pr}" if item.pr else ""
    lines = [
        f"{item.id} [{item.topic}] stakes {item.stakes.value}{holds}{pr}",
        f"Queued {item.queued_at:%Y-%m-%d %H:%M} UTC by {item.slot} ({item.skill})",
        "",
        item.for_maintainer(),
        "",
    ]
    answer = view.answer
    if answer is None:
        lines.append("No answer yet: the agent's choice stands.")
        return "\n".join(lines)
    lines.append(
        f"Answer ({answer.answered_at:%Y-%m-%d}, {answer.outcome.value}):"
        f" {answer.answer}"
    )
    lines.append(
        f"Reason: {answer.reason}" if answer.reason else "Reason: none given"
    )
    if len(view.answers) > 1:
        lines.append(f"(replaces {len(view.answers) - 1} earlier answer(s))")
    return "\n".join(lines)


def _view_json(view: ItemView) -> dict[str, object]:
    return {
        "item": view.item.model_dump(mode="json"),
        "answers": [a.model_dump(mode="json") for a in view.answers],
    }


def _read_text(file: str | None) -> str:
    return Path(file).read_text(encoding="utf-8") if file else sys.stdin.read()


def _enqueue(
    args: argparse.Namespace,
    store: ReviewQueueStore,
    check: Callable[[], Checker],
    now: datetime,
) -> int:
    item = QueuedItem(
        id=new_id(ITEM_PREFIX, now),
        queued_at=now,
        slot=args.slot or socket.gethostname(),
        skill=args.skill,
        topic=args.topic,
        stakes=args.stakes,
        holds_pr=args.holds_pr,
        pr=args.pr,
        text=_read_text(args.file).strip(),
        choice=args.choice.strip(),
    )
    outcome = enqueue_checked(store, item, check())
    if isinstance(outcome, SentBack):
        print(outcome.render())
        return SENT_BACK
    for warning in outcome.warnings:
        print(warning, file=sys.stderr)
    print(outcome.item.id)
    return 0


def _run(
    args: argparse.Namespace,
    store: ReviewQueueStore,
    check: Callable[[], Checker],
    now: datetime,
) -> int:
    if args.command == "enqueue":
        return _enqueue(args, store, check, now)
    if args.command == "answer":
        view = store.answer(
            Answer(
                item_id=args.item_id,
                answered_at=now,
                answer=args.answer.strip(),
                reason=(args.reason or "").strip() or None,
                outcome=args.outcome,
            )
        )
        print(render_view(view))
    elif args.command == "show":
        view = store.item(args.item_id)
        print(json.dumps(_view_json(view)) if args.json else render_view(view))
    elif args.command == "search":
        found = store.search(args.terms)
        if args.json:
            print(json.dumps([_view_json(v) for v in found]))
        else:
            print(
                "\n\n".join(render_view(v) for v in found)
                or "No answered items match."
            )
    elif args.command == "miss":
        miss = store.log_miss(
            Miss(
                id=new_id(MISS_PREFIX, now),
                logged_at=now,
                slot=args.slot or socket.gethostname(),
                topic=args.topic,
                description=args.description.strip(),
                pr=args.pr,
            )
        )
        print(miss.id)
    else:
        period = DateRange(since=args.since, until=args.until)
        items, misses = store.snapshot()
        print(queue_report(items, misses, period).render())
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    store: ReviewQueueStore | None = None,
    check: Checker | None = None,
    clock: Clock = _utc_now,
) -> int:
    args = _parser().parse_args(argv)

    def checker() -> Checker:
        return check or make_checker(ClaudeCliModelCall(), repo_root())

    try:
        return _run(
            args, store or ReviewQueueStore(store_dir()), checker, clock()
        )
    except (StoreError, ValidationError, OSError, UnicodeDecodeError) as exc:
        print(f"review-queue: {exc}", file=sys.stderr)
        return USAGE_ERROR


def cli() -> None:
    sys.exit(main())
