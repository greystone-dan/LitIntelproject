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
