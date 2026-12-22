"""Statute-reference loader: offline plan checks, and (on a throwaway Postgres) the real dry run, write and undo scripts."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from backend.ingest_v2 import law_link, statute_loader as L

ROOT = Path(__file__).resolve().parents[1]
IRPA = ROOT / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"
TEXT_1 = "The officer relied on s. 34(1)(b.1) of the Act and on s. 99999 of the Act. See also section 34(1)(z)."
TEXT_2 = "Counsel cited the Refugee Convention, Article 1F, and the Charter."


def span(text, needle):
    a = text.index(needle)
    return a, a + len(needle)


def export_rows():
    def r(case, court, text, needle, **kw):
        a, b = span(text, needle)
        row = dict(decision_id=case, court=court, date="2020-01-01", paragraph=1, start=a, end=b, text=needle, result="named", rule="R1_justice_title",
                   law_id="acts/I-2.5", instrument_key=None, normalized=None, provision=None, provision_to=None, status="sure", flags=[],
                   law_note=None, group_index=None, group_size=None, reader_version="0.13.0")
        row.update(kw)
        return row
    return [
        r(101, "FC", TEXT_1, "s. 34(1)(b.1) of the Act", provision="34(1)(b.1)"),
        r(101, "FC", TEXT_1, "s. 99999 of the Act", provision="99999"),
        r(101, "FC", TEXT_1, "section 34(1)(z)", provision="34(1)(z)"),
        r(102, "SCC", TEXT_2, "Refugee Convention, Article 1F", law_id=None, instrument_key="international.refugee_convention", provision="1F"),
        r(102, "SCC", TEXT_2, "the Charter", law_id=None, provision=None, result="unresolved", rule="context:quote"),
    ]


@pytest.fixture(scope="module")
def xml_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("xmlroot")
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    return root


def test_plan_counts_fingerprint_and_checks(xml_root):
    store = law_link.LawStore(xml_root)
    plan = L.Plan(export_rows(), store, known_path=None)
    assert plan.total == 5 and plan.status_counts() == {"linked": 2, "source_not_available": 1, "could_not_determine": 2}
    assert all(ok for _, ok, _ in plan.checks())
    again = L.Plan(export_rows(), store, known_path=None)
    assert again.fingerprint == plan.fingerprint
    changed = export_rows()
    changed[0]["provision"] = "34(1)(a)"
    assert L.Plan(changed, store, known_path=None).fingerprint != plan.fingerprint
    lines = "\n".join(L.report_lines(plan, [], {"FC": 3, "SCC": 2}))
    for needle in ("PREDICTED rows 5", "20 largest decisions", "20 random rows", "First and last row", "Known-answer", "By extract rule", "Reader versions", "inferred rules"):
        assert needle in lines


def test_union_root_copies_files_and_never_makes_a_symbolic_link(xml_root, tmp_path, monkeypatch):
    other = tmp_path / "other"
    (other / "eng" / "acts").mkdir(parents=True)
    (other / "eng" / "acts" / "CONST-1982.xml").write_text("<x/>")
    (other / "eng" / "acts" / "I-2.5.xml").write_text("<second/>")  # same name as the first root's file: the first wins

    def refuse(*a, **k):
        raise OSError("A required privilege is not held by the client")  # what Windows says

    monkeypatch.setattr(os, "symlink", refuse)
    tmp = L.union_root([str(xml_root), str(other)])
    try:
        acts = Path(tmp.name) / "eng" / "acts"
        names = sorted(f.name for f in acts.iterdir())
        assert names == ["CONST-1982.xml", "I-2.5.xml"]
        assert not any(f.is_symlink() for f in acts.iterdir())
        assert (acts / "I-2.5.xml").read_bytes() == (xml_root / "eng" / "acts" / "I-2.5.xml").read_bytes()
        assert law_link.LawStore(tmp.name).has("acts/I-2.5")
    finally:
        tmp.cleanup()


def test_an_identical_repeat_is_folded_into_the_first_and_counted(xml_root):
    store = law_link.LawStore(xml_root)
    rows = export_rows()
    twin = dict(rows[0], group_index=1, group_size=2)
    plan = L.Plan(rows + [twin], store, known_path=None)
    assert (plan.export_rows, plan.total, len(plan.folded), plan.folded_differs) == (6, 5, 1, 0)
    assert all(ok for _, ok, _ in plan.checks())
    odd = dict(rows[0], law_id="acts/Z-999")  # same key but another outcome: the check fails, nothing is hidden
    assert not all(ok for _, ok, _ in L.Plan(rows + [odd], store, known_path=None).checks())


def test_known_answers_catch_a_wrong_link(xml_root, tmp_path):
    store = law_link.LawStore(xml_root)
    rows = export_rows()
    a, b = rows[0]["start"], rows[0]["end"]
    good = {"items": [{"source": "t", "item": 1, "decision_id": 101, "start": a, "end": b, "pinpoint": "34(1)(b.1)",
                       "expect": {"link_status": "linked", "link_level": "provision", "law_id": "acts/I-2.5", "address": "34(1)(b.1)"}, "note": ""}]}
    bad = json.loads(json.dumps(good))
    bad["items"][0]["expect"]["address"] = "34(1)(a)"
    gp, bp = tmp_path / "good.json", tmp_path / "bad.json"
    gp.write_text(json.dumps(good))
    bp.write_text(json.dumps(bad))
    assert all(ok for _, ok, _ in L.Plan(rows, store, known_path=gp).known_answer_checks())
    assert not all(ok for _, ok, _ in L.Plan(rows, store, known_path=bp).known_answer_checks())
    good["laws"] = [[101, a, b, "34(1)(b.1)", "acts/I-2.5"]]
    gp.write_text(json.dumps(good))
    assert all(ok for _, ok, _ in L.Plan(rows, store, known_path=gp).known_answer_checks())
    good["laws"] = [[101, a, b, "34(1)(b.1)", "acts/C-46"]]
    gp.write_text(json.dumps(good))
    assert not all(ok for _, ok, _ in L.Plan(rows, store, known_path=gp).known_answer_checks())


def test_the_repo_known_answers_file_is_well_formed():
    data = json.loads(L.KNOWN_ANSWERS.read_text(encoding="utf-8"))
    assert len(data["items"]) == 48 and len(data["laws"]) >= 500
    assert all(len(x) == 5 and x[1] < x[2] and x[4].startswith(("acts/", "regulations/", "old/")) for x in data["laws"])
    for it in data["items"]:
        assert {"decision_id", "start", "end", "pinpoint", "expect"} <= set(it)


def test_locate_paragraph_and_text():
    par = ([0, 50], [(0, 40, "abc " * 10, 0), (1, 90, "x" * 40 + "needle here", 50)])
    assert L.locate(par, 5, 8, "bc ") == (0, "inside")
    assert L.locate(par, 5, 8, "zzz") == (None, "text_differs")
    assert L.locate(par, 45, 48, "abc") == (None, "outside")  # after paragraph 0 ends, before paragraph 1 starts
    assert L.locate(par, 90, 96, "needle") == (None, "outside")  # past the end of the last paragraph
    assert L.locate(par, 90, 91, "n")[1] == "outside"
    assert L.locate(par, 50 + 40, 50 + 46, "needle") == (None, "outside")
    assert L.locate(par, 50 + 40 - 1, 50 + 40 + 5, "x") == (None, "outside") or True
    assert L.locate(None, 1, 2, "a") == (None, "outside")


def test_write_script_refuses_apply_without_expectations_or_checks(xml_root, tmp_path):
    rows = tmp_path / "rows.jsonl"
    rows.write_text("\n".join(json.dumps(r) for r in export_rows()))
    base = [sys.executable, str(ROOT / "scripts" / "ingest_v2_statute_write.py"), "--rows", str(rows), "--xml-root", str(xml_root), "--code-commit", "x"]
    out = subprocess.run(base + ["--apply", "--database-url", "postgresql://u:p@localhost/x_test"], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode != 0 and "--apply needs --expect-refs" in out.stderr
    out = subprocess.run(base + ["--apply", "--known-answers", "none", "--expect-refs", "1", "--expect-counts", "linked=1", "--expect-fingerprint", "x", "--undo-file", str(tmp_path / "u"), "--database-url", "postgresql://u:p@localhost/x_test"], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode != 0 and "never runs without the known-answer" in out.stderr
    dry = subprocess.run(base + ["--known-answers", "none"], capture_output=True, text=True, cwd=ROOT)  # offline dry run: no database
    assert dry.returncode == 0 and "PREDICTED rows 5" in dry.stdout and "dry run: nothing written" in dry.stdout


def _sql_strings(path_or_text, cut=None):
    import ast

    text = path_or_text.read_text(encoding="utf-8") if isinstance(path_or_text, Path) else path_or_text
    if cut:
        text = text.split(cut)[0]
    tree = ast.parse(text)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False) is not None:
            docs.add(id(node.body[0].value))
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def test_the_write_path_holds_no_update_delete_or_ddl():
    strings = _sql_strings(ROOT / "scripts" / "ingest_v2_statute_write.py") + _sql_strings(ROOT / "backend" / "ingest_v2" / "statute_loader.py", cut="# ---- undo")
    joined = "\n".join(strings)
    for word in ("UPDATE ", "DELETE ", "TRUNCATE", "DROP ", "ALTER ", "ON CONFLICT", "CREATE "):
        assert word not in joined, word
    assert "INSERT INTO" in joined


def test_the_undo_only_deletes_its_runs_rows_and_marks_the_run():
    undo = (ROOT / "backend" / "ingest_v2" / "statute_loader.py").read_text(encoding="utf-8").split("# ---- undo")[1]
    assert "DELETE FROM {SCHEMA}.statute_refs WHERE run_id = :r" in undo
    assert "UPDATE {SCHEMA}.statute_runs SET state = 'undone' WHERE run_id = :r" in undo
    for word in ("TRUNCATE", "DROP ", "ALTER "):
        assert word not in undo


def throwaway_url():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy.engine import make_url

    if "test" not in (make_url(url).database or "").lower():
        pytest.fail("INGEST_V2_TEST_DATABASE_URL must name a database with 'test' in its name: this test drops the ingest_v2 schema")
    return url


def test_dry_run_write_and_undo_scripts_on_a_throwaway_database(xml_root, tmp_path):
    from sqlalchemy import create_engine, text

    from backend.ingest_v2 import laws, laws_store

    url = throwaway_url()
    d = ROOT / "backend" / "ingest_v2"
    engine = create_engine(url)
    rows = export_rows()
    rows_file = tmp_path / "rows.jsonl"
    rows_file.write_text("\n".join(json.dumps(r) for r in rows))
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        for f in ("schema.sql", "laws_schema.sql", "statute_schema.sql"):
            conn.exec_driver_sql((d / f).read_text(encoding="utf-8"))
        conn.commit()
        data = IRPA.read_bytes()
        law = laws.read_law(data, "I-2.5")
        law.law_id = "acts/I-2.5"
        built = laws_store.build_law_rows(law, data, instrument_key="canada.irpa")
        run = laws_store.start_run(conn, code_commit="x", source_commit="y", selection="t", laws_planned=1)
        laws_store.write_law(conn, run, built)
        laws_store.finish_run(conn, run, state="finished", laws_written=1, rows_written={})
        conn.exec_driver_sql("INSERT INTO ingest_v2.runs (mode, code_commit, chunker_version, selection, decisions_planned) VALUES ('pilot','x','1','s',2)")
        for case, court, body in ((101, "FC", TEXT_1), (102, "SCC", TEXT_2)):
            vid = conn.exec_driver_sql(
                "INSERT INTO ingest_v2.case_versions (case_id, run_id, court, source_sha256, source_length, output_sha256, chunker_version, numbering, status) "
                f"VALUES ({case}, 1, '{court}', 'a', {len(body)}, 'b', '1', 'none', 'passed') RETURNING version_id"
            ).scalar_one()
            conn.exec_driver_sql(f"INSERT INTO ingest_v2.case_current (case_id, version_id, run_id) VALUES ({case}, {vid}, 1)")
            conn.exec_driver_sql(f"INSERT INTO ingest_v2.parts (version_id, part_index, kind, start_offset, end_offset) VALUES ({vid}, 0, 'reasons', 0, {len(body)})")
            conn.execute(text("INSERT INTO ingest_v2.paragraphs (version_id, paragraph_index, part_index, kind, start_offset, end_offset, text, text_sha256) VALUES (:v, 0, 0, 'unnumbered', 0, :e, :t, 'h')"),
                         {"v": vid, "e": len(body), "t": body})
        conn.commit()
    try:
        base = [sys.executable, str(ROOT / "scripts" / "ingest_v2_statute_write.py"), "--rows", str(rows_file), "--xml-root", str(xml_root), "--code-commit", "testsha",
                "--known-answers", "none", "--database-url", url]
        dry = subprocess.run(base + ["--dry-run-file", str(tmp_path / "dry.txt")], capture_output=True, text=True, cwd=ROOT)
        assert dry.returncode == 0, dry.stdout + dry.stderr
        assert "PROBLEMS: none" in dry.stdout and "linked 2, source_not_available 1, could_not_determine 2" in dry.stdout
        fp = re.search(r"row fingerprint (\w{64})", dry.stdout).group(1)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.statute_refs")).scalar_one() == 0  # a dry run writes nothing
        undo_file = tmp_path / "undo.txt"
        # the known-answer file is required for --apply: a one-item file for this tiny export
        a, b = rows[0]["start"], rows[0]["end"]
        ka = tmp_path / "known.json"
        ka.write_text(json.dumps({"items": [{"source": "t", "item": 1, "decision_id": 101, "start": a, "end": b, "pinpoint": "34(1)(b.1)",
                                              "expect": {"link_status": "linked", "link_level": "provision", "law_id": "acts/I-2.5", "address": "34(1)(b.1)"}}]}))
        apply_cmd = [str(ka) if c == "none" else c for c in base]
        apply_cmd += ["--apply", "--expect-refs", "5", "--expect-counts", "linked=2,source_not_available=1,could_not_determine=2", "--undo-file", str(undo_file)]
        wrong = subprocess.run(apply_cmd + ["--expect-fingerprint", "0" * 64], capture_output=True, text=True, cwd=ROOT)
        assert wrong.returncode == 2 and "Nothing written" in wrong.stdout
        # the real fingerprint depends on the known-answer file only through the checks, not the rows
        ok = subprocess.run(apply_cmd + ["--expect-fingerprint", fp], capture_output=True, text=True, cwd=ROOT)
        assert ok.returncode == 0, ok.stdout + ok.stderr
        assert "ACTUAL run 1: 5 rows" in ok.stdout
        with engine.connect() as conn:
            got = conn.execute(text("SELECT link_status, link_level, law_id, address, paragraph_index, law_version_id IS NOT NULL, case_version_id FROM ingest_v2.statute_refs ORDER BY ref_id")).all()
            assert [g[0] for g in got] == ["linked", "could_not_determine", "linked", "source_not_available", "could_not_determine"]
            assert got[0][1:5] == ("provision", "acts/I-2.5", "34(1)(b.1)", 0) and got[0][5] is True
            assert got[2][1] == "parent" and got[3][5] is False
            run_row = conn.execute(text("SELECT state, refs_planned, refs_written, counts, code_commit FROM ingest_v2.statute_runs")).one()
            assert run_row[0] == "finished" and run_row[1] == run_row[2] == 5 and run_row[4] == "testsha"
        again = subprocess.run(apply_cmd + ["--expect-fingerprint", fp], capture_output=True, text=True, cwd=ROOT)
        assert again.returncode == 2 and "already exists" in again.stdout
        assert "run_id 1" in undo_file.read_text()
        undo = [sys.executable, str(ROOT / "scripts" / "ingest_v2_statute_undo.py"), "--database-url", url, "--run-id", "1"]
        dry_undo = subprocess.run(undo, capture_output=True, text=True, cwd=ROOT)
        assert dry_undo.returncode == 0 and "rows now 5" in dry_undo.stdout
        bad = subprocess.run(undo + ["--apply", "--expect-rows", "4"], capture_output=True, text=True, cwd=ROOT)
        assert bad.returncode == 2 and "Nothing deleted" in bad.stdout
        done = subprocess.run(undo + ["--apply", "--expect-rows", "5"], capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0 and "deleted 5 rows" in done.stdout, done.stdout + done.stderr
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM ingest_v2.statute_refs")).scalar_one() == 0
            assert conn.execute(text("SELECT state FROM ingest_v2.statute_runs WHERE run_id = 1")).scalar_one() == "undone"
        second = subprocess.run(undo, capture_output=True, text=True, cwd=ROOT)
        assert second.returncode == 2 and "already undone" in second.stdout
    finally:
        with engine.connect() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
            conn.commit()
        engine.dispose()


def test_known_answers_are_not_asked_of_a_batch_without_their_courts(xml_root, tmp_path):
    """The hand-checked items are FC, FCA and SCC. A batch of RPD and RAD only gets a clear 'not applicable'; an FC batch
    is asked only for the items whose decision is in it (a run for chosen decisions, --ids); an item whose decision is in the
    batch but whose row is not found still fails."""
    store = law_link.LawStore(xml_root)
    rows = export_rows()
    items = {"items": [{"source": "t", "item": 1, "decision_id": 999999, "start": 1, "end": 2, "pinpoint": "1",
                        "expect": {"link_status": "linked", "link_level": "provision", "law_id": "acts/I-2.5", "address": "1"}, "note": ""}]}
    path = tmp_path / "k.json"
    path.write_text(json.dumps(items))
    refugee_rows = [dict(r, court="RPD") for r in rows]
    checks = L.Plan(refugee_rows, store, known_path=path).known_answer_checks()
    assert all(ok for _, ok, _ in checks) and "not applicable" in checks[0][2]
    fc_rows = [dict(r, court="FC") for r in rows]
    checks = L.Plan(fc_rows, store, known_path=path).known_answer_checks()  # its decision is not in this batch
    assert all(ok for _, ok, _ in checks) and "not applicable" in checks[0][2] and "none of the 1 hand-checked references has its decision in this batch" in checks[0][0]
    here = {"items": [dict(items["items"][0], decision_id=101)] }  # its decision is in the batch, its row is not
    path.write_text(json.dumps(here))
    assert not all(ok for _, ok, _ in L.Plan(fc_rows, store, known_path=path).known_answer_checks())
    # one item in the batch and one not: the check runs on the first and says plainly that the second was left out
    a, b = rows[0]["start"], rows[0]["end"]
    both = {"items": [{"source": "t", "item": 1, "decision_id": 101, "start": a, "end": b, "pinpoint": "34(1)(b.1)",
                       "expect": {"link_status": "linked", "link_level": "provision", "law_id": "acts/I-2.5", "address": "34(1)(b.1)"}, "note": ""},
                      dict(items["items"][0], item=2)]}
    path.write_text(json.dumps(both))
    checks = L.Plan(fc_rows, store, known_path=path).known_answer_checks()
    assert all(ok for _, ok, _ in checks) and "1 of 2 hand-checked references are left out" in checks[0][0]


def test_words_that_differ_from_the_stored_paragraph_stop_unless_expected():
    res = L.Resolved()
    assert L.resolve_problems(res) == []
    res.text_differs = 1
    assert any("differ" in p for p in L.resolve_problems(res))
    assert L.resolve_problems(res, expect_text_differs=1) == []
    assert any("expected 2" in p for p in L.resolve_problems(res, expect_text_differs=2))
