"""The side-by-side page script (scripts/ingest_v2_side_by_side.py): id reading and escaping. No database."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_side_by_side.py"


def _module():
    spec = importlib.util.spec_from_file_location("ingest_v2_side_by_side", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ids_are_read_from_the_first_column_without_repeats(tmp_path):
    mod = _module()
    path = tmp_path / "ids.csv"
    path.write_text("id,group,citation\n12,FC,2020 FC 1\n7,RAD,TB1-1\n12,FC,2020 FC 1\n", encoding="utf-8")
    assert mod.read_ids(str(path)) == [12, 7]
    path.write_text("\n".join(str(i) for i in range(mod.MAX_IDS + 1)), encoding="utf-8")
    with pytest.raises(SystemExit):
        mod.read_ids(str(path))


def test_decision_text_is_escaped():
    assert _module().esc("<b>R. v. A & B</b>") == "&lt;b&gt;R. v. A &amp; B&lt;/b&gt;"
