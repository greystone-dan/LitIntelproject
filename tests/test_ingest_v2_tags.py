"""Keyword tags for pipeline v3: matching rules, variants, locations and the shipped vocabulary."""

from __future__ import annotations

import textwrap

import pytest

from backend.ingest_v2.tag_vocab import build, build_grouped, descendants, fold, variants
from backend.ingest_v2.tags import Matcher, tag_decision


@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    d = tmp_path_factory.mktemp("vocab")
    (d / "01_test.txt").write_text(textwrap.dedent("""\
        TREE: issue | Legal issues
        Refugee protection | fr: protection des réfugiés | a: refugee protection
          Internal flight alternative | fr: possibilité de refuge intérieur | a: internal flight alternative; IFA
          Well-founded fear | fr: crainte fondée | a: well-founded fear
        Judgment | a: judgment
        Race | a: race {amb}
        TREE: actor | Decision-makers
        Refugee Protection Division | a: Refugee Protection Division; RPD
        TREE: country | Countries | proper
        Canada (domestic) | a: Canada | flag: broad
        Canada as party | a: v. Canada; Canada (Citizenship and Immigration) | flag: broad
        Turkey | fr: Turquie | a: Turkey; Türkiye
        Côte d'Ivoire | a: Côte d'Ivoire; Ivory Coast
        British Columbia | cs: B.C.
        United States | cs: U.S.; U.S.A.
        """), encoding="utf-8")
    (d / "stop.list").write_text("# test\nmotion\n", encoding="utf-8")
    v = build(str(d), languages=("en", "fr"))
    assert v.problems == []
    return Matcher(v)


def found(m, text):
    """(words as found, the flat tag they belong to): a tag is one exact wording."""
    return [(h.surface, m.vocab.topics[h.topic].name) for h in m.find(text)]


def test_whole_words_only(tiny):
    assert found(tiny, "embrace the grace") == []
    assert found(tiny, "a matter of race") == [("race", "race")]


def test_longest_match_wins(tiny):
    assert found(tiny, "the Refugee Protection Division held") == [("Refugee Protection Division", "Refugee Protection Division")]
    assert found(tiny, "refugee protection was refused") == [("refugee protection", "refugee protection")]


def test_short_forms_need_capitals(tiny):
    assert found(tiny, "an IFA in Colombo") == [("IFA", "IFA")]
    assert found(tiny, "the ifa was") == []


def test_a_short_form_is_not_taken_from_the_start_of_a_longer_abbreviation(tiny):
    # B.C. inside B.C.A.C. (the Court of Appeal's reporter) is not British Columbia; a full stop and a space is the short form
    assert found(tiny, "(2001), 80 B.C.A.C. 12") == []
    assert found(tiny, "moved to B.C. and then to the U.S.A. and the U.S. later") == [("B.C.", "B.C."), ("U.S.A.", "U.S.A."), ("U.S.", "U.S.")]
    assert found(tiny, "to B.C.") == [("B.C.", "B.C.")]


def test_proper_names_need_capitals(tiny):
    assert found(tiny, "roast turkey") == []
    assert found(tiny, "returned to Turkey and TURKEY") == [("Turkey", "Turkey"), ("TURKEY", "Turkey")]


def test_folding_accents_hyphens_apostrophes(tiny):
    assert found(tiny, "a well founded fear") == [("well founded fear", "well-founded fear")]
    assert found(tiny, "a well‑founded fear") == [("well‑founded fear", "well-founded fear")]
    assert found(tiny, "Cote d’Ivoire") == [("Cote d’Ivoire", "Côte d'Ivoire")]
    assert found(tiny, "la possibilite de refuge interieur") == [("possibilite de refuge interieur", "possibilité de refuge intérieur")]


def test_generated_variants(tiny):
    assert found(tiny, "internal flight alternatives") == [("internal flight alternatives", "internal flight alternative")]
    assert found(tiny, "the judgement") == [("judgement", "judgment")]
    assert found(tiny, "des possibilités de refuge intérieur") == [("possibilités de refuge intérieur", "possibilité de refuge intérieur")]


def test_punctuation_must_match(tiny):
    assert found(tiny, "well-founded, fear") == []


def test_canada_party_is_not_the_country(tiny):
    got = found(tiny, "Smith v. Canada (Citizenship and Immigration) and came to Canada")
    # "v. Canada" and "Canada (Citizenship and Immigration)" only partly overlap, so both are kept (0.4.0)
    assert got == [("v. Canada", "v. Canada"), ("Canada (Citizenship and Immigration)", "Canada (Citizenship and Immigration)"), ("Canada", "Canada")]
    got = found(tiny, "Canada (Citizenship and Immigration) v. Smith")
    assert got == [("Canada (Citizenship and Immigration)", "Canada (Citizenship and Immigration)")]


def test_offsets_point_into_original_text(tiny):
    text = "Œuvre: the claimant’s IFA — Côte d’Ivoire."
    for h in tiny.find(text):
        assert text[h.start:h.end] == h.surface


def test_stop_list_applies_to_generated_forms(tmp_path):
    (tmp_path / "01.txt").write_text("TREE: proceeding | P\nMotion | a: motion\n", encoding="utf-8")
    (tmp_path / "stop.list").write_text("motions\n", encoding="utf-8")
    m = Matcher(build(str(tmp_path)))
    assert found(m, "two motions and one motion") == [("motion", "motion")]


def test_spelling_on_two_topics_is_reported(tmp_path):
    (tmp_path / "01.txt").write_text("TREE: issue | I\nA | a: same words\nB | a: same words\n", encoding="utf-8")
    v = build(str(tmp_path))
    assert any("on two topics" in p for p in v.problems)


def test_variant_rules():
    assert ("refugee claims", "plural") in variants("refugee claim", "en")
    assert variants("fear of persecution", "en") == []
    assert ("tribunaux", "plural") in variants("tribunal", "fr")
    assert ("craintes fondées de persécution", "plural") in variants("crainte fondée de persécution", "fr")
    assert fold("Côte  d’Ivoire") == "cote d'ivoire"


def test_hits_located_in_paragraphs(tiny):
    text = "REASONS\n\n[1] The claimant fears return to Turkey.\n\n[2] The RPD found an IFA.\n"
    hits = tag_decision(text, "FC", matcher=tiny)
    by = {h.surface: h for h in hits}
    assert by["Turkey"].paragraph_number == 1
    assert by["RPD"].paragraph_number == 2 and by["IFA"].paragraph_number == 2
    assert text[by["IFA"].start:by["IFA"].end] == "IFA"


def test_shipped_vocabulary_builds_clean():
    v = build()
    assert v.problems == []
    assert len(v.topics) > 5000
    ids = set(v.topics)
    assert all(t.parent is None or t.parent in ids for t in v.topics.values())
    keys = {}
    for s in v.spellings:
        k = (s.mode, s.text if s.mode == "cs" else fold(s.text))
        assert keys.setdefault(k, s.topic) == s.topic


def test_context_marks_names_titles_and_citations():
    from backend.ingest_v2.tags import _mark_context

    m = Matcher()
    t = ("Dunsmuir v. New Brunswick, 2008 SCC 9. The Canada Border Services Agency, Bell Canada and the Canada Evidence Act. "
         "He moved to Ontario from Sri Lanka.")
    hits = m.find(t)
    _mark_context(hits, t)
    ctx = {(h.surface, h.context) for h in hits}
    assert ("New Brunswick", "case_name") in ctx
    assert ("Canada Border Services Agency", None) in ctx
    assert ("Canada", None) not in ctx   # "Bell Canada" and "Canada Evidence Act" are marked
    assert ("Ontario", None) in ctx and ("Sri Lanka", None) in ctx


def test_french_parked_by_default_and_also_parents(tmp_path):
    (tmp_path / "a.txt").write_text(
        "TREE: issue | Legal issues\n"
        "Refugee protection | fr: protection des réfugiés | a: refugee protection\n"
        "  State protection | fr: protection de l'État | a: state protection\n"
        "TREE: review | Grounds of review\n"
        "Treatment of evidence | a: treatment of the evidence\n"
        "  Country documentation reliance | a: country documentation | also: issue > Refugee protection > State protection\n"
        "  Bad link | a: bad link spelling | also: issue > No such topic\n",
        encoding="utf-8")
    v = build_grouped(str(tmp_path))
    assert {s.lang for s in v.spellings} == {"en"}
    assert v.topics["issue.refugee_protection"].fr_names == ["protection des réfugiés"]   # names kept, not matched
    t = v.topics["review.treatment_of_evidence.country_documentation_reliance"]
    assert t.also == ["issue.refugee_protection.state_protection"]
    assert any("also: target not found" in p for p in v.problems)
    both = build_grouped(str(tmp_path), languages=("en", "fr"))
    assert "fr" in {s.lang for s in both.spellings}


def test_broad_spellings_list_flags_in_place(tmp_path):
    (tmp_path / "a.txt").write_text(
        "TREE: issue | Legal issues\n"
        "Removal | a: removal from Canada\n"
        "  Deportation | a: deportation order; deported\n", encoding="utf-8")
    (tmp_path / "broad_spellings.list").write_text("# test\ndeported\n", encoding="utf-8")
    v = build_grouped(str(tmp_path))
    by = {s.text: s for s in v.spellings}
    assert by["deported"].topic == "issue.removal.deportation" and "broad" in by["deported"].flags
    assert "broad" not in by["deportation order"].flags
    assert v.problems == []


def test_broad_filter_reaches_places_linked_to_a_country(tmp_path):
    from backend.ingest_v2.tag_vocab import descendants
    (tmp_path / "a.txt").write_text(
        "TREE: country | Countries | proper\n"
        "Sri Lanka\n"
        "TREE: place | Places | proper\n"
        "Sri Lanka places | a: -\n"
        "  Colombo\n"
        "  Jaffna\n"
        "ADD: Sri Lanka places > Colombo | also: country > Sri Lanka\n", encoding="utf-8")
    v = build_grouped(str(tmp_path))
    assert v.problems == []
    got = descendants(v, "country.sri_lanka")
    assert "place.sri_lanka_places.colombo" in got and "place.sri_lanka_places.jaffna" not in got
    assert descendants(v, "place.sri_lanka_places") >= {"place.sri_lanka_places.colombo", "place.sri_lanka_places.jaffna"}


def test_partial_overlaps_kept_contained_dropped(tmp_path):
    (tmp_path / "a.txt").write_text(
        "TREE: issue | Legal issues\n"
        "Well-founded fear | a: well-founded fear\n"
        "  Fear of persecution | a: fear of persecution\n"
        "TREE: actor | Decision-makers\n"
        "Supreme Court of Canada\n"
        "TREE: country | Countries | proper\n"
        "Canada\n", encoding="utf-8")
    m = Matcher(build(str(tmp_path)))
    got = found(m, "a well-founded fear of persecution, said the Supreme Court of Canada")
    assert got == [("well-founded fear", "well-founded fear"), ("fear of persecution", "fear of persecution"),
                   ("Supreme Court of Canada", "Supreme Court of Canada")]


def test_same_words_on_two_topics_in_different_case_modes_is_reported(tmp_path):
    # "Amhara" as a place (capitals needed) and "amhara" as a people (any case) would tag one passage twice
    (tmp_path / "01.txt").write_text("TREE: country | C | proper\nAmhara | a: Amhara\n", encoding="utf-8")
    (tmp_path / "02.txt").write_text("TREE: fact | F\nEthiopian groups | a: amhara\n", encoding="utf-8")
    v = build(str(tmp_path))
    assert any("on more than one topic" in p for p in v.problems)


def test_related_links_are_shown_but_never_widen_a_filter(tmp_path):
    (tmp_path / "01.txt").write_text(
        "TREE: proceeding | P\nStay test | a: balance of convenience | related: proceeding > Motion for stay\n"
        "Motion for stay | a: motion for a stay\nRelease | a: release from detention | related: proceeding > Motion for stay\n",
        encoding="utf-8")
    v = build_grouped(str(tmp_path))
    assert v.problems == []
    assert v.topics["proceeding.stay_test"].related == ["proceeding.motion_for_stay"]
    assert descendants(v, "proceeding.release") == {"proceeding.release"}


def test_real_geography_runs_region_country_province_city():
    v = build_grouped()
    assert v.problems == []
    by = {(t.tree, t.path): t.id for t in v.topics.values()}
    erbil = [t for t in v.topics.values() if t.tree == "place" and t.name == "Erbil"]
    assert erbil and erbil[0].path.startswith("Middle East > Iraq > Kurdistan Region of Iraq")
    assert erbil[0].id in descendants(v, by[("place", "Middle East")])
    colombo = [t for t in v.topics.values() if t.tree == "place" and t.name == "Colombo"][0]
    assert colombo.id in descendants(v, by[("place", "South Asia > Sri Lanka")])


def test_flat_list_is_one_tag_per_exact_wording(tmp_path):
    (tmp_path / "01.txt").write_text(
        "TREE: issue | Legal issues\n"
        "Study permit | a: study permit; student visa; minor child; minor children\n"
        "  Children | a: child\n"
        "Removal | a: -\n", encoding="utf-8")
    g = build_grouped(str(tmp_path))
    v = build(str(tmp_path))
    names = {t.name for t in v.topics.values()}
    assert names == {"study permit", "student visa", "minor child", "child"}   # a grouping label with no wording is not a tag
    assert all(t.parent is None and t.level == 1 and not t.also and not t.related and not t.flags for t in v.topics.values())
    by = {s.text: v.topics[s.topic].name for s in v.spellings}
    assert by["minor children"] == "minor child" and by["children"] == "child" and by["student visas"] == "student visa"
    assert by["student visa"] != by["study permit"]                    # related words are two tags
    assert {v.group_of[k] for k in v.topics} == {"issue.study_permit", "issue.study_permit.children"}
    assert "issue.removal" in g.topics                                  # the grouping label is still in the grouped build


def test_flat_hits_equal_grouped_hits_in_place(tmp_path):
    (tmp_path / "01.txt").write_text("TREE: issue | I\nA | a: student visa; study permit; IFA\n  B | a: child\n", encoding="utf-8")
    text = "The student visa, the study permits, an IFA and the children."
    old = [(h.start, h.end) for h in Matcher(build_grouped(str(tmp_path))).find(text)]
    new = [(h.start, h.end) for h in Matcher(build(str(tmp_path))).find(text)]
    assert old == new and len(new) == 4


def test_shipped_flat_list_has_the_requested_tags():
    m = Matcher()
    got = {(h.surface, m.vocab.topics[h.topic].name) for h in m.find(
        "The student visa and the Post-Graduate Work Permit, a Temporary Residence Permit; minor children and children; "
        "CRA, CERB and the Canada Revenue Agency used AI and artificial intelligence. Mr. Ai and ai were not tags.")}
    assert ("student visa", "student visa") in got and ("Post-Graduate Work Permit", "post-graduate work permit") in got
    assert ("Temporary Residence Permit", "temporary residence permit") in got
    assert ("minor children", "minor child") in got and ("children", "child") in got
    assert ("CRA", "CRA") in got and ("CERB", "CERB") in got and ("Canada Revenue Agency", "Canada Revenue Agency") in got
    assert ("AI", "AI") in got and ("artificial intelligence", "artificial intelligence") in got
    assert all(surface.lower() != "ai" or surface == "AI" for surface, _ in got)


def test_grouping_files_match_the_outline_files():
    import importlib.util
    import pathlib

    spec = importlib.util.spec_from_file_location("tag_groups_script", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "ingest_v2_tag_groups.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main.__doc__ is None or True
    from backend.ingest_v2 import tag_vocab as tv
    for name, text in mod.expected().items():
        assert (pathlib.Path(tv.VOCAB_DIR) / name).read_text(encoding="utf-8") == text, f"{name} is out of date: run scripts/ingest_v2_tag_groups.py"


def test_capital_ai_as_amnesty_international_is_marked_not_dropped():
    from backend.ingest_v2.tags import _mark_context

    m = Matcher()

    def ai_hits(text):
        hits = [h for h in m.find(text) if h.surface == "AI"]
        _mark_context(hits, text)
        return [h.context for h in hits]

    # Amnesty International's short form: kept, marked org_name (no new context value, so no table change)
    assert ai_hits("Amnesty International (AI) said so. AI reported more. The AI Report is clear.") == ["org_name"] * 3
    assert ai_hits("Sources agree (HRW 2011; AI 6 Aug. 2013; US 2012).") == ["org_name"]
    assert ai_hits("In 2012, AI reports that police failed to act.") == ["org_name"]
    # artificial intelligence: not marked, even when the decision also names Amnesty International
    assert ai_hits("Counsel used AI to draft the memorandum, a generative artificial intelligence tool.") == [None]
    assert ai_hits("Amnesty International reported abuse. Counsel relied on generative AI and AI hallucinations.") == [None]   # "generative AI" is its own longer tag
    # a date-shaped citation is Amnesty's even in a decision that discusses artificial intelligence
    assert ai_hits("Artificial intelligence was used. See also (AI 2012).") == ["org_name"]
    # no Amnesty wording, no source word: left as the plain word
    assert ai_hits("The respondent practised AI since 1974.") == [None]


def test_names_in_the_front_page_lists_of_parties_and_interveners_are_not_tags():
    # Daniel 2027-01-01: "Tag no names in the list" (bug report 20261217-193419)
    from backend.ingest_v2.tags import tag_decision

    text = (
        "SUPREME COURT OF CANADA\nCitation: Mason v. Canada, 2023 SCC 21\nBetween:\nEarl Mason\nAppellant\nand\n"
        "Minister of Citizenship and Immigration\nRespondent\n- and -\n"
        "Attorney General of Ontario, Canadian Council for Refugees and United Nations High Commissioner for Refugees\n"
        "Interveners\nCoram: Wagner C.J. and Karakatsanis J.\n"
        "[1] The Canadian Council for Refugees argued about the Minister of Citizenship and Immigration.\n"
    )
    hits = tag_decision(text, "SCC")
    listed = [h for h in hits if h.start < text.index("[1]") and h.surface in ("Canadian Council for Refugees", "Minister of Citizenship and Immigration")]
    assert listed and all(h.context == "case_name" for h in listed)
    body = [h for h in hits if h.start > text.index("[1]") and h.surface == "Canadian Council for Refugees"]
    assert body and all(h.context is None for h in body)
    # the court's header lines after the list are not part of it
    assert not any(h.context and h.start > text.index("Coram") for h in hits)


def test_every_context_the_tagger_can_mark_is_allowed_by_the_stored_table():
    # Reviewer 2027-01-01: a context the table's CHECK does not list would fail the whole tag write
    import pathlib
    import re as _re

    from backend.ingest_v2 import tags as T

    sql = (pathlib.Path(T.__file__).parent / "tag_schema.sql").read_text(encoding="utf-8")
    allowed = set(_re.findall(r"'(\w+)'", _re.search(r"context\s+text\s+CHECK\s*\(context IN \(([^)]*)\)", sql).group(1)))
    source = pathlib.Path(T.__file__).read_text(encoding="utf-8")
    produced = set(_re.findall(r'\(\s*"(\w+)",\s*[A-Z_]+_RE\)', source))                  # context_spans' (kind, regex) pairs
    produced |= set(_re.findall(r'\.append\(\([^)]*,\s*"(\w+)"\)\)', source))               # party lists, Amnesty's AI
    produced |= set(_re.findall(r'h\.context\s*=\s*"(\w+)"', source))
    assert produced and produced <= allowed, produced - allowed
