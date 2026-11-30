"""Outcome reader 3.1.1: the ending reader cross-checks reader 2.9.2; every case is answered, doubt is a flag."""
import csv
import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend.ingest_v2 import outcome_ending as oe

ROOT = Path(__file__).resolve().parent.parent
GOLD = Path(__file__).parent / "fixtures" / "outcome_gold.json.gz"
PAD = "The applicant seeks judicial review of a decision of an officer. " * 40
SIGN = '\n"John Smith"\nJudge\n'

CASES = [
    ("FC", "\nJUDGMENT\nTHIS COURT'S JUDGMENT is that:\n1. The application for judicial review is dismissed.\n"
           "2. No question is certified." + SIGN, "dismissed", False),
    ("FC", "\nJUDGMENT\nTHIS COURT'S JUDGMENT is that:\n1. The application for judicial review is allowed and the "
           "matter is remitted to a different officer for redetermination.\n2. No question is certified." + SIGN,
     "granted", False),
    ("FC", "\nJUDGMENT\nTHIS COURT'S JUDGMENT is that:\n1. The application for judicial review is allowed in part.\n"
           "2. No question is certified." + SIGN, "granted_in_part", False),
    ("FCA", '\nJUDGMENT\nThe appeal is dismissed with costs.\n"Jane Doe"\nJ.A.\n', "dismissed", False),
    ("SCC", "\nAppeal dismissed with costs.\nSolicitors for the appellant: A and B, Toronto.\n", "dismissed", False),
    ("SCC", "\nAppeal allowed.\nSolicitors for the appellant: A and B, Toronto.\n", "granted", False),
    ("RAD", "\nCONCLUSION\nThe appeal is dismissed. The RAD confirms the decision of the RPD that the Appellant is "
            "neither a Convention refugee nor a person in need of protection.\n", "dismissed", False),
    ("RPD", "\nCONCLUSION\nThe panel finds that the claimant is a Convention refugee and accepts the claim.\n",
     "granted", False),
]


@pytest.mark.parametrize("court,ending,answer,flagged", CASES)
def test_plain_endings(court, ending, answer, flagged):
    got, flag, why = oe.final_answer(PAD + ending, court)
    assert (got, flag) == (answer, flagged)
    assert why == "agree-sure"


def test_costs_assessment_is_always_flagged():
    text = (PAD + "\nASSESSMENT OF COSTS - REASONS\nThe bill of costs is assessed and allowed in the amount of "
            '$2,000.\nCERTIFICATE OF ASSESSMENT\n"A"\nAssessment Officer\n')
    _answer, flag, why = oe.final_answer(text, "FC")
    assert flag is True
    assert why == "costs-assessment"


def test_every_case_gets_an_answer_and_a_true_false_flag():
    """Seen set (used to build the readers): a guard that nothing is held back, not an accuracy claim."""
    with gzip.open(GOLD, "rt", encoding="utf-8") as handle:
        rows = json.load(handle)[:150]
    for row in rows + [{"text": "", "court": "FC"}, {"text": "No ruling here.", "court": "RAD"}]:
        answer, flag, why = oe.final_answer(row["text"], row["court"])
        assert answer in {"granted", "dismissed", "granted_in_part"}
        assert isinstance(flag, bool)
        assert why


def test_dry_run_script_reads_a_csv_and_has_no_write_path(tmp_path):
    source = (ROOT / "scripts" / "ingest_v2_outcome_dry_run.py").read_text(encoding="utf-8")
    for word in ("INSERT INTO", "DELETE FROM", "CREATE TABLE", "ALTER TABLE", "DROP ", "TRUNCATE", " SET ",
                 "--apply", ".commit("):
        assert word not in source
    cases = tmp_path / "cases.csv"
    with cases.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "court", "full_text"])
        for number, (court, ending, _answer, _flag) in enumerate(CASES, start=1):
            writer.writerow([number, court, PAD + ending])
    report = tmp_path / "rows.csv"
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ingest_v2_outcome_dry_run.py"), "--cases-csv", str(cases),
         "--code-commit", "test", "--report", str(report)],
        capture_output=True, text=True, cwd=ROOT, timeout=300)
    assert done.returncode == 0, done.stderr
    assert "nothing written" in done.stdout
    assert len(list(csv.DictReader(report.open(encoding="utf-8")))) == len(CASES)


def test_dry_run_database_path_reads_in_batches_and_only_selects(monkeypatch):
    """The database path with a stand-in connection: every statement is a SELECT and every decision is read."""
    import argparse
    import importlib.util
    from collections import namedtuple

    from backend import batch_safety
    from backend.ingest_v2 import store

    spec = importlib.util.spec_from_file_location("outcome_dry_run", ROOT / "scripts" / "ingest_v2_outcome_dry_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    Row = namedtuple("Row", "id court citation full_text")
    table = {n: Row(n, court, f"2020 X {n}", PAD + ending) for n, (court, ending, _a, _f) in enumerate(CASES, start=1)}
    seen = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, statement, params):
            seen.append(str(statement))
            if "ids" in params:
                return [table[i] for i in params["ids"]]
            return [(i,) for i in sorted(table) if table[i].court in params["courts"]]

        def rollback(self):
            pass

    class Engine:
        def connect(self):
            return Conn()

    monkeypatch.setattr(store, "resolve_url", lambda *a, **k: "postgresql://stand-in")
    monkeypatch.setattr(store, "describe_url", lambda url: "stand-in")
    monkeypatch.setattr(batch_safety, "make_limited_engine", lambda *a, **k: Engine())
    monkeypatch.setattr(batch_safety, "lower_process_priority", lambda: "unchanged")
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)
    args = argparse.Namespace(database_url=None, site_dir=None, health_url=None, batch_size=3, max_duty=0.5)
    courts = ["FC", "FCA", "SCC", "RPD", "RAD"]
    rows = list(module.from_database(args, courts))
    assert [r["id"] for r in rows] == sorted(table)
    assert len(seen) == 1 + 3  # one id list, then three batches of up to 3
    assert all(s.lstrip().upper().startswith("SELECT") for s in seen)

    class Down:
        def __init__(self, url):
            pass

        def wait_until_healthy(self):
            return False

    monkeypatch.setattr(batch_safety, "HealthGate", Down)
    with pytest.raises(SystemExit):
        list(module.from_database(args, courts))


_SEED_CHECK = """
import sys
from backend.ingest_v2 import outcome_ending as oe
oe.clause_ruling = lambda c: [(-1, "M", c), (-1, "D", c), (-1, "A", c)]
text = "The appellant brought an action. " * 60 + "\\nAppeal dismissed with costs.\\nSolicitors for the appellant: A and B.\\n"
x = oe.read_scc(text)
print(x["answer"], sorted(x["doubt"]), x["sure"])
"""


def test_several_results_without_a_subject_read_the_same_whatever_the_hash_seed():
    """3.1.0 picked from an unordered set here, so the answer changed between runs (P5, decision 50763)."""
    import os

    seen = set()
    for seed in ("0", "1", "2", "3", "4", "5", "6", "7"):
        done = subprocess.run([sys.executable, "-c", _SEED_CHECK], capture_output=True, text=True, cwd=ROOT,
                              env={**os.environ, "PYTHONHASHSEED": seed})
        assert done.returncode == 0, done.stderr
        seen.add(done.stdout.strip())
    assert seen == {"M ['several-results'] False"}


def test_no_answer_is_picked_from_an_unordered_set_of_several():
    """Every next(iter(...)) left in the reader sits where the set can hold only one value."""
    source = (ROOT / "backend" / "ingest_v2" / "outcome_ending.py").read_text(encoding="utf-8")
    assert source.count("next(iter(") == 6
    scc = source.split("def read_scc(")[1].split("# ---------- Refugee divisions")[0]
    assert "elif len(pols) > 1:" in scc and scc.count("next(iter(pols))") == 2
