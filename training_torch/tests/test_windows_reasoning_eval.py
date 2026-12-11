from collections import Counter

from training_torch.windows_reasoning_eval import (
    FORMATS, cases, metrics, normalize_answer, prompt, transfer_cases,
)
from training_torch.windows_reasoning_train import training_rows


def test_splits_have_balanced_labels_and_disjoint_prompts():
    dev, final = cases("development"), cases("final")
    for suite in (dev, final):
        assert Counter(row["expected"] for row in suite) == {"true": 6, "false": 6, "null": 6}
    for style in FORMATS:
        dev_prompts = {prompt(row, style)[1]["content"] for row in dev}
        final_prompts = {prompt(row, style)[1]["content"] for row in final}
        assert len(dev_prompts) == len(final_prompts) == 18
        assert dev_prompts.isdisjoint(final_prompts)


def test_metrics_keep_abstention_separate_from_false_negatives():
    pairs = [
        ("true", "true"), ("true", "false"), ("true", "null"),
        ("false", "false"), ("false", "true"), ("false", "invalid"),
        ("null", "null"), ("null", "true"), ("null", "null"),
    ]
    result = metrics([{"expected": expected, "answer": answer} for expected, answer in pairs])
    assert result["sensitivity"] == result["specificity"] == 1 / 3
    assert result["accuracy"] == 4 / 9
    assert result["missed_weaknesses"] == 2
    assert result["fn"] == result["fp"] == result["abstentions_on_known"] == 1
    assert result["abstentions"] == 3
    assert result["unsupported_assertions"] == result["invalid"] == 1


def test_training_and_confirmation_states_are_separate():
    train = training_rows()
    assert Counter(row["answer"] for row in train) == {"true": 48, "false": 48, "null": 48}
    assert Counter(row["answer"] for row in training_rows(prompt_aligned=True)) == {
        "true": 48, "false": 48, "null": 48,
    }
    vectors = {tuple(row["values"]) for row in train}
    for split in ("development", "final", "confirmation"):
        held = {tuple(row["evidence"].values()) for row in cases(split)}
        assert vectors.isdisjoint(held)
        vectors.update(held)


def test_targeted_transfer_prompts_are_disjoint_and_balanced():
    transfer = transfer_cases()
    assert Counter(row["expected"] for row in transfer) == {"true": 6, "false": 6, "null": 6}
    final_prompts = {prompt(row, "targeted")[1]["content"] for row in transfer}
    assert len(final_prompts) == 18
    assert final_prompts.isdisjoint(
        prompt(row, "targeted")[1]["content"] for row in cases("development")
    )


def test_readback_converts_only_valid_enabled_values_to_weakness_claims():
    assert [normalize_answer(raw, "state-readback") for raw in (
        " true ", "false", "null", "False", "false because disabled",
    )] == ["false", "true", "null", "False", "false because disabled"]
    assert Counter(row["expected"] for row in transfer_cases(readback=True)) == {
        "true": 6, "false": 6, "null": 6,
    }
