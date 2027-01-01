from backend.case_formatter import format_decision

FC = "\n".join([
    "Doe v. Canada", "Court (s) Database", "Federal Court Decisions", "Decision Content",
    "Date: 20230515", "Docket: IMM-1-22", "Ottawa, Ontario, May 15, 2023", "PRESENT: Mr. Justice X",
    "BETWEEN:", "JANE DOE", "Applicant", "and", "THE MINISTER", "Respondent", "JUDGMENT AND REASONS",
    "I. Overview [1] The applicant seeks review.", "[2] She is a citizen.", "II. Analysis",
    "A. Standard of review", "[3] Reasonableness applies.", "(a) first limb", "“" + "x" * 210,
    "FEDERAL COURT", "SOLICITORS OF RECORD", "DOCKET:", "IMM-1-22", "SOLICITORS OF RECORD:", "Counsel", "For The Applicant",
])
SCC_MODERN = "\n".join([
    "Case", "Collection", "Decision Content", "Reasons for Judgment:", "2006: December 11; 2007: October 19.",
    "1 First paragraph.", "II. Facts", "2 Second paragraph.", "96 A statute line.", "Appeal allowed.",
    "Solicitors for the appellant: A.",
])
SCC_OLD = "\n".join([
    "Case", "Decision Content", "Held: appeal allowed.", "Some reasoning.", "Appeal allowed with costs.",
    "Solicitors for the appellant: A.", "[1] (1887), 56 L.J.Q.B. 621.", "[2] [1910] A.C. 614.",
])


def _kinds(text):
    return [(b["type"], text[b["start"]:b["end"]]) for b in format_decision(text)]


def test_blocks_are_ordered_in_range_and_never_alter_text():
    for text in (FC, SCC_MODERN, SCC_OLD):
        blocks = format_decision(text)
        assert all(0 <= b["start"] < b["end"] <= len(text) for b in blocks)
        assert all(a["end"] <= b["start"] for a, b in zip(blocks, blocks[1:]))


def test_fc_header_headings_paragraphs_and_footer():
    kinds = _kinds(FC)
    assert kinds[0][0] == "meta" and kinds[0][1].endswith("Decision Content")
    assert ("role", "Applicant") in kinds and ("doctitle", "JUDGMENT AND REASONS") in kinds
    assert ("heading", "I. Overview") in kinds
    para = next(b for b in format_decision(FC) if b["type"] == "para" and b["num"] == 1)
    assert FC[para["start"]:para["end"]].startswith("[1] The applicant") and FC[para["start"]:para["mark_end"]] == "[1]"
    assert ("heading", "A. Standard of review") in kinds
    assert [k for k, _ in kinds if k == "listitem"] and [k for k, _ in kinds if k == "quote"]
    footer = [t for k, t in kinds if k == "footer"]
    assert footer[0] == "FEDERAL COURT" and footer[-1] == "For The Applicant"


def test_modern_scc_bare_numbering_follows_sequence_only():
    nums = [b["num"] for b in format_decision(SCC_MODERN) if b["type"] == "para"]
    assert nums == [1, 2]
    assert ("text", "96 A statute line.") in _kinds(SCC_MODERN)


def test_old_scc_bracket_notes_after_counsel_are_footnotes_not_paragraphs():
    kinds = [k for k, _ in _kinds(SCC_OLD)]
    assert "para" not in kinds and kinds.count("footnote") == 2 and "footer" in kinds


def test_empty_text():
    assert format_decision(None) == [] and format_decision("") == []


FCA = "\n".join([
    "Doe v. Canada", "Decision Content", "Date: 20230101", "Docket: A-1-23", "CORAM:", "WEBB J.A.", "BETWEEN:",
    "JOHN DOE", "Appellant", "and", "HIS MAJESTY", "Respondent", "REASONS FOR JUDGMENT",
    "WEBB J.A.", "[1] First paragraph.", "“" + "q" * 90, "[…]", "[Emphasis added.]", "Analysis", "[2] Second.",
    "“I agree.", "“Jane Roe”", "Judge", "FEDERAL COURT OF APPEAL", "NAMES OF COUNSEL AND SOLICITORS OF RECORD", "DOCKET: A-1-23",
])


def test_fca_signature_quote_filler_and_plain_headings():
    kinds = _kinds(FCA)
    assert ("courtline", "WEBB J.A.") in kinds
    assert ("quote", "[…]") in kinds and ("quote", "[Emphasis added.]") in kinds
    assert ("heading", "Analysis") in kinds
    assert ("signature", "“Jane Roe”") in kinds and ("signature", "Judge") in kinds
    assert kinds[-1][0] == "footer"


def test_short_citation_shaped_bracket_lines_are_footnotes_even_without_counsel_footer():
    text = "\n".join(["Case", "Decision Content", "Reasoning here.", "[1] (1887), 56 L.J.Q.B. 621.", "[2] [1910] A.C. 614."])
    assert [k for k, _ in _kinds(text)].count("footnote") == 2


def test_citation_counts_annotate_only_exact_existing_paragraph_blocks():
    text = "Decision Content\n[1] First.\n[2] Second."
    blocks = format_decision(text, {1: 12, 3: 4})
    cited = next(block for block in blocks if block["type"] == "para" and block["num"] == 1)
    uncited = next(block for block in blocks if block["type"] == "para" and block["num"] == 2)

    assert cited["cited_by_count"] == 12
    assert cited["citation_tooltip"] == "Cited by 12 cases"
    assert "cited_by_count" not in uncited


def test_single_case_citation_tooltip_uses_singular():
    block = next(
        block for block in format_decision("Decision Content\n[1] First.", {1: 1})
        if block["type"] == "para"
    )
    assert block["citation_tooltip"] == "Cited by 1 case"


def test_no_incoming_pinpoints_leave_paragraphs_unannotated():
    blocks = format_decision("Decision Content\n[1] First.")
    paragraph = next(block for block in blocks if block["type"] == "para")
    assert "cited_by_count" not in paragraph
    assert "citation_tooltip" not in paragraph


def test_quoted_paragraph_numbers_are_not_paragraphs_of_the_decision():
    text = "\n".join([
        "Case", "Decision Content", "[1] First.", "[2] Second.", "[3] The court said:",
        "[16] A quoted paragraph from another case.", "[17] And another one.", "[4] Back in this decision.", "[5] Last.",
    ])
    kinds = [(b["type"], b.get("num")) for b in format_decision(text)]
    assert [n for t, n in kinds if t == "para"] == [1, 2, 3, 4, 5]
    assert [t for t, _ in kinds].count("quote") == 2


def test_a_real_jump_in_the_numbers_still_draws_every_paragraph():
    text = "\n".join(["Case", "Decision Content", "[1] First.", "[2] Second.", "[10] After a gap.", "[11] Next.", "[12] Next."])
    assert [b["num"] for b in format_decision(text) if b["type"] == "para"] == [1, 2, 10, 11, 12]


def test_signature_lines_with_initials_are_not_headings():
    text = "\n".join([
        "Case", "Decision Content", "[1] First.", "[2] Last. I agree.", "I agree. C. Michael Ryer J.A.”", "D. G. Near J.A.”",
    ])
    kinds = _kinds(text)
    assert ("signature", "I agree. C. Michael Ryer J.A.”") in kinds and ("signature", "D. G. Near J.A.”") in kinds


def test_long_question_headings_and_plain_subheadings():
    question = "C. Do the guidelines that the Chairperson issued " + "with respect to many countries and many claims " * 4 + "fetter the discretion?"
    assert 160 < len(question) <= 300
    text = "\n".join(["Case", "Decision Content", "[1] First.", question, "[2] Second.", "Definitions", "[3] Third.", "A plain sentence of text", "[4] Fourth."])
    kinds = _kinds(text)
    assert ("heading", question) in kinds and ("heading", "Definitions") in kinds
    assert ("text", "A plain sentence of text") in kinds  # a line that is not followed by a paragraph and is not title case stays text


def test_old_format_cover_roles_and_title():
    text = "\n".join([
        "Case", "Decision Content", "Date: 20010706", "BETWEEN:", "ROUSKO VALTCHEV,", "Applicant,", "- and -",
        "THE MINISTER OF CITIZENSHIP AND IMMIGRATION", "Respondent.", "REASONS FOR ORDER and ORDER", "Muldoon, J .", "1. Introduction", "[1] Text here.",
    ])
    kinds = _kinds(text)
    assert ("role", "Applicant,") in kinds and ("role", "Respondent.") in kinds
    assert ("doctitle", "REASONS FOR ORDER and ORDER") in kinds and ("courtline", "Muldoon, J .") in kinds


# ---- 12-18 hunts: quotes, tables of contents, lists, repeated covers, footnotes -----------------------------------

def _body(*lines):
    return "\n".join(["Case", "Decision Content", "Date: 20230515", *lines])


def _nums(text):
    return [b["num"] for b in format_decision(text) if b["type"] == "para"]


def test_quoted_number_after_a_colon_is_a_quote_even_when_the_real_number_repeats_it():
    text = _body(
        "[40] The Tribunal discussed the principles:",
        "[41] First, it must be remembered that a treaty is an exchange of solemn promises.",
        "[41] With respect to ambiguous provisions, the Tribunal set out generous interpretation.",
        "[42] Next.",
    )
    assert _nums(text) == [40, 41, 42]
    kinds = [b["type"] for b in format_decision(text)]
    assert kinds.count("quote") == 1


def test_a_real_repeat_of_a_number_without_an_introducing_colon_stays_a_paragraph():
    assert _nums(_body("[1] First.", "[1] Typed twice by mistake.", "[2] Second.")) == [1, 1, 2]


def test_numbers_in_an_appendix_are_quotes_not_paragraphs():
    text = _body("[1] Reasons.", "[2] More reasons.", "APPENDIX B", "[100] Quoted from another decision.", "[3] Also quoted.")
    assert _nums(text) == [1, 2]


def test_table_of_contents_with_bracketed_numbers_is_not_headings_or_paragraphs():
    text = _body(
        "[3] A table of contents follows.",
        "Table of Contents paragraph",
        "A. THE ISSUES [4]",
        "B. THE FACTS [6]",
        "1. Decision of the Commission [14]",
        "C. CONCLUSION [26]",
        "A. THE ISSUES",
        "[4] This appeal raises issues.",
        "B. THE FACTS",
        "[6] The facts.",
    )
    kinds = [b["type"] for b in format_decision(text)]
    assert kinds.count("toc") == 5
    assert _nums(text) == [3, 4, 6]
    assert kinds.count("heading") == 2


def test_table_of_contents_with_the_number_on_its_own_line():
    text = _body(
        "TABLE OF CONTENTS", "Paragraph", "I. Introduction", "[1]", "II. Background", "[16]", "III. Law", "[30]",
        "I. Introduction", "[1] The applicant arrived.", "II. Background", "[16] Sixteen.",
    )
    kinds = [b["type"] for b in format_decision(text)]
    assert kinds.count("toc") == 8 and _nums(text) == [1, 16]


def test_numbered_questions_in_a_row_are_a_list_not_section_headings():
    text = _body(
        "[1] The questions are:",
        "1. Did the officer err in law?",
        "2. Was the decision reasonable?",
        "[2] Analysis follows.",
        "1. Standard of Review",
        "[3] Reasonableness applies.",
        "2. Analysis",
        "[4] The officer erred.",
    )
    by_text = {text[b["start"]:b["end"]]: b["type"] for b in format_decision(text)}
    assert by_text["1. Did the officer err in law?"] == "listitem"
    assert by_text["2. Was the decision reasonable?"] == "listitem"
    assert by_text["1. Standard of Review"] == "heading" and by_text["2. Analysis"] == "heading"


def test_question_and_answer_lines_are_not_headings():
    text = _body("[1] The transcript reads:", "Q. Okay. Now what did you do next?", "A. I left the building.", "[2] Next.")
    by_text = {text[b["start"]:b["end"]]: b["type"] for b in format_decision(text)}
    assert by_text["Q. Okay. Now what did you do next?"] == "quote"
    assert by_text["A. I left the building."] == "quote"


def test_two_headings_run_together_become_two_blocks():
    text = _body("[1] Intro.", "IV. ANALYSIS A. STANDARD OF REVIEW", "[2] Reasonableness.")
    heads = [text[b["start"]:b["end"]] for b in format_decision(text) if b["type"] == "heading"]
    assert heads == ["IV. ANALYSIS", "A. STANDARD OF REVIEW"]


def test_a_judge_signature_split_over_two_lines_is_one_block():
    text = _body("[1] Done.", "“Yves de Montigny”", "J.A.", "“I agree.", "Marc Noël”")
    sigs = [text[b["start"]:b["end"]] for b in format_decision(text) if b["type"] == "signature"]
    assert sigs[0] == "“Yves de Montigny”\nJ.A."


def test_footnote_marker_inside_a_sentence_is_not_a_paragraph():
    text = _body(
        "APPEAL from the judgment of the Court of Appeal for British Columbia [1] sustaining, by a majority, the conviction.",
        "[1] [1927] 2 W.W.R. 265.",
        "[2] (1911) 44 Can. S.C.R. 331.",
    )
    kinds = [b["type"] for b in format_decision(text)]
    assert "para" not in kinds and "heading" not in kinds


def test_citation_footnotes_after_the_counsel_line_stay_footnotes():
    text = _body(
        "1 First paragraph.",
        "Solicitor for respondent: Attorney General for Nova Scotia.",
        "[1] 9 Ed. sec. 405.",
        "[2] 1 Smith L.C. 9 Ed. at p. 523.",
        "[3] 9 4 U. S. R. 469.",
        "[4] Pp. 112 et seq.",
    )
    kinds = [b["type"] for b in format_decision(text)]
    assert kinds.count("para") <= 1 and kinds.count("footnote") + kinds.count("footer") >= 4


def test_cover_lines_printed_again_above_the_reasons_are_dropped_once():
    cover = ["Date: 20261201", "Docket: A-77-25", "Citation: 2026 FCA 211", "CORAM:", "RENNIE J.A.", "LASKIN J.A.", "BETWEEN:", "CANADIAN NATIONAL RAILWAY COMPANY", "Appellant", "and", "ATTORNEY GENERAL OF CANADA", "Respondent"]
    text = "\n".join(["Case", "Decision Content", *cover, "Heard at Ottawa, Ontario, on March 5, 2026.", *cover, "REASONS FOR JUDGMENT", "[1] The reasons."])
    docs = [text[b["start"]:b["end"]] for b in format_decision(text)]
    assert docs.count("Docket: A-77-25") == 1
    assert "REASONS FOR JUDGMENT" in docs and docs.count("Respondent") == 1


def _types(text):
    return [(b["type"], text[b["start"]:b["end"]]) for b in format_decision(text)]


def test_lines_quoted_after_a_colon_are_a_block_quote_even_without_quote_marks():
    # Bug report 2026-12-17 (2023 SCC 21, para 24): quoted IRPA sections sat at the paragraph's margin.
    text = (
        "Decision Content\n"
        "[24] The Federal Court ruled that the interpretation conflicted with the IRPA, which provides:\n"
        "Serious criminality\n"
        "36 (1) A permanent resident or a foreign national is inadmissible on grounds of serious criminality for\n"
        "(a) having been convicted in Canada of an offence under an Act of Parliament;\n"
        "(b) having been convicted of an offence outside Canada.\n"
        "[25] The Court of Appeal allowed the appeal.\n"
    )
    kinds = _types(text)
    quoted = [kind for kind, line in kinds if line.startswith(("Serious", "36 (1)", "(a) having", "(b) having"))]
    assert quoted == ["quote"] * 4
    assert [kind for kind, line in kinds if line.startswith("[25]")] == ["para"]


def test_a_list_alone_after_a_colon_stays_a_list():
    text = (
        "Decision Content\n"
        "[7] The issues are:\n"
        "(a) Was the decision reasonable?\n"
        "(b) Was the process fair?\n"
        "[8] I turn to the first issue.\n"
    )
    assert [kind for kind, line in _types(text) if line.startswith("(")] == ["listitem", "listitem"]


def test_the_courts_own_short_lines_after_a_colon_keep_their_style():
    # Reviewer 2027-01-01: issue lists, factor lists and lettered or bulleted summaries are the Court's own words.
    text = (
        "Decision Content\n"
        "[12] The Applicant raises the following issues:\n"
        "Did the RAD breach the Applicant's procedural fairness rights by making new credibility findings?\n"
        "Did the RAD err in assessing the genuineness of the Applicant's practice?\n"
        "[13] The obligatory factors for consideration are:\n"
        "relevance;\n"
        "necessity to assist the trier of fact;\n"
        "These factors are to be read in context.\n"
        "[14] The Applicant submits the officer erred in:\n"
        "a. finding the Applicant did not have one year of continuous work experience, a finding that the Applicant says"
        " ignored the letters from two employers and the pay records filed with the application and the officer's notes;\n"
        "[15] I turn to the first issue.\n"
    )
    assert "quote" not in [kind for kind, _ in _types(text)]


def test_quoted_prose_after_a_colon_is_a_block_quote():
    text = (
        "Decision Content\n"
        "[20] As stated in Villafranca:\n"
        "No government that makes any claim to democratic values or protection of human rights can guarantee the"
        " protection of all of its citizens at all times. Thus, it is not enough for a claimant merely to show that"
        " his government has not always been effective at protecting persons in his particular situation.\n"
        "[Emphasis added.]\n"
        "[21] I agree.\n"
    )
    kinds = _types(text)
    assert [kind for kind, line in kinds if line.startswith(("No government", "[Emphasis"))] == ["quote", "quote"]
