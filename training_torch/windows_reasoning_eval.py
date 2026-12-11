"""Offline prompt and model comparison on disjoint synthetic telemetry cases."""

import argparse
from collections import Counter
import json
from pathlib import Path
from urllib.request import Request

from training_torch.windows_demo import ARTIFACTS, MODEL_FILES, verify_file
from training_torch.windows_lab import CHECKS, SEEDS, original_prompt
from training_torch.windows_qwen import LOOPBACK, NEW_TOKENS, gguf_predictor, write_report


FORMATS = ("original", "direct", "structured")
VALUES = (False, True, None)
# Two complete rotations per split. Each control has two positive, two
# negative, and two unknown labels in each split. The original demo is held out.
SPLITS = {"development": ((0, 0, 1), (0, 1, 1)), "final": ((0, 0, 2), (0, 2, 2)),
          "confirmation": ((0, 0, 0), (0, 1, 0))}
LABELS = {False: "true", True: "false", None: "null"}


def cases(split):
    return [
        {"id": f"{split}-{orbit}-{shift}-{field}", "evidence": dict(zip(CHECKS, values)),
         "field": field, "expected": LABELS[value]}
        for orbit, seed in enumerate(SPLITS[split])
        for shift in range(3)
        for values in [tuple(VALUES[(item + shift) % 3] for item in seed)]
        for field, value in zip(CHECKS, values)
    ]


def prompt(case, style):
    evidence, field = case["evidence"], case["field"]
    descriptions = case.get("descriptions", CHECKS)
    if style == "original":
        return original_prompt(evidence, field)
    control = descriptions[field].removesuffix(" enabled")
    question = f"Is {control} disabled?"
    if style == "state-readback":
        record = {"requested_control": field, "enabled_observations": evidence}
        return [
            {"role": "system", "content": "Read back one value from the supplied JSON."},
            {"role": "user", "content": (
                f"{json.dumps(record)}\nReturn the recorded value for {field} from enabled_observations. "
                "Copy the JSON literal exactly: true, false, or null."
            )},
        ]
    if style == "direct":
        observed = json.dumps({descriptions[key]: value for key, value in evidence.items()})
        facts = f"Observed enabled flags: {observed}"
    elif style == "targeted":
        states = {True: "ON", False: "OFF", None: "UNOBSERVED"}
        facts = json.dumps({
            "requested_control": control,
            "observed_setting": states[evidence[field]],
            "other_observations": {descriptions[key]: states[value] for key, value in evidence.items() if key != field},
        })
        return [
            {"role": "system", "content": "Classify the observed setting of the requested control."},
            {"role": "user", "content": (
                f"{facts}\nIs the requested control off? Answer only true for OFF, "
                "false for ON, or null for UNOBSERVED."
            )},
        ]
    else:
        # Keep the full fixture so development and final prompts remain disjoint.
        states = {False: "disabled", True: "enabled", None: "unobserved"}
        facts = json.dumps({
            "target": field, "observations": {key: states[value] for key, value in evidence.items()},
        })
    return [
        {"role": "system", "content": "Answer a Windows logging question using only the observation."},
        {"role": "user", "content": (
            f"{facts}\n{question}\nAnswer with one JSON literal: true, false, or null "
            "for an unknown or unobserved value."
        )},
    ]


def metrics(rows):
    counts = Counter((row["expected"], row["answer"]) for row in rows)
    totals = Counter(row["expected"] for row in rows)
    tp, tn, unknown = (counts[(value, value)] for value in ("true", "false", "null"))
    return {
        "total": len(rows), "tp": tp, "tn": tn, "correct_unknown": unknown,
        "fp": counts[("false", "true")], "fn": counts[("true", "false")],
        "missed_weaknesses": totals["true"] - tp,
        "abstentions": sum(row["answer"] == "null" for row in rows),
        "abstentions_on_known": counts[("true", "null")] + counts[("false", "null")],
        "unsupported_assertions": counts[("null", "true")] + counts[("null", "false")],
        "invalid": sum(row["answer"] == "invalid" for row in rows),
        "sensitivity": tp / totals["true"], "specificity": tn / totals["false"],
        "accuracy": (tp + tn + unknown) / len(rows),
    }


def evaluate(predict, suite, style):
    rows = []
    for case in suite:
        raw = predict(prompt(case, style))
        answer = normalize_answer(raw, style)
        rows.append({**case, "raw": raw, "answer": answer if answer in LABELS.values() else "invalid"})
    return {"metrics": metrics(rows), "cases": rows}


def normalize_answer(raw, style):
    answer = raw.strip()
    if style == "state-readback":
        # The model reports the observed enabled flag. Invert only valid
        # Booleans to score the distinct claim that the control is disabled.
        return {"true": "false", "false": "true"}.get(answer, answer)
    return answer


def post(port, endpoint, body):
    request = Request(f"http://127.0.0.1:{port}/{endpoint}", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    with LOOPBACK.open(request, timeout=15) as response:
        return json.load(response)


def inspect_server(port, example):
    observations = {}
    for style in FORMATS:
        chat = prompt(example, style)
        rendered = post(port, "apply-template", {"messages": chat})["prompt"]
        tokens = post(port, "tokenize", {"content": rendered, "parse_special": True})["tokens"]
        observations[style] = {"messages": chat, "rendered": rendered, "token_ids": tokens}
    observations["literal_token_ids"] = {
        literal: post(port, "tokenize", {"content": literal, "add_special": False})["tokens"]
        for literal in ("true", "false", "null")
    }
    return observations


def selection_key(result):
    scores = result["metrics"]
    return (scores["sensitivity"] + scores["specificity"], scores["accuracy"],
            -scores["unsupported_assertions"], -scores["invalid"])


def continuation(args, server, hashes, model_paths):
    previous = json.loads(args.development_report.read_text(encoding="utf-8"))
    if previous["artifacts"] != hashes:
        raise ValueError("The development report does not match the verified comparison artifacts.")
    selected = previous["selected"]
    _, style = selected.split("/")
    incumbent = previous["runs"][selected]
    candidate_hash = verify_file(args.candidate, args.candidate_sha256)
    print(f"Evaluating bounded LoRA continuation with the frozen {style} prompt", flush=True)
    with gguf_predictor(server, args.candidate, args.out / "dev-candidate.log") as predict:
        candidate = evaluate(predict, cases("development"), style)
        if args.aligned_confirmation:
            readback = evaluate(predict, cases("development"), "state-readback")
            if selection_key(readback) > selection_key(candidate):
                style, candidate = "state-readback", readback
    accepted = selection_key(candidate) > selection_key(incumbent)
    candidate_style = style
    if not accepted:
        _, style = selected.split("/")
    paths = {**model_paths, "continuation": args.candidate}
    chosen = "continuation" if accepted else selected.split("/")[0]
    write_report(args.out / "selection.json", {
        "artifacts": {**hashes, "continuation": candidate_hash},
        "prompt": style, "selected_before_confirmation": chosen,
        "incumbent": {"configuration": selected, "metrics": incumbent["metrics"]},
        "continuation": candidate, "continuation_prompt": candidate_style,
    })
    print(f"Frozen continuation selection: {chosen}/{style}", flush=True)
    results = {}
    suite = transfer_cases(aligned=True) if args.aligned_confirmation else cases("confirmation")
    for model, path in paths.items():
        with gguf_predictor(server, path, args.out / f"confirmation-{model}.log") as predict:
            results[model] = evaluate(predict, suite, style)
        print(f"Confirmation {model}/{style}: {results[model]['metrics']}", flush=True)
    write_report(args.out / "confirmation.json", {
        "selected_before_confirmation": chosen, "prompt": style, "runs": results,
    })


def transfer_cases(readback=False, aligned=False):
    rows = []
    groups = (
        (("Security audit log forwarding", "Firewall dropped-packet logging", "Defender event collection"),
         (0, 1, 2)),
        (("Account lockout auditing", "Scheduled task audit logging", "DNS diagnostic logging"), (0, 0, 2)),
    ) if not readback else (
        (("privilege_use_audit", "registry_audit", "endpoint_alert_forwarding"), (0, 2, 1)),
        (("driver_event_collection", "device_control_logging", "remote_session_audit"), (0, 1, 0)),
    )
    if aligned:
        groups = (
            (("system_integrity_audit", "PowerShell module auditing", "AppLocker event collection"),
             (0, 1, 2)),
            (("kernel_event_forwarding", "Authentication diagnostics", "Sandbox audit logging"), (0, 2, 2)),
        )
    for index, (names, orbit) in enumerate(groups):
        keys = names if readback or aligned else ("first", "second", "third")
        descriptions = dict(zip(keys, names))
        for shift in range(3):
            evidence = dict(zip(descriptions, (VALUES[(item + shift) % 3] for item in orbit)))
            for field, value in evidence.items():
                rows.append({"id": f"transfer-{index}-{shift}-{field}", "evidence": evidence,
                             "field": field, "expected": LABELS[value], "descriptions": descriptions})
    return rows


def targeted_followup(args, server, hashes, model_paths, new_style):
    previous = json.loads(args.development_report.read_text(encoding="utf-8"))
    if previous["artifacts"] != hashes:
        raise ValueError("Development artifact hashes differ.")
    development = {previous["selected"]: previous["runs"][previous["selected"]]}
    for model, path in model_paths.items():
        with gguf_predictor(server, path, args.out / f"dev-{model}.log") as predict:
            development[f"{model}/{new_style}"] = evaluate(predict, cases("development"), new_style)
    winner = max(development, key=lambda name: selection_key(development[name]))
    write_report(args.out / "selection.json", {"selected": winner, "runs": development, "artifacts": hashes})
    print(f"Frozen transfer selection: {winner}", flush=True)
    _, style = winner.split("/")
    results = {}
    for model, path in model_paths.items():
        with gguf_predictor(server, path, args.out / f"transfer-{model}.log") as predict:
            for candidate_style in dict.fromkeys((style, "direct")):
                name = f"{model}/{candidate_style}"
                results[name] = evaluate(predict, transfer_cases(readback=new_style == "state-readback"), candidate_style)
                print(f"Transfer {name}: {results[name]['metrics']}", flush=True)
    write_report(args.out / "transfer.json", {"selected": winner, "runs": results})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--candidate", type=Path)
    cli.add_argument("--candidate-sha256")
    cli.add_argument("--development-report", type=Path)
    cli.add_argument("--aligned-confirmation", action="store_true")
    followups = cli.add_mutually_exclusive_group()
    followups.add_argument("--targeted-followup", action="store_true")
    followups.add_argument("--readback-followup", action="store_true")
    args = cli.parse_args()
    followup = args.targeted_followup or args.readback_followup
    if args.aligned_confirmation and not args.candidate:
        cli.error("--aligned-confirmation requires a candidate GGUF")
    if followup and (not args.development_report or args.candidate or args.candidate_sha256):
        cli.error("A prompt follow-up requires only --development-report")
    if not followup and len([
        value for value in (args.candidate, args.candidate_sha256, args.development_report) if value
    ]) not in (0, 3):
        cli.error("--candidate, --candidate-sha256 and --development-report belong together")
    args.out.mkdir(parents=True, exist_ok=False)
    server = args.bundle / "llama" / "llama-server.exe"
    hashes = {name: verify_file(args.bundle / name, digest) for name, digest in ARTIFACTS.items()}
    model_paths = {model: args.bundle / name for model, name in MODEL_FILES.items()}
    if followup:
        new_style = "state-readback" if args.readback_followup else "targeted"
        targeted_followup(args, server, hashes, model_paths, new_style)
        return
    if args.candidate:
        continuation(args, server, hashes, model_paths)
        return
    development = cases("development")
    dev_vectors = {tuple(case["evidence"].values()) for case in development}
    final_vectors = {tuple(case["evidence"].values()) for case in cases("final")}
    old_vectors = {values for _, values, _ in SEEDS}
    if (dev_vectors & final_vectors) or ((dev_vectors | final_vectors) & old_vectors):
        raise ValueError("Synthetic split overlap.")
    dev, inspection = {}, {}
    for model, filename in MODEL_FILES.items():
        def inspect(port):
            inspection[model] = inspect_server(port, development[0])

        with gguf_predictor(
            server, args.bundle / filename, args.out / f"dev-{model}.log", inspect=inspect,
        ) as predict:
            for style in FORMATS:
                result = evaluate(predict, development, style)
                dev[f"{model}/{style}"] = result
                print(f"Development {model}/{style}: {result['metrics']}", flush=True)
    winner = max(dev, key=lambda name: selection_key(dev[name]))
    write_report(args.out / "development.json", {
        "artifacts": hashes, "temperature": 0, "max_new_tokens": NEW_TOKENS,
        "selection_rule": "Max sensitivity + specificity, then accuracy, fewer unsupported assertions "
                          "and invalid outputs. Exact ties favor first-listed baseline then prompt order.",
        "selected": winner, "runs": dev, "template_and_tokens": inspection,
    })
    print(f"Frozen selection: {winner}", flush=True)

    final = cases("final")
    _, chosen = winner.split("/")
    results = {}
    for model, filename in MODEL_FILES.items():
        styles = dict.fromkeys((chosen, "original")) if model == "tuned" else (chosen,)
        with gguf_predictor(server, args.bundle / filename, args.out / f"final-{model}.log") as predict:
            for style in styles:
                result = evaluate(predict, final, style)
                results[f"{model}/{style}"] = result
                print(f"Final {model}/{style}: {result['metrics']}", flush=True)
    write_report(args.out / "final.json", {"selected_on_development": winner, "runs": results})


if __name__ == "__main__":
    main()
