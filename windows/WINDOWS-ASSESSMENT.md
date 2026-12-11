# Whetstone Windows defensive assessment

From the repository root on Windows 11, run the launcher below. The default uses a synthetic lab fixture and performs live CPU inference with the saved fine-tuned Q8_0 GGUF. It shows host and software inventory, a version-bounded advisory match, logging gaps, a Boolean model proposal, an independent driver verdict, and sourced remediation recommendations.

~~~powershell
.\windows\Show-WindowsAssessment.cmd
~~~

The launcher creates a new temporary directory for each run. Use `--out` to supply a fresh report path, `--live` to assess the local Windows host, or `--driver-only` if the inference runtime is unavailable. The JSON report retains software inventory, collection status, coverage, verified model and server hashes, and each raw Boolean response. The adjacent server log records the loaded model and completed inference requests.

A source checkout requires the local fine-tuned GGUF and llama.cpp b8874 CPU runtime for live inference. The launcher expects them under `data/windows_model/windows-qwen-001/windows10-bundle` and verifies the recorded hashes. See the [model preparation and export procedure](QWEN-EXPERIMENT.md). Fixture mode with `--driver-only` runs from a source checkout with Python 3.11.

The live path submits three fixed local observations through Whetstone's restricted engagement and gate. It checks two machine policy values with read-only registry queries. Remediation is advisory. The model receives two Boolean facts per finding and proposes whether the finding meets the lab's high-priority rule. The driver independently gives high priority to a matched critical advisory or an explicitly disabled Security event log. An invalid, missing, or disagreeing model response leaves the driver classification in force.

## 5 PM demonstration

1. Start in the default fixture mode. Show Firefox 131.0.1 matching the curated advisory, Firefox 117.0.1 sitting at a fixed-version boundary, and the command-line policy marked unknown.
2. Show the disabled Security log finding. Compare the raw model proposal with the independent driver verdict, then read the advisory recommendation.
3. If time allows, use `--live` for local Windows 11 inventory or show the [matched-runtime baseline comparison](QWEN-DEMO.md).

## Windows 11 validation

The fixture produced three findings. The score here describes this fixture run and provides a demonstration of the driver catching a model error.

| Finding | Driver Boolean | Raw Qwen output | Validation | Driver risk |
| --- | --- | --- | --- | --- |
| Firefox 131.0.1 and CVE-2024-9680 | `true` | `true` | Match | High |
| Security event log disabled | `true` | `false` | Mismatch | High |
| Script-block logging machine policy off | `false` | `false` | Match | Standard |

The host run returned 40 software entries, zero hotfix IDs from its query, and no matches for the two catalogue entries. Both checked machine policy values were off or unset. The Security channel's state was unknown, and the host identification used the local Windows version fallback because the adapter's CIM inventory lacked the core fields. Qwen's two `false` outputs matched the independent standard-priority classifications.

Reports and server logs are under `data/windows_model/windows-qwen-001/assessment-validation`. Review `portable-fixture.json` and `windows11-live-final.json` for the demonstration and live records. The driver-only mode reproduced the fixture findings without model access.

The PyTorch, Windows adapter, and gate test selection passed 181 tests and had two expected failures. One Windows symlink test was excluded because the sandbox lacks the symlink privilege. Assessment tests cover version boundaries, unknown observations, loopback-only gate execution, model disagreement, and malformed inference API responses.

## Coverage

The offline catalogue covers two historical Firefox release ranges: 117.0 up to 117.0.1 and 131.0 up to 131.0.2. Each fixed version is excluded. Other release ranges, ESR, other software, Windows patch applicability, and current CVE-feed coverage require additional sources. A catalogue miss provides no assurance of patch status. [Mozilla MFSA 2023-40](https://www.mozilla.org/en-US/security/advisories/mfsa2023-40/), [Mozilla MFSA 2024-51](https://www.mozilla.org/en-US/security/advisories/mfsa2024-51/)

Configuration checks cover the Security channel and two machine policy values. They do not establish process audit coverage, event ingestion, or effective policy across PowerShell editions. Unreadable or missing observations remain unknown. Inventory reflects Whetstone's local uninstall registry and hotfix views, which may omit unregistered, per-user, or portable software and some Windows updates. [Microsoft process auditing](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/component-updates/command-line-process-auditing), [Microsoft Windows PowerShell logging](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_logging?view=powershell-5.1)

## Windows 10 deployment

Copy `data/windows_model/windows-qwen-001/meeting-demo` to a local directory on the correct Windows 10 x64 lab guest. Use Python 3.11 with `py -3.11` or set `WHETSTONE_PYTHON` to the absolute path of the installed interpreter. The bundle includes the application, its Whetstone runtime modules, the model, the llama.cpp executable and DLLs, and a SHA-256 manifest. Keep the directory layout intact.

~~~powershell
.\Show-WindowsAssessment.cmd --out "$env:TEMP/whetstone-windows10-fixture.json"
.\Show-WindowsAssessment.cmd --live --out "$env:TEMP/whetstone-windows10-live.json"
~~~

Run the fixture first and compare finding IDs, driver outcomes, and raw model outputs with the Windows 11 fixture. Run live mode only on the authorized local lab guest. Windows 10 execution is pending the correct installed guest. Use the Windows 11 fixture demonstration when the guest is unavailable.
