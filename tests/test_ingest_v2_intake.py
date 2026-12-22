"""The one-command intake (backend/ingest_v2/intake.py, scripts/ilit_ingest.py).

The end-to-end test needs a THROWAWAY Postgres database named in INGEST_V2_TEST_DATABASE_URL (it drops and creates the
ingest_v2 schema and a small public.cases table there); without it, it skips with a visible reason. It checks that the dry
run's predictions equal what the apply writes on every layer, that a second run of the same decisions changes nothing it
should not, and that the undo removes exactly the intake's rows.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from backend.ingest_v2 import intake

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "backend" / "ingest_v2"
SCHEMA_FILES = ("schema.sql", "metadata_all_schema.sql", "outcome_schema.sql", "outcome_reading_schema.sql", "citation_schema.sql",
                "citation_decisions_court_check_rpd_rad.sql",
                "citation_resolve_schema.sql", "citation_pinpoint_schema.sql", "laws_schema.sql", "statute_schema.sql", "tag_schema.sql")
WRITTEN = ["paragraphs", "details", "outcome_readings", "citations", "links", "pinpoints", "law_references", "tags"]  # for FC, FCA and SCC
IRPA_XML = ROOT / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"

HEAD = ("{title}\nDecision Content\nDate: {date}\nDocket: {docket}\nCitation: {citation}\nBETWEEN:\n{party}\nApplicant\nand\n"
        "THE MINISTER OF CITIZENSHIP AND IMMIGRATION\nRespondent\nJUDGMENT AND REASONS\n")
TEXT_A = HEAD.format(title="Smith v. Canada (Citizenship and Immigration)", date="20240105", docket="IMM-11-23", citation="2024 FC 10",
                     party="JOHN SMITH") + (
    "I. Overview\n[1] The applicant seeks judicial review of a decision refusing his claim for refugee protection under section 96 of the "
    "Immigration and Refugee Protection Act, SC 2001, c 27.\n"
    "II. Analysis\n[2] The standard of review is reasonableness: Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65 at para 23.\n"
    "[3] The officer relied on Jones v. Canada (Citizenship and Immigration), 2023 FC 20 at paras 3-4, which concerned credibility.\n"
    "[4] The officer also considered paragraph 112(3)(b) of the Immigration and Refugee Protection Act.\n"
    "III. Conclusion\n[5] The application for judicial review is dismissed.\n")
TEXT_B = HEAD.format(title="Jones v. Canada (Citizenship and Immigration)", date="20230110", docket="IMM-5-22", citation="2023 FC 20",
                     party="MARY JONES") + (
    "[1] This is an application for judicial review of a decision of the Refugee Protection Division.\n"
    "[2] The applicant's credibility was the determinative issue.\n"
    "[3] Credibility findings are owed deference.\n"
    "[4] A tribunal may draw negative inferences from inconsistencies.\n"
    "[5] The application for judicial review is allowed.\n")


@pytest.fixture
def db(tmp_path):
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from backend.batch_safety import make_limited_engine

    # the same one-connection engine the command line uses: a layer that opens a second connection fails here
    engine = make_limited_engine(url, statement_timeout_ms=600_000, application_name="ilit-intake-test")
    with engine.connect() as conn:
        conn.exec_driver_sql("DROP SCHEMA IF EXISTS ingest_v2 CASCADE")
        conn.exec_driver_sql("DROP TABLE IF EXISTS public.cases")
        conn.exec_driver_sql(
            "CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, secondary_citation text, title text, date date, "
            "docket_number text, language text, full_text text)")
        for f in SCHEMA_FILES:
            conn.exec_driver_sql((SQL_DIR / f).read_text(encoding="utf-8"))
        conn.commit()
        yield engine, conn
        conn.rollback()
        conn.exec_driver_sql("DROP SCHEMA IF EXISTS ingest_v2 CASCADE")
        conn.exec_driver_sql("DROP TABLE IF EXISTS public.cases")
        conn.commit()
    engine.dispose()


def _add_cases(conn, rows):
    from sqlalchemy import text

    conn.execute(text("INSERT INTO public.cases (id, court, citation, title, date, docket_number, language, full_text) "
                      "VALUES (:id, :court, :citation, :title, :date, :docket, 'en', :full_text)"), rows)
    conn.commit()


def _load_irpa(conn, xml_root: Path):
    from backend.ingest_v2 import laws, laws_store

    target = xml_root / "eng" / "acts" / "I-2.5.xml"
    target.parent.mkdir(parents=True)
    (xml_root / "eng" / "regulations").mkdir()
    shutil.copyfile(IRPA_XML, target)
    data = target.read_bytes()
    rows = laws_store.build_law_rows(laws.read_law(data, "I-2.5"), data, instrument_key="canada.irpa")
    run = laws_store.start_run(conn, code_commit="test", source_commit="test", selection="test", laws_planned=1)
    written = laws_store.write_law(conn, run, rows)
    laws_store.finish_run(conn, run, state="finished", laws_written=1, rows_written=written)
    conn.commit()


def _counts(conn) -> dict:
    tables = ("case_versions", "case_current", "paragraphs", "case_metadata_all", "outcome_readings", "case_citations", "citation_decisions",
              "case_citation_resolutions", "case_citation_pinpoints", "statute_refs", "tag_hits", "tag_decisions", "tag_topics")
    out = {t: conn.exec_driver_sql(f"SELECT count(*) FROM ingest_v2.{t}").scalar_one() for t in tables}
    conn.rollback()
    return out


def test_dry_run_apply_rerun_and_undo(db, tmp_path):
    from backend.ingest_v2 import law_link

    engine, conn = db
    if not IRPA_XML.exists():
        pytest.skip("IRPA XML not in the repo snapshot")
    xml_root = tmp_path / "xml"
    _load_irpa(conn, xml_root)
    # B is already in the library with its v3 rows (an earlier run); A is the new decision.
    _add_cases(conn, [{"id": 2, "court": "FC", "citation": "2023 FC 20", "title": "Jones v. Canada (Citizenship and Immigration)",
                       "date": "2023-01-10", "docket": "IMM-5-22", "full_text": TEXT_B}])
    law_store = law_link.LawStore(xml_root)
    first = intake.build_plan(conn, intake.fetch_decisions(conn, [2]), law_store=law_store, code_commit="test", selection="B")
    undo_b = intake.UndoRecord(tmp_path / "undo_b.json", "B", intake.manifest_sha256(first.manifest))
    intake.apply_plan(conn, first, code_commit="test", note="B", undo=undo_b, say=lambda *_: None)
    _add_cases(conn, [{"id": 1, "court": "FC", "citation": "2024 FC 10", "title": "Smith v. Canada (Citizenship and Immigration)",
                       "date": "2024-01-05", "docket": "IMM-11-23", "full_text": TEXT_A}])
    before = _counts(conn)

    # the command line: a dry run writes nothing and saves the manifest and the report
    import importlib.util

    spec = importlib.util.spec_from_file_location("ilit_ingest", ROOT / "scripts" / "ilit_ingest.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    out = tmp_path / "out"
    assert cli.main(["--database-url", os.environ["INGEST_V2_TEST_DATABASE_URL"], "--new", "--xml-root", str(xml_root),
                     "--code-commit", "test", "--out", str(out)]) == 0
    assert _counts(conn) == before
    assert len(list(out.glob("manifest_*.json"))) == 1 and len(list(out.glob("dry_run_*.txt"))) == 1

    # dry run: only A is new; nothing is written
    assert intake.new_decision_ids(conn) == [1]
    plan = intake.build_plan(conn, intake.fetch_decisions(conn, [1]), law_store=law_store, code_commit="test", selection="new")
    assert _counts(conn) == before
    m = plan.manifest
    L = m["layers"]
    assert intake.problems_in(m) == []
    assert L["paragraphs"]["new_versions"] == 1 and L["paragraphs"]["pointers_moved"] == 0
    assert L["citations"]["rows"] >= 2 and L["links"]["resolved"] >= 1        # 2023 FC 20 is in the library
    assert L["pinpoints"]["rows"] >= 1                                         # "at paras 3-4" of decision 2
    assert L["law_references"]["statute_refs"] >= 1 and L["law_references"]["by_status"].get("linked", 0) >= 1
    assert L["tags"]["tag_decisions"] == 1
    sha = intake.manifest_sha256(m)

    # apply: the plan is computed again and must give the same manifest; actual rows equal the predictions
    again = intake.build_plan(conn, intake.fetch_decisions(conn, [1]), law_store=law_store, code_commit="test", selection="new")
    assert intake.manifest_sha256(again.manifest) == sha
    undo = intake.UndoRecord(tmp_path / "undo.json", "new", sha)
    actual = intake.apply_plan(conn, again, code_commit="test", note="t", undo=undo, say=lambda *_: None)
    assert [r["layer"] for r in json.loads((tmp_path / "undo.json").read_text())["runs"]] == WRITTEN
    assert actual["citations"]["case_citations"] == L["citations"]["rows"]
    assert actual["links"]["case_citation_resolutions"] == L["links"]["parts"]
    assert actual["pinpoints"]["case_citation_pinpoints"] == L["pinpoints"]["rows"]
    assert actual["law_references"]["statute_refs"] == L["law_references"]["statute_refs"]
    assert actual["tags"]["tag_hits"] == L["tags"]["tag_hits"]
    assert intake.new_decision_ids(conn) == []
    # the pinpoint row points at decision 2's stored paragraphs
    target = conn.exec_driver_sql("SELECT p.target_case_id, p.status FROM ingest_v2.case_citation_pinpoints p JOIN ingest_v2.case_citation_resolutions r "
                                  "USING (resolution_id) WHERE r.source_case_id = 1").all()
    conn.rollback()
    assert (2, "ok") in [tuple(t) for t in target]

    # a second plan of the same decision: paragraphs, details and outcome are "same", nothing new for them
    rerun = intake.build_plan(conn, intake.fetch_decisions(conn, [1]), law_store=law_store, code_commit="test", selection="again")
    assert rerun.manifest["layers"]["paragraphs"]["new_versions"] == 0
    assert rerun.manifest["layers"]["details"]["case_metadata_all"] == 0 and rerun.manifest["layers"]["outcome_readings"]["outcome_readings"] == 0

    # undo: dry run counts, then removes exactly the intake's rows; B's rows stay
    record = json.loads((tmp_path / "undo.json").read_text())
    lines, stops, total = intake.undo_check(conn, record)
    assert stops == [] and total > 0
    with pytest.raises(intake.StopIntake):
        intake.undo_apply(conn, record, total + 1)
    assert _counts(conn) != before
    intake.undo_apply(conn, record, total)
    after = _counts(conn)
    assert {k: v for k, v in after.items() if k != "tag_topics"} == {k: v for k, v in before.items() if k != "tag_topics"}
    assert intake.new_decision_ids(conn) == [1]


def test_undo_record_is_never_overwritten(tmp_path):
    p = tmp_path / "u.json"
    intake.UndoRecord(p, "x", "sha")
    with pytest.raises(intake.StopIntake):
        intake.UndoRecord(p, "x", "sha")


def test_manifest_sha_ignores_only_the_time():
    a = {"made_at": "1", "layers": {"x": 1}}
    assert intake.manifest_sha256(a) == intake.manifest_sha256({**a, "made_at": "2"})
    assert intake.manifest_sha256(a) != intake.manifest_sha256({**a, "layers": {"x": 2}})


def test_pending_lookup_answers_for_versions_not_yet_written():
    from backend.ingest_v2 import store

    rows = store.build_rows(7, "FC", "2024 FC 10", TEXT_A)
    look = intake.PendingLookup({7: rows})

    class NoDb:  # the lookup must not query for pending decisions
        def execute(self, *a, **k):
            raise AssertionError("no query expected")

    from backend.ingest_v2 import citation_store

    real_cv, real_ps = citation_store.current_versions, citation_store.paragraph_spans
    citation_store.current_versions = lambda conn, ids: {}
    citation_store.paragraph_spans = lambda conn, v: {}
    try:
        cur = look.current_versions(NoDb(), [7])
        assert cur[7][0] == -7 and cur[7][2] == rows.version["source_sha256"]
        starts, items = look.paragraph_spans(NoDb(), [-7])[-7]
        assert len(starts) == len(rows.paragraphs) and starts == sorted(starts)
    finally:
        citation_store.current_versions, citation_store.paragraph_spans = real_cv, real_ps


def test_report_lines_many_decisions_with_one_held_out(monkeypatch):
    """More than 60 decisions, one with no paragraphs (held out by chunking): the 'most citations' list must not crash."""
    from collections import defaultdict
    from types import SimpleNamespace

    rows = [(i, "FC", f"2024 FC {i}", None if i == 7 else 10, i, 0, 0, 0, "granted") for i in range(1, 81)]
    monkeypatch.setattr(intake, "per_decision_rows", lambda plan: rows)
    monkeypatch.setattr(intake, "problems_in", lambda m: [])
    layers = defaultdict(lambda: defaultdict(lambda: 0))
    layers["paragraphs"]["held_out_failed_checks"] = [7]
    layers["details"]["status"] = layers["outcome"]["answers"] = layers["outcome_readings"]["answers"] = {}
    layers["links"]["by_rung"] = {}
    manifest = {"intake_version": "t", "code_commit": "c", "selection": "s", "decisions": list(range(80)), "by_court": {"FC": 80},
                "readers": {}, "layers": layers}
    out = intake.report_lines(SimpleNamespace(manifest=manifest))
    ids = [int(l.split()[1]) for l in out if l.startswith("  id ")]
    assert ids[:3] == [80, 79, 78] and len(ids) == 40


def test_resume_writes_only_layers_six_to_eight(db, tmp_path):
    """An intake that stopped after layer 5 is finished by --resume: layers 1 to 5 are not touched, counts equal the manifest,
    the undo record is extended, and the whole intake can then be undone."""
    from backend.ingest_v2 import law_link
    from sqlalchemy import text

    engine, conn = db
    if not IRPA_XML.exists():
        pytest.skip("IRPA XML not in the repo snapshot")
    xml_root = tmp_path / "xml"
    _load_irpa(conn, xml_root)
    _add_cases(conn, [
        {"id": 2, "court": "FC", "citation": "2023 FC 20", "title": "Jones v. Canada (Citizenship and Immigration)", "date": "2023-01-10",
         "docket": "IMM-5-22", "full_text": TEXT_B},
        {"id": 1, "court": "FC", "citation": "2024 FC 10", "title": "Smith v. Canada (Citizenship and Immigration)", "date": "2024-01-05",
         "docket": "IMM-11-23", "full_text": TEXT_A}])
    law_store = law_link.LawStore(xml_root)
    plan = intake.build_plan(conn, intake.fetch_decisions(conn, [1, 2]), law_store=law_store, code_commit="test", selection="both")
    sha = intake.manifest_sha256(plan.manifest)
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(plan.manifest, indent=2, sort_keys=True), encoding="utf-8")
    undo_file = tmp_path / "undo.json"
    undo = intake.UndoRecord(undo_file, "both", sha)
    intake.apply_plan(conn, plan, code_commit="test", note="t", undo=undo, say=lambda *_: None)
    full = _counts(conn)
    L = plan.manifest["layers"]
    assert L["pinpoints"]["rows"] >= 1 and L["law_references"]["statute_refs"] >= 1

    # make it look as if the run stopped after layer 5: take layers 6-8 out again and cut the record
    record = json.loads(undo_file.read_text())
    from backend.ingest_v2 import citation_pinpoint_store as pins, tag_store as tags, statute_loader as laws
    with conn.begin():
        for item in reversed(record["runs"]):
            if item["layer"] == "tags":
                tags.undo_run(conn, item["run_id"], item["rows"])
            elif item["layer"] == "law_references":
                laws.undo_run(conn, item["run_id"], item["rows"]["statute_refs"])
            elif item["layer"] == "pinpoints":
                pins.undo_run(conn, item["run_id"], item["rows"]["case_citation_pinpoints"])
    record["runs"] = [r for r in record["runs"] if r["layer"] in intake.LAYERS[:6]]
    undo_file.write_text(json.dumps(record, indent=2, sort_keys=True))
    conn.rollback()
    stopped = _counts(conn)
    first_five = ("case_versions", "case_current", "paragraphs", "case_metadata_all", "outcome_readings", "case_citations", "citation_decisions",
                  "case_citation_resolutions")
    assert all(stopped[k] == full[k] for k in first_five) and stopped["case_citation_pinpoints"] == 0 and stopped["tag_hits"] == 0

    import importlib.util

    spec = importlib.util.spec_from_file_location("ilit_ingest", ROOT / "scripts" / "ilit_ingest.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    args = ["--database-url", os.environ["INGEST_V2_TEST_DATABASE_URL"], "--resume", str(undo_file), "--manifest", str(manifest_file),
            "--xml-root", str(xml_root), "--code-commit", "test"]
    assert cli.main(args) == 0                                              # dry run: checks everything, writes nothing
    assert _counts(conn) == stopped
    assert cli.main(args + ["--apply", "--expect-manifest", "0" * 64]) == 2  # wrong manifest SHA: nothing written
    assert _counts(conn) == stopped

    # a changed decision text stops the resume
    conn.execute(text("UPDATE public.cases SET full_text = full_text || ' x' WHERE id = 2"))
    conn.commit()
    assert cli.main(args + ["--apply", "--expect-manifest", sha]) == 3
    assert _counts(conn) == stopped
    conn.execute(text("UPDATE public.cases SET full_text = :t WHERE id = 2"), {"t": TEXT_B})
    conn.commit()

    assert cli.main(args + ["--apply", "--expect-manifest", sha]) == 0
    done = _counts(conn)
    assert {k: v for k, v in done.items() if k != "tag_topics"} == {k: v for k, v in full.items() if k != "tag_topics"}
    after = json.loads(undo_file.read_text())
    assert [r["layer"] for r in after["runs"]] == WRITTEN
    assert after["runs"][:5] == record["runs"]                             # the first five entries are untouched
    assert cli.main(args + ["--apply", "--expect-manifest", sha]) == 3     # nothing left to resume
    assert _counts(conn) == done
    lines, stops, total = intake.undo_check(conn, after)
    assert stops == [] and total > 0
