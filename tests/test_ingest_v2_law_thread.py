from backend.ingest_v2 import law_thread

STORED = {
    "acts/I-2.5": {"34", "34(1)", "34(1)(f)", "25", "25(1)"},
    "regulations/SOR-2002-227": {"34", "25", "25(1)"},
    "acts/F-7": {"18.1"},
}


def fit(law, provision):
    body = STORED.get(law)
    if body is None:
        return "unstored"
    if provision in body:
        return "exact"
    return "parent" if law_thread.top_section(provision) in body else "absent"


def row(text, provision, result="unresolved", law_id=None, key=None, normalized=""):
    return {"text": text, "provision": provision, "result": result, "law_id": law_id, "instrument_key": key, "normalized": normalized}


def test_bare_number_takes_the_law_the_decision_ties_it_to():
    tie = row("section 34 of the IRPA", "34", "defined", "acts/I-2.5")
    bare = row("paragraph 34(1)(f)", "34(1)(f)")
    got = law_thread.thread_law(bare, [tie, bare], fit)
    assert (got.grade, got.law, got.assign) == ("tight", "acts/I-2.5", True)


def test_another_named_law_with_the_same_label_makes_it_loose_until_three_ties():
    tie = row("section 25 of the IRPA", "25", "defined", "acts/I-2.5")
    other = row("section 3 of the Regulations", "3", "defined", "regulations/SOR-2002-227")
    bare = row("s. 25", "25")
    assert law_thread.thread_law(bare, [tie, other, bare], fit).grade == "loose"
    got = law_thread.thread_law(bare, [tie, dict(tie), dict(tie), other, bare], fit)
    assert (got.grade, got.ties, got.rivals) == ("tight", 3, 1)


def test_two_laws_tied_to_the_same_number_is_a_conflict():
    a = row("section 25 of the IRPA", "25", "defined", "acts/I-2.5")
    b = row("section 25 of the Charter", "25", "named", None, "canada.charter")
    bare = row("s. 25", "25")
    got = law_thread.thread_law(bare, [a, b, bare], fit)
    assert (got.grade, got.law) == ("conflict", None)


def test_label_missing_from_the_tied_law_is_not_assigned():
    tie = row("section 34 of the Regulations", "34", "defined", "regulations/SOR-2002-227")
    bare = row("paragraph 34(1)(f)", "34(1)(f)")
    assert law_thread.thread_law(bare, [tie, bare], fit).grade == "loose"


def test_unstored_law_needs_three_ties_and_picks_without_a_link():
    ties = [row("s. 7 of the Charter", "7", "named", None, "canada.charter") for _ in range(3)]
    bare = row("s. 7", "7")
    assert law_thread.thread_law(bare, ties[:1] + [bare], fit).grade == "loose"
    got = law_thread.thread_law(bare, ties + [bare], fit)
    assert (got.grade, got.law) == ("tight_unstored", "canada.charter")


def test_rule_labels_and_section_labels_do_not_tie_each_other():
    tie = row("Rule 34 of the Federal Courts Rules", "34", "named", "regulations/SOR-98-106")
    bare = row("section 34", "34")
    assert law_thread.thread_law(bare, [tie, bare], fit).grade == "none"


def test_context_rows_are_not_ties_and_no_number_means_none():
    ctx = row("s. 34", "34", "context", "acts/I-2.5")
    bare = row("s. 34", "34")
    assert law_thread.thread_law(bare, [ctx, bare], fit).grade == "none"
    assert law_thread.thread_law(row("the Act", None), [ctx], fit).grade == "none"


def test_provincial_title_is_a_law_key():
    r = row("s. 4 of the Class Proceedings Act", "4", "not_federal", normalized="Class Proceedings Act s. 4")
    assert law_thread.law_key(r) == "NF:Class Proceedings Act"


def test_habit_needs_the_only_fitting_named_law_to_be_the_usual_law():
    named = row("section 3 of the IRPA", "3", "defined", "acts/I-2.5")
    bare = row("paragraph 34(1)(f)", "34(1)(f)")
    habit = {law_thread.habit_key("FC", False, "34(1)(f)"): "acts/I-2.5"}
    assert law_thread.habit_law(bare, [named, bare], fit, habit, "FC") == "acts/I-2.5"
    assert law_thread.habit_law(bare, [named, bare], fit, habit, "SCC") is None  # another court's habit is not used
    assert law_thread.habit_law(bare, [named, bare], fit, {}, "FC") is None
    other = row("section 2 of the Federal Courts Act", "2", "named", "acts/F-7")
    assert law_thread.habit_law(row("s. 18.1", "18.1"), [named, other], fit, habit, "FC") is None  # label has no habit


def test_habit_refuses_when_two_named_laws_fit():
    a = row("section 3 of the IRPA", "3", "defined", "acts/I-2.5")
    b = row("section 3 of the Regulations", "3", "defined", "regulations/SOR-2002-227")
    habit = {law_thread.habit_key("FC", False, "25(1)"): "acts/I-2.5"}
    assert law_thread.habit_law(row("s. 25(1)", "25(1)"), [a, b], fit, habit, "FC") is None


def test_build_habit_counts_each_decision_once_and_needs_share_and_size():
    rows = [{"decision_id": d, "court": "FC", "text": "s. 72(1) of the IRPA", "provision": "72(1)", "result": "named", "law_id": "acts/I-2.5"} for d in range(40)]
    rows += [dict(rows[0])] * 50  # repeats inside one decision do not count again
    rows += [{"decision_id": 100, "court": "FC", "text": "s. 72(1) of the Act", "provision": "72(1)", "result": "defined", "law_id": "acts/F-7"}]
    rows += [{"decision_id": d, "court": "FC", "text": "s. 8", "provision": "8", "result": "named", "law_id": "acts/C-46" if d % 2 else "acts/I-2.5"} for d in range(60)]
    table = law_thread.build_habit(rows)
    assert table == {law_thread.habit_key("FC", False, "72(1)"): "acts/I-2.5"}


def test_reader_gives_a_bare_number_the_law_its_decision_ties_it_to():
    from backend.ingest_v2.citations import read_citations

    # the number comes before either law is named, which the ladder (earlier-named laws only) leaves alone
    text = (
        "[1] The only question is whether the reassessment was open under subparagraph 152(4)(a)(i).\n\n"
        "[2] The parties joined issue on several points.\n\n[3] Costs were also argued.\n\n[4] The hearing took two days.\n\n"
        "[5] The Court's jurisdiction rests on section 12 of the Tax Court of Canada Act, RSC 1985, c T-2.\n\n"
        "[6] The Minister relies on paragraph 152(4)(a) of the Income Tax Act, RSC 1985, c 1 (5th Supp).\n"
    )
    rows = [r for r in read_citations(text, "FCA", decision_year=2010).rows if r.kind == "statute" and r.provision == "152(4)(a)(i)"]
    assert rows and rows[0].law_id == "acts/I-3.3" and rows[0].result_rule == "context:thread"


def test_reader_leaves_a_number_alone_when_its_words_point_elsewhere():
    from backend.ingest_v2 import law_context

    class R:
        def __init__(self, start, end, text):
            self.start, self.end, self.text = start, end, text

    text = "relying on ss. 7, 12, or 15 of the Charter; see 2014, ch. 22, art. 8 and paragraph 10(1)(b) of the former Regulations"
    a = text.index("12"); b = text.index("art. 8"); c = text.index("paragraph 10")
    assert law_context._points_elsewhere(R(a, a + 2, "12"), text)
    assert law_context._points_elsewhere(R(b, b + 6, "art. 8"), text)
    assert law_context._points_elsewhere(R(c, c + len("paragraph 10(1)(b)"), "paragraph 10(1)(b)"), text)
    plain = "the officer relied on paragraph 34(1)(f) in refusing the claim"
    d = plain.index("paragraph")
    assert not law_context._points_elsewhere(R(d, d + len("paragraph 34(1)(f)"), "paragraph 34(1)(f)"), plain)


def test_thread_never_copies_a_charter_key_from_words_that_name_the_quebec_charter():
    from backend.ingest_v2 import law_context
    from backend.ingest_v2.citations import read_citations

    def run(charter_words):
        text = (
            "[1] The claim turns on s. 10.\n\n[2] The parties joined issue.\n\n[3] Costs were argued.\n\n[4] Two days.\n\n"
            f"[5] The applicant relies on s. 10 of the {charter_words}. Discrimination under s. 10 of the {charter_words} "
            f"requires a distinction. She also cites s. 10 of the {charter_words}.\n"
        )
        rows = [r for r in read_citations(text, "SCC", decision_year=2010).rows if r.kind == "statute"]
        bare = rows[0]
        assert bare.text == "s. 10"
        for r in rows[1:]:  # the key error the blind read found: a federal Charter key on the three naming rows
            r.result, r.instrument_key, r.law_id = "named", law_context.CHARTER, None
        law_context._unresolved(bare, "R2_no_rule")
        law_context.resolve_thread(rows, text, "SCC")
        return bare

    assert run("Quebec Charter").result == "unresolved"
    got = run("Canadian Charter of Rights and Freedoms")
    assert got.result_rule == "context:thread" and got.instrument_key == law_context.CHARTER


def test_reader_leaves_a_number_of_the_same_act_alone():
    from backend.ingest_v2 import law_context

    class R:
        def __init__(self, start, end, text):
            self.start, self.end, self.text = start, end, text

    for text, words in (
        ("ou des paragraphes 110(8.1) ou (8.2) de la même loi", "paragraphes 110(8.1)"),
        ("under subsection 12(3) of the same Act", "subsection 12(3)"),
        ("under subsection 12(3) of that Act", "subsection 12(3)"),
        ("au sens du paragraphe 5(1) de cette loi", "paragraphe 5(1)"),
    ):
        a = text.index(words)
        assert law_context._points_elsewhere(R(a, a + len(words), words), text), text


def test_a_number_of_a_report_manual_guideline_or_named_statute_is_not_given_a_law():
    # wrong rows of three blind reads: glued letters item 47, former Act item 21, W3 item 108
    from backend.ingest_v2 import law_context

    stop = law_context.other_document_after
    for after in (
        ", 14a, 21a of the Allen Report",
        " of the Immigration Manual",
        " of the OP6 Manual is also relevant",
        " et 7 du Statut de Rome",
        " et du paragraphe 2 de l’article 8 du Statut de Rome",
        " et au paragraphe 2 de l’article 8 du Statut de Rome sont, au 17 juillet 1998",
        " and 7 and paragraph 2 of Article 8 of the Rome Statute",
        " of the Ministerial Guidelines",
        " du Guide, qui sont destinées",
    ):
        assert stop(after), after
    for after in (
        " of the Act provides that the Report",
        " and 15 of the Act. The report says",
        " of the Statute Revision Act",
        " of the statute, which stated in clear terms",
        "(1) of the Regulations",
        " of the Federal Courts Rules",
        " requires the officer to consider the guidelines",
    ):
        assert not stop(after), after


def test_words_after_the_number_that_name_a_different_law_stop_an_inferred_law():
    # blind read T4 (2026-12-03): 10 of the 14 wrong laws had the other law's name right after the number
    from backend.ingest_v2.law_context import names_other_instrument as other

    irpa = ("Immigration and Refugee Protection Act", "Loi sur l’immigration et la protection des réfugiés")
    assert other(" of the Regulations, where the fact", "acts/I-2.5", irpa) == "regulations_not_act:Regulations"
    assert other(" du Règlement prévoit", "acts/I-2.5", irpa)
    assert other(" of the Plan Regulations (the “CRDO Provisions”)", "acts/C-8", ("Canada Pension Plan",))
    assert other(" of the PLTA, which grants", "regulations/SOR-81-1030", ("Crown Corporation Payments Regulations",)) == "initials:PLTA"
    assert other(" of the 1947 Act (i.e. those born", "acts/C-29", ("Citizenship Act",))
    assert other(" of the National Transportation Act, 1987 used", "acts/C-10.4", ("Canada Transportation Act",))
    assert other(" of the Act, the officer", "regulations/SOR-2002-227", ("Immigration and Refugee Protection Regulations",))
    # the inferred law's own name, its initials, a bare "the Act" for an Act, or no name at all: nothing to stop
    for tail in (" of the Act provides", " of the IRPA.", " of the Immigration and Refugee Protection Act, SC 2001, c 27", " de la Loi prévoit", " requires that the claimant"):
        assert other(tail, "acts/I-2.5", irpa) is None, tail
    assert other(" of the Code. The central question", "acts/L-2", ("Canada Labour Code",)) is None
