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
