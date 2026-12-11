from collections import Counter

import pytest

from training_torch.windows_defensive_contract import questions, score_predictions
from training_torch.windows_research_eval import benchmark, cases, driver, messages


def test_research_set_is_balanced_and_labels_stay_out_of_prompts():
    suite = cases()
    assert len(suite) == len({item["id"] for item in suite}) == 96
    assert Counter(item["expected"] for item in suite) == {"true": 32, "false": 32, "null": 32}
    assert len({item["domain"] for item in suite}) == 8
    for item in suite:
        assert driver(item["observations"].values()) == item["expected"]
        assert item["id"] not in str(messages(item))


def test_benchmark_keeps_missing_runtime_timings_unknown():
    result = benchmark([{"latency_ms": 5, "timings": {}}], 123, None)
    assert result["timing_samples"] == 0
    assert result["prompt_tokens_per_second"] is None
    assert result["generation_tokens_per_second"] is None
    assert result["latency_p50_ms"] == result["latency_p95_ms"] == 5


def test_exchange_omits_labels_and_rejects_duplicate_case_ids():
    exported = questions()
    assert len(exported["questions"]) == 96
    assert all(set(row) == {"id", "messages"} for row in exported["questions"])
    payload = {"dataset_sha256": exported["dataset_sha256"],
               "predictions": [{"id": row["id"], "raw": "null"} for row in exported["questions"]]}
    assert score_predictions(payload)["metrics"]["correct_unknown"] == 32
    payload["predictions"].append(payload["predictions"][0])
    with pytest.raises(ValueError, match="one raw string"):
        score_predictions(payload)
