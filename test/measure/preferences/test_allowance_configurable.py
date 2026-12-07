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
"""The outlive allowance is set by the caller, 24 hours when none is set
(CEH-08-006, #6901).

One hand-built case ends its embargo 30 hours after the first status that
reports P: it does not meet the goal against the 24-hour default, and meets
it against an allowance of 48 hours, through a measure's
:func:`~vultron.measure.standing.case_standing` and through the case shadow
tool's analysis and its ``VULTRON_SHADOW__OUTLIVE_ALLOWANCE`` setting.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

import vultron.shadow.dashboard.page.reading as reading_page
from test.measure.history.builders import (
    VENDOR,
    Ledger,
    case_status,
    exit_embargo,
    publish,
    seat_vendor,
    status,
)
from test.shadow.dashboard._support import TIMEOUT, texts
from vultron.config import clear_config_cache, config_override
from vultron.config.shadow import ShadowConfig
from vultron.core.models.case_reading import CaseReading
from vultron.measure.preferences import EmbargoOutlive
from vultron.measure.standing import StandingRecord, case_standing
from vultron.shadow.analysis import CaseAnalysis, analyse, point_analysis
from vultron.shadow.dashboard.app import APP_PATH, outlive_allowance
from vultron.shadow.readers import VultronCaseReader

_THREAT = {"kind": "THREAT_SIGNAL", "signals": ["P"]}
_LATE = timedelta(hours=30)
_LONGER = timedelta(hours=48)
_CASE_FILE = "late-exit.jsonl"


def _late_exit_ledger() -> Ledger:
    """A vendor reports P, and the embargo ends 30 hours later."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(
        VENDOR,
        status(
            f"{VENDOR}-P",
            VENDOR,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(f"{VENDOR}-cs-P", "Pxa"),
        ),
    )
    adoption = publish(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    for entry in ledger.entries[adoption:]:
        entry["published"] = (
            datetime.fromisoformat(entry["published"]) + _LATE
        ).isoformat()
    return ledger


def _outlive(standing: StandingRecord | None) -> EmbargoOutlive:
    assert standing is not None
    assert standing.path_preferences is not None
    (reading,) = standing.path_preferences.case.outlive
    assert reading.delta > _LATE
    return reading


@pytest.fixture
def ledger_dir(tmp_path: Path) -> Path:
    """A ledger directory holding the late-exit case as one file."""
    # The measure builders leave out what only a case reader checks.
    rows = (
        json.dumps(
            {
                **e,
                "logObjectId": e["payloadSnapshot"]["id"],
                "receivedAt": e["published"],
            }
        )
        for e in _late_exit_ledger().entries
    )
    (tmp_path / _CASE_FILE).write_text("\n".join(rows) + "\n")
    return tmp_path


def _reading(ledger_dir: Path) -> CaseReading:
    return VultronCaseReader(root=ledger_dir).read_case(_CASE_FILE)


@pytest.mark.spec("CEH-08-006")
def test_a_measure_run_judges_the_default_allowance_when_none_is_set() -> None:
    standing = case_standing(_late_exit_ledger().case_ledger())
    reading = _outlive(standing)
    assert reading.allowance == timedelta(hours=24)
    assert reading.met is False


@pytest.mark.spec("CEH-08-006")
def test_a_measure_run_judges_the_allowance_it_sets() -> None:
    standing = case_standing(
        _late_exit_ledger().case_ledger(), outlive_allowance=_LONGER
    )
    reading = _outlive(standing)
    assert reading.allowance == _LONGER
    assert reading.met is True


@pytest.mark.spec("CEH-08-006")
def test_the_shadow_analysis_judges_the_default_or_the_set_allowance(
    ledger_dir: Path,
) -> None:
    reading = _reading(ledger_dir)
    assert _outlive(analyse(reading).standing).met is False
    longer = analyse(reading, outlive_allowance=_LONGER)
    assert longer.outlive_allowance == _LONGER
    assert _outlive(longer.standing).met is True


@pytest.mark.spec("CEH-08-006")
def test_a_picked_point_keeps_the_analysis_allowance(
    ledger_dir: Path,
) -> None:
    """The scoreboard at a picked point is judged as the whole reading is."""
    reading = _reading(ledger_dir)
    longer = analyse(reading, outlive_allowance=_LONGER)
    last = reading.ledger[-1].log_index
    at_point = point_analysis(longer, last)
    assert at_point.outlive_allowance == _LONGER
    assert _outlive(at_point.standing).met is True


@pytest.mark.spec("CEH-08-006")
def test_the_shadow_setting_is_the_default_when_unset() -> None:
    assert outlive_allowance(ShadowConfig()) == timedelta(hours=24)
    zero = ShadowConfig(outlive_allowance=timedelta(0))
    assert outlive_allowance(zero) == timedelta(0)


@pytest.mark.spec("CEH-08-006")
def test_a_negative_shadow_setting_is_refused() -> None:
    with pytest.raises(ValidationError, match="must not be negative"):
        ShadowConfig(outlive_allowance=timedelta(hours=-1))


@pytest.fixture
def analyses(monkeypatch: pytest.MonkeyPatch) -> list[CaseAnalysis]:
    """Each analysis the page draws, as it draws it."""
    drawn: list[CaseAnalysis] = []

    def spy(reading: CaseReading, **kwargs: timedelta) -> CaseAnalysis:
        result = analyse(reading, **kwargs)
        drawn.append(result)
        return result

    monkeypatch.setattr(reading_page, "analyse", spy)
    return drawn


def _page_over(ledger_dir: Path, **env: str) -> None:
    with config_override(VULTRON_SHADOW__LEDGER_DIR=str(ledger_dir), **env):
        at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
        at.selectbox[0].select(_CASE_FILE).run()
    assert not at.exception


@pytest.mark.spec("CEH-08-006")
def test_the_shadow_page_judges_the_default_when_nothing_is_set(
    ledger_dir: Path, analyses: list[CaseAnalysis]
) -> None:
    _page_over(ledger_dir)
    assert analyses
    assert all(a.outlive_allowance == timedelta(hours=24) for a in analyses)
    assert _outlive(analyses[-1].standing).met is False


@pytest.mark.spec("CEH-08-006")
def test_the_shadow_page_judges_the_allowance_its_setting_names(
    ledger_dir: Path, analyses: list[CaseAnalysis]
) -> None:
    _page_over(ledger_dir, VULTRON_SHADOW__OUTLIVE_ALLOWANCE="PT48H")
    assert analyses
    assert all(a.outlive_allowance == _LONGER for a in analyses)
    assert _outlive(analyses[-1].standing).met is True


@pytest.mark.spec("CEH-08-006")
def test_a_negative_shadow_setting_stops_the_page_with_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The refused setting fails the config load itself, inside the page."""
    monkeypatch.setenv("VULTRON_SHADOW__OUTLIVE_ALLOWANCE", "-PT1H")
    clear_config_cache()
    try:
        at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    finally:
        monkeypatch.delenv("VULTRON_SHADOW__OUTLIVE_ALLOWANCE")
        clear_config_cache()
    assert not at.exception
    (error,) = texts(at.error)
    assert "must not be negative" in error
    assert not at.selectbox
