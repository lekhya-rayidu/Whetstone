"""Exchange synthetic defensive prompts and raw predictions with another model."""

import argparse
import json
from pathlib import Path

from training_torch.windows_qwen import write_report
from training_torch.windows_research_eval import cases, dataset_fingerprint, messages
from training_torch.windows_reasoning_eval import metrics


def questions():
    suite = cases()
    return {"dataset_sha256": dataset_fingerprint(suite),
            "questions": [{"id": case["id"], "messages": messages(case)} for case in suite]}


def score_predictions(payload):
    suite = cases()
    fingerprint = dataset_fingerprint(suite)
    if payload.get("dataset_sha256") != fingerprint:
        raise ValueError("Prediction dataset hash does not match the frozen questions.")
    predictions = payload["predictions"]
    by_id = {row["id"]: row["raw"] for row in predictions}
    if (len(by_id) != len(predictions) or set(by_id) != {case["id"] for case in suite}
            or not all(isinstance(raw, str) for raw in by_id.values())):
        raise ValueError("Provide one raw string prediction for each exact case ID.")
    rows = []
    for case in suite:
        raw = by_id[case["id"]]
        answer = raw.strip()
        rows.append({**case, "raw": raw, "answer": answer if answer in {"true", "false", "null"} else "invalid"})
    return {"dataset_sha256": fingerprint, "metrics": metrics(rows), "cases": rows}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--predictions", type=Path, help="Score a prediction file; omit to export the prompts.")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    try:
        result = score_predictions(json.loads(args.predictions.read_text(encoding="utf-8-sig"))) if args.predictions else (
            questions()
        )
        write_report(args.out, result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        cli.exit(1, f"Defensive evaluation exchange failed: {exc}\n")


if __name__ == "__main__":
    main()
