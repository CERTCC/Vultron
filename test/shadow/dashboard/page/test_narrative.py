"""The page's case narrative, run headless with Streamlit's ``AppTest``:
one line per ledger entry, each with its hindsight mark (#6670,
#6672, #6888).
"""

from __future__ import annotations

import re

from streamlit.testing.v1 import AppTest

from test.shadow.dashboard._support import RCVV, texts
from test.shadow.dashboard.page._support import (
    BACKGROUND,
    page_frame,
    page_table,
)
from test.support.ledger_stream import recording_rows
from vultron.measure.advice import BAND_COLOUR_MAPS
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


def test_each_narrative_line_carries_its_hindsight_mark_in_its_shade(
    recordings_app: AppTest,
) -> None:
    """#6672 AC-1: one mark per line, each an icon from the mark table,
    with the note saying what it graded; a best, good or sub-optimal mark's
    cell alone takes a shade from its band's legend."""
    at = recordings_app.run()
    at.selectbox[0].select("rcvv-embargo/case-actor.jsonl").run()
    assert not at.exception
    assert HINDSIGHT_NOTE in texts(at.caption)
    narrative = page_table(at, "Case narrative")
    marks = narrative[view.HINDSIGHT_COLUMN].tolist()
    labels = {f"{icon} {mark}" for mark, icon in view.HINDSIGHT_ICONS.items()}
    assert set(marks) <= labels
    assert "⭐ best" in marks
    assert "🔘 not graded" in marks
    assert "➖ neutral" in marks
    notes = narrative[view.HINDSIGHT_NOTE_COLUMN].tolist()
    assert all(
        note
        for mark, note in zip(marks, notes, strict=True)
        if mark.split()[0] in ("🎲", "🔘")
    )
    styles = page_frame(at, "Case narrative").proto.arrow_data.styler.styles
    # Only the mark's column is styled, and only on a shaded mark's row.
    assert set(re.findall(r"_col(\d+)", styles)) == {"1"}
    assert {int(r) for r in re.findall(r"row(\d+)_col1", styles)} == {
        row
        for row, mark in enumerate(marks)
        if mark.split()[0] in ("⭐", "👍", "⚠️")
    }
    shaded = BACKGROUND.findall(styles)
    legend_shades = {
        s.background
        for colour_map in BAND_COLOUR_MAPS.values()
        for deepest in range(1, 6)
        for s in view.band_legend_shades(colour_map, deepest)
    }
    assert set(shaded) <= legend_shades


#: A word naming a move, which the page never uses (#6888 AC-3).
_MOVE_WORD = re.compile(r"\bmov(e|es|ed|ing)\b", re.IGNORECASE)


def test_every_line_has_a_mark_and_none_calls_an_activity_not_a_move(
    recordings_app: AppTest,
) -> None:
    """#6888 AC-1, AC-3: every line's mark is one of ⭐ 👍 ⚠️ ➖ 👎 🎲 🔘,
    none is empty, and neither 💬 nor "move" shows on the page."""
    at = recordings_app.run()
    at.selectbox[0].select("rcvv-embargo/case-actor.jsonl").run()
    assert not at.exception
    narrative = page_table(at, "Case narrative")
    marks = narrative[view.HINDSIGHT_COLUMN].tolist()
    assert marks
    assert {mark.split()[0] for mark in marks} <= {
        "⭐",
        "👍",
        "⚠️",
        "➖",
        "👎",
        "🎲",
        "🔘",
    }
    assert all(mark.split(" ", 1)[1] for mark in marks)
    shown = [
        *texts(at.caption),
        *texts(at.subheader),
        *texts(at.markdown),
        *(label for frame in at.dataframe for label in frame.value.columns),
        *marks,
        *narrative[view.HINDSIGHT_NOTE_COLUMN].tolist(),
    ]
    assert not [text for text in shown if "💬" in text]
    assert not [text for text in shown if _MOVE_WORD.search(text)]
