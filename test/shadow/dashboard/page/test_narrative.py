"""The page's case narrative, run headless with Streamlit's ``AppTest``:
one line per ledger entry, each with its hindsight mark (#6670,
#6672, #6888).
"""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

from test.shadow.dashboard._support import RCVV, texts
from test.shadow.dashboard.page._support import page_table
from test.shadow.wording import ISSUE_NUMBER, MARK_ICONS, MOVE_WORD
from test.support.ledger_stream import recording_rows
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.page import HINDSIGHT_NOTE, NARRATIVE_NOTE


def test_a_recorded_case_shows_its_narrative_one_line_per_entry(
    recordings_app: AppTest,
) -> None:
    """#6670 AC-1, AC-2: one line per ledger entry, in log-index order,
    naming who did what and which states it changed."""
    at = recordings_app.run()
    at.selectbox[0].select("rcvv-embargo/case-actor.jsonl").run()
    assert not at.exception
    assert "Case narrative" in texts(at.subheader)
    assert NARRATIVE_NOTE in texts(at.caption)
    narrative = page_table(at, "Case narrative")
    entries = recording_rows(RCVV)
    assert narrative["#"].tolist() == list(range(len(entries)))
    assert narrative["Activity"].tolist()[0] == "Case Actor created the case"
    changes = " ".join(narrative["State changes"])
    assert "EM: " in changes
    assert "VFD: " in changes
    assert "PXA: " in changes


@pytest.mark.spec("SHD-09-021")
def test_each_narrative_line_carries_its_hindsight_mark(
    recordings_app: AppTest,
) -> None:
    """#6672 AC-1: one mark per line, each an icon from the mark table,
    with the note saying what it graded or why it grades nothing; no cell
    is shaded."""
    at = recordings_app.run()
    at.selectbox[0].select("rcvv-embargo/case-actor.jsonl").run()
    assert not at.exception
    assert HINDSIGHT_NOTE in texts(at.caption)
    narrative = page_table(at, "Case narrative")
    marks = narrative[view.HINDSIGHT_COLUMN].tolist()
    labels = {f"{icon} {mark}" for mark, icon in view.HINDSIGHT_ICONS.items()}
    assert set(marks) <= labels
    assert "⭐ not beaten" in marks
    assert "🔘 not graded" in marks
    assert "➖ no change" in marks
    notes = narrative[view.HINDSIGHT_NOTE_COLUMN].tolist()
    assert all(
        note
        for mark, note in zip(marks, notes, strict=True)
        if mark.split()[0] in ("🎲", "🔘")
    )
    frame = next(
        f for f in at.dataframe if view.HINDSIGHT_COLUMN in f.value.columns
    )
    assert "background-color" not in frame.proto.arrow_data.styler.styles


def test_every_line_has_a_mark_and_none_calls_an_activity_not_a_move(
    recordings_app: AppTest,
) -> None:
    """#6888 AC-1, AC-3: every line's mark is one of ⭐ ⚠️ 👎 ➖ 🎲 🔘,
    none is empty, and no text or table cell on the page shows 💬, a word
    naming a move, or an issue number."""
    at = recordings_app.run()
    at.selectbox[0].select("rcvv-embargo/case-actor.jsonl").run()
    assert not at.exception
    narrative = page_table(at, "Case narrative")
    marks = narrative[view.HINDSIGHT_COLUMN].tolist()
    assert marks
    assert {mark.split()[0] for mark in marks} <= MARK_ICONS
    assert all(mark.split(" ", 1)[1] for mark in marks)
    cells = [
        str(cell)
        for frame in at.dataframe
        for column in frame.value.columns
        if column != "#"
        for cell in frame.value[column].tolist()
    ]
    shown = [
        *texts(at.caption),
        *texts(at.subheader),
        *texts(at.markdown),
        *texts(at.error),
        *texts(at.warning),
        *(label for frame in at.dataframe for label in frame.value.columns),
        *cells,
    ]
    assert not [text for text in shown if "💬" in text]
    assert not [text for text in shown if MOVE_WORD.search(text)]
    assert not [text for text in shown if ISSUE_NUMBER.search(text)]
