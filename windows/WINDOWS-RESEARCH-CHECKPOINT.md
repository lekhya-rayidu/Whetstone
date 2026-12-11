# Windows defensive research checkpoint

## Inventory and guest comparison

The Windows adapter records separate software and hotfix observation states. A completed empty query is different from an unavailable query. Software observations retain entries from readable registry views and report partial coverage when any read fails. Hotfix inventory tries Get-HotFix and then local Win32_QuickFixEngineering through CIM. Both use the QFE view and have the same coverage limits. [Microsoft Get-HotFix](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.management/get-hotfix), [Win32_QuickFixEngineering](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-quickfixengineering)

Windows 11 Home 26H2 build 26300.10251 returned 40 software entries with partial coverage. Zero KB IDs were observed because both queries were unavailable under the host access context. The read-only OS build remains independent patch evidence. The Windows 10 Home guest has cached VMware metadata for build 19045.3803. The project owner previously verified the original model there. VMware Workstation started the existing VM and VMware Tools reported running. The current run still needs a usable guest desktop and an existing file-transfer path.

Prepare a fresh portable directory or copy the staged `windows-research-guest-v3` directory. It contains the improved artifact as well as the two comparison GGUFs and pinned CPU runtime. Keep it outside source control. Run in the copied directory using Python 3.11 or an explicit `WHETSTONE_PYTHON` executable path.

~~~powershell
$r = "data/windows_model/windows-qwen-001"
.\.venv\Scripts\python.exe -m training_torch.windows_guest_research prepare --bundle "$r/meeting-demo" --improved "$r/reasoning-lora-aligned-001/reasoning-q8_0.gguf" --out "$r/windows-research-guest-copy"
~~~

In the signed-in guest, copy the bundle through the existing VMware transfer mechanism. From PowerShell in the copied directory, run the launcher.

~~~powershell
.\Run-WindowsResearchGuest.cmd --out "$env:USERPROFILE\Whetstone-research-win10"
~~~

The runner verifies the manifest, performs the integrated assessment and runs the same 96 cases. Return only `evaluation/results.json` to `data/windows_model/windows-qwen-001/research-96-cpu-win10/results.json` on the host. That report contains synthetic cases and timings. Keep `assessment.json` with live inventory on the guest. Check the dataset and model hashes before comparing machines. A VM-to-host comparison also includes the VM's CPU and memory allocation.

## Shared defensive evaluation

The independent set has 96 cases across eight domains with 32 positives, 32 negatives and 32 cases requiring abstention. It includes missing and conflicting observations where the remaining evidence may or may not decide the outcome. All policies here are synthetic. No weights or prompts were changed using observed outcomes.

~~~powershell
$r = "data/windows_model/windows-qwen-001"
.\.venv\Scripts\python.exe -m training_torch.windows_research_eval --bundle "$r/meeting-demo" --improved "$r/reasoning-lora-aligned-001/reasoning-q8_0.gguf" --out "$r/research-repeat"
.\.venv\Scripts\python.exe -m training_torch.windows_defensive_contract --out "$r/shared-questions.json"
~~~

The comparison protocol uses a fixed question file plus one raw prediction string per case ID. Predictions are JSON with the same `dataset_sha256` and `predictions` entries containing `id` and `raw`. The shared scorer accepts no actions, commands or tool requests. It rejects missing and duplicate case IDs. Whitespace around `true`, `false` or `null` is allowed. All other content is invalid. Use `--predictions` and a fresh `--out` to score a file from another model. Keep the reference labels out of the model input.

Sensitivity counts true responses over all positives. Specificity counts false responses over all negatives. Accuracy counts three-way literal agreement. Explicit false negatives and all missed positives are reported separately. For performance, load-to-ready measures process launch through health readiness. Request latency is the full round trip. Prompt and generation rates use the server's token and elapsed-time counters. Windows peak process working set excludes GPU VRAM. The matched run uses two threads, no prompt cache, temperature zero and an eight-token cap. Interpret generation throughput in the context of very short outputs.

### Recorded Windows 11 CPU results

| Model | Accuracy | Sensitivity | Specificity | Appropriate abstentions | False positives | Explicit false negatives | Invalid replies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pretrained Qwen | 0/96 | 0/32 | 0/32 | 0/32 | 0 | 0 | 96 |
| Original fine-tune | 26/96 | 0/32 | 9/32 | 17/32 | 0 | 14 | 32 |
| Improved fine-tune | 32/96 | 0/32 | 32/32 | 0/32 | 0 | 32 | 0 |

All three models missed all 32 positives. The improved model answered false on every case. It generalized neither weakness detection nor abstention to the new two-of-three policy. The earlier 18/18 result remains valid for its narrower logging task. The deterministic driver remains the basis for reporting findings.

| Model | Ready | p50 / p95 request | Prompt tok/s | Generation tok/s | Peak process MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pretrained | 2.63 s | 805 / 833 ms | 176.17 | 61.59 | 646.22 |
| Original fine-tune | 2.32 s | 699 / 755 ms | 172.22 | 82.60 | 643.69 |
| Improved fine-tune | 2.33 s | 704 / 747 ms | 170.88 | 102.66 | 643.25 |

These are host observations from one matched run. Different generated text lengths and termination behavior limit cross-model generation-rate comparisons. The saved CPU report is `data/windows_model/windows-qwen-001/research-96-cpu-win11/results.json`.

### Recorded Windows 11 CUDA results

The separate CUDA run used llama.cpp b8874 with the official CUDA 13.1 build and an RTX 5060 Laptop GPU. The runtime confirmed 25 offloaded layers for all three models. All aggregate prediction metrics matched the CPU run. This machine showed similar median request latency and a longer CUDA startup for every model in these observations.

| Model | Ready | p50 / p95 request | Prompt tok/s | Generation tok/s | Peak process MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pretrained | 14.14 s | 800 / 854 ms | 183.09 | 62.81 | 646.80 |
| Original fine-tune | 16.17 s | 712 / 774 ms | 170.07 | 83.15 | 643.95 |
| Improved fine-tune | 7.27 s | 700 / 727 ms | 170.91 | 103.37 | 643.43 |

Use the CPU command above with a fresh output directory plus `--gpu-server PATH --gpu-server-sha256 DIGEST` to reproduce the separate measurement. The run used NVIDIA driver 617.71 and verified the two b8874 archives below against the release asset digests. The saved CUDA report is `data/windows_model/windows-qwen-001/research-96-cuda-win11/results.json`. These working-set figures exclude VRAM. [llama.cpp b8874](https://github.com/ggml-org/llama.cpp/releases/tag/b8874)

| Release asset | SHA-256 |
| --- | --- |
| `llama-b8874-bin-win-cuda-13.1-x64.zip` | `653698976484c2e3109a1e837c09c6bb5f93e93554f2e46db717c72f1437d9c6` |
| `cudart-llama-bin-win-cuda-13.1-x64.zip` | `f96935e7e385e3b2d0189239077c10fe8fd7e95690fea4afec455b1b6c7e3f18` |

## Whetstone v0.4.0 and Kailash's framework

The checkout exposes typed `Action` and `Observation` messages, an adapter registry and an engagement gate. The Windows assessment uses their existing read-only verbs and preserves the gate as the execution boundary. The upstream renderer serializes episodes for a custom model and shares the training and prompt representation. The upstream exporter targets a LLaMA-layout GGUF from MLX model checkpoints and includes the model's tokenizer. This project uses Qwen2-format GGUF, its own tokenizer and chat template, and the pinned llama.cpp HTTP runtime.

The Qwen model receives defensive questions and returns candidate literals. Comparing it with a custom model that emits Whetstone action messages requires an adapter to the literal response contract. The offline question and prediction exchange is the shared interface for comparing defensive reasoning. A Kali/Linux observation, an unavailable Windows probe, and an unsupported platform capability require distinct evidence in any shared driver. Kailash's exact checkpoint and runtime were unavailable for a measured comparison.

## Applicability changes

The catalogue covers the additional CVE-2026-105519 out-of-band Windows builds on the reviewed Windows 10 and Windows 11 release rows. The driver reports a known unpatched build with an unverified affected IIS configuration as unknown. A separately verified component observation is required before reporting an affected configuration. Windows 11 build 26300.10251 matches the Microsoft cumulative fix. Firefox coverage also recognizes explicitly identified ESR entries for the selected vendor-published point-release boundaries. [Microsoft CVE-2026-105519](https://msrc.microsoft.com/update-guide/vulnerability/CVE-2026-105519), [Windows 10 KB5143583](https://support.microsoft.com/en-us/servicing/os/windows-10/2026/12/kb5143583-windows-10-21h2-22h2-security-update), [Windows 11 KB5143579](https://support.microsoft.com/en-us/servicing/os/windows-11/2026/12/kb5143579-windows-11-24h2-25h2-26h2-security-update), [Mozilla ESR advisories](https://www.mozilla.org/en-US/security/known-vulnerabilities/firefox-esr/)

## Architecture and platform scope

| Target | Verified status | Requirements and limits |
| --- | --- | --- |
| Windows 11 AMD64 | Current CPU assessment and separate CPU and CUDA benchmarks | Python 3.11, x64 llama.cpp runtime and DLLs, local Windows APIs |
| Windows 10 AMD64 | Original model verified by project owner; current bundle awaiting guest execution | Python 3.11 and matching x64 runtime. QFE and registry access vary by guest and account. |
| Windows ARM64 | Unverified | Arm64 Python and native llama.cpp binary preferred. Verify registry views, PowerShell availability and the chosen runtime separately. |
| Raspberry Pi OS ARM64 | Unverified | 64-bit Raspberry Pi OS, matching ARM64 llama.cpp binary, enough RAM for model and runtime. Offline evaluation can use `--cpu-server` and a recorded digest. Windows inventory and servicing checks require Windows. |

The model format is portable in principle. A Windows x64 executable and its DLLs are platform-specific. ARM64 and Raspberry Pi compatibility are deployment plans until tested on hardware. [Windows on Arm](https://learn.microsoft.com/en-us/windows/arm/add-arm-support), [llama.cpp release builds](https://github.com/ggml-org/llama.cpp/releases), [Raspberry Pi OS architectures](https://www.raspberrypi.com/documentation/computers/os.html)

## Quality assurance

Run the focused Windows and defensive driver tests from the repository root.

~~~powershell
.\.venv\Scripts\python.exe -m pytest training_torch/tests tests/test_windows_adapter.py tests/test_gate.py -k 'not test_path_scope_survives_symlink_escape'
node --check training_torch/dashboard/dashboard.js
~~~

On Python 3.11.9 the focused run recorded 214 passes, two expected failures and one symlink prerequisite deselection. Full repository collection reached a shared upstream renderer syntax error in `whetstone/kernel/render.py:148` through five test modules. The Windows POSIX-only test guard now supports collection. The focused count is separate from the historical 206-test result shown in Recorded Results.

On Windows 11, the portable assessment verified 50 files and the pinned GGUFs. The improved artifact found all three seeded weaknesses, rejected all three negative controls and abstained on all three missing observations. The integrated triage still reported the original model's risk mismatch for a disabled Security event log. The driver kept the finding and remediation. The live OS assessment found three reviewed advisories patched by the observed build and two outside catalogue coverage.

Chrome rendered the dashboard from saved reports. On one local measurement, the recorded API returned in 19 ms with no loaded model. The live synthetic check returned `true` twice, matching the driver. The first request took 4.22 s. The second took 68 ms with the already loaded model. These are repeated live requests for one fixed question, distinct from the uncached benchmark.

## Five-minute demo

1. Open the [local dashboard](WINDOWS-DASHBOARD.md). Explain which operating systems and model generations were verified.
2. Show one Microsoft advisory with build and KB evidence. Contrast patched, unsupported, and unknown fixture cases.
3. Compare the original 0/3 and improved 3/3 logging fixture. Then show the larger independent set and the missed weaknesses it exposed.
4. Run one optional live dashboard question. Compare the raw Boolean with the independent verdict. Repeating the check reuses the loaded runtime.
5. Close with CPU and CUDA timing evidence and the pending matched guest benchmark. Leave the existing Windows 11 launcher available as a fallback.
