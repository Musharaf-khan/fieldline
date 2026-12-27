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


def test_no_prompt_example_shares_a_problem_and_part_with_a_hard_case():
    for _, reply in x.EXAMPLES:
        codes = {c["code"] for c in reply["problem_codes"]}
        for case in x.load_hard_cases():
            same = codes & set(case.expected.required_codes) and reply["component"]["value"] in case.expected.components
            assert not same, case.id
