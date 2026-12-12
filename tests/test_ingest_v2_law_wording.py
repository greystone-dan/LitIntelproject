"""Quoted wording match (offline): a number inside quoted law text takes the law whose stored words the quote repeats."""

import gzip
import json
import shutil
from pathlib import Path

import pytest

from backend.ingest_v2.research import law_wording

IRPA = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    root = tmp_path_factory.mktemp("xml")
    (root / "eng" / "acts").mkdir(parents=True)
    shutil.copy(IRPA, root / "eng" / "acts" / "I-2.5.xml")
    return law_wording.WordingIndex.from_xml(root)


def _decision(index, tail="", named=True, words="paragraph 34(1)(f)"):
    body = index.body("acts/I-2.5").labels
    quote = " ".join(body[a] for a in ("36(1)", "36(1)(a)", "36(1)(b)", "36(1)(c)", "36(2)", "36(2)(a)", "36(2)(b)") if body.get(a))
    lead = "[1] The officer relied on section 36 of the Immigration and Refugee Protection Act.\n\n" if named else "[1] The officer refused the claim.\n\n"
    text = f"{lead}[2] The provision reads:\n{quote} This is subject to {words}{tail}.\n\n[3] The applicant disagrees.\n"
    start = text.index(words)
    row = {"text": words, "provision": "34(1)(f)", "start": start, "end": start + len(words), "result": "unresolved", "rule": "R2_inside_quoted_text", "law_id": None}
    rows = [row]
    if named:
        a = text.index("section 36")
        rows.append({"text": "section 36 of the Immigration and Refugee Protection Act", "provision": "36", "start": a, "end": a + 10, "result": "named", "rule": "R1_justice_title", "law_id": "acts/I-2.5"})
    return row, rows, text


def test_runs_are_stable_numbers():
    assert law_wording.runs("a b c d e f") == law_wording.runs("A b, c d e f.") and len(law_wording.runs("a b c d e f")) == 2
    assert law_wording.runs("one two three four") == []


def test_a_number_inside_quoted_irpa_text_takes_irpa(index):
    row, rows, text = _decision(index)
    got = law_wording.wording_law(row, rows, text, index)
    assert got.law == "acts/I-2.5"


def test_filters_stop_the_match(index):
    row, rows, text = _decision(index, named=False)
    assert law_wording.wording_law(row, rows, text, index).stopped_by == "law_not_named_in_decision"
    row, rows, text = _decision(index, tail=" of the Charter")
    assert law_wording.wording_law(row, rows, text, index).stopped_by == "words_point_elsewhere"
    row, rows, text = _decision(index, tail=" of the Act")
    assert law_wording.wording_law(row, rows, text, index).stopped_by == "skip_words"
    row, rows, text = _decision(index, words="paragraph 9999(1)(f)")
    row["provision"] = "9999(1)(f)"
    assert law_wording.wording_law(row, rows, text, index).stopped_by == "label_not_in_law"


def test_only_unresolved_quoted_rows_are_touched_and_plain_text_gets_nothing(index):
    row, rows, text = _decision(index)
    assert law_wording.wording_law(dict(row, rule="R2_no_rule"), rows, text, index).law is None
    assert law_wording.wording_law(dict(row, result="named"), rows, text, index).law is None
    plain = "[1] The officer relied on section 36 of the Immigration and Refugee Protection Act.\n\n[2] The applicant says paragraph 34(1)(f) does not apply to her at all.\n"
    a = plain.index("paragraph 34")
    r = dict(row, start=a, end=a + len("paragraph 34(1)(f)"))
    got = law_wording.wording_law(r, [r] + rows[1:], plain, index)
    assert got.law is None and got.candidate is None


def test_index_round_trip_and_offline_script(index, tmp_path):
    import scripts.research.ingest_v2_laws_wording_offline as script

    path = tmp_path / "idx.npz"
    index.save(path)
    again = law_wording.WordingIndex.load(path, index.root)
    row, rows, text = _decision(index)
    assert law_wording.wording_law(row, rows, text, again).law == "acts/I-2.5"
    for i, r in enumerate(rows):
        r.update(decision_id=7, court="FC", instrument_key=None, normalized=None)
    rf, tf = tmp_path / "rows.jsonl.gz", tmp_path / "texts.jsonl"
    with gzip.open(rf, "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    tf.write_text(json.dumps({"decision_id": 7, "text": text}) + "\n", encoding="utf-8")
    picks, counts = script.run([str(rf)], str(tf), again, ("FC",))
    assert [(r["provision"], law) for r, law in picks] == [("34(1)(f)", "acts/I-2.5")] and counts["given_a_law"] == 1
    assert script.run([str(rf)], str(tf), again, ("SCC",))[0] == []  # only the courts asked for
    tf.write_text(json.dumps({"decision_id": 7, "text": "x" + text}) + "\n", encoding="utf-8")
    assert script.run([str(rf)], str(tf), again, ("FC",))[1]["offset_mismatch"] == 1  # shifted text: never guess


def test_french_la_section_is_a_division_not_a_section():
    f = law_wording._points_elsewhere
    assert f("section 2", "a demandé un permis de travail conformément à la ", "; b) il quittera le Canada")
    assert not f("section 2", "pursuant to ", " and the officer")
    assert not f("article 2", "conformément à l’", "; b)")


def test_every_result_carries_its_courts_evidence_line():
    assert "W3" in law_wording.status_for("FC") and "1 wrong law in 117 rows read" in law_wording.status_for("FC")
    assert "W5" in law_wording.status_for("FCA") and "0 wrong law in 120 rows read" in law_wording.status_for("FCA")
    assert law_wording.COURTS == ("FC", "FCA")
    for court in ("SCC", None):
        assert law_wording.status_for(court).startswith("NOT BLIND-READ")
