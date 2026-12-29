"""Whether a tagged word stands under its topic: the decision has to bear it out."""

import numpy as np

from backend.ingest_v2.tag_nesting import IMMIGRATION_TOPICS, TAG_FILES, Nesting, homes

NESTING = Nesting.of_vocabulary()


def standing(*words: str, immigration: bool = True) -> set[str]:
    """Of the words found in one decision, those that stand under their topic."""
    tags = np.array([NESTING.number[f"term.{word}"] for word in words])
    places = NESTING.placed(np.zeros(len(tags), dtype=np.int64), tags, np.array([not immigration]))
    return {word for word, place in zip(words, places) if place >= 0}


def topic_of(word: str, *others: str) -> str:
    """The topic a word stands under in an immigration decision that also holds the others."""
    tags = np.array([NESTING.number[f"term.{name}"] for name in (word, *others)])
    place = NESTING.placed(np.zeros(len(tags), dtype=np.int64), tags, np.array([False]))[0]
    return NESTING.topic_of[place] if place >= 0 else ""


def test_a_topic_of_immigration_law_needs_a_decision_of_that_field():
    words = ("credibility", "inconsistencies", "internal_flight_alternative")
    assert standing(*words) == set(words)
    assert standing(*words, immigration=False) == set()


def test_a_place_needs_its_country_or_another_place_in_it():
    assert standing("hyderabad") == set() and standing("shan") == set()  # Hyderabad in Pakistan, a person called Shan
    assert standing("hyderabad", "india") == {"hyderabad", "india"} == standing("hyderabad", "india", immigration=False)
    assert standing("hyderabad", "punjab", "pakistan") == {"pakistan"}  # both are places of Pakistan too
    assert standing("lagos", "abuja") == {"lagos", "abuja"}  # two places in Nigeria


def test_a_word_with_several_meanings_needs_a_second_word_of_its_subject():
    assert standing("tripartite_test") == set()
    assert standing("tripartite_test", "toth") == {"tripartite_test", "toth"}


def test_outside_immigration_law_a_single_word_about_a_person_needs_a_second_one():
    assert standing("accountant") == {"accountant"}
    assert standing("accountant", immigration=False) == set()
    assert standing("accountant", "carpenter", immigration=False) == {"accountant", "carpenter"}


def test_words_of_other_decisions_do_not_count():
    tags = np.array([NESTING.number["term.lagos"], NESTING.number["term.abuja"]])
    assert (NESTING.placed(np.array([0, 1]), tags, np.zeros(2, dtype=bool)) < 0).all()


def test_the_topics_named_in_the_rules_are_in_the_vocabulary():
    known = {line.split("\t")[0] for line in (TAG_FILES / "old_topics.tsv").read_text(encoding="utf-8").splitlines()}
    assert all(any(key == topic or key.startswith(topic + ".") for key in known) for topic in IMMIGRATION_TOPICS)


def test_the_words_of_case_75780():
    assert standing("compelling_reasons", "refugee_claim") == {"refugee_claim"}  # reasons to stay on a permit, not an end to cessation
    assert standing("compelling_reasons", "reavailment") == {"compelling_reasons", "reavailment"}
    lines = (TAG_FILES / "tag_groups.tsv").read_text(encoding="utf-8").splitlines()
    home = dict(line.split("\t")[0:3:2] for line in lines)
    assert home["term.student_visa"] != home["term.study_permit"]


def test_the_same_words_are_the_persons_own_case_or_what_was_done_to_them():
    own, suffered = "fact.criminal_conduct_at_issue.violent_offences", "fact.country_conditions_and_harm_suffered"
    assert topic_of("assault", "serious_criminality", "internal_flight_alternative").startswith(own)
    assert topic_of("assault", "internal_flight_alternative") == f"{suffered}.crimes_suffered"
    assert topic_of("detention", "detention_review", "internal_flight_alternative").startswith("enforcement.detention")
    assert topic_of("detention", "internal_flight_alternative") == f"{suffered}.arrest_and_torture_abroad"
    assert topic_of("detention", "study_permit") == ""  # neither


def test_words_of_section_97_are_not_the_charter():
    assert topic_of("cruel_and_unusual", "internal_flight_alternative").startswith("issue.refugee_protection.person_in_need_of_protection")
    assert topic_of("the_rule_of_law") == "" and topic_of("the_rule_of_law", "charter_rights").startswith("issue.charter")


def test_every_line_of_the_corrections_names_known_words_and_topics():
    known = {line.split("\t")[0] for line in (TAG_FILES / "old_topics.tsv").read_text(encoding="utf-8").splitlines()}
    wordings = {home.tag: home.wording for home in homes()}
    lines = [line.split("\t") for line in (TAG_FILES / "nesting.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    assert len(lines) == len({line[0] for line in lines}) > 300
    for tag, wording, topic, needs, otherwise in lines:
        assert wordings[tag] == wording
        assert topic == "-" or topic in known, (wording, topic)
        assert {*needs.split(), *([otherwise] if otherwise else [])} <= known, (wording, needs, otherwise)
    assert all(sure.any() for sure, _ in NESTING.rules)  # a rule no word can meet would drop its words everywhere
