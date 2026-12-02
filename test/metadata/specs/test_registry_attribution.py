"""The spec registry reports load failures attributed to their file.

Requirements: SR-03-008, SR-03-009, SR-04-002, MS-17-002.

Lives under ``test/metadata/specs/`` because its fixture cites a synthetic
spec ID, which ``spec-lint`` rejects anywhere else (SR-04-008).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from test.support.child_env import child_env
from vultron.metadata.file_loading import MetadataLoadErrors
from vultron.metadata.specs.registry import load_registry

_UNQUOTED_COLON = "statement: the actor: sends it\n"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


_SPEC_FILE = """\
id: TS
title: Test
description: A test spec file.
scope: [prototype]
groups:
- id: TS-01
  title: Group
  specs:
  - id: TS-01-001
    priority: MUST
    kind: project
    statement: Something MUST happen.
    rationale: Because testing.
"""


@pytest.mark.spec("SR-03-008")
class TestLoadRegistry:
    def test_valid_corpus_loads(self, tmp_path: Path) -> None:
        _write(tmp_path / "specs" / "ts.yaml", _SPEC_FILE)

        assert load_registry(tmp_path / "specs").get("TS-01-001")

    def test_yaml_fault_names_the_file(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "specs" / "ts.yaml",
            _SPEC_FILE.replace(
                "statement: Something MUST happen.",
                "statement: the actor: MUST send it",
            ),
        )

        with pytest.raises(MetadataLoadErrors) as info:
            load_registry(tmp_path / "specs")

        assert "specs/ts.yaml:12:" in str(info.value)
        assert "<unicode string>" not in str(info.value)

    @pytest.mark.spec("SR-01-003")
    def test_file_version_key_is_rejected(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "specs" / "ts.yaml",
            _SPEC_FILE.replace("scope:", 'version: "1.0.0"\nscope:'),
        )

        with pytest.raises(MetadataLoadErrors) as info:
            load_registry(tmp_path / "specs")

        assert "specs/ts.yaml — " in str(info.value)
        assert "version" in str(info.value)

    def test_invalid_enum_names_the_file(self, tmp_path: Path) -> None:
        _write(
            tmp_path / "specs" / "ts.yaml",
            _SPEC_FILE.replace("priority: MUST", "priority: OUGHT"),
        )

        with pytest.raises(MetadataLoadErrors) as info:
            load_registry(tmp_path / "specs")

        assert "specs/ts.yaml — " in str(info.value)
        assert "priority" in str(info.value)

    @pytest.mark.spec("SR-03-011")
    @pytest.mark.spec("SR-03-009")
    def test_every_failing_file_is_reported_structurally(
        self, tmp_path: Path
    ) -> None:
        _write(tmp_path / "specs" / "a.yaml", "a: 1\n" + _UNQUOTED_COLON)
        _write(
            tmp_path / "specs" / "b.yaml",
            _SPEC_FILE.replace("priority: MUST", "priority: OUGHT"),
        )

        with pytest.raises(MetadataLoadErrors) as info:
            load_registry(tmp_path / "specs")

        assert [f.path for f in info.value.failures] == [
            "specs/a.yaml",
            "specs/b.yaml",
        ]
        assert "specs/a.yaml" in str(info.value)
        assert "specs/b.yaml" in str(info.value)


@pytest.mark.spec("SR-04-002")
@pytest.mark.spec("MS-17-002")
def test_spec_lint_reports_a_syntax_fault_without_a_traceback(
    tmp_path: Path,
) -> None:
    spec_dir = tmp_path / "specs"
    _write(spec_dir / "a.yaml", "a: 1\n" + _UNQUOTED_COLON)

    # Below the 30s unit ceiling, so an overrun fails this test by name instead
    # of tripping the ``thread``-method ceiling, which kills the session (#4868).
    result = subprocess.run(
        [sys.executable, "-m", "vultron.metadata.specs.lint", str(spec_dir)],
        env=child_env(),
        capture_output=True,
        text=True,
        timeout=25,
        check=False,
    )

    assert result.returncode == 1
    assert "[FATAL] Registry load failed" in result.stderr
    assert "specs/a.yaml:2:21" in result.stderr
    assert "Traceback" not in result.stderr
