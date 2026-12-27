from collections import Counter

from fieldline import extract as x


def test_there_are_30_distinct_synthetic_cases():
    cases = x.load_hard_cases()
    assert [c.id for c in cases] == [f"hard-{i:02}" for i in range(1, 31)]
    assert all(c.synthetic for c in cases)
    assert max(Counter(c.scenario for c in cases).values()) == 1
    assert max(Counter(c.narrative for c in cases).values()) == 1


def test_expectations_make_sense():
    for c in x.load_hard_cases():
        assert not set(c.expected.required_codes) & set(c.expected.optional_codes), c.id
        assert c.expected.components and c.expected.outcomes, c.id
        assert all(q in c.narrative for q in c.expected.misleading_quotes), c.id
        assert 40 <= len(c.narrative) <= 4000, c.id


def test_prompt_example_does_not_give_away_a_case():
    shown = x.EXAMPLE_ANSWER["component"]["value"]
    assert all(shown not in c.expected.components for c in x.load_hard_cases())
