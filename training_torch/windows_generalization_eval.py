"""Compare frozen defensive policy prompts and decoders with local GGUF models."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
from time import perf_counter

from training_torch.windows_dashboard import IMPROVED_HASH
from training_torch.windows_demo import ARTIFACTS, MODEL_FILES, verify_file
from training_torch.windows_generalization_data import LABELS, cases, prompt
from training_torch.windows_qwen import gguf_server, llama_completion, write_report
from training_torch.windows_reasoning_eval import metrics, post
from training_torch.windows_research_eval import benchmark, messages, peak_working_set_mib


GRAMMAR = 'root ::= "true" | "false" | "null"'
CONFIGURATIONS = ("compact/raw", "compact/grammar", "json/grammar")
SMOLLM2_SHA256 = "48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201"


def fingerprint(split):
    evidence = [{"row": row, "prompts": [prompt(row, style) for style in ("compact", "json")]}
                for row in split]
    return sha256(json.dumps(evidence, separators=(",", ":")).encode()).hexdigest()


def inspect(port, cases_to_inspect):
    result = {}
    for label, chat in cases_to_inspect.items():
        rendered = post(port, "apply-template", {"messages": chat})["prompt"]
        result[label] = {
            "rendered": rendered,
            "tokens": post(port, "tokenize", {"content": rendered, "parse_special": True})["tokens"],
            "raw_budgets": {},
        }
        for cap in (8, 48):
            response = post(port, "v1/chat/completions", {
                "messages": chat, "temperature": 0, "max_tokens": cap, "cache_prompt": False,
            })["choices"][0]
            result[label]["raw_budgets"][cap] = {
                "text": response["message"]["content"], "stop": response["finish_reason"],
            }
    result["literal_token_ids"] = {
        literal: post(port, "tokenize", {"content": literal, "add_special": False})["tokens"]
        for literal in LABELS
    }
    return result


def evaluate(port, suite, configuration, startup_ms, pid):
    style, decoder = configuration.split("/")
    predictions = []
    for row in suite:
        started = perf_counter()
        raw, timings = llama_completion(
            port, prompt(row, style), cache_prompt=False, grammar=GRAMMAR if decoder == "grammar" else None,
        )
        answer = raw.strip()
        predictions.append({**row, "raw": raw, "answer": answer if answer in LABELS else "invalid",
                            "latency_ms": round((perf_counter() - started) * 1000, 2), "timings": timings})
    scores = metrics(predictions)
    if decoder == "grammar" and scores["invalid"]:
        raise RuntimeError("The grammar-constrained transport did not return the required literal.")
    return {"metrics": scores, "cases": predictions,
            "performance": benchmark(predictions, startup_ms, peak_working_set_mib(pid))}


def rank(run):
    scores = run["metrics"]
    return (scores["accuracy"], scores["sensitivity"], scores["specificity"],
            -scores["unsupported_assertions"], -scores["invalid"])


def select(runs):
    model, configuration = max(runs, key=lambda key: rank(runs[key])).split(":", 1)
    return {"model": model, "configuration": configuration}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--improved", type=Path)
    cli.add_argument("--candidate", type=Path)
    cli.add_argument("--candidate-sha256")
    cli.add_argument("--smollm2-development", type=Path, help="Run a separate development-only comparison.")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--selection", type=Path, help="Frozen development report. Omit to run development only.")
    cli.add_argument("--probes", action="store_true", help="Capture decoded text and templates during development.")
    args = cli.parse_args()
    if bool(args.candidate) != bool(args.candidate_sha256):
        cli.error("Provide both the candidate and its SHA-256.")
    if args.smollm2_development:
        if args.improved or args.candidate or args.selection:
            cli.error("The alternative pretrained comparison is development-only and runs separately.")
        models = {"smollm2": (args.smollm2_development, SMOLLM2_SHA256)}
    else:
        if not args.improved:
            cli.error("Provide the pinned improved GGUF for the matched comparison.")
        models = {name: (args.bundle / file, ARTIFACTS[file]) for name, file in MODEL_FILES.items()}
        models["improved"] = (args.improved, IMPROVED_HASH)
        if args.candidate:
            models["policy-lora"] = (args.candidate, args.candidate_sha256)
    hashes = {name: verify_file(*artifact) for name, artifact in models.items()}
    server = args.bundle / "llama" / "llama-server.exe"
    runtime_hash = verify_file(server, ARTIFACTS["llama/llama-server.exe"])
    development = cases("development")
    configurations = CONFIGURATIONS
    selected = None
    if args.selection:
        frozen = json.loads(args.selection.read_text(encoding="utf-8"))
        if (frozen["status"] != "complete" or frozen["split"] != "development"
                or frozen["dataset_sha256"] != fingerprint(development) or frozen["model_sha256"] != hashes
                or frozen["runtime_sha256"] != runtime_hash or frozen["selected"] != select(frozen["runs"])):
            raise ValueError("The development selection does not match this experiment.")
        selected = frozen["selected"]
        configurations = (selected["configuration"],)
    split = "confirmation" if args.selection else "development"
    suite = cases(split) if args.selection else development
    report = {"status": "incomplete", "split": split, "os": platform.platform(),
              "model_sha256": hashes, "runtime_sha256": runtime_hash, "runs": {},
              "dataset_sha256": fingerprint(suite)}
    if args.selection:
        report["selection_sha256"] = sha256(args.selection.read_bytes()).hexdigest()
    args.out.mkdir(parents=True, exist_ok=False)
    try:
        for name, (model, _) in models.items():
            start = perf_counter()
            with gguf_server(server, model, args.out / f"{name}.log") as (port, process):
                ready_ms = (perf_counter() - start) * 1000
                if args.probes and not args.selection:
                    old = messages({"domain": "drive auditing", "observations": {"A": False, "B": True, "C": None}})
                    report.setdefault("probes", {})[name] = inspect(port, {"historical_format": old,
                                                                          "compact_format": prompt(suite[0])})
                for configuration in configurations:
                    key = f"{name}:{configuration}"
                    run = evaluate(port, suite, configuration, ready_ms, process.pid)
                    report["runs"][key] = run
                    print(key, json.dumps(run["metrics"]), flush=True)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        report["error"] = str(exc)
        write_report(args.out / "results.json", report)
        raise
    report["status"] = "complete"
    report["selected"] = selected or select(report["runs"])
    write_report(args.out / "results.json", report)
    print("Frozen development selection:", report["selected"], flush=True)


if __name__ == "__main__":
    main()
