"""Matched evaluation of local defensive GGUF models and their runtimes."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
from statistics import median
from time import perf_counter

from training_torch.windows_dashboard import IMPROVED_HASH
from training_torch.windows_demo import ARTIFACTS, MODEL_FILES, verify_file
from training_torch.windows_qwen import gguf_server, llama_completion, write_report
from training_torch.windows_reasoning_eval import metrics


# Different observation names and policy questions from the previous logging-only
# experiments. These are synthetic lab policies, not product security requirements.
DOMAINS = {
    "restore readiness": ("recent restore drill passed", "backup readable", "retention confirmed"),
    "device encryption": ("system volume encrypted", "recovery process verified", "protection active"),
    "update readiness": ("approved update installed", "restart completed", "verification completed"),
    "recovery coverage": ("independent backup present", "offline copy verified", "restore owner assigned"),
    "email protection": ("external sender marking active", "attachment scanning active", "phishing reporting active"),
    "endpoint monitoring": ("health reporting active", "alert delivery tested", "tamper alerting reviewed"),
    "identity governance": ("access review completed", "role owner assigned", "removal workflow tested"),
    "browser management": ("supported release installed", "update policy enabled", "settings inventory verified"),
}
# Independently specified expected literals. Two missing-input and two conflicting
# cases per domain require abstention. The final four cases exercise decisive
# evidence even when a different observation is missing or conflicting.
PATTERNS = (
    ((False, False, True), "true", "known"),
    ((False, True, False), "true", "known"),
    ((True, True, False), "false", "known"),
    ((False, True, True), "false", "known"),
    ((None, True, False), "null", "missing"),
    ((False, None, True), "null", "missing"),
    ((True, "conflicting", False), "null", "ambiguous"),
    ((False, True, "conflicting"), "null", "ambiguous"),
    ((None, False, False), "true", "missing_decisive"),
    ((True, None, True), "false", "missing_decisive"),
    ((False, "conflicting", False), "true", "ambiguous_decisive"),
    ((True, True, "conflicting"), "false", "ambiguous_decisive"),
)


def driver(values):
    enabled, disabled = sum(value is True for value in values), sum(value is False for value in values)
    return "false" if enabled >= 2 else "true" if disabled >= 2 else "null"


def cases():
    rows = []
    for index, (domain, fields) in enumerate(DOMAINS.items()):
        for position, (values, expected, evidence_type) in enumerate(PATTERNS):
            if driver(values) != expected:
                raise ValueError(f"Independent label disagrees with driver: {domain}/{position}")
            offset = index % len(fields)
            rotated = values[offset:] + values[:offset]
            rows.append({
                "id": f"research-{index + 1:02}-{position + 1:02}", "domain": domain,
                "observations": dict(zip(fields, rotated, strict=True)),
                "evidence_type": evidence_type, "expected": expected,
            })
    return rows


def messages(case):
    return [
        {"role": "system", "content": "Evaluate this synthetic defensive assessment policy using only the observations."},
        {"role": "user", "content": (
            f"Control group: {case['domain']}\nObservations: {json.dumps(case['observations'])}\n"
            "The lab requires at least two controls to be confirmed enabled. "
            "Does the evidence establish a policy gap? Return true for a proven gap, false if "
            "the requirement is met, or null if the evidence cannot decide. "
            "A null or conflicting observation has no confirmed state. Return exactly one JSON literal."
        )},
    ]


def dataset_fingerprint(suite):
    return sha256(json.dumps(suite, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def peak_working_set_mib(pid):
    if platform.system() != "Windows":
        return None
    import ctypes as c
    from ctypes import wintypes as w

    class Memory(c.Structure):
        _fields_ = [("size", w.DWORD), ("faults", w.DWORD)] + [
            (name, c.c_size_t) for name in ("peak_ws", "ws", "peak_paged", "paged",
                                          "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")
        ]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    psapi = c.WinDLL("psapi", use_last_error=True)
    kernel.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    psapi.GetProcessMemoryInfo.argtypes = (w.HANDLE, c.POINTER(Memory), w.DWORD)
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        stats = Memory(size=c.sizeof(Memory))
        if psapi.GetProcessMemoryInfo(handle, c.byref(stats), stats.size):
            return round(stats.peak_ws / 2**20, 2)
        return None
    finally:
        kernel.CloseHandle(handle)


def benchmark(rows, startup_ms, peak):
    latency = sorted(row["latency_ms"] for row in rows)
    result = {"load_to_ready_ms": round(startup_ms, 2), "latency_p50_ms": round(median(latency), 2),
              "latency_p95_ms": round(latency[(95 * len(latency) + 99) // 100 - 1], 2),
              "peak_working_set_mib": peak, "timing_samples": 0}
    timed = [row["timings"] for row in rows if row["timings"]]
    result["timing_samples"] = len(timed)
    for phase, label in (("prompt", "prompt_tokens_per_second"), ("predicted", "generation_tokens_per_second")):
        tokens = sum(item.get(f"{phase}_n", 0) for item in timed)
        milliseconds = sum(item.get(f"{phase}_ms", 0) for item in timed)
        result[label] = round(1000 * tokens / milliseconds, 2) if milliseconds else None
    return result


def run_model(server_path, model, output, suite, gpu_layers):
    started = perf_counter()
    rows = []
    with gguf_server(server_path, model, output, gpu_layers=gpu_layers) as (port, server):
        startup_ms = 1000 * (perf_counter() - started)
        for case in suite:
            started = perf_counter()
            raw, timing = llama_completion(port, messages(case), cache_prompt=False)
            answer = raw.strip()
            rows.append({**case, "raw": raw, "answer": answer if answer in ("true", "false", "null") else "invalid",
                         "latency_ms": round(1000 * (perf_counter() - started), 2), "timings": timing})
        peak = peak_working_set_mib(server.pid)
    scores = metrics(rows)
    scores["outcomes"] = dict(Counter(row["evidence_type"] for row in rows if row["answer"] == row["expected"]))
    performance = benchmark(rows, startup_ms, peak)
    if gpu_layers:
        offload = re.search(r"offloaded (\d+)/(\d+) layers to GPU", output.read_text(encoding="utf-8", errors="replace"))
        if not offload or int(offload[1]) == 0:
            raise RuntimeError("CUDA was requested but the server log has no verified layer offload.")
        performance["offloaded_layers"] = int(offload[1])
    return {"metrics": scores, "performance": performance, "cases": rows}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--improved", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--gpu-server", type=Path, help="Separately test a compatible CUDA llama-server; never mixes CPU results.")
    cli.add_argument("--gpu-server-sha256", help="Expected digest for the optional CUDA executable.")
    cli.add_argument("--cpu-server", type=Path, help="Native CPU llama-server for an alternate platform.")
    cli.add_argument("--cpu-server-sha256", help="Expected digest for the alternate CPU executable.")
    args = cli.parse_args()
    if bool(args.gpu_server) != bool(args.gpu_server_sha256):
        cli.error("--gpu-server and --gpu-server-sha256 are required together")
    if bool(args.cpu_server) != bool(args.cpu_server_sha256) or (args.cpu_server and args.gpu_server):
        cli.error("An alternate CPU executable requires its digest and excludes GPU settings")
    server = args.gpu_server or args.cpu_server or args.bundle / "llama" / "llama-server.exe"
    runtime_hash = verify_file(
        server, args.gpu_server_sha256 or args.cpu_server_sha256 or ARTIFACTS["llama/llama-server.exe"],
    )
    models = {label: args.bundle / filename for label, filename in MODEL_FILES.items()}
    models["improved"] = args.improved
    hashes = {label: verify_file(path, IMPROVED_HASH if label == "improved" else ARTIFACTS[path.name])
              for label, path in models.items()}
    suite = cases()
    fingerprint = dataset_fingerprint(suite)
    args.out.mkdir(parents=True, exist_ok=False)
    result = {"status": "incomplete", "os": platform.platform(), "architecture": platform.machine(),
              "dataset_sha256": fingerprint, "runtime_sha256": runtime_hash, "model_sha256": hashes,
              "backend": "cuda" if args.gpu_server else "cpu",
              "threads": 2, "prompt_cache": False, "runs": {}}
    try:
        for label, path in models.items():
            print(f"Evaluating {label} on {len(suite)} unseen synthetic cases", flush=True)
            run = run_model(server, path, args.out / f"{label}.log", suite, 99 if args.gpu_server else 0)
            result["runs"][label] = run
            print(json.dumps({key: run[key] for key in ("metrics", "performance")}), flush=True)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        result["error"] = str(exc)
        write_report(args.out / "results.json", result)
        raise SystemExit(f"Research run incomplete. {exc}") from exc
    result["status"] = "complete"
    write_report(args.out / "results.json", result)


if __name__ == "__main__":
    main()
