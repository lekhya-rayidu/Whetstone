from base64 import b64encode
from io import StringIO
import json
from shutil import which
import subprocess
from types import SimpleNamespace

import pytest

from training_torch import windows_assessment as app
from training_torch import windows_qwen
from whetstone import Observation
from whetstone.adapters.windows import _SOFTWARE_SCRIPT


def test_fixture_matches_known_advisory_without_flagging_fixed_version_or_unknown_control():
    report = app.assess(*app.fixture(), "fixture")
    assert report["host"]["build"] == "22631"
    assert [item["id"] for item in report["findings"]] == [
        "CVE-2024-9680", "security_log_enabled", "script_block_policy",
    ]
    assert [item["driver"]["expected"] for item in report["findings"]] == [True, True, False]
    assert report["configuration"]["command_line_policy"] == "unknown"
    assert [row["assessment"] for row in report["advisory_coverage"]] == [
        "matched", "no_catalog_match",
    ]


def test_advisory_boundaries_and_unknown_firefox_versions():
    rows = [
        {"name": "Mozilla Firefox", "publisher": "Mozilla", "version": version}
        for version in ("117.0", "117.0.1", "131.0.1", "131.0.2", "131.0esr")
    ]
    rows.append({"name": "Mozilla Firefox ESR", "publisher": "Mozilla", "version": "131.0.1"})
    rows.append({"name": "Mozilla Firefox", "publisher": "Not Mozilla", "version": "131.0.1"})
    report = app.assess({}, {"software": rows}, {}, {}, "fixture")
    assert [finding["id"] for finding in report["findings"]] == ["CVE-2023-4863", "CVE-2024-9680"]
    assert [row["assessment"] for row in report["advisory_coverage"]] == [
        "matched", "no_catalog_match", "matched", "no_catalog_match", "unassessed_version",
        "no_catalog_match",
    ]


def test_firefox_esr_boundary_with_explicit_channel():
    rows = [
        {"name": "Mozilla Firefox ESR (x64 en-US)", "publisher": " Mozilla ", "version": version}
        for version in ("115.16.0esr", "115.16.1esr")
    ]
    report = app.assess({}, {"software": rows}, {}, {}, "fixture")
    assert [finding["id"] for finding in report["findings"]] == ["CVE-2024-9680"]
    assert report["advisory_coverage"][1]["assessment"] == "no_catalog_match"


def test_inventory_distinguishes_confirmed_empty_from_unavailable():
    inventory = app.parse_software(json.dumps({
        "software": [], "hotfixes": [],
        "inventory_status": {"software": "complete", "hotfixes": "unavailable"},
    }))
    report = app.assess({}, inventory, {}, {}, "fixture")
    assert report["software"] == report["hotfix_ids"] == []
    assert report["software_evidence"] == "complete"
    assert report["hotfix_evidence"] == "unavailable"


def test_model_outputs_are_validated_without_changing_priority_or_becoming_actions():
    findings = app.assess(*app.fixture(), "fixture")["findings"]
    outputs = iter([" false\n", "true", '"true"'])
    app.classify(findings, lambda _: next(outputs))
    assert [finding["model"]["validation"] for finding in findings] == ["mismatch", "match", "invalid"]
    assert [finding["driver"]["risk"] for finding in findings] == ["high", "high", "standard"]


def test_live_driver_uses_local_read_only_verbs_and_preserves_unknown_telemetry():
    actions = []

    def execute(verb, action):
        actions.append((verb.id, action.target, verb.intent.value))
        return Observation(action, verb.id != "detect.telemetry", data={})

    def must_not_read(*_):
        raise AssertionError("Policy reads require a successful telemetry observation.")

    _, _, controls, reports = app.collect_local(
        SimpleNamespace(execute=execute), must_not_read, os_reader=lambda: {},
    )
    assert actions == [(name, "127.0.0.1", "observe") for name in app.OBSERVATIONS]
    assert set(controls.values()) == {None}
    assert reports["detect.telemetry"]["ok"] is False


def test_windows10_shaped_inventory_preserves_cim_hotfix_and_partial_registry_rows():
    payload = json.dumps({
        "software": {"DisplayName": "Mozilla Firefox", "Publisher": "Mozilla", "DisplayVersion": "131.0.1"},
        "hotfixes": {"HotFixID": "KB5143583", "Description": "Security Update"},
        "inventory_status": {"software": "partial", "hotfixes": "complete"},
        "hotfix_source": "Win32_QuickFixEngineering",
    })
    observed = app.parse_software(payload)
    host = {"servicing": {"edition": "Core", "installation": "Client", "release": "22H2", "build": "19045"}}
    report = app.assess(host, observed, {}, {}, "fixture")
    assert report["software_evidence"] == "partial"
    assert report["hotfix_evidence"] == "complete"
    assert report["hotfix_source"] == "Win32_QuickFixEngineering"
    assert report["hotfix_ids"] == ["KB5143583"]
    assert report["os_advisories"][-1]["state"] == "not_affected"


@pytest.mark.parametrize(("scenario", "software_state", "hotfix_state", "source"), (
    ("fallback", "partial", "complete", "Win32_QuickFixEngineering"),
    ("empty", "complete", "complete", "Get-HotFix"),
    ("unavailable", "unavailable", "unavailable", None),
))
def test_inventory_script_with_windows_powershell_fixtures(scenario, software_state, hotfix_state, source):
    shell = which("powershell.exe")
    if not shell:
        pytest.skip("Windows PowerShell is required for this collector regression.")
    fixtures = r"""
function Get-ItemProperty {
    [CmdletBinding()]
    param([string]$Path)
    if ($scenario -eq 'empty') { return }
    if ($scenario -eq 'fallback' -and $Path -notmatch 'Wow6432Node') {
        [pscustomobject]@{DisplayName='Fixture application'; DisplayVersion='1.0'}
        return
    }
    Write-Error -Category PermissionDenied -Message 'Fixture registry denial'
}
function Get-HotFix {
    [CmdletBinding()]
    param()
    if ($scenario -ne 'empty') { throw 'Fixture primary failure' }
}
function Get-CimInstance {
    [CmdletBinding()]
    param([string]$ClassName)
    if ($scenario -eq 'fallback' -and $ClassName -eq 'Win32_QuickFixEngineering') {
        [pscustomobject]@{HotFixID='KB5143583'; Description='Security Update'}
        return
    }
    throw 'Fixture fallback failure'
}
"""
    script = f"$scenario = '{scenario}'\n{fixtures}\n{_SOFTWARE_SCRIPT}"
    encoded = b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                            capture_output=True, text=True, check=True, timeout=15)
    inventory = app.parse_software(result.stdout)
    assert inventory["inventory_status"] == {"software": software_state, "hotfixes": hotfix_state}
    assert inventory.get("hotfix_source") == source
    assert len(inventory["software"]) == len(inventory["hotfixes"]) == (scenario == "fallback")


@pytest.mark.parametrize("payload", [
    {"choices": []}, {"choices": [{"message": None}]},
    {"choices": [{"message": {"content": None}}]},
])
def test_malformed_completion_is_a_runtime_failure(monkeypatch, payload):
    monkeypatch.setattr(
        windows_qwen.LOOPBACK, "open",
        lambda request, timeout: StringIO(json.dumps(payload)),
    )
    with pytest.raises(RuntimeError, match="chat completion"):
        windows_qwen.llama_predict(1234, [])
