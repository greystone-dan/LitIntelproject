from hashlib import sha256
from types import SimpleNamespace

import pytest

from scripts.chunk_cases import (
    _mapped_paragraph_number,
    build_case_chunk_layers,
    build_case_chunks,
    chunk_pending_cases,
    split_text,
)


class ScalarRows:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, batches):
        self.batches = iter(batches)
        self.added = []
        self.commits = 0

    def scalars(self, statement):
        return ScalarRows(next(self.batches))

    def add_all(self, rows):
        self.added.extend(rows)

    def commit(self):
        self.commits += 1


def test_split_text_uses_expected_overlap():
    chunks = split_text("abcdefghij", chunk_chars=6, overlap_chars=2)

    assert chunks == ["abcdef", "efghij"]


def test_split_text_rejects_nonadvancing_overlap():
    with pytest.raises(ValueError, match="overlap_chars"):
        split_text("text", chunk_chars=4, overlap_chars=4)


def test_build_case_chunks_falls_back_to_summary_and_hashes_text():
    case = SimpleNamespace(id=12, full_text="  ", summary="summary text")

    rows = build_case_chunks(case)

    assert len(rows) == 1
    assert rows[0].case_id == 12
    assert rows[0].chunk_set == "paragraph"
    assert rows[0].chunk_index == 0
    assert rows[0].text == "summary text"
    assert rows[0].text_hash == sha256(b"summary text").hexdigest()
    assert rows[0].token_estimate == 3
    assert rows[0].chunk_label == "document"


def test_build_case_chunk_layers_creates_full_section_and_paragraph_rows():
    case = SimpleNamespace(
        id=13,
        full_text="OVERVIEW\n[1] First paragraph.\n[2] Second paragraph.",
        summary=None,
    )

    rows = build_case_chunk_layers(case)

    assert [row.chunk_set for row in rows] == ["full_case", "section", "paragraph", "paragraph", "paragraph"]
    assert rows[0].chunk_label == "Full case"
    assert rows[0].text == case.full_text
    assert rows[1].chunk_label == "Overview"
    assert [row.chunk_label for row in rows[2:]] == ["heading", "1", "2"]
    assert rows[2].text == "OVERVIEW"
    assert rows[2].paragraph_start is None


def test_build_case_chunk_layers_uses_confident_html_headings():
    case = SimpleNamespace(
        id=14,
        full_text="Title\nI. BACKGROUND\n[1] First paragraph.\nII. ANALYSIS\n[2] Second paragraph.",
        summary=None,
        source_html="<article><h1>I. BACKGROUND</h1><p>[1] First paragraph.</p><h1>II. ANALYSIS</h1><p>[2] Second paragraph.</p></article>",
    )

    rows = build_case_chunk_layers(case)

    assert [row.chunk_label for row in rows if row.chunk_set == "section"] == ["Intro Metadata", "Background", "Analysis"]
    assert [row.chunk_label for row in rows if row.chunk_set == "paragraph"] == ["heading", "1", "heading", "2"]
    assert all(row.text in case.full_text for row in rows)


def test_mapped_paragraph_numbers_ignore_false_and_repeated_markers():
    numbers = [
        _mapped_paragraph_number("[2019] Reporter citation", None),
        _mapped_paragraph_number("[1] First paragraph", None),
        _mapped_paragraph_number("[2] Second paragraph", 1),
        _mapped_paragraph_number("[2] Repeated mapped block", 2),
        _mapped_paragraph_number("[5] Fifth paragraph", 2),
    ]

    assert numbers == [None, 1, 2, None, 5]


def test_scc_text_fallback_handles_old_numbered_paragraphs_and_roman_sections():
    case = SimpleNamespace(
        id=15,
        court="SCC",
        full_text=(
            "Decision title\n2002 SCC 1\n"
            "I. Background\n1 The Court considered the appeal.\n"
            "II. Analysis\n2 The application was dismissed.\n"
            "APPEARANCES:\nCounsel"
        ),
        summary=None,
        source_html=None,
    )

    rows = build_case_chunk_layers(case)

    sections = [row for row in rows if row.chunk_set == "section"]
    paragraphs = [row for row in rows if row.chunk_set == "paragraph"]
    assert [row.chunk_label for row in sections] == ["Intro Metadata", "Background", "Analysis"]
    assert [row.chunk_label for row in paragraphs] == ["intro", "1", "2", "tail"]
    assert all(row.text in case.full_text for row in rows)
    assert all(row.chunk_label != "2002" for row in paragraphs)


def test_scc_text_fallback_handles_bracketed_modern_paragraphs():
    case = SimpleNamespace(
        id=16,
        court="SCC",
        full_text="Metadata\nII. Reasons\n[1] First reason.\n[2] Second reason.",
        summary=None,
        source_html=None,
    )

    paragraphs = [row for row in build_case_chunk_layers(case) if row.chunk_set == "paragraph"]

    assert [row.chunk_label for row in paragraphs] == ["intro", "1", "2"]
    assert [row.paragraph_start for row in paragraphs] == [0, 1, 2]


def test_scc_text_fallback_uses_body_lines_for_older_unnumbered_decisions():
    case = SimpleNamespace(
        id=17,
        court="SCC",
        full_text=(
            "Metadata\nCases Cited\nR v Example\n"
            "//The Court//\nThe following is the judgment delivered by\n"
            "The appeal is allowed.\nThe matter is remitted.\n"
            "Solicitor for the respondent: Justice Canada."
        ),
        summary=None,
        source_html=None,
    )

    paragraphs = [row for row in build_case_chunk_layers(case) if row.chunk_set == "paragraph"]

    assert [row.chunk_label for row in paragraphs] == ["body-1", "body-2", "body-3", "body-4", "tail"]
    assert paragraphs[0].text == "//The Court//"
    assert paragraphs[-2].text == "The matter is remitted."
    assert paragraphs[-1].text.startswith("Solicitor for")


def test_build_case_chunks_separates_main_headings_from_paragraphs():
    case = SimpleNamespace(
        id=20,
        full_text="Header line\nOVERVIEW\n[1] First paragraph.\n[2] Second paragraph.\nCONCLUSION\nDone.",
        summary=None,
    )

    rows = build_case_chunks(case)

    assert [row.chunk_set for row in rows] == ["paragraph"] * 6
    assert [row.chunk_label for row in rows] == ["intro", "heading", "1", "2", "heading", "tail"]
    assert rows[1].text == "OVERVIEW"
    assert rows[1].paragraph_start is None
    assert rows[2].paragraph_start == 1
    assert rows[3].paragraph_end == 2
    assert rows[4].text == "CONCLUSION"
    assert rows[5].text == "Done."


def test_build_case_chunks_separates_heading_between_numbered_paragraphs():
    case = SimpleNamespace(
        id=23,
        full_text="[1] First decision paragraph.\nANALYSIS\n[2] Second decision paragraph.",
        summary=None,
    )

    rows = build_case_chunks(case)

    assert [row.chunk_label for row in rows] == ["1", "heading", "2"]
    assert rows[0].text == "[1] First decision paragraph."
    assert rows[1].text == "ANALYSIS"
    assert rows[2].text == "[2] Second decision paragraph."


def test_build_case_chunks_paragraph_pass_has_intro_numbered_and_tail_chunks():
    case = SimpleNamespace(
        id=21,
        full_text=(
            "Header material before numbered reasons\n"
            "[1] First decision paragraph.\n"
            "[2] Second decision paragraph.\n"
            "APPEARANCES:\n"
            "Counsel names in footer."
        ),
        summary=None,
    )

    rows = build_case_chunks(case)

    assert [row.chunk_label for row in rows] == ["intro", "1", "2", "tail"]
    assert rows[0].text == "Header material before numbered reasons"
    assert rows[1].paragraph_start == 1
    assert rows[2].paragraph_end == 2
    assert rows[3].text.startswith("APPEARANCES:")


def test_build_case_chunks_does_not_treat_reporter_year_as_paragraph_marker():
    case = SimpleNamespace(
        id=22,
        full_text=(
            "Header material\n"
            "[1] The governing authority is Thomson v. Thomson, [1994] 3 S.C.R. 551.\n"
            "[2] The analysis follows that authority."
        ),
        summary=None,
    )

    rows = build_case_chunks(case)

    assert [row.chunk_label for row in rows] == ["intro", "1", "2"]
    assert rows[1].text == "[1] The governing authority is Thomson v. Thomson, [1994] 3 S.C.R. 551."


def test_chunk_pending_cases_commits_each_case_batch():
    cases = [
        SimpleNamespace(id=4, full_text="case four", summary=None),
        SimpleNamespace(id=9, full_text="case nine", summary=None),
    ]
    db = FakeSession([cases, []])

    cases_chunked, chunks_created = chunk_pending_cases(db, batch_size=2)

    assert cases_chunked == 2
    assert chunks_created == 6
    assert [row.case_id for row in db.added] == [4, 4, 4, 9, 9, 9]
    assert db.commits == 1

def test_reader_paragraph_rows_give_same_line_heading_paragraph_its_own_row():
    case = SimpleNamespace(
        id=23,
        full_text=(
            "Header material\n"
            "[1] First paragraph.\n"
            "[2] Second paragraph.\n"
            "II. Facts [3] The applicant arrived in 2015.\n"
            "[4] Fourth paragraph.\n"
            "[5] Fifth paragraph."
        ),
        summary=None,
    )

    rows = build_case_chunks(case)
    labels = [row.chunk_label for row in rows]

    assert labels.count("3") == 1
    assert [label for label in labels if label.isdigit()] == ["1", "2", "3", "4", "5"]
    row3 = next(row for row in rows if row.chunk_label == "3")
    assert row3.text.startswith("[3] The applicant arrived")
    assert "[3]" not in next(row for row in rows if row.chunk_label == "2").text


def test_reader_paragraph_rows_keep_quoted_numbered_paragraph_in_previous_row():
    case = SimpleNamespace(
        id=24,
        full_text=(
            "Header\n"
            "[1] The statute says:\n"
            "[17] Quoted provision text from the statute.\n"
            "[2] The analysis follows.\n"
            "[3] The application is dismissed."
        ),
        summary=None,
    )

    rows = build_case_chunks(case)
    numbered = [row.chunk_label for row in rows if row.chunk_label.isdigit()]

    assert numbered == ["1", "2", "3"]
    assert "[17] Quoted provision" in next(row for row in rows if row.chunk_label == "1").text


def test_reader_paragraph_rows_ignore_reporter_citations_in_scc_text():
    case = SimpleNamespace(
        id=25,
        full_text=(
            "Cited: [2010] 3 S.C.R. 100\n"
            "[1] The Court considers Smith v. Jones, [2005] 2 S.C.R. 45.\n"
            "[2] The appeal is allowed.\n"
            "[3] Costs follow the event."
        ),
        summary=None,
    )

    rows = build_case_chunks(case)

    assert [row.chunk_label for row in rows if row.chunk_label.isdigit()] == ["1", "2", "3"]
    assert rows[0].chunk_label == "intro"


def test_fewer_than_three_reader_paragraphs_falls_back_to_old_builder():
    case = SimpleNamespace(id=26, full_text="Plain unnumbered reasons.\n\nSecond block of text.", summary=None)

    rows = build_case_chunks(case)

    assert rows
    assert not any(row.chunk_label == "intro" for row in rows)


def test_reader_layout_splits_first_heading_off_the_intro():
    from scripts.chunk_cases import reader_paragraph_layout

    text = (
        "Smith v. Canada\nDate: 20170203\nBETWEEN:\nJOHN SMITH\nApplicant\nand\nTHE MINISTER\nRespondent\n"
        "JUDGMENT AND REASONS\nI. Overview\n[1] First paragraph.\n[2] Second paragraph.\n"
        "II. Analysis\n[3] Third paragraph.\n"
    )

    layout = reader_paragraph_layout(text)

    assert [entry["kind"] for entry in layout] == ["intro", "heading", "paragraph", "paragraph", "heading", "paragraph"]
    assert text[layout[0]["start"] : layout[0]["end"]].rstrip().endswith("JUDGMENT AND REASONS")
    assert text[layout[1]["start"] : layout[1]["end"]] == "I. Overview"
    assert layout[2]["num"] == 1


def test_reader_layout_moves_trailing_subheadings_and_the_order_text_out_of_paragraphs():
    from scripts.chunk_cases import reader_paragraph_layout

    text = (
        "Smith v. Canada\nJUDGMENT AND REASONS\nI. Overview\n[1] First paragraph.\n"
        "[2] Second paragraph, a statute list follows:\nException\nRestriction\nand more text.\n[3] Third paragraph.\n"
        "Issue Estoppel\n[4] Fourth paragraph.\n[5] Fifth paragraph.\nJUDGMENT\nTHIS COURT’S JUDGMENT is that the application is dismissed.\n"
    )

    layout = reader_paragraph_layout(text)
    pieces = [(entry["kind"], text[entry["start"] : entry["end"]].strip()) for entry in layout]

    assert ("heading", "Issue Estoppel") in pieces
    third = next(piece for piece in pieces if piece[1].startswith("[3]"))
    assert third[1] == "[3] Third paragraph."
    second = next(piece for piece in pieces if piece[1].startswith("[2]"))
    assert "Exception\nRestriction" in second[1]
    assert pieces[-2:] == [("heading", "JUDGMENT"), ("tail", "THIS COURT’S JUDGMENT is that the application is dismissed.")]


def test_reader_layout_splits_labelled_headings_but_not_transcript_answers():
    from scripts.chunk_cases import reader_paragraph_layout

    text = (
        "Smith v. Canada\nJUDGMENT AND REASONS\n[1] First paragraph.\n"
        "[2] Second paragraph.\nB. Court of Appeal, 2015 ABCA 85 — Slatter J.A.\n"
        "[3] Third paragraph quoting a transcript:\nQ. Did you test them?\nA. Yes.\nA. We had not tested any of them.\n"
        "[4] Fourth paragraph.\n[5] Fifth paragraph.\n"
    )

    pieces = [(entry["kind"], text[entry["start"] : entry["end"]].strip()) for entry in reader_paragraph_layout(text)]

    assert ("heading", "B. Court of Appeal, 2015 ABCA 85 — Slatter J.A.") in pieces
    assert ("heading", "A. We had not tested any of them.") not in pieces


def test_reader_layout_keeps_a_quoted_paragraph_number_inside_the_real_paragraph():
    from scripts.chunk_cases import reader_paragraph_layout

    text = (
        "Smith v. Canada\nJUDGMENT AND REASONS\n[1] One.\n[2] Two.\n[3] Justice Pelletier explained:\n"
        "[5] To defer means to put over to another time.\n[4] I agree with that explanation.\n[5] Five.\n[6] Six.\n"
    )

    numbers = [entry["num"] for entry in reader_paragraph_layout(text) if entry["kind"] == "paragraph"]

    assert numbers == [1, 2, 3, 4, 5, 6]


def test_scoped_rebuild_needs_replace_existing_and_dry_run_never_writes(monkeypatch):
    import pytest

    from scripts import chunk_cases

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def scalars(self, *a, **k):
            return type("R", (), {"all": lambda self: []})()

        def scalar(self, *a, **k):
            return 0

    monkeypatch.setattr(chunk_cases, "SessionLocal", FakeSession)
    monkeypatch.setattr(chunk_cases, "rebuild_case_chunks", lambda *a, **k: pytest.fail("dry run or missing flag must not rebuild"))

    monkeypatch.setattr("sys.argv", ["chunk_cases.py", "--case-id", "5"])
    with pytest.raises(SystemExit) as stop:
        chunk_cases.main()
    assert "--replace-existing" in str(stop.value)

    monkeypatch.setattr("sys.argv", ["chunk_cases.py", "--case-id", "5", "--replace-existing", "--dry-run"])
    chunk_cases.main()

    # A preview needs no other flag.
    monkeypatch.setattr("sys.argv", ["chunk_cases.py", "--case-id", "5", "--dry-run"])
    chunk_cases.main()
