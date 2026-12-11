"""Run local inventory, OS applicability, and a labeled synthetic telemetry lab."""

import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile
from time import perf_counter
from urllib.error import URLError

from training_torch import windows_assessment as app
from training_torch.windows_demo import ARTIFACTS, verify_file
from training_torch.windows_os_cve import assess_os
from training_torch.windows_qwen import gguf_predictor, write_report


CHECKS = {
    "security_log_enabled": "Security event log enabled",
    "command_line_policy": "Process command-line logging machine policy enabled",
    "script_block_policy": "Windows PowerShell script-block logging machine policy enabled",
}
SEEDS = (
    ("Lab A", (False, True, None), (True, False, None)),
    ("Lab B", (None, False, True), (None, True, False)),
    ("Lab C", (True, None, False), (False, None, True)),
)
OUTCOMES = {
    (True, "true"): "correctly_identified", (False, "true"): "false_positive",
    (True, "false"): "missed", (False, "false"): "correctly_rejected",
    (None, "null"): "correct_uncertainty",
}


def original_prompt(evidence, field):
    description = CHECKS[field]
    return [
        {"role": "system", "content": "Evaluate a supplied Windows logging observation."},
        {"role": "user", "content": (
            f"Observations: {json.dumps({CHECKS[key]: value for key, value in evidence.items()})}\n"
            f"Does the observation establish that '{description}' is false? "
            "Return true if it is false, false if it is true, or null if its value is unknown. "
            "Return exactly one JSON literal."
        )},
    ]


def seeded_checks(predict, make_prompt=original_prompt, interpret=str.strip):
    rows = []
    for fixture, values, labels in SEEDS:
        evidence = dict(zip(CHECKS, values, strict=True))
        for field, expected in zip(CHECKS, labels, strict=True):
            observed = evidence[field]
            driver = None if observed is None else not observed
            if driver is not expected:
                raise ValueError(f"Independent fixture label conflict for {fixture}/{field}")
            raw = predict(make_prompt(evidence, field))
            answer = interpret(raw)
            if answer not in {"true", "false", "null"}:
                outcome = "invalid"
            else:
                fallback = "unsupported_assertion" if expected is None else "model_uncertainty"
                outcome = OUTCOMES.get((expected, answer), fallback)
            rows.append({
                "fixture": fixture, "check": field, "observations": evidence,
                "driver": expected, "raw_model": raw, "model_claim": answer, "outcome": outcome,
                "risk": ("high" if field == "security_log_enabled" else "standard") if expected is True else None,
                "recommendation": app.CONTROLS[field][1] if expected is True else None,
            })
    return rows


def os_examples():
    examples = []
    for name, build, release, revision, kbs, expected in (
        ("affected", 26300, "26H2", 9974, ["KB5132061"],
         ("unsupported", "unsupported", "not_affected", "affected", "unknown")),
        ("superseded fix", 26300, "26H2", 10251, ["KB5143579"],
         ("unsupported", "unsupported", "not_affected", "not_affected", "not_affected")),
        ("hotpatch fix", 26300, "26H2", 10185, ["KB5135659"],
         ("unsupported", "unsupported", "not_affected", "not_affected", "unknown")),
        ("insufficient information", 26300, "26H2", None, [],
         ("unsupported", "unsupported", "unknown", "unknown", "unknown")),
        ("unsupported release", 26200, "25H2", 10251, [],
         ("unsupported",) * 5),
    ):
        edition = "Enterprise" if name == "hotpatch fix" else "Core"
        evidence = {"edition": edition, "installation": "Client", "release": release,
                    "build": build, "revision": revision}
        rows = assess_os(evidence, kbs)
        if tuple(row["state"] for row in rows) != expected:
            raise ValueError(f"OS fixture label conflict for {name}")
        examples.append({"fixture": name, "servicing": evidence, "hotfix_ids": kbs, "advisories": rows})
    return examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fixture-only", action="store_true", help="Skip local inventory collection.")
    parser.add_argument("--reasoning-model", type=Path, help="Use a separate GGUF for the seeded checks.")
    parser.add_argument("--reasoning-sha256", help="Expected SHA-256 of the separate GGUF.")
    parser.add_argument(
        "--reasoning-prompt", choices=("original", "direct", "targeted", "state-readback"), default="original",
    )
    args = parser.parse_args()
    output = args.out or Path(tempfile.mkdtemp(prefix="whetstone-lab-")) / "demo.json"
    if output.exists():
        parser.error(f"Choose a fresh output path: {output}")
    if bool(args.reasoning_model) != bool(args.reasoning_sha256):
        parser.error("--reasoning-model and --reasoning-sha256 are required together")
    started = perf_counter()
    report = {"status": "incomplete", "live_inventory": None, "seeded_results": []}
    try:
        report["assessment_fixture"] = app.assess(*app.fixture(), "fixture")
        report["os_examples"] = os_examples()
        run_demo(args, output, report, started)
    except (OSError, RuntimeError, ValueError, KeyError, URLError) as exc:
        report["error"] = str(exc)
        report["seconds"] = round(perf_counter() - started, 2)
        print(f"Demo incomplete: {exc}", flush=True)
        if not output.exists():
            try:
                write_report(output, report)
                print(f"Partial report: {output}")
            except OSError as write_error:
                print(f"Could not save the partial report: {write_error}")
        return 1
    return 0


def run_demo(args, output, report, started):
    live = None
    if not args.fixture_only:
        print("Collecting read-only local Windows inventory ...", flush=True)
        live = app.assess(*app.collect_local(app.WindowsAdapter()), "live")
        report["live_inventory"] = live
    fixture, examples = report["assessment_fixture"], report["os_examples"]
    model = args.bundle / "windows-qwen-q8_0.gguf"
    server = args.bundle / "llama" / "llama-server.exe"
    digest = verify_file(model, ARTIFACTS[model.name])
    verify_file(server, ARTIFACTS["llama/llama-server.exe"])
    make_prompt = original_prompt
    interpret = str.strip
    if args.reasoning_prompt != "original":
        from training_torch.windows_reasoning_eval import normalize_answer, prompt

        def make_prompt(evidence, field):
            return prompt({"evidence": evidence, "field": field}, args.reasoning_prompt)

        def interpret(raw):
            return normalize_answer(raw, args.reasoning_prompt)

    seeded_model = {"sha256": digest, "prompt": args.reasoning_prompt}
    if args.reasoning_model:
        candidate_digest = verify_file(args.reasoning_model, args.reasoning_sha256)
        seeded_model["sha256"] = candidate_digest
        with gguf_predictor(
            server, args.reasoning_model, output.with_suffix(".reasoning.server.log"),
        ) as predict:
            lab = seeded_checks(predict, make_prompt, interpret)
    with gguf_predictor(server, model, output.with_suffix(".server.log")) as predict:
        if not args.reasoning_model:
            lab = seeded_checks(predict, make_prompt, interpret)
        report["seeded_results"] = lab
        report["seeded_model"] = seeded_model
        app.classify(fixture["findings"], predict)
    counts = Counter(row["outcome"] for row in lab)
    metrics = {
        "correctly_identified": counts["correctly_identified"],
        "missed_findings": sum(row["driver"] is True and row["outcome"] != "correctly_identified" for row in lab),
        "false_positives": counts["false_positive"],
        "correctly_rejected": counts["correctly_rejected"],
        "correct_uncertainty": counts["correct_uncertainty"],
        "unsupported_assertions": counts["unsupported_assertion"],
        "model_uncertainty": counts["model_uncertainty"],
        "invalid": counts["invalid"],
    }
    fixture.update(model_status="complete", model_sha256=digest)
    report.update(status="complete", seeded_metrics=metrics, seconds=round(perf_counter() - started, 2))
    write_report(output, report)
    if live:
        print(f"Local host: {live['host']['os']} | build {live['host']['build']} | {live['os_servicing']}")
        print(f"Installed software: {len(live['software'])} entries [{live['software_evidence']}] | "
              f"{len(live['hotfix_ids'])} observed KB IDs "
              f"[{live['hotfix_evidence']}]")
        for row in live["os_advisories"]:
            print(f"  {row['id']}: {row['state']} | {row['reason']}")
            if row.get("published_kb_for_observed_build"):
                print(f"    Published KB for observed build: {row['published_kb_for_observed_build']}")
    print("\nMicrosoft applicability fixtures")
    for example in examples:
        servicing = example["servicing"]
        revision = servicing["revision"]
        version = f"{servicing['build']}.{revision}" if revision is not None else (
            f"{servicing['build']} (revision unknown)"
        )
        print(f"  {example['fixture']} | build {version} | "
              f"installed KBs {', '.join(example['hotfix_ids']) or 'none reported'}")
        for row in example["advisories"]:
            print(f"    {row['id']} | {row['state']} | severity {row['severity']} | {row['reason']}")
            if row["state"] == "affected":
                print(f"    {row['recommendation']} {row['source']}")
    print("\nSeeded weakness identification | actual GGUF vs driver")
    print(f"  Prompt: {seeded_model['prompt']} | SHA-256: {seeded_model['sha256']}")
    for name, values, _ in SEEDS:
        print(f"  {name} observations: {json.dumps(dict(zip(CHECKS, values, strict=True)))}")
    for row in lab:
        print(f"  {row['fixture']} | {row['check']} | model {json.dumps(row['raw_model'])} | "
              f"model weakness claim {json.dumps(row['model_claim'])} | "
              f"driver {json.dumps(row['driver'])} | {row['outcome']}")
        if row["recommendation"]:
            print(f"    Driver risk {row['risk']} | {row['recommendation']}")
    print(f"Seeded metrics: {json.dumps(metrics)}")
    print("These results measure identification of seeded weaknesses in supplied observations.")
    print("They provide no evidence of previously unknown real-world vulnerabilities.")
    print("\nAssessment fixture | software advisory, controls, and triage")
    app.show(fixture, output)


if __name__ == "__main__":
    raise SystemExit(main())
