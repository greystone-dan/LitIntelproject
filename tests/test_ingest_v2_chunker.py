"""Known-answer tests for chunker v2 (backend/ingest_v2). Each text is a short excerpt shaped like a real decision
in which the old chunker went wrong; the decision it comes from is named in the test."""

from backend.ingest_v2 import check_result, chunk_decision
from backend.ingest_v2.chunker import heading_shape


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


OLD_SCR_HEADER = (
    "Russell v. Russell\nCollection\nSupreme Court Judgments\nReport\n(1918) 57 SCR 1\nDecision Content\n"
    "Held: the caveat was good. Per Idington J.—The Act governs the caveat in this case.\n"
    "APPEAL from a decision of the Appellate Division reversing the judgment of the trial judge[1].\n"
    "R. B. Bennett K.C. for the appellant.\nJ. D. Matheson for the respondent.\n"
)
OLD_BODY = " ".join(
    ["The facts of the matter are not in dispute between the parties."] * 30
)


def test_old_scc_footnotes_are_not_paragraphs_and_each_judge_opens_reasons():
    # (1918) 57 SCR 1 and [1974] SCR 1144: no paragraph numbers; the footnotes "[1] ..." at the end were read as
    # paragraphs 1 and 2, leaving the whole decision in the front matter. Each judge's reasons open with
    # "NAME J.—" running into the text; the headnote's "Per Idington J.—" is not reasons.
    text = (
        OLD_SCR_HEADER
        + "THE CHIEF JUSTICE:—I would allow the appeal. "
        + OLD_BODY
        + "\nI would allow the appeal.\nDAVIES J. (dissenting):—The single question is the caveat. "
        + OLD_BODY
        + "\n[Page 3]\nIDINGTON J.—The Alberta Legislature passed an Act. "
        + OLD_BODY
        + " and so it"
        + "\n[Page 4]\ncontinues on the next page.\nAppeal allowed with costs.\n"
        + "Solicitors for the appellant: Bennett & Co.\n[1] (1917) 12 Alta. L.R. 1.\n[2] [1916] 2 A.C. 1.\n"
    )
    result = chunk_decision(text, "SCC")
    report = check_result(text, result)
    assert result.numbering == "none"
    reasons = [p for p in result.parts if p.kind == "reasons"]
    assert [p.title for p in reasons] == [
        "THE CHIEF JUSTICE:—",
        "DAVIES J. (dissenting):—",
        "IDINGTON J.—",
    ]
    assert "Per Idington" in text[result.parts[0].start : result.parts[0].end]
    assert not {"reasons_text_lost", "reasons_small"} & {
        f["code"] for f in report["flags"]
    }, report["flags"]
    # The page marker in mid-sentence stays inside the paragraph it interrupts.
    joined = [
        text[p.start : p.end]
        for p in result.paragraphs
        if "[Page 4]" in text[p.start : p.end]
    ]
    assert joined and joined[0].endswith("continues on the next page.")


def test_old_scc_numbered_sections_are_not_paragraphs():
    # [1993] 1 SCR 554: "1. The Standard of Review" opens a section in an unnumbered decision; each judge numbers
    # sections from 1 again, which failed as duplicate paragraph numbers.
    section = " ".join(
        ["The tribunal applied the wrong test to the complaint before it."] * 80
    )
    text = (
        OLD_SCR_HEADER.replace("(1918) 57 SCR 1", "[1993] 1 SCR 554")
        + "The judgment of the Court was delivered by\nLAMER C.J.—\n1. The Standard of Review\n"
        + section
        + "\n2. Family Status\n"
        + section
        + "\nThe following are the reasons delivered by\nL'HEUREUX-DUBÉ J. (dissenting)—\n1. The Standard of Review\n"
        + section
        + "\n2. Purpose of the Act\n"
        + section
        + "\nAppeal dismissed.\n"
    )
    result = chunk_decision(text, "SCC")
    report = check_result(text, result)
    assert report["status"] != "failed", report["flags"]
    assert result.numbering == "none"
    assert sum(1 for p in result.parts if p.kind == "reasons") == 2
    assert "1. The Standard of Review" in [h.text for h in result.headings]


def test_headnote_paragraph_references_do_not_hide_the_real_numbering():
    # 2006 SCC 33: the headnote line "[1] [14] [17] [26] [34]" was read as paragraph 1, so the bare numbering of
    # the reasons ("1 These appeals ...") was never used.
    body = "\n".join(
        f"{n} Paragraph {n} of the reasons sets out the analysis." for n in range(1, 8)
    )
    text = (
        SCC_HEADER.replace("1 William", "One William")
        .replace("2 Kelvin", "Two Kelvin")
        .replace("3 Main", "Three Main")
        .replace("4 Bay", "Four Bay")
        + "[1] [14] [17] [26] [34]\nThe judge must weigh the evidence.\n"
        + "The judgment of the Court was delivered by\nThe Chief Justice —\n"
        + body
        + "\nAppeals dismissed.\n"
    )
    result, numbers = _numbers(text, "SCC")
    assert numbers == list(range(1, 8))


def test_heading_after_an_issue_list_is_not_left_in_the_paragraph():
    # 2019 FC 734: "D. Was it ...?" ends a list of issues and "VI. Standard of Review" follows. A single "D" was read
    # as a roman numeral (500), so the heading was taken for the next list item and stayed in paragraph 2.
    text = (
        FC_HEADER
        + "[1] The applicant seeks judicial review of the decision.\n"
        + "[2] The issues are as follows.\n"
        + "C. Was the Panel’s refusal to consider provincial rebates unreasonable?\n"
        + "D. Was it unreasonable for the Panel to order past excess revenues to be forfeited based on the HIPC test as set out in the guidelines "
        + "after conceding there was insufficient evidence on which to establish any liability based on that test?\n"
        + "VI. Standard of Review\n"
        + "[3] The standard of review is reasonableness.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3]
    assert "VI. Standard of Review" in _headings(result)
    assert not _para(result, text, 2).endswith("Standard of Review")


def test_heading_after_a_table_of_contents_is_not_left_in_the_paragraph():
    # 2006 FCA 233: a table of contents ending "V. Conclusion [100]" is followed by the heading "I. FACTS".
    text = (
        FC_HEADER
        + "[1] The appeal concerns the Tribunal’s decision.\n"
        + "[2] These reasons are organised as follows:\n"
        + "IV. Did the Tribunal err in law? [60]\n"
        + "V. Conclusion [100]\n"
        + "I. FACTS\n"
        + "[3] The respondent is a company based in Hamilton.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text, "FCA")
    assert numbers == [1, 2, 3]
    assert "I. FACTS" in _headings(result)


def test_long_lettered_heading_glued_to_the_paragraph_number():
    # 2025 FC 562: "C. The RAD did not err ... Criminal Code [21] Paragraph 380(1)(a) ..." sits on one line, the
    # heading is 39 words, and a quoted "[21]" starts a line further on.
    heading = (
        "C. The RAD did not err by finding that the Applicant likely received more than five thousand dollars in "
        "services while living under the assumed identity of Asha, equivalent to a crime under subsection 380(1) "
        "of the Criminal Code"
    )
    text = (
        FC_HEADER
        + "[1] The applicant seeks judicial review.\n"
        + "[2] I therefore conclude that the error is not dispositive of the application.\n"
        + heading
        + " [3] Paragraph 380(1)(a) of the Criminal Code states that everyone who defrauds the public is guilty.\n"
        + "[4] The applicant submits the RAD erred, quoting another decision:\n"
        + "[3] Applying the reasoning in that case, the section provides shelter.\n"
        + "[5] I disagree.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers[:3] == [1, 2, 3]
    assert heading in _headings(result)
    report = check_result(text, result)
    assert "long_heading" not in [f["code"] for f in report["flags"]]


def test_list_items_ending_a_paragraph_are_not_flagged_and_a_jump_is_a_heading():
    # 2016 FC 1141: the issue list "A. ... B. The decision under review is unreasonable." ends paragraph 2 and was
    # flagged as a stuck heading. 2010 FC 1099: "A. Do the Defendants ...?" then "V. Analysis: the Trade-marks
    # issues" (V is not the item after A) is a heading, not the next list item.
    text = (
        FC_HEADER
        + "[1] The applicant seeks judicial review.\n"
        + "[2] Ms. Kim says that the decision should be sent back because of the following issues:\n"
        + "A. The IAD breached procedural fairness by repeatedly interrupting counsel during the hearing.\n"
        + "B. The decision under review is unreasonable.\n"
        + "[3] With respect to copyright, the following question must be determined:\n"
        + "A. Do the Defendants’ packages infringe the copyright in the label, contrary to sections 2, 3 and 27 "
        + "of the Copyright Act, or do these packages breach the parties’ Agreement memorialized in 1952?\n"
        + "V. Analysis: the Trade-marks issues\n"
        + "[4] There is no dispute between the parties.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3, 4]
    assert _para(result, text, 2).endswith("unreasonable.")
    assert "V. Analysis: the Trade-marks issues" in _headings(result)
    report = check_result(text, result)
    assert "heading_stuck_at_end" not in [f["code"] for f in report["flags"]]


def test_headnote_paragraph_references_at_the_end_of_a_line_are_not_paragraph_one():
    # 2008 SCC 18: a headnote line ends "... under s. 24(2) of the Charter . [1] [17]"; "[1]" was taken as
    # paragraph 1 and the rest of the headnote became a 24,000-character paragraph.
    body = "\n".join(
        f"[{n}] Paragraph {n} of the reasons sets out the analysis."
        for n in range(1, 6)
    )
    text = (
        SCC_HEADER
        + "Per LeBel J.: The search breached s. 8 and the evidence should be excluded under s. 24(2) of the "
        + "Charter . [1] [17]\n"
        + "It is undisputed that the search was not specifically authorized by statute.\n"
        + "The reasons of LeBel, Fish, Abella and Charron JJ. were delivered by\nLeBel J. —\n"
        + body
        + "\nAppeal dismissed.\n"
    )
    result, numbers = _numbers(text, "SCC")
    assert numbers == [1, 2, 3, 4, 5]
    assert _para(result, text, 1).startswith("[1] Paragraph 1")


def test_heading_after_a_list_in_another_style_is_flagged_and_list_items_are_not():
    # 2019 FC 1457: "IV. Standard of Review" after the issue list "A. ... D. Did the RAD err ...?" sits between the
    # headings "III. Issues" and "V. Analysis". If it is left at the end of the paragraph, the check must flag it
    # (v2.3.0 read "D." as a roman numeral and let it pass). "B. ..." after "A. ..." is a list item: no flag.
    from backend.ingest_v2.checks import _fills_heading_gap, _next_item

    assert _next_item(
        "A. Did the RAD err in refusing new evidence;", "B. Did the RAD err?"
    )
    assert not _next_item(
        "D. Did the RAD err in its assessment?", "IV. Standard of Review"
    )
    assert not _next_item(
        "10. The adjustments are intended (p. 238).", "10.4. Item (a) – QST on GST"
    )
    assert _next_item("10.3. Item", "10.4. Item (a) – QST on GST")
    text = (
        FC_HEADER
        + "III. Issues\n"
        + "[1] The overarching issue is whether the RAD’s decision was reasonable. More specifically:\n"
        + "A. Did the RAD err in refusing to admit new evidence under IRPA s 110(4);\n"
        + "B. Did the RAD err in its treatment of corroborative evidence; and\n"
        + "C. Did the RAD err in its assessment of the fraudulent marriage?\n"
        + "IV. Standard of Review\n"
        + "[2] The standard of review is reasonableness.\n"
        + "V. Analysis\n"
        + "[3] The application is dismissed.\n"
        + FC_FOOTER
    )
    result = chunk_decision(text, "FC")
    para = next(p for p in result.paragraphs if p.number == 1)
    # As if the chunker had left "IV. Standard of Review" in paragraph 1.
    others = [h for h in result.headings if h.text in ("III. Issues", "V. Analysis")]
    assert len(others) == 2
    assert _fills_heading_gap("IV. Standard of Review", others, para.start, para.end)
    assert not _fills_heading_gap("C. Did the RAD err?", others, para.start, para.end)
    if "IV. Standard of Review" not in _headings(result):
        codes = [f["code"] for f in check_result(text, result)["flags"]]
        assert "heading_stuck_at_end" in codes


def test_glued_and_full_stop_less_numbers_fill_a_gap_but_footnotes_do_not():
    # 2003 FCT 193: "... Regulations, 1978.[3] The Respondent appealed": paragraph 3 glued to the sentence before.
    # 2024 FC 934: "... used to perform the farming operation [100] The relay device": the full stop is missing.
    # 2001 FCA 228: "... (Minister of National Defence).[1] The Motions Judge": a footnote reference, no gap to fill.
    text = (
        FC_HEADER
        + "[1] The applicant seeks judicial review.\n"
        + "[2] The officer refused the sponsorship under the Immigration Regulations, 1978.[3] The Respondent "
        + "appealed this decision to the IAD.\n"
        + "[4] The claim element reads: the tractor and the implement are used to perform the operation [5] The "
        + "relay device of Claim 1 must have a bus connector.\n"
        + "[6] The application is dismissed.\n"
        + FC_FOOTER
    )
    _, numbers = _numbers(text)
    assert numbers == [1, 2, 3, 4, 5, 6]
    footnotes = (
        FC_HEADER
        + "This appeal is reported as McCague v. Canada (Minister of National Defence).[1] The Motions Judge held "
        + "that the regulation applied.\n"
        + "The contextual approach requires more.[2] Thus, the term retirement age is not defined.\n"
        + FC_FOOTER
    )
    _, numbers = _numbers(footnotes)
    assert all(n is None for n in numbers)


def test_table_of_contents_ranges_are_not_paragraphs():
    # 2021 FC 7: "I. Introduction" / "[1] - [4]" in the table of contents read as paragraphs 1 and 4, and the real
    # paragraphs 2 and 3 were reported as skipped.
    from backend.ingest_v2.chunker import _candidates, _lines

    text = (
        FC_HEADER
        + "TABLE OF CONTENTS\nI. Introduction\n[1] - [4]\nII. Procedural History\n[4] - [12]\n"
        + "I. Introduction\n"
        + "".join(
            f"[{n}] Paragraph {n} of the reasons sets out the analysis.\n"
            for n in range(1, 5)
        )
        + FC_FOOTER
    )
    marks = _candidates(_lines(text), bare=False)
    assert [m.num for m in marks] == [1, 2, 3, 4]
    _, numbers = _numbers(text)
    assert numbers == [1, 2, 3, 4]


def test_heading_after_a_list_is_split_off_only_when_it_does_not_continue_the_list():
    # 2006 FC 71: the order sought "3) ... 4) Such other order ..." then "2. Factual Background" (a heading).
    # 2010 FC 317: "A. ... D. Did the Appeal Division ...?" then "VI. Analysis" (D read as a roman numeral before).
    text = (
        FC_HEADER
        + "1. Introduction\n"
        + "[1] The appellant seeks the following relief:\n"
        + "1) An order staying the proceeding;\n"
        + "2) In the alternative, an order striking out the claim;\n"
        + "3) Such other order as this Court may seem just.\n"
        + "2. Factual Background\n"
        + "[2] The issues are:\n"
        + "A. The Board failed to disclose the full report;\n"
        + "B. The Appeal Division reached an unreasonable decision.\n"
        + "3. Analysis\n"
        + "[3] The appeal is dismissed.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3]
    assert "2. Factual Background" in _headings(result)
    assert "3. Analysis" in _headings(result)
    assert _para(result, text, 1).endswith("may seem just.")
    assert _para(result, text, 2).endswith("unreasonable decision.")


def test_text_before_a_gap_filling_number_stays_in_the_paragraph():
    # 2002 FCT 706 / 2002 FCT 708: "... (Toronto: Carswell, 2000) at page 326.] [2] I am guided": the wrapped
    # end of a quotation was peeled off as a heading when [41] was found.
    text = (
        FC_HEADER
        + "[1] Where there is ambiguity, the Court looks at both versions:\n"
        + "[The shared meaning rule is set out in Sullivan, Driedger on the Construction of Statutes, 3rd ed.\n"
        + "(Toronto: Carswell, 2000) at page 326.] [2] I am guided by the above cited authorities.\n"
        + "[3] The application is dismissed.\n"
        + FC_FOOTER
    )
    result, numbers = _numbers(text)
    assert numbers == [1, 2, 3]
    assert _para(result, text, 1).endswith("at page 326.]")
    assert not any("326" in h for h in _headings(result))


def test_check_flags_headings_that_read_like_fragments():
    # Fragments seen as headings in the v2.4.0 review: 2002 FCT 708, 2003 FCT 14, 2023 FCA 194, 2017 FC 334.
    from backend.ingest_v2.checks import _looks_like_fragment

    for fragment in (
        "114 at pages 116-117 (F.C.A.).]",
        "[nos italiques]",
        "352",
        "(see Re Mahjoub, 2016 FC 808, paras 65 & 78)",
        "(Decision, p.2)",
    ):
        assert _looks_like_fragment(fragment), fragment
    for heading in (
        "IV. Standard of Review",
        "(2) Position of the Applicant",
        "b) General Principles",
        "OTTAWA (ONTARIO)",
        "Step (4) -- The Duty to Report a) Duty to Report Regarding Bills",
        "Analysis",
    ):
        assert not _looks_like_fragment(heading), heading


RAD_COVER = (
    "RAD File No. / No de dossier de la SAR : MB9-05712\nPrivate Proceeding / Huis clos\n"
    "Reasons and Decision – Motifs et décision\nPanel\nA. Member\nTribunal\nCounsel for the Minister\nN/A\n"
    "Conseil du (de la) ministre\n"
)


def test_irb_cover_signature_endnotes_and_footer_stay_out_of_the_paragraphs():
    # MB9-05712 (RAD), TB1-19815 (RPD): the cover-table labels were stored as headings, and the signature, the
    # endnotes and the repeated form footer were glued to the last paragraph.
    text = (
        RAD_COVER
        + "[1] The appellants are citizens of Haiti.1\n"
        + "ANALYSIS\n"
        + "[2] The RPD record shows the complaint was altered.2\n"
        + "[3] The appeal is dismissed.\n"
        + "(signed)\nMaria De Andrade\nMe Maria De Andrade\nJanuary 7, 2020\nDate\nIRB translation\n"
        + "Original language: French\n"
        + "1 RPD record, page 136.\n"
        + "2 Canada (Minister of Citizenship and Immigration) v. Huruglica, 2016 FCA 93.\n"
        + "---------------\nRAD File No. / No de dossier de la SAR : MB9-05712\nRAD.25.02 (April 4, 2019)\n"
        + "Disponible en français\n"
    )
    result, numbers = _numbers(text, "RAD")
    assert numbers == [1, 2, 3]
    assert _headings(result) == ["ANALYSIS"]
    assert _para(result, text, 3) == "[3] The appeal is dismissed."
    # The same text read as an FC decision keeps the old behaviour: the IRB rules apply to RPD and RAD only.
    fc, _ = _numbers(text, "FC")
    assert "Counsel for the Minister" in _headings(fc)


def test_irb_decision_without_numbers_starts_after_the_cover_and_ends_before_the_endnotes():
    # TB3-05263, MA6-01348 (RPD, oral reasons): no paragraph numbers; the cover ended the reasons at once (each
    # cover line a paragraph) and the endnotes were paragraphs.
    body = [
        "MEMBER: These are the reasons for the decision in the claim of XXXX XXXX, a citizen of Bangladesh, who claims refugee protection under sections 96 and 97(1).",
        "The panel finds that you are a Convention refugee for the following reasons, which I will now explain to you in some detail as required.",
        "You testified in a straightforward manner and the panel did not note any inconsistencies in your testimony or in the documents.1",
        "The country condition evidence corroborates your allegations about the problems faced by Hindus and the lack of police protection there.",
    ]
    text = (
        "IMMIGRATION AND REFUGEE BOARD\n- REFUGEE PROTECTION DIVISION -\nHELD AT: Toronto, Ontario\n"
        "DATE: October 1, 2013\nBEFORE: A. Member - Member\nAPPEARANCES:\nXXXX XXXX - Claimant\nDECISION\n"
        + "\n".join(body)
        + "\n---------- REASONS CONCLUDED ----------\n"
        + "1 Exhibit 9, item 12.1, Bangladesh, International Religious Freedom Report 2011.\n"
    )
    result = chunk_decision(text, "RPD")
    paras = [text[p.start : p.end] for p in result.paragraphs]
    assert paras == body
    assert _headings(result) == ["DECISION"]


def test_older_scc_joins_broken_lines_and_leaves_footnotes_out():
    # [1935] SCR 26, [1942] SCR 31: lines broken mid-sentence became separate paragraphs, and the footnote block
    # at the end ("[1] [1922] 2 K.B. 530.") was stored as paragraphs.
    text = (
        "Rex v. Smith\nDecision Content\nSupreme Court of Canada\n"
        "LAMONT J.—The question was raised in the case of The King v. Kehr[2], in which\n"
        "it was urged on behalf of the defendant that the facts did not constitute an offence.\n"
        "I am of opinion that section 69 of the Criminal Code is applicable to these facts as found.\n"
        "The appeal should be dismissed with costs throughout, for the reasons I have given.\n"
        "Appeal dismissed.\n"
        "[1] [1922] 2 K.B. 530.\n[2] (1910) 18 Can. Cr. Cas. 202.\n"
    )
    result = chunk_decision(text, "SCC")
    paras = [text[p.start : p.end] for p in result.paragraphs]
    assert paras[0].endswith("did not constitute an offence.")
    assert len(paras) == 3  # "Appeal dismissed." is the closing line, not a paragraph
    assert not any(p.startswith("[1]") or p.startswith("[2]") for p in paras)


def test_older_scc_opinions_by_the_chief_justice_or_a_dissent_open_their_own_reasons():
    # (1917) 55 SCR 587: "The Chief Justice.—" and "Davies J. (dissenting).—" were not read as opinion openings,
    # so the Chief Justice's reasons stayed in the front matter.
    text = (
        "Vancouver v. Smith\nDecision Content\nSupreme Court of Canada\n"
        "Appeal from the Court of Appeal for British Columbia, which held the company liable for the accident.\n"
        "The Chief Justice.—The facts of the cases from the judgments in which these appeals are brought are simple.\n"
        "The employees of the company had reason to foresee the probability of such interference with the line.\n"
        "Davies J. (dissenting).—I think the judgment of the Court of Appeal for British Columbia was wrong here.\n"
        "Appeal dismissed with costs.\n"
    )
    result = chunk_decision(text, "SCC")
    titles = [p.title for p in result.parts if p.kind == "reasons"]
    assert titles == ["The Chief Justice.—", "Davies J. (dissenting).—"]
    assert text[result.paragraphs[0].start :].startswith("The Chief Justice.—The facts")


def test_irb_member_signature_and_date_before_the_date_label_are_not_in_the_last_paragraph():
    # RAD MB4-00039: "Diane Sokolyk" / "15 janvier 2014" / "Date" stayed at the end of paragraph 2.
    text = (
        "Refugee Appeal Division\nRAD File No. / N° de dossier de la SAR : MB4-00001\nREASONS FOR DECISION\n"
        "[1] The Refugee Appeal Division received a Notice of Appeal from the decision of the Refugee Protection Division.\n"
        "[2] The appeal is dismissed for lack of jurisdiction because the claim was referred before the coming into force.\n"
        "[3] The appeal is therefore dismissed.\n"
        "Diane Sokolyk\nMe Diane Sokolyk\n15 janvier 2014\nDate\n/lea\n"
    )
    result = chunk_decision(text, "RAD")
    last = result.paragraphs[-1]
    assert text[last.start : last.end] == "[3] The appeal is therefore dismissed."
    # FC keeps today's handling: the rule is for RPD and RAD only.
    assert chunk_decision(text, "FC").paragraphs[-1].number == 3


def test_older_scc_footnotes_after_a_short_oral_judgment_are_not_numbered_paragraphs():
    # [1984] 1 SCR 582: "[1] 10 W.C.B. 391." after the "Solicitors for" lines became paragraphs 1 and 2.
    text = (
        "Smith v. The Queen\nDecision Content\nSupreme Court of Canada\n"
        "APPEAL from a judgment of the Court of Appeal[1], allowing the Crown's appeal from the acquittal[2].\n"
        "The judgment of the Court was delivered orally by\n"
        "THE CHIEF JUSTICE—It will not be necessary to call on you. We are all in agreement with the Court of Appeal.\n"
        "Judgment accordingly.\n"
        "Solicitors for the appellant: Wilson, Regina.\nSolicitor for the respondent: R. Tassé, Ottawa.\n"
        "[1] 10 W.C.B. 391.\n[2] 8 W.C.B. 438.\n"
    )
    result = chunk_decision(text, "SCC")
    assert [p.number for p in result.paragraphs] == [None]
    assert text[result.paragraphs[0].start :].startswith(
        "THE CHIEF JUSTICE—It will not"
    )


def test_a_bare_one_in_a_long_older_scc_decision_is_a_quoted_clause_not_the_numbering():
    # [1975] 2 SCR 124: "1. The Company undertakes ..." in a quoted contract made the whole decision paragraph 1.
    body = (
        "The agreement between the parties was long and detailed, and it set out many obligations of each.\n"
        * 100
    )
    text = (
        "Deuterium v. Burns\nDecision Content\nSupreme Court of Canada\n"
        "The judgment of the Court was delivered by\n"
        "RITCHIE J.—The relevant clause of the agreement reads as follows:\n"
        "1. The Company undertakes to construct and complete the plant.\n"
        + body
        + "Appeal dismissed with costs.\n"
    )
    result = chunk_decision(text, "SCC")
    assert all(p.number is None for p in result.paragraphs)
    assert len(result.paragraphs) > 50


def _heads_of(text, court):
    result = chunk_decision(text, court)
    return result, [text[h.start : h.end] for h in result.headings]


def test_numbered_heading_shapes_from_irb_and_fc_reasons_are_headings():
    # MC0-10090, 2009 FC 563, TA9-20488, MB8-08941, 2018 FC 176, [1988] 1 SCR 564: these stayed at the end of the
    # paragraph above.
    titles = [
        "1- Regarding the criteria in Zeng",
        "1st prong of IFA test",
        "97(1)(a) - Danger of Torture",
        "1F(b) Exclusion of the Principal Appellant",
        "IV. the Issues",
        "2‑‑Sources",
    ]
    body = "".join(
        f"[{i}] The panel considered the evidence before it with care in this part.\n{t}\n"
        for i, t in enumerate(titles, 1)
    )
    text = (
        "REASONS FOR DECISION\n"
        + body
        + f"[{len(titles) + 1}] The appeal is dismissed.\n"
    )
    result, heads = _heads_of(text, "RAD")
    assert heads == titles
    assert all(
        not text[p.start : p.end].endswith(tuple(titles)) for p in result.paragraphs
    )
    # Amounts, dates and long numbered sentences are still not headings.
    assert heading_shape("74-Barry Ibrahima") is None
    assert heading_shape("1980 to 1984") is None


def test_a_heading_after_a_list_under_a_colon_is_split_off():
    # TB1-13142: "CONCLUSION" after the quoted list under "Furthermore:"; 2001 FCT 736: "3. Analysis" after the
    # items "1. whether ..." and "2. whether ...".
    text = (
        "REASONS\n"
        + "".join(
            f"[{i}] The claimant gave evidence about the events in question here.\n"
            for i in range(1, 6)
        )
        + "[6] As stated in the Longia decision:\nFurthermore:\n"
        "Once the CRDD has decided a claim, it lacks jurisdiction to reopen for new facts.2\nCONCLUSION\n"
        "[7] Having considered all of the evidence, the claim is rejected.\n"
        "[8] The test is twofold, in my view:\n"
        "1. whether the decision maker has applied the right test that is, whether the application raises an issue;\n"
        "2. whether the decision maker has erred in law or in appreciation of the facts in determining the issue.\n"
        "3. Analysis\n[9] In my view, the right test was applied.\n"
    )
    result, heads = _heads_of(text, "RPD")
    assert heads == ["CONCLUSION", "3. Analysis"]
    sixth = next(p for p in result.paragraphs if p.number == 6)
    assert text[sixth.start : sixth.end].endswith("new facts.2")


def test_scc_judgments_below_lines_and_quoted_ellipsis_titles_are_headings():
    # [1996] 3 SCR 139 and 2012 SCC 55.
    text = (
        "Decision Content\n[1] The appellants were charged with fishing out of season in the region.\n"
        "II. Judgments Below\nSuperior Court, [1989] R.J.Q. 1893, [1991] 1 C.N.L.R. 107\n"
        "[2] The Superior Court dismissed the appeal from the acquittal entered at trial.\n"
        "Court of Appeal (Vallerand and Deschamps JJ.A.), [1993] R.J.Q. 1350\n"
        "[3] The Court of Appeal allowed the appeal in part, for the reasons given.\n"
        "B. The Meaning of “Irregularities . . . That Affected the Result”\n[4] The words must be read in context.\n"
    )
    _, heads = _heads_of(text, "SCC")
    assert heads[-4:] == [
        "II. Judgments Below",
        "Superior Court, [1989] R.J.Q. 1893, [1991] 1 C.N.L.R. 107",
        "Court of Appeal (Vallerand and Deschamps JJ.A.), [1993] R.J.Q. 1350",
        "B. The Meaning of “Irregularities . . . That Affected the Result”",
    ]
    # A quoted list item that opens with a quotation mark is not a heading.
    assert (
        heading_shape('7. "Long range plans . . . must adhere to the principle . . ."')
        is None
    )
