"""Law-text reader (backend/ingest_v2/laws.py): small XML cases and, when present, the IRPA file in the repo."""

from pathlib import Path

import pytest

from backend.ingest_v2 import laws

NS = 'xmlns:lims="http://justice.gc.ca/lims"'

SMALL = f"""<?xml version="1.0"?>
<Statute {NS} lims:current-date="2026-01-02" lims:pit-date="2025-12-15" xml:lang="en">
<Identification><LongTitle>An Act about tests</LongTitle><ShortTitle>Test Act</ShortTitle>
<Chapter><ConsolidatedNumber>T-1</ConsolidatedNumber></Chapter></Identification>
<Introduction><Enacts><Provision><Text>Her Majesty enacts as follows:</Text></Provision></Enacts></Introduction>
<Body>
<Heading level="1"><TitleText>Interpretation</TitleText></Heading>
<Section lims:inforce-start-date="2013-06-19"><MarginalNote>Definitions</MarginalNote><Label>2</Label>
  <Subsection><Label>(1)</Label><Text>In this Act,</Text>
    <Definition><Text><DefinedTermEn>Board</DefinedTermEn> means the Board;</Text></Definition>
    <Definition><Text><DefinedTermEn>foreign national</DefinedTermEn> means a person;</Text></Definition></Subsection></Section>
<Section lims:inforce-start-date="2013-06-19"><MarginalNote>Security</MarginalNote><Label>34</Label>
  <Subsection><Label>(1)</Label><Text>A person is inadmissible for</Text>
    <Paragraph><Label>(a)</Label><Text>espionage;</Text></Paragraph>
    <Paragraph><Label>(b.1)</Label><Text>subversion;</Text></Paragraph>
    <ContinuedSectionSubsection><Text>and nothing else.</Text></ContinuedSectionSubsection></Subsection>
  <Subsection><Label>(1.2)</Label><Text>Conditions:</Text>
    <Paragraph><Label>(c)</Label><Text>if</Text>
      <Subparagraph><Label>(ii)</Label><Text>either</Text>
        <Clause><Label>(A)</Label><Text>first,</Text></Clause><Clause><Label>(B)</Label><Text>second.</Text></Clause></Subparagraph></Paragraph></Subsection>
  <Subsection><Label>(2)</Label><Text>[Repealed, 2013, c. 16, s. 13]</Text></Subsection></Section>
<Section><Label><FootnoteRef idref="x">*</FootnoteRef>189</Label><Text>A footnoted section.<FootnoteRef idref="y">*</FootnoteRef></Text></Section>
<Section><Label>5</Label><Text>Applies where</Text>
  <Paragraph><Label>(a)</Label><Text>first;</Text></Paragraph>
  <Text>and after the list, trailing words.</Text></Section>
<Section><Label>6</Label><Text>See below.</Text>
  <RelatedOrNotInForce><BillPiece><Section><Label>6</Label><Text>quoted six</Text></Section></BillPiece></RelatedOrNotInForce></Section>
</Body>
<Schedule><ScheduleFormHeading><Label>SCHEDULE 1</Label><TitleText>Things</TitleText></ScheduleFormHeading><Text>One, two.</Text></Schedule>
</Statute>""".encode()


@pytest.fixture(scope="module")
def small():
    return laws.read_law(SMALL, "T-1")


def by_addr(res, addr):
    return next(p for p in res.provisions if p.address == addr)


def test_identity_and_dates(small):
    assert small.law_id == "acts/T-1"
    assert small.kind == "Act" and small.lang == "en"
    assert small.current_date == "2026-01-02" and small.pit_date == "2025-12-15"


def test_nesting_labels_and_addresses(small):
    p = by_addr(small, "34(1)(b.1)")
    assert p.level == "paragraph" and p.label == "(b.1)" and p.text == "subversion;"
    assert small.provisions[p.parent_index].address == "34(1)"
    assert by_addr(small, "34").marginal_note == "Security"
    assert by_addr(small, "34").in_force_from == "2013-06-19"


def test_definition_address_and_term(small):
    d = by_addr(small, '2(1)"Board"')
    assert d.level == "definition" and d.defined_term == "Board" and d.text.startswith("Board means")


def test_repealed_status(small):
    assert by_addr(small, "34(2)").status == "repealed"


def test_footnote_label_is_read_and_mark_dropped(small):
    p = by_addr(small, "189")
    assert p.label == "189" and p.text == "A footnoted section."


def test_continued_text_and_trailing_words_keep_document_order(small):
    assert by_addr(small, "34(1)~continued").text == "and nothing else."
    trailing = by_addr(small, "5~text")
    assert trailing.text == "and after the list, trailing words." and trailing.level == "continued"
    addrs = [p.address for p in small.provisions]
    assert addrs.index("5(a)") < addrs.index("5~text")
    assert "trailing_text_split" in small.flags


def test_quoted_section_is_its_own_zone_with_its_own_address(small):
    quoted = by_addr(small, "R1:6")
    assert quoted.zone == "related-not-in-force" and quoted.text == "quoted six"
    body6 = by_addr(small, "6")
    assert body6.zone == "body" and "quoted six" not in body6.text
    assert small.counts()["body_sections"] == 5


def test_schedule_is_one_provision_with_its_title(small):
    s = by_addr(small, "S1")
    assert s.zone == "schedule" and s.level == "schedule" and s.marginal_note.endswith("Things")
    assert s.text == "One, two."


def test_headings_and_enacting_words(small):
    assert [h.text for h in small.headings] == ["Interpretation"]
    assert small.provisions[0].zone == "enacting" and small.provisions[0].text.startswith("Her Majesty")
    assert by_addr(small, "2").heading_index == 0


def test_offsets_point_at_text_and_flat_text_rule(small):
    for p in small.provisions:
        if p.text:
            assert small.flat_text[p.start_offset:p.end_offset] == p.text
    for h in small.headings:
        assert small.flat_text[h.start_offset:h.end_offset] == h.text
    assert "\n\n5 Applies where\n\n(a) first;" in small.flat_text  # a labelled block: label, space, text
    assert "\n\n34 " not in small.flat_text  # a section with no words of its own has no block
    assert "  " not in small.flat_text.replace("\n\n", " ")


def test_checks_pass_on_small(small):
    checks = laws.run_checks(SMALL, small)
    assert all(c.ok for c in checks), [c for c in checks if not c.ok]


def test_independent_check_catches_dropped_text(small):
    import dataclasses

    broken = dataclasses.replace(small, provisions=[dataclasses.replace(p, text=p.text.replace("subversion;", "")) if p.address == "34(1)(b.1)" else p for p in small.provisions])
    failed = [c for c in laws.run_checks(SMALL, broken) if not c.ok]
    assert any(c.name == "body_text_matches_independent_read" for c in failed)


def test_resolve_reference(small):
    stored = {small.law_id: laws.build_address_index(small.provisions)}
    assert laws.resolve_reference("acts/T-1", "34 (1) (B.1)", stored).status == "found"
    up = laws.resolve_reference("acts/T-1", "34(1)(z)", stored)
    assert up.status == "found_parent" and up.address == "34(1)"
    assert laws.resolve_reference("acts/T-1", "99", stored).status == "section_missing"
    assert laws.resolve_reference("acts/T-1", None, stored).status == "no_provision"
    assert laws.resolve_reference("acts/OTHER", "1", stored).status == "law_not_stored"
    assert laws.resolve_reference(None, "1", stored).status == "law_not_stored"
    # a quoted section is never what a reference resolves to
    assert laws.resolve_reference("acts/T-1", "R1:6", stored).status == "section_missing"


def test_schema_file_has_the_five_tables():
    sql = (Path(laws.__file__).parent / "laws_schema.sql").read_text(encoding="utf-8")
    for t in ("law_runs", "law_versions", "law_parts", "law_headings", "law_provisions"):
        assert f"CREATE TABLE ingest_v2.{t} " in sql
    assert "public." not in sql.replace("public.* ", "").replace("into public.*", "")


IRPA = Path(__file__).resolve().parents[1] / "data" / "reference_library" / "IRPA DATA" / "IRPA.xml"


@pytest.mark.skipif(not IRPA.exists(), reason="IRPA.xml not in this checkout")
def test_irpa_known_answers():
    data = IRPA.read_bytes()
    r = laws.read_law(data, "IRPA")
    assert r.law_id == "acts/I-2.5"
    assert r.counts()["body_sections"] == 324  # 317 in the offline index: its builder drops the 7 labels with a footnote mark
    p = by_addr(r, "34(1)(b.1)")
    assert p.in_force_from == "2013-06-19" and p.text.startswith("engaging in an act of subversion")
    assert by_addr(r, "34(2)").status == "repealed"
    assert by_addr(r, '2(1)"Board"').text.startswith("Board means")
    for label in ("189", "190", "191", "192", "193", "200", "275"):
        assert by_addr(r, label).zone == "body"
    assert all(c.ok for c in laws.run_checks(data, r)), [c for c in laws.run_checks(data, r) if not c.ok]


def test_resolve_keeps_capital_clause_labels_and_multiword_definitions(small):
    stored = {small.law_id: laws.build_address_index(small.provisions)}
    a = laws.resolve_reference("acts/T-1", "34(1.2)(c)(ii)(A)", stored)
    b = laws.resolve_reference("acts/T-1", "34 (1.2) (c) (ii) (B)", stored)
    assert (a.status, a.address) == ("found", "34(1.2)(c)(ii)(A)")
    assert (b.status, b.address) == ("found", "34(1.2)(c)(ii)(B)")  # not collapsed onto a lower-case label
    lower = laws.resolve_reference("acts/T-1", "34(1.2)(c)(ii)(b)", stored)
    assert lower.address == "34(1.2)(c)(ii)(B)"  # lower case still finds the capital label when nothing else matches
    d = laws.resolve_reference("acts/T-1", '2(1) "foreign  national"', stored)
    assert (d.status, d.address) == ("found", '2(1)"foreign national"')
    assert laws.resolve_reference("acts/T-1", '2(1)"Foreign National"', stored).status == "found"
    missing = laws.resolve_reference("acts/T-1", '2(1)"no such term"', stored)
    assert (missing.status, missing.address) == ("found_parent", "2(1)")  # a definition address steps up to its subsection


def test_resolve_finds_range_labels_stored_with_spaces():
    base = dict(part_index=0, heading_index=None, parent_index=None, zone="body", level="subsection", marginal_note=None,
                text="x", in_force_from=None, status="normal")
    prov = laws.Provision(provision_index=0, label="(3) to (5)", address="14(3) to (5)", **base)
    stored = {"acts/T-1": laws.build_address_index([prov])}
    hit = laws.resolve_reference("acts/T-1", "14 (3) to (5)", stored)
    assert (hit.status, hit.address) == ("found", "14(3) to (5)")
    assert laws.READER_VERSION == "1.1.0"
