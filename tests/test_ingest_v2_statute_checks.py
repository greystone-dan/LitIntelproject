"""Read-only statute checks: where references sit relative to stored paragraphs, decisions with no stored copy, source check."""

import ast
import json
import re
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.ingest_v2.research import statute_checks as C

ROOT = Path(__file__).resolve().parents[1]


def test_classify_outside_each_category():
    par, head, part = [(10, 30), (40, 60)], [(30, 40)], [(10, 60)]
    f = lambda a, b: C.classify_outside(par, head, part, a, b)
    assert f(12, 20) is None  # inside one paragraph
    assert f(25, 35) == "crossing_a_paragraph_boundary"  # begins inside, ends after
    assert f(35, 45) == "crossing_a_paragraph_boundary"  # begins between, runs into the next
    assert f(31, 38) == "in_a_heading"
    assert f(0, 5) == "before_the_first_paragraph"
    assert f(70, 75) == "after_the_last_paragraph"
    assert C.classify_outside(par, [], part, 30, 38) == "between_paragraphs_inside_a_part"
    assert C.classify_outside([(0, 10), (30, 40)], [], [(0, 10), (30, 40)], 15, 20) == "outside_every_part"
    assert C.classify_outside([], [], [], 3, 4) == "before_the_first_paragraph"  # no paragraphs at all
    assert f(10, 30) is None and f(10, 31) == "crossing_a_paragraph_boundary"  # end is exclusive


def test_every_statement_in_the_checks_is_a_select():
    import re

    for path in (ROOT / "backend" / "ingest_v2" / "research" / "statute_checks.py", ROOT / "scripts" / "research" / "ingest_v2_statute_check.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef)) and ast.get_docstring(n, clean=False) is not None}
        strings = []
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                strings.append(n.value)
            elif isinstance(n, ast.JoinedStr):  # an f-string: its fixed parts
                strings.append("".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values))
        sql = [x for x in strings if re.match(r"\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE|SET)\b", x)]
        assert all(s.lstrip().startswith("SELECT") for s in sql), [s for s in sql if not s.lstrip().startswith("SELECT")]
        assert sql or path.name.startswith("ingest_v2_statute_check")  # the module holds the statements, the script holds none
    assert "postgresql_readonly=True" in (ROOT / "scripts" / "research" / "ingest_v2_statute_check.py").read_text(encoding="utf-8")


def throwaway_url():
    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy.engine import make_url

    if "test" not in (make_url(url).database or "").lower():
        pytest.fail("INGEST_V2_TEST_DATABASE_URL must name a database with 'test' in its name: this test drops the ingest_v2 schema")
    return url


def test_check_script_on_a_throwaway_database(tmp_path):
    from sqlalchemy import create_engine, text

    url = throwaway_url()
    d = ROOT / "backend" / "ingest_v2"
    S = "TITLE Para one s. 34 of the Act. (note) SUBHEAD Para two s. 35 of the Act. END"
    pos = lambda needle: (S.index(needle), S.index(needle) + len(needle))
    p1, p2 = pos("Para one s. 34 of the Act. "), pos("Para two s. 35 of the Act. ")
    head = pos("SUBHEAD ")
    part = (p1[0], p2[1])
    refs = {
        "inside": pos("s. 34"), "crossing": (p1[1] - 6, p1[1] + 3), "heading": (head[0], head[0] + 7), "before": pos("TITLE"),
        "after": pos("END"), "gap": pos("(note)"), "inside2": pos("s. 35"),
    }
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.cases"))
        for f in ("schema.sql",):
            conn.exec_driver_sql((d / f).read_text(encoding="utf-8"))
        conn.exec_driver_sql("CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, full_text text)")
        conn.execute(text("INSERT INTO public.cases VALUES (101, 'FC', '2020 FC 1', :t), (103, 'FC', '2020 FC 3', :t)"), {"t": S})
        conn.exec_driver_sql("INSERT INTO ingest_v2.runs (mode, code_commit, chunker_version, selection, decisions_planned) VALUES ('pilot','x','1','s',2)")
        vid = conn.exec_driver_sql(
            "INSERT INTO ingest_v2.case_versions (case_id, run_id, court, source_sha256, source_length, output_sha256, chunker_version, numbering, status) "
            f"VALUES (101, 1, 'FC', 'a', {len(S)}, 'b', '1', 'none', 'passed') RETURNING version_id"
        ).scalar_one()
        conn.exec_driver_sql("INSERT INTO ingest_v2.case_versions (case_id, run_id, court, source_sha256, source_length, output_sha256, chunker_version, numbering, status) "
                             f"VALUES (103, 1, 'FC', 'a', {len(S)}, 'b', '1', 'none', 'failed')")
        conn.exec_driver_sql(f"INSERT INTO ingest_v2.case_current (case_id, version_id, run_id) VALUES (101, {vid}, 1)")
        conn.exec_driver_sql(f"INSERT INTO ingest_v2.parts (version_id, part_index, kind, start_offset, end_offset) VALUES ({vid}, 0, 'reasons', {part[0]}, {part[1]})")
        conn.exec_driver_sql(f"INSERT INTO ingest_v2.headings (version_id, heading_index, part_index, level, style, text, start_offset, end_offset) VALUES ({vid}, 0, 0, 1, 'caps', 'SUBHEAD', {head[0]}, {head[1]})")
        for i, (a, b) in enumerate((p1, p2)):
            conn.execute(text("INSERT INTO ingest_v2.paragraphs (version_id, paragraph_index, part_index, kind, start_offset, end_offset, text, text_sha256) VALUES (:v, :i, 0, 'unnumbered', :a, :b, :t, 'h')"),
                         {"v": vid, "i": i, "a": a, "b": b, "t": S[a:b]})
        conn.commit()
    rows = []
    for name, (a, b) in refs.items():
        rows.append(dict(decision_id=101, court="FC", start=a, end=b, text=S[a:b], provision=None, provision_to=None, law_id=None, result="unresolved", rule="x", flags=[]))
    rows.append(dict(decision_id=103, court="FC", start=0, end=5, text="TITLE", provision=None, provision_to=None, law_id=None, result="unresolved", rule="x", flags=[]))
    rows.append(dict(decision_id=101, court="FC", start=3, end=9, text="WRONG!", provision=None, provision_to=None, law_id=None, result="unresolved", rule="x", flags=[]))  # words differ from the source
    rf = tmp_path / "rows.jsonl"
    rf.write_text("\n".join(json.dumps(r) for r in rows))
    try:
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "research" / "ingest_v2_statute_check.py"), "--rows", str(rf), "--database-url", url, "--sample-size", "50"],
                             capture_output=True, text=True, cwd=ROOT)
        assert out.returncode == 0, out.stdout + out.stderr
        o = out.stdout
        assert "9 references from 2 decisions" in o
        assert "inside one stored paragraph: 2; outside: 6" in o
        for cat, n in (("crossing_a_paragraph_boundary", 2), ("in_a_heading", 1), ("before_the_first_paragraph", 1), ("after_the_last_paragraph", 1), ("between_paragraphs_inside_a_part", 1)):
            assert re.search(rf"{cat}\s+{n} / 1\b", o), (cat, o)
        assert "DECISIONS WITH NO CURRENT STORED COPY: 1" in o and "case 103: in public.cases True" in o and "'failed'" in o
        assert "words at the offsets in public.cases.full_text equal the reference text on 5, differ on 1" in o
        assert "ref 'WRONG!'" in o  # the difference is shown
    finally:
        with engine.connect() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
            conn.execute(text("DROP TABLE IF EXISTS public.cases"))
            conn.commit()
        engine.dispose()
