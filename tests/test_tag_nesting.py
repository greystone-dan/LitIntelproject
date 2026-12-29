"""Whether a tagged word stands under its topic: the decision has to bear it out."""

import numpy as np

from backend.ingest_v2.tag_nesting import IMMIGRATION_TOPICS, TAG_FILES, Nesting

NESTING = Nesting.of_vocabulary()


def standing(*words: str, immigration: bool = True) -> set[str]:
    """Of the words found in one decision, those that stand under their topic."""
    tags = np.array([NESTING.number[f"term.{word}"] for word in words])
    stands = NESTING.stands(np.zeros(len(tags), dtype=np.int64), tags, np.array([not immigration]))
    return {word for word, stood in zip(words, stands) if stood}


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
    assert not NESTING.stands(np.array([0, 1]), tags, np.zeros(2, dtype=bool)).any()


def test_the_topics_named_in_the_rules_are_in_the_vocabulary():
    known = {line.split("\t")[0] for line in (TAG_FILES / "old_topics.tsv").read_text(encoding="utf-8").splitlines()}
    assert all(any(key == topic or key.startswith(topic + ".") for key in known) for topic in IMMIGRATION_TOPICS)


def test_the_words_of_case_75780():
    assert standing("compelling_reasons", "refugee_claim") == {"refugee_claim"}  # reasons to stay on a permit, not an end to cessation
    assert standing("compelling_reasons", "reavailment") == {"compelling_reasons", "reavailment"}
    lines = (TAG_FILES / "tag_groups.tsv").read_text(encoding="utf-8").splitlines()
    home = dict(line.split("\t")[0:3:2] for line in lines)
    assert home["term.student_visa"] != home["term.study_permit"]
