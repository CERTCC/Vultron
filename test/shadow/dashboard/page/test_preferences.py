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
"""The page shows the case's path preferences, at the picked point, with
the outlive goal judged against the configured allowance (#7109).

Spec: SHD-11-001, SHD-11-002, SHD-11-003, SHD-11-004.
"""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from test.measure.history.builders import (
    VENDOR,
    Ledger,
    basis,
    case_status,
    seat_vendor,
    status,
)
from test.measure.preferences._support import late_exit_ledger
from test.shadow.dashboard._support import recording_analysis, texts
from test.shadow.dashboard.page._support import (
    COLUMNS,
    page_over_file,
    page_table,
    point_picker,
)
from vultron.config import config_override
from vultron.measure.preferences import PathPreferences
from vultron.shadow.analysis import CaseAnalysis, point_analysis
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.minimap import markdown_literal

_RCVV = "rcvv-embargo/case-actor.jsonl"
_LATE_FILE = "late-exit.jsonl"
_EVIDENCE_FILE = "evidence.jsonl"
_POST = "https://vendor.example/advisory"


def _preferences(analysis: CaseAnalysis) -> PathPreferences:
    assert analysis.standing is not None
    assert analysis.standing.path_preferences is not None
    return analysis.standing.path_preferences


def _table_rows(at: AppTest, heading: str) -> list[dict[str, object]]:
    return [
        {str(k): v for k, v in row.items()}
        for row in page_table(at, heading).to_dict("records")
    ]


def _frames(at: AppTest, heading: str) -> int:
    return sum(
        frame.value.columns.tolist() == COLUMNS[heading]
        for frame in at.dataframe
    )


@pytest.mark.spec("SHD-11-001")
@pytest.mark.spec("SHD-11-003")
@pytest.mark.spec("SHD-11-005")
def test_a_recorded_case_shows_every_path_preference(
    recordings_app: AppTest,
) -> None:
    """The rcvv-embargo recording replaces its default embargo, revises it
    once, has a duration ratio, one outlive reading and one breach."""
    at = recordings_app.run()
    at.selectbox[0].select(_RCVV).run()
    assert not at.exception
    assert "Path preferences" in texts(at.subheader)
    analysis = recording_analysis()
    preferences = _preferences(analysis)
    names = analysis.actor_names
    assert _table_rows(at, "Embargo Invites") == view.invite_rows(
        preferences.participants, names
    )
    markdown = texts(at.markdown)
    case = preferences.case
    for line in view.embargo_lines(case, names):
        assert f"- {markdown_literal(line)}" in markdown
    assert view.embargo_lines(case, names)[:2] == [
        "A negotiated embargo replaced the default embargo.",
        "Embargo revised 1 time.",
    ]
    assert view.embargo_lines(case, names)[2].startswith(
        "Embargo duration over the time to the last fix: "
    )
    assert _table_rows(
        at, "Embargo against public signals"
    ) == view.outlive_rows(case.outlive)
    assert preferences.closures
    assert _table_rows(at, "Report closures") == view.closure_rows(
        preferences.closures, names
    )
    (breach,) = case.embargo_breaches
    assert markdown_literal(view.breach_line(breach)) in markdown
    assert _table_rows(at, "Breach perspectives") == view.perspective_rows(
        breach, names
    )
    captions = texts(at.caption)
    for note in (
        view.INVITES_NOTE,
        view.OUTLIVE_NOTE,
        view.CLOSURES_NOTE,
        view.BREACHES_NOTE,
        view.allowance_line(analysis.outlive_allowance),
    ):
        assert note in captions


@pytest.mark.spec("SHD-11-004")
def test_the_page_shows_one_breach_per_embargo_and_no_breach_count(
    recordings_app: AppTest,
) -> None:
    at = recordings_app.run()
    at.selectbox[0].select(_RCVV).run()
    assert _frames(at, "Breach perspectives") == 1
    for frame in at.dataframe:
        assert not any(
            "breach" in str(column).lower() for column in frame.value.columns
        )


@pytest.mark.spec("SHD-10-001")
def test_the_path_preferences_follow_the_picked_point(
    recordings_app: AppTest,
) -> None:
    """At a picked point the section shows that point's own path
    preferences: before anyone reports P, the case has no breach and no
    outlive reading."""
    log_index = 3
    at = recordings_app.run()
    at.selectbox[0].select(_RCVV).run()
    point_picker(at).select(log_index).run()
    assert not at.exception
    point = point_analysis(recording_analysis(), log_index)
    preferences = _preferences(point)
    names = point.actor_names
    assert _table_rows(at, "Embargo Invites") == view.invite_rows(
        preferences.participants, names
    )
    markdown = texts(at.markdown)
    for line in view.embargo_lines(preferences.case, names):
        assert f"- {markdown_literal(line)}" in markdown
    whole = _preferences(recording_analysis()).case
    assert view.embargo_lines(preferences.case, names) != view.embargo_lines(
        whole, names
    )
    captions = texts(at.caption)
    assert view.NO_BREACH in captions
    assert _frames(at, "Breach perspectives") == 0
    assert view.NO_OUTLIVE in captions
    assert preferences.closures == []
    assert view.NO_CLOSURE in captions
    assert view.CLOSURES_NOTE not in captions


@pytest.fixture
def ledger_dir(tmp_path: Path) -> Path:
    """A ledger directory holding a case whose embargo ends 30 hours after
    the first report of P."""
    late_exit_ledger().write_reader_file(tmp_path / _LATE_FILE)
    return tmp_path


def _outlive_cells(at: AppTest) -> tuple[object, object]:
    (row,) = _table_rows(at, "Embargo against public signals")
    return row["Allowance"], row["Goal"]


@pytest.mark.spec("SHD-11-002")
def test_the_default_allowance_reads_not_met_with_it_shown(
    ledger_dir: Path,
) -> None:
    at = page_over_file(ledger_dir, _LATE_FILE)
    assert not at.exception
    assert _outlive_cells(at) == ("1d", "❌ not met")


@pytest.mark.spec("SHD-11-002")
def test_the_configured_allowance_reads_met_with_it_shown(
    ledger_dir: Path,
) -> None:
    with config_override(VULTRON_SHADOW__OUTLIVE_ALLOWANCE="PT48H"):
        at = page_over_file(ledger_dir, _LATE_FILE)
    assert not at.exception
    assert _outlive_cells(at) == ("2d", "✅ met")
    assert any("an allowance of 2d." in c for c in texts(at.caption))


def _breach_with_evidence() -> Ledger:
    """A vendor reports P while the embargo is in force, saying it made it
    public itself and linking its post."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    own = basis("P", "SENDER", evidence=(_POST,))
    ledger.add_status(
        VENDOR,
        status(
            f"{VENDOR}-P",
            VENDOR,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(f"{VENDOR}-cs-P", "Pxa", bases=[own]),
        ),
    )
    return ledger


@pytest.mark.spec("SHD-11-003")
def test_a_breach_shows_its_evidence_beside_who_said_what(
    tmp_path: Path,
) -> None:
    _breach_with_evidence().write_reader_file(tmp_path / _EVIDENCE_FILE)
    at = page_over_file(tmp_path, _EVIDENCE_FILE)
    assert not at.exception
    (row,) = _table_rows(at, "Breach perspectives")
    assert row["Made public by, as stated"] == "the reporter"
    assert row["Evidence"] == _POST
    assert markdown_literal(f"Evidence: {_POST}") in texts(at.caption)
