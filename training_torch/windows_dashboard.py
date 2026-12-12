"""Local, report-first dashboard for the Whetstone research demonstration."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock
from time import perf_counter
from uuid import uuid4
import webbrowser

from training_torch.windows_demo import ARTIFACTS, verify_file
from training_torch.windows_lab import CHECKS
from training_torch.windows_qwen import gguf_predictor
from training_torch.windows_reasoning_eval import normalize_answer, prompt


ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).with_name("dashboard")
DATA = ROOT / "data" / "windows_model" / "windows-qwen-001"
IMPROVED_HASH = "85aa426aa1e2daf41bb29809e7e4d24b6407624724cc39f12d9a571e3aff9e36"
REPORTS = {
    "qa": ("Integrated Windows 11 QA", "os-qa-final-d74afdf1/demo.json"),
    "original": ("Original seeded lab", "security-lab-final-0d7ba5ed/demo.json"),
    "confirmation": ("Fresh synthetic confirmation", "reasoning-aligned-confirmation-001/confirmation.json"),
    "failure": ("Missing-model failure check", "failure-check-ea40db59/failure.json"),
    "legacy": ("Original GGUF runtime check", "os-qa-final-d74afdf1/demo.server.log"),
}
RESEARCH = {
    "Windows 11 CPU": ("research-96-cpu-win11/results.json", "26300", "cpu"),
    "Windows 11 CUDA": ("research-96-cuda-win11/results.json", "26300", "cuda"),
    "Windows 10 CPU": ("research-96-cpu-win10/results.json", "19045", "cpu"),
}
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}


def source(label, path):
    changed = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return {"label": label, "path": path.relative_to(ROOT).as_posix(), "modified_at": changed.isoformat()}


def generalization_data():
    confirmation = DATA / "generalization-confirmation-001" / "results.json"
    development = DATA / "generalization-development-001" / "results.json"
    if not confirmation.is_file() or not development.is_file():
        return None
    selected_bytes = development.read_bytes()
    held_out = json.loads(confirmation.read_text(encoding="utf-8"))
    dev = json.loads(selected_bytes)
    if (held_out.get("status") != "complete" or held_out.get("split") != "confirmation"
            or dev.get("status") != "complete" or dev.get("split") != "development"
            or held_out.get("selection_sha256") != sha256(selected_bytes).hexdigest()
            or held_out.get("selected") != dev.get("selected")
            or held_out.get("model_sha256") != dev.get("model_sha256")):
        return None
    chosen = held_out["selected"]
    run = held_out["runs"][f"{chosen['model']}:{chosen['configuration']}"]
    return {
        "selected": chosen,
        "source": source("Held-out synthetic policy confirmation", confirmation),
        "development": source("Frozen policy development selection", development),
        "runs": {
            key.split(":", 1)[0]: {"metrics": value["metrics"], "performance": value["performance"]}
            for key, value in held_out["runs"].items()
        },
        "cases": [{key: row[key] for key in ("domain", "rule", "expected", "raw", "answer")}
                  for row in run["cases"]],
    }


def dashboard_data():
    docs = ROOT / "windows" / "WINDOWS-OS-APPLICABILITY.md"
    sources = {key: source(label, DATA / name) for key, (label, name) in REPORTS.items()}
    sources["notes"] = source("QA and VMware status notes", docs)
    files = {
        key: json.loads((DATA / name).read_text(encoding="utf-8"))
        for key, (_, name) in REPORTS.items() if name.endswith(".json")
    }
    latest = DATA / "research-qa-win11.json"
    if latest.is_file():
        record = json.loads(latest.read_text(encoding="utf-8"))
        if record.get("status") == "complete":
            files["qa"] = record
            sources["qa"] = source("Current Windows 11 research QA", latest)
    notes = docs.read_text(encoding="utf-8")
    tests = re.search(r"suite passed (\d+) tests", notes)
    guest = re.search(r"VMware cached metadata identifies the guest as ([^.]+\.\d+)\.", notes)
    if tests is None or guest is None:
        raise ValueError("The QA notes lack the recorded test count or cached guest identity.")
    qa, original, confirm, failure = (files[key] for key in ("qa", "original", "confirmation", "failure"))
    live = qa["live_inventory"]
    research = {}
    reference = None
    for label, (relative, build, backend) in RESEARCH.items():
        path = DATA / relative
        if not path.is_file():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        if (report.get("status") != "complete" or report.get("backend") != backend
                or not re.search(rf"^Windows-.*10\.0\.{build}(?:-|$)", report.get("os", ""))):
            continue
        fingerprint = report.get("dataset_sha256"), report.get("model_sha256")
        if reference is None:
            reference = fingerprint
        if fingerprint != reference:
            continue
        research[label] = {"source": source(label + " matched evaluation", path), "runs": {
            model: {"metrics": run["metrics"], "performance": run["performance"]}
            for model, run in report["runs"].items()
        }}
        sources[label] = research[label]["source"]
    generalization_error = None
    try:
        generalization = generalization_data()
    except (OSError, ValueError, TypeError, KeyError):
        generalization = None
        generalization_error = "The recorded policy confirmation could not be read."
    if generalization:
        sources["policy_dev"] = generalization["development"]
        sources["policy_confirmation"] = generalization["source"]
    return {
        "sources": sources, "host": live["host"], "servicing": live["os_servicing"],
        "software_count": len(live["software"]), "hotfix_count": len(live["hotfix_ids"]),
        "software_evidence": live.get("software_evidence", "historical observation"),
        "hotfix_evidence": live["hotfix_evidence"], "controls": live["configuration"],
        "guest": guest[1], "advisories": live["os_advisories"], "lab": qa["seeded_results"],
        "guest_models": {
            "original": "Verified",
            "improved": "Matched synthetic evaluation recorded" if "Windows 10 CPU" in research
            else "Awaiting validation",
        },
        "original_metrics": original["seeded_metrics"], "improved_metrics": qa["seeded_metrics"],
        "original_model_status": qa["assessment_fixture"]["model_status"],
        "improved_model_status": qa["status"],
        "triage": qa["assessment_fixture"]["findings"], "confirmation": confirm["runs"],
        "tests_passed": int(tests[1]), "failure_status": failure["status"], "research": research,
        "generalization": generalization, "generalization_error": generalization_error,
        "failure_cause": "Model artifact missing" if "No such file or directory" in failure["error"]
        else "Recorded model failure",
    }


def open_live_predictor():
    model = DATA / "reasoning-lora-aligned-001" / "reasoning-q8_0.gguf"
    server = DATA / "meeting-demo" / "llama" / "llama-server.exe"
    verify_file(model, IMPROVED_HASH)
    verify_file(server, ARTIFACTS["llama/llama-server.exe"])
    log = DATA / "dashboard-live" / f"{uuid4().hex}.log"
    return gguf_predictor(server, model, log)


def live_check(predict):
    field = "command_line_policy"
    observations = {"security_log_enabled": True, field: False, "script_block_policy": None}
    expected = not observations[field]
    raw = predict(prompt({"evidence": observations, "field": field}, "direct"))
    claim = normalize_answer(raw, "direct")
    return {
        "question": f"Is {CHECKS[field].removesuffix(' enabled')} disabled?",
        "observations": {CHECKS[name]: value for name, value in observations.items()},
        "raw_model": raw, "driver": expected,
        "validation": "invalid" if claim not in ("true", "false", "null")
        else "match" if claim == json.dumps(expected) else "mismatch",
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }


def create_server(port):
    lock = Lock()

    class DashboardServer(ThreadingHTTPServer):
        model_stack = None
        predict = None

        def clear_live_model(self):
            if self.model_stack is not None:
                self.model_stack.close()
            self.model_stack = self.predict = None

        def get_predictor(self):
            if self.predict is None:
                with ExitStack() as stack:
                    self.predict = stack.enter_context(open_live_predictor())
                    self.model_stack = stack.pop_all()
            return self.predict

        def server_close(self):
            super().server_close()
            with lock:
                self.clear_live_model()

    class Handler(BaseHTTPRequestHandler):
        def send_data(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def json_data(self, status, payload):
            self.send_data(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

        @property
        def authority(self):
            return f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if self.headers.get("Host") != self.authority:
                self.json_data(403, {"error": "Open the exact loopback URL printed by the launcher."})
            elif self.path in STATIC_ROUTES:
                filename, content_type = STATIC_ROUTES[self.path]
                self.send_data(200, (STATIC / filename).read_bytes(), content_type)
            elif self.path == "/api/recorded":
                try:
                    self.json_data(200, dashboard_data())
                except (OSError, ValueError, KeyError) as exc:
                    self.json_data(503, {"error": f"Recorded evidence unavailable: {exc}"})
            else:
                self.json_data(404, {"error": "Unknown dashboard route."})

        def do_POST(self):
            if self.path != "/api/live":
                self.json_data(404, {"error": "Unknown dashboard route."})
                return
            if (self.headers.get("Host") != self.authority
                    or self.headers.get("Origin") != f"http://{self.authority}"):
                self.json_data(403, {"error": "Live inference requires the local dashboard origin."})
                return
            if not lock.acquire(blocking=False):
                self.json_data(409, {"error": "A live inference is already running."})
                return
            try:
                started = perf_counter()
                warm = self.server.predict is not None
                result = live_check(self.server.get_predictor())
                result.update(warm_runtime=warm, elapsed_ms=round((perf_counter() - started) * 1000, 2))
            except (OSError, RuntimeError, ValueError, KeyError) as exc:
                self.server.clear_live_model()
                self.json_data(503, {"error": f"Live inference failed: {exc}"})
            else:
                self.json_data(200, result)
            finally:
                lock.release()

    return DashboardServer(("127.0.0.1", port), Handler)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    with create_server(args.port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Whetstone research dashboard: {url}", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
