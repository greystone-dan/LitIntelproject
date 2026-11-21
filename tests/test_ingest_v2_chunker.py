"""Known-answer tests for chunker v2 (backend/ingest_v2). Each text is a short excerpt shaped like a real decision
in which the old chunker went wrong; the decision it comes from is named in the test."""

from backend.ingest_v2 import check_result, chunk_decision


def _numbers(text, court="FC"):
    result = chunk_decision(text, court)
    return result, [p.number for p in result.paragraphs]


def _para(result, text, number):
    para = next(p for p in result.paragraphs if p.number == number)
    return text[para.start : para.end]


def _headings(result):
    return [h.text for h in result.headings]


FC_HEADER = (
    "Smith v. Canada (Citizenship and Immigration)\nDecision Content\nDate: 20220101\nDocket: IMM-1-21\n"
    "Citation: 2022 FC 1\nBETWEEN:\nJOHN SMITH\nApplicant\nand\nTHE MINISTER OF CITIZENSHIP AND IMMIGRATION\n"
    "Respondent\nJUDGMENT AND REASONS\n"
)
FC_FOOTER = (
    "JUDGMENT in IMM-1-21\nTHIS COURT’S JUDGMENT is that the application is dismissed.\n“A. Judge”\nJudge\n"
    "FEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET:\nIMM-1-21\nCounsel Name\nFOR THE APPLICANT\n"
)


def test_quoted_number_does_not_steal_the_real_paragraph():
    # 2022 FC 1640: a quoted "[33]" sat inside paragraph 32; the real [33] came after the heading "VI. Analysis".
    text = (
        FC_HEADER
        + "I. Overview\n[1] This is an application.\n[2] A reviewing court considers the decision as a whole:\n"
        + "[3] Under reasonableness review, the burden is on the party challenging the decision.\n[Emphasis added]\n"
        + "VI. Analysis\n[3] The parties agree on the two-prong test.\n[4] The Applicants submit the RAD erred.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3, 4]
    assert _para(result, text, 3).startswith("[3] The parties agree")
    assert "Under reasonableness review" in _para(result, text, 2)
    assert _para(result, text, 2).endswith("[Emphasis added]")
    assert _headings(result) == ["I. Overview", "VI. Analysis"]
    assert check_result(text, result)["status"] in {"passed", "flagged"}


def test_heading_glued_to_number_on_same_line():
    # 2016 FC 392 / 2025 FC 833: "...royalties? [143] In the Royalties Motion" lost paragraph 143.
    text = (
        FC_HEADER
        + "[1] First paragraph.\n[2] Second paragraph.\n"
        + "B. Should questions be certified for appeal? [3] In written submissions the applicant proposed two questions.\n"
        + "[4] Last paragraph.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3, 4]
    assert _para(result, text, 3).startswith("[3] In written submissions")
    assert "B. Should questions be certified for appeal?" in _headings(result)
    assert _para(result, text, 2) == "[2] Second paragraph."


def test_glued_heading_wins_over_earlier_quoted_number():
    # 2017 FC 494: a quoted "[21]" started a line under a sentence ending ":", the real [21] was glued to a heading.
    text = (
        FC_HEADER
        + "[1] One.\n[2] Justice Snider conducted the following analysis:\n"
        + "[3] In Al Yamani the Court held something.\n"
        + "B. Should questions be certified? [3] In written submissions made after the hearing, the applicant asked.\n"
        + "[4] Four.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3, 4]
    assert _para(result, text, 3).startswith("[3] In written submissions")
    assert "In Al Yamani" in _para(result, text, 2)


def test_signature_and_translation_are_not_in_the_last_paragraph():
    # 2020 FC 989: the judge's signature and "Certified true translation" were stored inside paragraph 26.
    text = (
        FC_HEADER
        + "[1] One.\n[2] The respondent is awarded $7,500 in costs.\n“Peter G. Pamel”\nJudge\n"
        + "Certified true translation\nJohanna Kratz\nFEDERAL COURT\nSOLICITORS OF RECORD\nDOCKET:\nT-412-19\n"
    )
    result, _ = _numbers(text)
    assert _para(result, text, 2) == "[2] The respondent is awarded $7,500 in costs."
    kinds = [p.kind for p in result.parts]
    assert kinds[:2] == ["front_matter", "reasons"]
    assert "signature" in kinds and kinds[-1] == "back_matter"
    report = check_result(text, result)
    assert report["status"] == "passed"  # a short judgment is reported, not flagged
    assert any(f["code"] == "few_paragraphs" for f in report["flags"])


def test_names_of_style_of_cause_are_not_headings():
    # 2005 FC 1698: "PATRICK EASON" and "Respondent" above the title were read as headings.
    text = (
        FC_HEADER.replace("JUDGMENT AND REASONS", "REASONS FOR ORDER AND ORDER")
        + "[1] One.\n[2] Two.\n[3] Three.\n"
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3]
    assert _headings(result) == []
    assert result.parts[1].title == "REASONS FOR ORDER AND ORDER"


def test_issue_list_inside_paragraph_is_not_headings():
    # 2002 FCA 107 / 2005 FC 1698: numbered items under "...as follows:" were stored as headings.
    text = (
        FC_HEADER
        + "[1] One.\n[2] The test for an extension is as follows:\n"
        + "1. There was a continuing intention to pursue the application;\n2. The matter has some merit;\n"
        + "3. There is a reasonable explanation for the delay; and\n"
        + "4. There is no prejudice to the other party in allowing the extension.\n"
        + "II. Analysis\n[3] Three.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3]
    assert _headings(result) == ["II. Analysis"]
    assert _para(result, text, 2).endswith("allowing the extension.")


SCC_HEADER = (
    "R. v. Example\nCollection\nSupreme Court Judgments\nNeutral citation\n2019 SCC 30\nDecision Content\n"
    "Respondents\n1 William Morgan Drive, Toronto, Ontario,\n2 Kelvin Avenue, Toronto, Ontario,\n"
    "3 Main Street, Toronto, Ontario,\n4 Bay Street, Toronto, Ontario,\n"
    "Counsel Name, for the appellant.\n"
)


def test_addresses_in_headnote_are_not_paragraphs():
    # 2019 SCC 30: street addresses in the front matter were read as paragraphs 1, 324 and 777.
    text = (
        SCC_HEADER
        + "The judgment of the Court was delivered orally by\n"
        + "[1] Brown J. — We agree with the dissenting judge.\n[2] The appeal is allowed, with costs throughout.\n"
        + "Appeal allowed with costs.\nSolicitors for the appellant: Firm LLP, Toronto.\n"
    )
    result, numbers = _numbers(text, "SCC")
    assert numbers == [1, 2]
    assert result.parts[0].kind == "front_matter"
    assert "William Morgan Drive" in text[result.parts[0].start : result.parts[0].end]
    assert [p.kind for p in result.parts][-1] == "back_matter"


def test_scc_opinions_headings_and_transcript():
    # 2012 SCC 5: headings restart in the dissent; a court transcript (Q./A.) was stored as a heading;
    # two headings were glued into one row.
    text = (
        SCC_HEADER
        + "The judgment of McLachlin C.J. and Deschamps J. was delivered by\n"
        + "[1] The Chief Justice — Sexual assault is an evil.\nI. Factual Background\n[2] K.B. is a young woman.\n"
        + "II. Legal Analysis\nA. Testimonial Competence: A Threshold Requirement\n[3] The trial judge said:\n"
        + "Q. How old are you now?\nA. I’m 22, you know that.\nQ. When’s your birthday?\nA. I don’t know.\n"
        + "[4] That exchange shows the problem.\n"
        + "The reasons of Binnie, LeBel and Fish JJ. were delivered by\n"
        + "[5] Binnie J. (dissenting) — I do not agree.\nI. Judicial History\n[6] The trial judge excluded the evidence.\n"
        + "Appeal allowed.\nSolicitors for the appellant: Attorney General.\n"
    )
    result, numbers = _numbers(text, "SCC")
    assert numbers == [1, 2, 3, 4, 5, 6]
    reasons = [p for p in result.parts if p.kind == "reasons"]
    assert len(reasons) == 2
    heads = {h.text: h for h in result.headings}
    assert set(heads) == {
        "I. Factual Background",
        "II. Legal Analysis",
        "A. Testimonial Competence: A Threshold Requirement",
        "I. Judicial History",
    }
    assert heads["A. Testimonial Competence: A Threshold Requirement"].level == 2
    assert (
        result.headings[
            heads["A. Testimonial Competence: A Threshold Requirement"].parent_index
        ].text
        == "II. Legal Analysis"
    )
    assert heads["I. Judicial History"].part_index == reasons[1].index
    assert "A. I don’t know." in _para(result, text, 3)
    para4 = next(p for p in result.paragraphs if p.number == 4)
    assert result.headings[para4.heading_index].text.startswith("A. Testimonial")


def test_fca_concurring_reasons_restart_numbering_and_signature_part():
    # 2020 FCA 82: "D. G. Near J.A." was stored as a heading; the appendix and counsel list formed one 40k row.
    text = (
        "Bank v. Canada\nDecision Content\nCORAM:\nWEBB J.A.\nBETWEEN:\nBANK\nAppellant\nand\nHER MAJESTY\n"
        "Respondent\nREASONS FOR JUDGMENT\nWEBB J.A.\nI. Background\n[1] This is an appeal.\n"
        '[2] I would dismiss this appeal with costs.\n"Wyman W. Webb"\nJ.A.\n“I agree\nD. G. Near J.A.”\n'
        "STRATAS J.A. (Concurring reasons)\n[1] I agree with my colleague.\n[2] I add a few words.\n“David Stratas”\nJ.A.\n"
        "APPENDIX\nRelevant Provisions of the Income Tax Act\n39 (1) For the purposes of this Act,\n"
        "FEDERAL COURT OF APPEAL\nNAMES OF COUNSEL AND SOLICITORS OF RECORD\nDOCKET:\nA-1-19\n"
    )
    result, numbers = _numbers(text, "FCA")
    assert numbers == [1, 2, 1, 2]
    kinds = [p.kind for p in result.parts]
    assert kinds == [
        "front_matter",
        "reasons",
        "signature",
        "reasons",
        "signature",
        "appendix",
        "back_matter",
    ]
    assert _headings(result) == ["I. Background"]
    assert _para(result, text, 2) == "[2] I would dismiss this appeal with costs."
    assert check_result(text, result)["status"] == "passed"


def test_old_scc_bare_numbers_after_title_only():
    # Older SCC decisions number paragraphs "1 Gonthier J. -- ..." without brackets.
    text = (
        "R. v. S.G.F.\nDecision Content\nS.G.F. Appellant\nv.\nHer Majesty The Queen Respondent\n"
        "2 Criminal law -- Evidence.\nThe judgment of the Court was delivered orally by\n"
        "1 Gonthier J. -- This appeal comes to us as of right. The appeal is accordingly dismissed.\n"
        "Judgment accordingly.\nSolicitor for the appellant: Michael Klein, Vancouver.\n"
    )
    result, numbers = _numbers(text, "SCC")
    assert numbers == [1]
    assert result.numbering == "bare"
    assert check_result(text, result)["status"] == "passed"


def test_every_piece_is_word_for_word_and_reasons_fully_covered():
    text = (
        FC_HEADER
        + "I. Overview\n[1] One.\nA. Facts\n[2] Two.\n(a) a list item;\n(b) another.\n[3] Three.\n"
        + FC_FOOTER
    )
    result = chunk_decision(text, "FC")
    report = check_result(text, result)
    assert report["status"] == "passed", report["flags"]
    for item in result.paragraphs + result.headings:
        piece = text[item.start : item.end]
        assert piece and piece == piece.strip()
    assert [p.number for p in result.paragraphs] == [1, 2, 3]
    assert _headings(result) == ["I. Overview", "A. Facts"]


def test_unnumbered_decision_is_flagged_not_dropped():
    text = "Decision Content\nORDER AND REASONS\nThe motion is dismissed.\nThe applicant has not shown harm.\n"
    result = chunk_decision(text, "FC")
    report = check_result(text, result)
    assert result.numbering == "none"
    assert [p.kind for p in result.paragraphs] == ["unnumbered", "unnumbered"]
    assert report["status"] == "flagged"


def test_empty_text():
    result = chunk_decision("", "FC")
    assert result.parts == [] and result.paragraphs == []


def test_compare_with_stored_rows_sorts_each_paragraph():
    import importlib.util
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_compare_stored.py"
    )
    spec = importlib.util.spec_from_file_location("ingest_v2_compare_stored", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    stored = module.stored_paragraphs(
        [
            {
                "chunk_index": "0",
                "chunk_label": "heading",
                "paragraph_start": "",
                "text": "I. Overview",
            },
            {
                "chunk_index": "1",
                "chunk_label": "1",
                "paragraph_start": "1",
                "text": "[1] One.\nII. Facts",
            },
            {
                "chunk_index": "2",
                "chunk_label": "2",
                "paragraph_start": "2",
                "text": "[2]  Two.",
            },
            {
                "chunk_index": "3",
                "chunk_label": "3",
                "paragraph_start": "3",
                "text": "[3] Three.",
            },
        ]
    )
    new = {1: "[1] One.", 2: "[2] Two.", 3: "[3] Three. And more.", 4: "[4] Four."}
    counts = module.compare(stored, new)
    assert counts == {"new_shorter": 1, "same": 1, "new_longer": 1, "only_new": 1}


def test_independent_measures_parts_tiling():
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace as P

    path = Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_measures.py"
    spec = importlib.util.spec_from_file_location("ingest_v2_measures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text = "abc\n\ndef"
    assert module.parts_tile_text(text, [P(start=0, end=3), P(start=5, end=8)]) == 1
    assert module.parts_tile_text(text, [P(start=0, end=3), P(start=6, end=8)]) == 0
    assert module.parts_tile_text(text, [P(start=0, end=6), P(start=5, end=8)]) == 0
    assert module.end_line_kind("Johanne Gauthier J.A.”") == "end"
