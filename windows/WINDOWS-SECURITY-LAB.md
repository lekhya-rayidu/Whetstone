# Windows security laboratory demonstration

See the [final Windows OS applicability and QA runbook](WINDOWS-OS-APPLICABILITY.md) for the expanded catalogue and current launcher. The original seeded run below remains the comparison baseline.

Run the integrated demo from the repository root. It uses the existing local fine-tuned GGUF and verifies its hash before inference.

~~~powershell
.\windows\Show-WindowsSecurityLab.cmd
~~~

The command collects read-only local OS and software inventory, runs separate OS applicability fixtures, evaluates nine seeded logging checks with the model, and runs the existing assessment fixture and risk validation. Add `--fixture-only` to omit live inventory when presenting. The JSON report and adjacent llama.cpp log are stored locally. The fallback remains `.\windows\Show-WindowsAssessment.cmd`.

## Microsoft catalogue

| Advisory | Windows 10 22H2 first fixed build | Windows 11 23H2 first fixed build | Microsoft severity |
| --- | --- | --- | --- |
| CVE-2024-30051 | 19045.4412 / KB5037768 | 22631.3593 / KB5037771 | Important |
| CVE-2024-30078 | 19045.4529 / KB5039211 | 22631.3737 / KB5039212 | Important |

The driver checks the client edition and release against the base build, then compares the servicing revision with the Microsoft threshold. It also recognizes the listed fixing KB or a verified later cumulative KB for the same release. Conflicting evidence, insufficient patch evidence, and releases outside the catalogue produce `unknown`. An empty KB list does not prove the absence of an update. [MSRC CVE-2024-30051](https://msrc.microsoft.com/update-guide/vulnerability/CVE-2024-30051), [MSRC CVE-2024-30078](https://msrc.microsoft.com/update-guide/vulnerability/CVE-2024-30078), [Windows cumulative updates](https://learn.microsoft.com/en-us/windows/deployment/update/release-cycle)

Microsoft update references include the historical fixed builds. Use approved servicing to install the latest applicable cumulative security update or move to a supported release. [KB5037768](https://support.microsoft.com/help/5037768), [KB5037771](https://support.microsoft.com/help/5037771), [KB5039211](https://support.microsoft.com/help/5039211), [KB5039212](https://support.microsoft.com/help/5039212)

## Demonstration results

The Windows 11 host reported build 26300.10251, 40 software entries and zero observed KB IDs. Both live OS advisory states were unknown because the catalogue does not cover that build. Both advisories returned affected, not affected, and unknown in their respective labeled fixtures.

Each seeded lab contains one disabled, one enabled, and one unreadable logging control. The model sees its observations and the question. The driver verifies the independently stated fixture labels against the observations and uses `true` for a known weakness, `false` for a known negative, and `null` for insufficient evidence. Driver risk and remediation are derived from the validated fixture outcomes.

The saved GGUF identified zero of three seeded weaknesses. It missed one with `false` and abstained on two with `null`. It produced no false positives, correctly rejected two of three known negatives, and correctly abstained on all three unreadable controls. It also abstained on one known negative. These results measure reactions to seeded observations and provide no evidence of new real-world vulnerabilities.
