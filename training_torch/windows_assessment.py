"""Run the local-only Whetstone Windows defensive assessment."""

import argparse
import json
from pathlib import Path
import platform
import re
import sys
import tempfile
from urllib.error import URLError

from training_torch.windows_demo import ARTIFACTS, verify_file
from training_torch.windows_qwen import gguf_predictor, write_report
from training_torch.windows_os_cve import assess_os, local_os_servicing
from whetstone import Action, Intent, REGISTRY, Side
from whetstone import verbs as _verbs  # Populate the shared registry.
from whetstone.adapters.windows import WindowsAdapter, parse_host_info, parse_software
from whetstone.gate import Gate, GateRefusal


OBSERVATIONS = ("enum.host", "enum.software", "detect.telemetry")
HOST_FIELDS = ("os", "version", "build", "architecture")
FIREFOX_RELEASE = re.compile(
    r"Mozilla Firefox(?P<esr> ESR)?(?: \((?:x64|x86|ARM64)(?: [A-Za-z0-9-]+)?\))?", re.I
)
ADVISORIES = (
    ("CVE-2023-4863", (117, 0, 0, 0), (117, 0, 1, 0),
     "https://www.mozilla.org/en-US/security/advisories/mfsa2023-40/"),
    ("CVE-2024-9680", (131, 0, 0, 0), (131, 0, 2, 0),
     "https://www.mozilla.org/en-US/security/advisories/mfsa2024-51/"),
)
ESR_ADVISORIES = (
    (ADVISORIES[0][0], (102, 15, 0, 0), (102, 15, 1, 0), ADVISORIES[0][3]),
    (ADVISORIES[0][0], (115, 2, 0, 0), (115, 2, 1, 0), ADVISORIES[0][3]),
    (ADVISORIES[1][0], (115, 16, 0, 0), (115, 16, 1, 0), ADVISORIES[1][3]),
    (ADVISORIES[1][0], (128, 3, 0, 0), (128, 3, 1, 0), ADVISORIES[1][3]),
)
AUDIT_DOC = (
    "https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/"
    "manage/component-updates/command-line-process-auditing"
)
PS_DOC = (
    "https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/"
    "about_logging?view=powershell-5.1"
)
CONTROLS = {
    "security_log_enabled": (
        "Security event log disabled",
        "Review the Security channel and event-log service configuration. "
        "Restore logging through approved management and verify ingestion.",
        "https://learn.microsoft.com/en-us/windows/security/threat-protection/auditing/event-4688",
    ),
    "command_line_policy": (
        "Machine policy for including process command lines is off or unset",
        "Review Process Creation auditing and command-line inclusion against the approved "
        "logging baseline. Review event-log access because arguments can contain sensitive data.",
        AUDIT_DOC,
    ),
    "script_block_policy": (
        "Windows PowerShell script-block logging machine policy is off or unset",
        "Review the approved script-block logging policy and Protected Event Logging, "
        "then verify collection of event 4104 after any approved change.",
        PS_DOC,
    ),
}
REGISTRY_POLICIES = {
    "command_line_policy": (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Audit",
        "ProcessCreationIncludeCmdLine_Enabled",
    ),
    "script_block_policy": (
        r"SOFTWARE\Policies\Microsoft\Windows\PowerShell\ScriptBlockLogging",
        "EnableScriptBlockLogging",
    ),
}


def read_machine_policy(path, name):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, kind = winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return False
    except OSError:
        return None
    return bool(value) if kind == winreg.REG_DWORD and value in (0, 1) else None


def collect_local(adapter, policy_reader=read_machine_policy, os_reader=local_os_servicing):
    """Check the shipped gate before submitting each fixed observation."""
    gate = Gate(registry=REGISTRY)
    observations, collection = {}, {}
    for name in OBSERVATIONS:
        action = Action(name, target="127.0.0.1")
        verb = REGISTRY.get(name)
        if verb.intent is not Intent.OBSERVE or verb.side not in (Side.NEUTRAL, Side.BLUE):
            collection[name] = {"gate": "deny", "rule": "assessment.observe_only", "ok": False}
            continue
        try:
            result = gate.submit(action, adapter.execute)
        except GateRefusal as error:
            decision = error.decision
            collection[name] = {"gate": decision.verdict.value, "rule": decision.rule, "ok": False}
            continue
        observation = result.observation
        ok = bool(observation and observation.ok and isinstance(observation.data, dict))
        collection[name] = {"gate": result.decision.verdict.value, "rule": result.decision.rule, "ok": ok}
        if ok:
            observations[name] = observation.data
    telemetry = observations.get("detect.telemetry", {})
    controls = {"security_log_enabled": telemetry.get("security_log_enabled")}
    for field, (path, key) in REGISTRY_POLICIES.items():
        controls[field] = policy_reader(path, key) if "detect.telemetry" in observations else None
    host = observations.get("enum.host", {})
    if "enum.host" in observations:
        servicing = os_reader()
        if host.get("build") and servicing.get("build"):
            servicing["build_consistent"] = str(host["build"]) == str(servicing["build"])
        host = {**host, "servicing": servicing}
    collection["enum.host"]["core_fields_available"] = all(host.get(field) for field in HOST_FIELDS)
    return host, observations.get("enum.software", {}), controls, collection


def fixture():
    host = parse_host_info(json.dumps({
        "os_caption": "Microsoft Windows 11 Pro", "version": "10.0.22631",
        "build": "22631", "architecture": "64-bit",
    }))
    software = parse_software(json.dumps({"software": [
        {"DisplayName": "Mozilla Firefox (x64 en-US)", "DisplayVersion": "131.0.1", "Publisher": "Mozilla"},
        {"DisplayName": "Mozilla Firefox (x86 en-US)", "DisplayVersion": "117.0.1", "Publisher": "Mozilla"},
        {"DisplayName": "Lab Document Viewer", "DisplayVersion": "3.0", "Publisher": "Lab"},
    ]}))
    controls = {
        "security_log_enabled": False, "command_line_policy": None, "script_block_policy": False,
    }
    return host, software, controls, {}


def numeric_version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){0,3}", value):
        return None
    parts = tuple(map(int, value.split(".")))
    return parts + (0,) * (4 - len(parts))


def assess(host, inventory, controls, collection, mode):
    software = [
        {key: row[key] for key in ("name", "publisher", "version") if isinstance(row.get(key), str)}
        for row in inventory.get("software", []) if isinstance(row, dict)
    ]
    findings, coverage = [], []
    for row in software:
        product = FIREFOX_RELEASE.fullmatch(row.get("name", "").strip())
        if not product or row.get("publisher", "").strip().casefold() != "mozilla":
            continue
        esr = bool(product["esr"])
        version_text = row.get("version", "").strip()
        if esr:
            version_text = version_text.casefold().removesuffix("esr").strip()
        version = numeric_version(version_text)
        if version is None:
            coverage.append({"software": row, "assessment": "unassessed_version"})
            continue
        matches = []
        for cve, start, fixed, source in ESR_ADVISORIES if esr else ADVISORIES:
            if start <= version < fixed:
                matches.append(cve)
                findings.append({
                    "id": cve, "kind": "advisory", "evidence": row, "vendor_impact": "critical",
                    "source": source,
                    "recommendation": "Update Firefox to a currently supported vendor release through "
                    "approved software management and verify the installed version.",
                })
        coverage.append({"software": row, "channel": "esr" if esr else "release",
                         "assessment": "matched" if matches else "no_catalog_match",
                         "matches": matches})
    statuses = {}
    for field, (title, recommendation, source) in CONTROLS.items():
        observed = controls.get(field)
        statuses[field] = "enabled" if observed is True else "gap" if observed is False else "unknown"
        if observed is False:
            findings.append({
                "id": field, "kind": "configuration", "title": title, "evidence": {field: False},
                "source": source, "recommendation": recommendation,
            })
    for finding in findings:
        critical, security_disabled = risk_facts(finding)
        finding["driver"] = {"expected": critical or security_disabled, "risk": (
            "high" if critical or security_disabled else "standard"
        )}
        finding["model"] = {"validation": "unavailable"}
    host_fields = {key: host.get(key) for key in HOST_FIELDS}
    host_source = "fixture" if mode == "fixture" else "whetstone"
    if mode == "live" and not host_fields["build"] and sys.platform == "win32":
        major, minor, build = sys.getwindowsversion()[:3]
        host_fields = {
            "os": "Microsoft Windows", "version": f"{major}.{minor}.{build}",
            "build": str(build), "architecture": platform.machine(),
        }
        host_source = "native_version_fallback"
    hotfix_ids = [
        row["id"] for row in inventory.get("hotfixes", [])
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    ]
    inventory_status = inventory.get("inventory_status", {})
    software_evidence = inventory_status.get("software") or (
        "observed" if software else "unavailable"
    )
    hotfix_evidence = inventory_status.get("hotfixes") or (
        "observed" if hotfix_ids else "unavailable"
    )
    servicing = host.get("servicing", {})
    return {
        "mode": mode, "execution_os": platform.platform(), "collection": collection,
        "host": host_fields, "host_source": host_source,
        "software": software, "hotfix_ids": hotfix_ids, "os_servicing": servicing,
        "software_evidence": software_evidence, "hotfix_evidence": hotfix_evidence,
        "hotfix_source": inventory.get("hotfix_source"),
        "os_advisories": assess_os(servicing, hotfix_ids),
        "advisory_coverage": coverage, "configuration": statuses, "findings": findings,
    }


def risk_facts(finding):
    return finding.get("vendor_impact") == "critical", finding["id"] == "security_log_enabled"


def classify(findings, predict):
    for finding in findings:
        critical, security_disabled = risk_facts(finding)
        facts = (
            f"Critical vendor advisory matched = {json.dumps(critical)}\n"
            f"Security event log explicitly disabled = {json.dumps(security_disabled)}"
        )
        raw = predict([
            {"role": "system", "content": "Apply the supplied defensive triage policy."},
            {"role": "user", "content": (
                f"{facts}\nIs at least one fact true? Return exactly one JSON Boolean. "
                "true means high priority and false means standard priority."
            )},
        ])
        answer = {"true": True, "false": False}.get(raw.strip()) if isinstance(raw, str) else None
        expected = finding["driver"]["expected"]
        finding["model"] = {
            "raw": raw, "answer": answer,
            "validation": "invalid" if answer is None else "match" if answer is expected else "mismatch",
        }


def show(report, output):
    host = report["host"]
    print(f"Host: {host['os'] or 'unavailable'} | build {host['build'] or 'unknown'} | "
          f"{host['architecture'] or 'unknown architecture'} [{report['host_source']}]")
    print(f"Software inventory: {len(report['software'])} entries [{report['software_evidence']}] | "
          f"{len(report['hotfix_ids'])} hotfix IDs [{report['hotfix_evidence']}]")
    if report["mode"] == "fixture":
        for row in report["software"]:
            print(f"  {row.get('name', '')} {row.get('version', 'unknown version')}")
    for name, status in report["configuration"].items():
        print(f"Control {name}: {status}")
    for row in report["os_advisories"]:
        print(f"OS advisory {row['id']} | {row['state']} | Microsoft severity {row['severity']}")
        print(f"  {row['reason']} {row['recommendation']}")
        print(f"  Source: {row['source']}")
    for finding in report["findings"]:
        print(f"\n{finding['id']} | {finding.get('title', finding['kind'])}")
        print(f"  Evidence: {json.dumps(finding['evidence'])}")
        print(f"  Risk: {finding['driver']['risk']} | driver {json.dumps(finding['driver']['expected'])} | "
              f"model {json.dumps(finding['model'].get('raw'))} [{finding['model']['validation']}]")
        print(f"  Recommendation: {finding['recommendation']}")
        print(f"  Source: {finding['source']}")
    print(f"\n{len(report['findings'])} findings across two curated Firefox advisories and three controls.")
    print(f"Model run: {report['model_status']}")
    if report.get("model_sha256"):
        print(f"Fine-tuned GGUF SHA-256: {report['model_sha256']}")
    print(f"Assessment report: {output}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--live", action="store_true", help="Read the local Windows host. Default uses the lab fixture.")
    cli.add_argument("--driver-only", action="store_true", help="Run the same assessment without model inference.")
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--out", type=Path, help="New JSON report path.")
    args = cli.parse_args()
    if args.live and platform.system() != "Windows":
        cli.error("Live collection requires Windows.")
    output = (args.out or Path(tempfile.mkdtemp(prefix="whetstone-assessment-")) / "assessment.json").resolve()
    if output.exists():
        cli.error(f"Choose a new report path: {output}")
    mode = "live" if args.live else "fixture"
    print(f"Whetstone defensive assessment | {mode}", flush=True)
    if args.live:
        print("Collecting approved local observations ...", flush=True)
        collected = collect_local(WindowsAdapter())
    else:
        collected = fixture()
    report = assess(*collected, mode)
    report["model_status"] = "skipped_by_operator" if args.driver_only else "no_findings"
    failure = False
    if report["findings"] and not args.driver_only:
        try:
            model = args.bundle / "windows-qwen-q8_0.gguf"
            server = args.bundle / "llama" / "llama-server.exe"
            report["model_sha256"] = verify_file(model, ARTIFACTS[model.name])
            report["llama_server_sha256"] = verify_file(server, ARTIFACTS["llama/llama-server.exe"])
            print("Checking risk classifications with the local fine-tuned GGUF ...", flush=True)
            with gguf_predictor(server, model, output.with_suffix(".server.log")) as predict:
                classify(report["findings"], predict)
            report["model_status"] = "complete"
        except (OSError, RuntimeError, ValueError, KeyError, URLError) as exc:
            failure = True
            report["model_status"] = "incomplete"
            report["model_error"] = str(exc)
            print(f"Model unavailable. Driver findings remain in the report. {exc}")
    write_report(output, report)
    show(report, output)
    return int(failure)


if __name__ == "__main__":
    raise SystemExit(main())
