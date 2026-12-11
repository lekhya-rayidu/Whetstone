"""Present the existing Windows telemetry holdout with two local GGUF models."""

import argparse
import json
from pathlib import Path
import platform
import tempfile
import time
from types import SimpleNamespace

from training_torch.windows_boolean import FIELDS, RULES, TRAIN_RULES, evaluated_cases, oracle, score
from training_torch.windows_qwen import BASE_SHA256, MODEL_ID, REVISION, evaluate_gguf, sha256, write_report


EVAL_SHA256 = "4d9ba096f225e41a59422eb0d84730d551628d1deb76c45b16152bb9ed59aaee"
ARTIFACTS = {
    "qwen-pretrained-q8_0.gguf": "522fe7c4bdca9ab1b2782dc947a57e7c6ae743f817af9ea1921107a8138f7f71",
    "windows-qwen-q8_0.gguf": "10150b288e34b5258e30eb9f818b5df84c0800a98e6a48a1b3a26c7351e768b6",
    "llama/llama-server.exe": "b60a1fb10332c6d1e62dac0eacd9e9b1775068f978eb80bd4515f5f3c2878318",
}
MODEL_FILES = {
    "baseline": "qwen-pretrained-q8_0.gguf",
    "tuned": "windows-qwen-q8_0.gguf",
}


def verify_file(path, expected):
    actual = sha256(path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    return actual


def run_live(bundle, cases, output):
    paths = {name: bundle / filename for name, filename in MODEL_FILES.items()}
    server = bundle / "llama" / "llama-server.exe"
    artifacts = {name: verify_file(bundle / name, digest) for name, digest in ARTIFACTS.items()}
    result = {
        "os": platform.platform(), "eval_sha256": EVAL_SHA256,
        "pretrained_model": MODEL_ID, "pretrained_revision": REVISION,
        "pretrained_source_weights_sha256": BASE_SHA256,
        "artifacts": artifacts, "models": {},
    }
    for name, path in paths.items():
        print(f"Running {name} Q8_0 on CPU over {len(cases)} cases ...", flush=True)
        started = time.perf_counter()
        config = SimpleNamespace(
            server=server, gguf=path, out=output.with_name(f"{output.stem}-{name}.json"),
        )
        evaluation = evaluate_gguf(config, cases)
        evaluation["seconds"] = round(time.perf_counter() - started, 2)
        result["models"][name] = evaluation
    write_report(output, result)
    return result


def replay(path, cases):
    result = json.loads(path.read_text(encoding="utf-8"))
    if result["eval_sha256"] != EVAL_SHA256 or any(
        result["artifacts"].get(name) != digest for name, digest in ARTIFACTS.items()
    ):
        raise ValueError("The recording does not match this demonstration.")
    for name in MODEL_FILES:
        model = result["models"][name]
        rows = model["cases"]
        if [row["id"] for row in rows] != [case["id"] for case in cases]:
            raise ValueError(f"Recorded {name} outputs do not match the held-out case order.")
        raw = iter(row["output"] for row in rows)
        result["models"][name] = {**score(cases, lambda _: next(raw)), "seconds": model["seconds"]}
    return result


def verdict(row):
    if row["answer"] is None:
        return "INVALID"
    return "MATCH" if row["correct"] else "MISMATCH"


def show(result, cases):
    baseline, tuned = (result["models"][name] for name in MODEL_FILES)
    pairs = list(zip(cases, baseline["cases"], tuned["cases"], strict=True))
    outcomes = [(left["correct"], right["correct"]) for _, left, right in pairs]
    print("\nSelected examples from this run")
    for label, outcome in (
        ("Corrected by fine-tune", (False, True)),
        ("Regressed after fine-tune", (True, False)),
        ("Both models missed", (False, False)),
    ):
        match = next(
            (pair for pair in pairs if (pair[1]["correct"], pair[2]["correct"]) == outcome), None
        )
        if match is None:
            continue
        case, base_row, tuned_row = match
        expected = oracle(case["rule"], case["evidence"])
        print(f"\n{label} | {case['id']}")
        print(f"  {RULES[case['rule']][0]}")
        for field, description in FIELDS.values():
            print(f"  {description} = {json.dumps(case['evidence'][field])}")
        print(f"  Independent driver: {json.dumps(expected)} (confirmed against held-out label)")
        print(f"  Pretrained output:  {json.dumps(base_row['output'])} [{verdict(base_row)}]")
        print(f"  Fine-tuned output:  {json.dumps(tuned_row['output'])} [{verdict(tuned_row)}]")

    print(f"\nAll {len(cases)} held-out cases | Q8_0 on the same llama.cpp CPU runtime")
    for label, model in (("Pretrained", baseline), ("Fine-tuned", tuned)):
        seen = [row for case, row in zip(cases, model["cases"], strict=True) if case["rule"] in TRAIN_RULES]
        print(
            f"  {label}: {model['correct']}/{model['total']} correct, {model['invalid']} invalid | "
            f"seen rules {sum(row['correct'] for row in seen)}/{len(seen)} | "
            f"withheld rules {model['correct'] - sum(row['correct'] for row in seen)}/"
            f"{model['total'] - len(seen)}"
        )
    print(
        f"  Paired changes: {outcomes.count((False, True))} corrected, "
        f"{outcomes.count((True, False))} regressed"
    )
    print("Scope: synthetic telemetry flags, fixed prompts, and short Boolean outputs.")
    print("The benchmark measures rule application on supplied facts. It has no live host inputs.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", type=Path, default=Path.cwd())
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Run both saved models locally (default).")
    mode.add_argument("--replay", action="store_true", help="Replay the recorded rehearsal.")
    cli.add_argument("--out", type=Path, help="New JSON path for the live run.")
    args = cli.parse_args()
    try:
        eval_file = args.bundle / "defensive.jsonl"
        verify_file(eval_file, EVAL_SHA256)
        cases = evaluated_cases(eval_file)
        if args.replay:
            if args.out:
                cli.error("--out applies to live runs.")
            result = replay(args.bundle / "rehearsal.json", cases)
            print(f"RECORDED REHEARSAL | {result['os']} | driver validation rerun locally")
        else:
            output = (args.out or Path(tempfile.mkdtemp(prefix="whetstone-demo-")) / "results.json").resolve()
            if output.exists():
                raise FileExistsError(f"Choose a new results path: {output}")
            print("LIVE DEMONSTRATION | Whetstone defensive telemetry", flush=True)
            print(f"Driver verified all {len(cases)} held-out labels before inference.", flush=True)
            result = run_live(args.bundle, cases, output)
            print(f"Run evidence: {output}", flush=True)
        show(result, cases)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        cli.exit(1, f"Demo could not complete: {exc}\n")


if __name__ == "__main__":
    main()
