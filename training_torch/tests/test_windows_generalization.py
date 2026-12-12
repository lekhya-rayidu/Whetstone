from collections import Counter

import pytest

from training_torch.windows_generalization_data import cases, closed_form, prompt, verified_outcome
from training_torch.windows_generalization_eval import fingerprint, select


def test_generalization_splits_are_balanced_and_disjoint():
    domains, prompts, hashes = set(), set(), set()
    for name, count in (("train", 576), ("development", 36), ("confirmation", 96)):
        rows = cases(name)
        assert Counter(row["expected"] for row in rows) == dict.fromkeys(("true", "false", "null"), count // 3)
        names = {row["domain"] for row in rows}
        contents = {tuple(message["content"] for message in prompt(row)) for row in rows}
        assert len(contents) == count
        assert not (names & domains or contents & prompts)
        assert fingerprint(rows) not in hashes
        assert all(row["id"] not in " ".join(message["content"] for message in prompt(row)) for row in rows)
        domains.update(names)
        prompts.update(contents)
        hashes.add(fingerprint(rows))


@pytest.mark.parametrize(("rule", "values", "expected"), (
    ("all", (True, "conflict", False), "true"),
    ("any", (True, "conflict", None), "false"),
    ("threshold", (True, "conflict", False), "null"),
    ("conditional", (False, None, True), "false"),
    ("conditional", ("conflict", False, True), "null"),
    ("conditional", (None, None, False), "true"),
))
def test_separate_policy_oracles(rule, values, expected):
    assert verified_outcome(rule, values) == closed_form(rule, values) == expected


def test_selection_uses_development_metrics_and_preserves_sensitivity_on_ties():
    common = {"accuracy": .50, "specificity": .50, "unsupported_assertions": 2, "invalid": 0}
    assert select({
        "baseline:compact/raw": {"metrics": {**common, "sensitivity": .25}},
        "policy-lora:compact/grammar": {"metrics": {**common, "sensitivity": .50}},
    }) == {"model": "policy-lora", "configuration": "compact/grammar"}
