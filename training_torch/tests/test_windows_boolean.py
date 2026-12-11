import json

import pytest

from training_torch.windows_boolean import (
    TRAIN_RULES, build_dataset, evaluated_cases, observation_evidence, score,
)


def test_holdout_has_disjoint_facts_and_independently_checked_gold(tmp_path):
    directory = tmp_path / "dataset"
    train, holdout = build_dataset(directory)
    assert len(train) == 144
    assert len(holdout) == 28
    assert sum(case["gold"] for case in holdout) == 14
    assert {tuple(case["evidence"].items()) for case in train}.isdisjoint(
        tuple(case["evidence"].items()) for case in holdout
    )
    assert {case["rule"] for case in train} == set(TRAIN_RULES)
    assert len({case["rule"] for case in holdout} - set(TRAIN_RULES)) == 3

    eval_file = directory / "eval" / "defensive.jsonl"
    assert evaluated_cases(eval_file) == holdout
    holdout[0]["gold"] = not holdout[0]["gold"]
    eval_file.write_text("\n".join(map(json.dumps, holdout)), encoding="utf-8")
    with pytest.raises(ValueError, match="Gold/oracle disagreement"):
        evaluated_cases(eval_file)


def test_boolean_scoring_rejects_non_boolean_generation(tmp_path):
    _, holdout = build_dataset(tmp_path / "dataset")
    outputs = iter([" true\n", "True", '"false"', "false"])
    report = score(holdout[:4], lambda _: next(outputs))
    assert report["by_rule"] == {"both": {"correct": 2, "invalid": 2, "total": 4}}
    assert [row["answer"] for row in report["cases"]] == [True, None, None, False]


def test_missing_telemetry_is_not_treated_as_false():
    with pytest.raises(ValueError, match="complete Boolean"):
        observation_evidence({"security_log_enabled": False})
