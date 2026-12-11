# Windows OS CVE applicability and QA

Run the integrated Windows 11 demo from the repository root.

~~~powershell
.\windows\Show-WindowsReasoningDemo.cmd
~~~

The launcher verifies pinned GGUF hashes, runs the independent OS and seeded fixtures, collects local inventory without changing settings, and writes JSON and llama.cpp logs to a fresh directory. Add `--fixture-only` to omit host inventory. The previous assessment launcher remains available as `.\windows\Show-WindowsAssessment.cmd`. A model startup or inference error produces exit code 1 and an incomplete report when the output location is writable.

## Reviewed Microsoft rules

| Advisory | Windows 10 22H2 | Windows 11 23H2 | Windows 11 26H2 |
| --- | --- | --- | --- |
| CVE-2024-30051 | 19045.4412 / KB5037768 | 22631.3593 / KB5037771 | Outside catalogue |
| CVE-2024-30078 | 19045.4529 / KB5039211 | 22631.3737 / KB5039212 | Outside catalogue |
| CVE-2026-97805 | 19045.7807 / KB5126657 | 22631.7652 / KB5126653 | 26300.9711 / KB5127648 |
| CVE-2026-145705 | 19045.7940 / KB5134642 | Outside catalogue | 26300.10248 / KB5135566 or supported Hotpatch 26300.10185 / KB5135659 |

Sources include the Microsoft Security Response Center advisory rows and Windows update documentation. [CVE-2024-30051](https://msrc.microsoft.com/update-guide/vulnerability/CVE-2024-30051), [CVE-2024-30078](https://msrc.microsoft.com/update-guide/vulnerability/CVE-2024-30078), [CVE-2026-97805](https://msrc.microsoft.com/en-US/security-guidance/advisory/CVE-2026-97805), [CVE-2026-145705](https://msrc.microsoft.com/update-guide/vulnerability/CVE-2026-145705)

The driver compares a confirmed client edition, release and servicing revision to Microsoft’s fixed build. It accepts a reviewed same-release cumulative KB when reported by inventory and checks for contradictory revisions. It reports an exact build-to-KB match separately from observed installed KBs. It treats missing or conflicting inputs as unknown and releases without a reviewed rule as unsupported. A Hotpatch KB is evaluated separately from the standard cumulative path, and inconsistent Home-edition Hotpatch evidence is unknown. For affected systems, use approved servicing to install the applicable cumulative update. Windows 10 devices may require applicable ESU coverage or a supported OS upgrade. [Microsoft cumulative servicing](https://learn.microsoft.com/en-us/windows/deployment/update/release-cycle), [Hotpatch prerequisites](https://learn.microsoft.com/en-us/windows/deployment/windows-autopatch/manage/windows-autopatch-hotpatch-updates), [Windows 10 December update and ESU](https://support.microsoft.com/help/5134642)

## Machine evidence

The Windows 11 host directly reported Home, 26H2, build 26300.10251. Microsoft maps that build to cumulative KB5143579, which includes the December fixes in KB5135566. The direct hotfix query was denied in the validation environment. The exact build is the evidence for both 2026 advisory results. [KB5143579](https://support.microsoft.com/en-us/servicing/os/windows-11/2026/12/kb5143579-windows-11-24h2-25h2-26h2-security-update)

VMware cached metadata identifies the guest as Windows 10 Home x64, build 19045.3803. The project owner confirmed Windows 10 validation of the original fine-tuned model. No guest was running during this QA pass, so current guest patch status and the improved model's Windows 10 validation remain pending.

## Final Windows 11 QA

The live run inventoried 40 software entries and logged 12 successful local GGUF requests. The driver classified the two 2026 CVEs as patched on the observed build and the two 2024 CVEs as outside this catalogue for 26H2. Five independently labeled scenarios covered affected, cumulative fix, Hotpatch fix, missing evidence, and an unsupported release.

The original model and prompt identified zero of three seeded weaknesses. The selected reasoning configuration identified three of three, correctly rejected all three known negatives, and abstained on all three unreadable observations. The separate legacy triage model still returned false for the disabled Security log, and the driver retained high priority and its sourced remediation.

The focused Windows, assessment, reasoning and gate suite passed 206 tests with two expected failures and one symlink test deselected because its Windows privilege is unavailable. A deliberate missing-model run returned exit code 1, printed the cause, and saved an incomplete JSON report. The legacy launcher completed independently.

~~~powershell
.\.venv\Scripts\python.exe -m pytest training_torch/tests tests/test_windows_adapter.py tests/test_gate.py -k 'not test_path_scope_survives_symlink_escape'
~~~
