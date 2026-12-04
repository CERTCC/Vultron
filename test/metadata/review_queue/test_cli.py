"""``review-queue`` commands, exit codes and output; no test makes a model call."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from test.metadata.review_queue._records import NOW
from test.metadata.review_queue.test_enqueue_and_report import Check, report
from vultron.metadata.planning.ask_check.hooks import Checker
from vultron.metadata.planning.review_queue import ReviewQueueStore
from vultron.metadata.planning.review_queue.cli import main

ENQUEUE = [
    "enqueue",
    "--skill",
    "build",
    "--topic",
    "refusal notices",
    "--stakes",
    "high",
    "--choice",
    "Sent the notice to everyone still on the case.",
    "--pr",
    "7001",
    "--holds-pr",
    "--slot",
    "vultron_inky",
]


def _run(
    capsys: pytest.CaptureFixture[str],
    store: ReviewQueueStore,
    argv: list[str],
    check: Checker | None = None,
) -> tuple[int, str, str]:
    code = main(
        argv, store=store, check=check or Check(report()), clock=lambda: NOW
    )
    out, err = capsys.readouterr()
    return code, out, err


def _enqueue(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    store: ReviewQueueStore,
    text: str = "Should a participant who left still get a refusal notice?",
    check: Checker | None = None,
) -> tuple[int, str, str]:
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    return _run(capsys, store, ENQUEUE, check)


def test_enqueue_prints_the_id_and_stores_the_item(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    code, out, _ = _enqueue(capsys, monkeypatch, store)
    assert code == 0
    item_id = out.strip()
    assert item_id.startswith("q-20261204-")
    stored = store.item(item_id).item
    assert stored.holds_pr is True
    assert stored.pr == 7001
    assert stored.slot == "vultron_inky"


def test_enqueue_reads_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = tmp_path / "item.md"
    text.write_text("Which store?\n", encoding="utf-8")
    store = ReviewQueueStore(tmp_path / "store")
    code, out, _ = _run(capsys, store, [*ENQUEUE, str(text)])
    assert code == 0
    assert store.item(out.strip()).item.text == "Which store?"


def test_a_sent_back_item_exits_1_with_the_findings(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    code, out, _ = _enqueue(
        capsys, monkeypatch, store, check=Check(report(blocked=True))
    )
    assert code == 1
    assert "sent this item back" in out
    assert store.items() == []


def test_a_check_warning_goes_to_stderr(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, out, err = _enqueue(
        capsys,
        monkeypatch,
        ReviewQueueStore(tmp_path),
        check=Check(report(error="timeout")),
    )
    assert code == 0
    assert out.strip().startswith("q-")
    assert "timeout" in err


def test_blank_item_text_exits_2(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    code, _, err = _enqueue(capsys, monkeypatch, store, text="  \n")
    assert code == 2
    assert "review-queue:" in err
    assert store.items() == []


def test_answer_then_show_and_search(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    item_id = _enqueue(capsys, monkeypatch, store)[1].strip()
    code, _, _ = _run(capsys, store, ["show", item_id])
    assert code == 0
    code, out, _ = _run(
        capsys,
        store,
        [
            "answer",
            item_id,
            "--answer",
            "Send it to them too.",
            "--outcome",
            "changed",
            "--reason",
            "this is effectively a thread of invites",
        ],
    )
    assert code == 0
    assert "Answer (2026-12-04, changed): Send it to them too." in out
    code, out, _ = _run(capsys, store, ["show", item_id])
    assert "Reason: this is effectively a thread of invites" in out
    code, out, _ = _run(capsys, store, ["show", item_id, "--json"])
    shown = json.loads(out)
    assert (
        shown["answers"][0]["reason"]
        == "this is effectively a thread of invites"
    )
    code, out, _ = _run(capsys, store, ["search", "thread", "--json"])
    assert [v["item"]["id"] for v in json.loads(out)] == [item_id]
    code, out, _ = _run(capsys, store, ["search", "nothing-like-this"])
    assert "No answered items match." in out


def test_show_before_an_answer_says_the_choice_stands(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    item_id = _enqueue(capsys, monkeypatch, store)[1].strip()
    _, out, _ = _run(capsys, store, ["show", item_id])
    assert "No answer yet: the agent's choice stands." in out
    assert "stakes high, holds its PR, PR #7001" in out


def test_an_answer_with_no_reason_is_shown_as_none_given(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    item_id = _enqueue(capsys, monkeypatch, store)[1].strip()
    _, out, _ = _run(
        capsys,
        store,
        ["answer", item_id, "--answer", "ok", "--outcome", "kept"],
    )
    assert "Reason: none given" in out
    stored = store.item(item_id).answer
    assert stored is not None
    assert stored.reason is None


@pytest.mark.parametrize(
    "argv",
    [
        ["show", "q-missing"],
        ["answer", "q-missing", "--answer", "ok", "--outcome", "kept"],
        ["report", "--since", "2026-12-14", "--until", "2026-12-01"],
    ],
)
def test_unknown_ids_and_bad_ranges_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    code, _, err = _run(capsys, ReviewQueueStore(tmp_path), argv)
    assert code == 2
    assert err.startswith("review-queue:")


def test_miss_and_report(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    item_id = _enqueue(capsys, monkeypatch, store)[1].strip()
    _run(
        capsys,
        store,
        ["answer", item_id, "--answer", "no", "--outcome", "reframed"],
    )
    code, out, _ = _run(
        capsys,
        store,
        [
            "miss",
            "--topic",
            "spec rules",
            "--description",
            "Flipped a rule.",
            "--pr",
            "7002",
        ],
    )
    assert code == 0
    assert out.strip().startswith("m-20261204-")
    code, out, _ = _run(
        capsys,
        store,
        ["report", "--since", "2026-12-01", "--until", "2026-12-14"],
    )
    assert code == 0
    assert "Queue yield: 1 of 1 answered (100%)" in out
    assert "Misses: 1" in out
    assert "[spec rules] Flipped a rule. (PR #7002)" in out


def test_the_default_store_is_the_environment_s(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The autouse fixture points VULTRON_REVIEW_QUEUE_DIR at tmp_path/store.
    monkeypatch.setattr("sys.stdin", io.StringIO("Which store?"))
    code = main(ENQUEUE, check=Check(report()), clock=lambda: NOW)
    capsys.readouterr()
    assert code == 0
    assert (tmp_path / "store" / "queue.jsonl").exists()


def test_a_second_answer_shows_it_replaces_the_first(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ReviewQueueStore(tmp_path)
    item_id = _enqueue(capsys, monkeypatch, store)[1].strip()
    _run(
        capsys,
        store,
        ["answer", item_id, "--answer", "no", "--outcome", "changed"],
    )
    _, out, _ = _run(
        capsys,
        store,
        ["answer", item_id, "--answer", "yes", "--outcome", "kept"],
    )
    assert "Answer (2026-12-04, kept): yes" in out
    assert "(replaces 1 earlier answer(s))" in out


def test_the_slot_defaults_to_the_host_name(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vultron.metadata.planning.review_queue.cli.socket.gethostname",
        lambda: "vultron_pinky",
    )
    store = ReviewQueueStore(tmp_path)
    argv = [a for a in ENQUEUE if a not in ("--slot", "vultron_inky")]
    monkeypatch.setattr("sys.stdin", io.StringIO("Which store?"))
    _, out, _ = _run(capsys, store, argv)
    assert store.item(out.strip()).item.slot == "vultron_pinky"
    _, out, _ = _run(
        capsys, store, ["miss", "--topic", "t", "--description", "d"]
    )
    assert store.misses()[0].slot == "vultron_pinky"


@pytest.mark.parametrize(
    "argv",
    [[*ENQUEUE, "/nonexistent/item.md"], ["search", " "]],
)
def test_a_missing_file_or_blank_search_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    code, _, err = _run(capsys, ReviewQueueStore(tmp_path), argv)
    assert code == 2
    assert err.startswith("review-queue:")
