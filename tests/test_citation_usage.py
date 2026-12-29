"""How a case is cited (backend/citation_usage.py): the part of a decision read from headings, the counting, and the SQL on a throwaway database."""

from __future__ import annotations

import pytest

from backend import citation_usage as cu


# ---- the part of the decision, from its headings (examples taken from real FC, FCA and SCC headings) ----

@pytest.mark.parametrize(
    "chain,expected",
    [
        (["IV. Issues and Standard of Review"], "standard"),
        (["V. Analysis", "A. Standard of review"], "standard"),
        (["ANALYSIS > 3. Standard of Review - Particulars"], "standard"),
        (["III. Analysis", "B. Did the RPD make a reviewable error in its analysis of forward-looking risk"], "analysis"),
        (["II. Issues and Standard of Review", "Did the Officer err by failing to reasonably assess the evidence?"], "analysis"),
        (["IV. Analysis A. Was the Officer\u2019s decision reasonable?"], "analysis"),
        (["V. Analysis", "B. Reasonableness"], "analysis"),
        (["V. Analysis", "A. Was there a breach of procedural fairness?"], "analysis"),
        (["APPLICATION OF THE STANDARD OF REVIEW TO THE DECISION"], "analysis"),
        (["IV. The H&C exemption"], "analysis"),
        (["I. Overview"], "background"),
        (["II. Background", "B. The RAD\u2019s Decision"], "background"),
        (["II. The challenged decision"], "background"),
        (["II. Issues"], "background"),
        (["II. Issues", "B. The new reliefs requested by the Applicants are not properly before the Court"], "analysis"),
        (["VIII. ANALYSIS A. Introduction"], "analysis"),
        (["II. The Legal Framework"], "framework"),
        (["III. Analysis", "A. Legal Principles"], "framework"),
        (["V. Submissions of the Parties"], "parties"),
        (["VII. ARGUMENT A. Applicant"], "parties"),
        (["VI. Does the Court have jurisdiction?", "B. The Plaintiff\u2019s Submissions"], "parties"),
        (["Argument and Analysis", "(a) Did the Board err?"], "analysis"),
        (["VI. Proposed Certified Questions"], "remedy"),
        (["VI. Analysis", "I. Are there questions for certification?"], "remedy"),
        (["V. Costs"], "remedy"),
        (["VII. Conclusion"], "remedy"),
        (["VI. Analysis", "v. Knowledge of the Organization", "vii. Conclusion"], "analysis"),
        (["Table of Contents", "IV. Analysis"], "analysis"),
        ([], None),
    ],
)
def test_section_of(chain, expected):
    assert cu.section_of(chain) == expected


# ---- counting (no database) ----

def _row(source, paragraph_index, found=(), year=2024, version=None, pin=None):
    return {"source_case_id": source, "version_id": version or source * 10, "paragraph_index": paragraph_index, "year": year,
            "found": list(found), "pin_status": pin or ("ok" if found else None)}


def test_summarize_paragraphs_sections_position_and_reliance():
    rows = [
        _row(1, 1, [85], year=2020), _row(1, 8, [125], year=2020),          # decision 1: para 85 in the standard section, 125 in the analysis
        _row(2, 2, [85], year=2025), _row(2, 3, [85, 99], year=2025), _row(2, 9, year=2025), _row(2, 9, year=2025),
        _row(3, None, year=2025, pin="page_only"),                         # a page only, outside the paragraphs
        _row(4, 5, year=2019),                                              # no pinpoint
    ]
    counts = {10: 10, 20: 10, 30: 10, 40: 10}
    chains = {(10, 1): ["Standard of Review"], (10, 8): ["Analysis", "A. Was the decision reasonable?"],
              (20, 2): ["III. Issues and Standard of Review"], (20, 3): ["III. Issues and Standard of Review"], (20, 9): ["VII. Conclusion"]}
    u = cu.summarize(rows, counts, chains)
    assert (u["citing_cases"], u["with_paragraph"], u["page_only"], u["no_pinpoint"]) == (4, 2, 1, 1)
    assert u["with_paragraph_pct"] == 50.0 and u["distinct_paragraphs"] == 3
    top = u["paragraphs"][0]
    assert top["number"] == 85 and top["cases"] == 2 and top["pct"] == 50.0
    assert u["recent_years"] == [2023, 2025] and u["recent_citing_cases"] == 2 and top["recent_cases"] == 1
    assert {s["key"]: s["mentions"] for s in top["sections"]} == {"standard": 3}
    assert top["main_section"] is None  # fewer than 5 placed citations: no "mostly"
    sections = {s["key"]: s["mentions"] for s in u["sections"]}
    assert sections == {"background": 0, "framework": 0, "standard": 3, "parties": 0, "analysis": 1, "remedy": 2}
    assert u["unplaced_mentions"] == 1 and u["outside_paragraphs"] == 1  # decision 4 has no heading; decision 3 sits outside
    assert sum(u["position"]["bins"]) == 7 and u["position"]["bins"][1] == 1 and u["position"]["bins"][9] == 2
    assert u["reliance"] == {"once": 2, "two_three": 1, "four_plus": 1}


def test_summarize_names_the_main_section_only_when_most_citations_sit_there():
    rows = [_row(s, 1, [44]) for s in range(1, 8)] + [_row(8, 2, [44])]
    chains = {(s * 10, 1): ["Standard of review"] for s in range(1, 8)} | {(80, 2): ["Analysis"]}
    u = cu.summarize(rows, {s * 10: 4 for s in range(1, 9)}, chains)
    assert u["paragraphs"][0]["main_section"] == "standard"


def test_summarize_of_nothing():
    u = cu.summarize([], {}, {})
    assert u["citing_cases"] == 0 and u["paragraphs"] == [] and u["position"]["median_pct"] is None and u["recent_years"] is None


def test_usage_is_off_without_the_v3_tables(monkeypatch):
    monkeypatch.delenv("ILIT_READ_V3", raising=False)
    assert cu.usage(None, 1) == {"available": False}


# ---- throwaway Postgres: the real tables, filled by the real store and scripts ----

def test_usage_on_a_throwaway_database(tmp_path, monkeypatch):
    import os

    url = os.environ.get("INGEST_V2_TEST_DATABASE_URL")
    if not url:
        pytest.skip("INGEST_V2_TEST_DATABASE_URL not set (a throwaway Postgres database is needed)")
    from sqlalchemy.engine import make_url

    name = (make_url(url).database or "").lower()
    if "caselibrary" in name or not ("test" in name or "throwaway" in name):
        pytest.skip(f"database {name!r} is not a throwaway")
    import importlib.util
    import re
    from pathlib import Path

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from backend.ingest_v2 import citation_pinpoint_store as ps, citation_resolve_store as rs, citation_store as cs, store

    root = Path(__file__).resolve().parents[1] / "backend" / "ingest_v2"
    scripts = Path(__file__).resolve().parents[1] / "scripts"

    def load(file):
        spec = importlib.util.spec_from_file_location(file[:-3], scripts / file)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    resolve_script, pin_script = load("ingest_v2_citation_resolve.py"), load("ingest_v2_citation_pinpoints.py")
    vavilov = "Vavilov\nREASONS\n" + "".join(f"[{n}] Paragraph {n} of the reasons.\n" for n in range(1, 6))
    texts = {
        1: ("SCC", vavilov),
        10: ("FC", "Smith v. Canada\nREASONS FOR JUDGMENT\nI. Overview\n[1] The applicant seeks judicial review.\n"
                   "II. Standard of Review\n[2] The standard is reasonableness: Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65 at para 3.\n"
                   "III. Analysis\n[3] The officer erred.\n[4] Reasons must be justified: Vavilov, 2019 SCC 65 at paras 4-5.\n"),
        11: ("FC", "Jones v. Canada\nREASONS\nAnalysis\n[1] Some words.\n[2] The decision was reasonable: Canada (Minister of Citizenship and Immigration) v. Vavilov, 2019 SCC 65.\n"),
    }
    engine = create_engine(url)
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS ingest_v2 CASCADE"))
        conn.execute(text("DROP TABLE IF EXISTS public.cases"))
        conn.execute(text((root / "schema.sql").read_text(encoding="utf-8")))
        conn.execute(text("CREATE TABLE public.cases (id bigint PRIMARY KEY, court text, citation text, secondary_citation text, title text, date date, docket_number text, full_text text)"))
        for i, c, cit, title, d in [(1, "SCC", "2019 SCC 65", "Canada (Minister of Citizenship and Immigration) v. Vavilov", "2019-12-19"),
                                    (10, "FC", "2024 FC 10", "Smith v. Canada", "2024-01-01"), (11, "FC", "2021 FC 11", "Jones v. Canada", "2021-01-01")]:
            conn.execute(text("INSERT INTO public.cases VALUES (:i, :c, :cit, NULL, :t, :d, NULL, :ft)"), {"i": i, "c": c, "cit": cit, "t": title, "d": d, "ft": texts[i][1]})
        conn.commit()
        run = store.start_run(conn, mode="pilot", code_commit="t", selection="t", decisions_planned=3)
        store.write_batch(conn, run, [store.build_rows(i, c, f"c{i}", t) for i, (c, t) in texts.items()])
        conn.commit()
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_schema.sql").read_text(encoding="utf-8")))
        conn.commit()
        recs = [cs.read_decision(i, c, f"c{i}", "2020-01-01", "en", t) for i, (c, t) in texts.items()]
        tally = cs.Tally()
        for r in recs:
            tally.add(r)
        res = cs.resolve(conn, recs)
        conn.rollback()
        with conn.begin():
            crun = cs.insert_run_and_rows(conn, recs, res, tally, code_commit="t", source="s", scope="FC,FCA,SCC", note=None, reader_version="v",
                                          reader_sha="x", chunker_version="c", decisions_planned=3, citations_planned=tally.rows)["run_id"]
        conn.exec_driver_sql(re.sub(r"--.*", "", (root / "citation_resolve_schema.sql").read_text(encoding="utf-8")))
        conn.commit()

    def run_script(mod, *argv) -> int:
        monkeypatch.setattr("sys.argv", ["x", "--database-url", url, *argv])
        return mod.main()

    rplan = tmp_path / "rplan.jsonl.gz"
    assert run_script(resolve_script, "--step", "plan", "--citation-run", str(crun), "--plan-out", str(rplan)) == 0
    t = rs.Tally()
    for r in rs.read_plan(rplan):
        t.add(r)
    assert run_script(resolve_script, "--step", "apply", "--citation-run", str(crun), "--code-commit", "t", "--plan-file", str(rplan),
                      "--expect-plan-sha256", rs.file_sha256(rplan), "--expect-fingerprint", rs.plan_fingerprint(rplan), "--expect-parts", str(t.parts),
                      "--expect-resolved", str(t.resolved), "--undo-file", str(tmp_path / "ru.txt")) == 0
    with engine.connect() as conn:
        rrun = conn.execute(text("SELECT max(resolve_run_id) FROM ingest_v2.citation_resolve_runs")).scalar_one()
    cites, targets, pplan = tmp_path / "cites.jsonl.gz", tmp_path / "targets.jsonl.gz", tmp_path / "pplan.jsonl.gz"
    assert run_script(pin_script, "--step", "export", "--resolve-run", str(rrun), "--cites-out", str(cites), "--targets-out", str(targets)) == 0
    sql_sha = ps.file_sha256(root / "citation_pinpoint_schema.sql")
    assert run_script(pin_script, "--step", "create", "--apply", "--expect-sha256", sql_sha) == 0
    assert run_script(pin_script, "--step", "plan", "--cites-file", str(cites), "--targets-file", str(targets), "--plan-out", str(pplan),
                      "--dry-run-file", str(tmp_path / "d.txt")) == 0
    n = len(list(cs.read_plan(pplan)))
    assert run_script(pin_script, "--step", "apply", "--resolve-run", str(rrun), "--code-commit", "t", "--plan-file", str(pplan),
                      "--expect-plan-sha256", ps.file_sha256(pplan), "--expect-fingerprint", ps.plan_fingerprint(pplan),
                      "--undo-file", str(tmp_path / "undo.txt"), "--expect-rows", str(n)) == 0

    monkeypatch.setenv("ILIT_READ_V3", "1")
    cu._CACHE.clear()
    with Session(engine) as db:
        u = cu.usage(db, 1)
    assert u["available"] and u["citing_cases"] == 2
    assert u["with_paragraph"] == 1 and u["no_pinpoint"] == 1  # Smith names paragraphs, Jones cites the case as a whole
    assert [p["number"] for p in u["paragraphs"]] == [3, 4, 5]
    p3 = u["paragraphs"][0]
    assert p3["cases"] == 1 and p3["excerpt"] == "Paragraph 3 of the reasons."
    assert {s["key"]: s["mentions"] for s in p3["sections"]} == {"standard": 1}
    assert {s["key"]: s["mentions"] for s in u["paragraphs"][1]["sections"]} == {"analysis": 1}
    sections = {s["key"]: s["mentions"] for s in u["sections"] if s["mentions"]}
    assert sections == {"standard": 1, "analysis": 2}
    assert u["position"]["mentions"] == 3 and u["recent_years"] == [2022, 2024] and u["recent_citing_cases"] == 1
    with Session(engine) as db:
        assert cu.usage(db, 1) is u  # cached
