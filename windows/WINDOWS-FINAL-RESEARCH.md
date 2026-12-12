# Windows defensive model generalization

This run preserves the [logging-only experiment](WINDOWS-REASONING-EVALUATION.md) and [original 96-case benchmark](WINDOWS-RESEARCH-CHECKPOINT.md). The original benchmark reused one two-of-three rule across eight domains. The logging fine-tune answered `false` on all 96 cases. Its training targets were balanced at 48 per literal, but each target was the state or inverse state of a single logging flag. Balanced labels alone gave it no examples of reasoning over combinations of evidence.

The pretrained GGUF returned 93 fenced JSON-object fragments and three `{"null"}` replies on the original benchmark. In a separate diagnostic with the same historical prompt format, llama.cpp returned `finish_reason=length` at eight generated tokens and a complete fenced object at 48. The longer output still failed the literal contract. A compact question returned bare `null` at both budgets for the inspected case. All four Qwen GGUFs had identical rendered chat and token IDs on the two probes, with 106 tokens for the historical prompt and 99 for the compact prompt. Their `true`, `false`, and `null` literals each fit in one token. These observations establish a formatting failure for the historical baseline and a transfer failure for the logging fine-tune. They do not identify an internal cause for either model's behavior.

## Protocol

| Split | Rows | Positive / negative / undecidable | Synthetic domains | Use |
| --- | ---: | ---: | ---: | --- |
| Training | 576 | 192 / 192 / 192 | 8 | One bounded continuation |
| Development | 36 | 12 / 12 / 12 | 3 | Choose model, prompt, and decoding mode |
| Confirmation | 96 | 32 / 32 / 32 | 4 | Score after development selection is written and hashed |

Domain names, observation fields, and complete prompts are disjoint across splits. Each split covers all four rule families: conjunction, disjunction, two-of-three, and a conditional requirement. Missing and conflicting observations can either permit or prevent a definitive result. A completion-enumerating reference and a closed-form verifier must agree on every label. Cases reuse rule families and some logical patterns, so confirmation tests transfer to new domains and observation combinations within a synthetic policy grammar.

The prompts contain only the policy, the observations, and the allowed output literals. Training used the compact ON/OFF representation. Development compared compact/raw, compact/grammar, and JSON/grammar under the pinned CPU runtime, two threads, temperature zero, an eight-token cap, and no prompt cache. The grammar constrains format only. Each of the three literals is available on every request. Development selection maximizes accuracy, then sensitivity and specificity, then minimizes unsupported assertions and invalid replies. Exact ties use the declared order. Confirmation compares all Qwen artifacts with the same selected representation and decoder. Raw responses, independent expected values, timings, and invalid outputs are kept in the local reports.

## Reproduce the local experiment

Use a fresh output directory and the pinned Qwen snapshot documented in [the original experiment](QWEN-EXPERIMENT.md).

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$r = "data/windows_model/windows-qwen-001"
$base = "PATH-TO-LOCAL-PINNED-QWEN-SNAPSHOT"
$fit = "$r/generalization-lora-repeat"
& $py -B -m training_torch.windows_reasoning_train --base $base --adapter "$r/reasoning-lora-aligned-001/adapter" --out $fit --steps 288 --generalization
& $py -B -m training_torch.windows_qwen merge --base $base --adapter "$fit/adapter" --out "$fit/merged"
& $py data/windows_model/llama.cpp/convert_hf_to_gguf.py "$fit/merged" --outtype q8_0 --model-name Whetstone-Qwen-Policy-Generalization --outfile "$fit/generalization-q8_0.gguf"
$hash = (Get-FileHash "$fit/generalization-q8_0.gguf").Hash.ToLowerInvariant()
$common = @("--bundle", "$r/meeting-demo", "--improved", "$r/reasoning-lora-aligned-001/reasoning-q8_0.gguf", "--candidate", "$fit/generalization-q8_0.gguf", "--candidate-sha256", $hash)
& $py -B -m training_torch.windows_generalization_eval @common --probes --out "$r/generalization-development-repeat"
& $py -B -m training_torch.windows_generalization_eval @common --selection "$r/generalization-development-repeat/results.json" --out "$r/generalization-confirmation-repeat"
~~~

The recorded training run finished 288 updates in 78.6 seconds after corpus verification and saved a separate adapter and GGUF. The verifier reported zero leaks in the synthetic corpus. The training JSONL SHA-256 was `a97029bfed3abe77ef2a9e2a217cabb94af2b628761fdb096c6319a14f78da03`.

The exported policy GGUF SHA-256 was `70068f5a2341c3687422c0864bf9352e0ba9380b5d905d575fe4a7a6127fa529`. The development winner was policy LoRA with the compact, unconstrained format. It scored 26/36 with 11/12 sensitivity, 12/12 specificity, and 3/12 appropriate abstentions. The literal grammar made no difference for that prompt and model in development. The JSON prompt with grammar found all twelve positives but correctly abstained on only one unknown, giving 25/36 overall.

The separate alternative pretrained comparison used SmolLM2-360M-Instruct Q8_0 at revision `2633ada`. It read only development cases and had no role in selecting or scoring the Qwen confirmation. Compact/raw returned 36 invalid replies. Compact/grammar scored 15/36 with zero detected positives, seven correct rejections, and eight appropriate abstentions. JSON/grammar answered `true` on every case, for 12/36. The local report is `generalization-smollm2-development-001/results.json`. [SmolLM2 GGUF and published SHA-256](https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF/blob/2633ada/smollm2-360m-instruct-q8_0.gguf)

~~~powershell
& $py -B -m training_torch.windows_generalization_eval --bundle "$r/meeting-demo" --smollm2-development "$r/smollm2-360m-instruct-q8_0.gguf" --out "$r/generalization-smollm2-development-repeat"
~~~

## Recorded confirmation results

All models ran the frozen compact/raw configuration on Windows 11 AMD64 CPU. Missed positives include explicit false negatives, invalid replies, and abstentions on positives. Correct abstentions are `null` on undecidable cases.

| GGUF | Accuracy | Sensitivity | Specificity | Correct abstentions | False positives | Explicit false negatives | All missed positives | Invalid replies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pretrained Qwen | 32/96 | 0/32 | 0/32 | 32/32 | 0 | 0 | 32 | 0 |
| Original fine-tune | 33/96 | 0/32 | 6/32 | 27/32 | 0 | 3 | 32 | 0 |
| Logging fine-tune | 24/96 | 0/32 | 24/32 | 0/32 | 3 | 28 | 32 | 0 |
| Policy LoRA | 73/96 | 28/32 | 29/32 | 16/32 | 3 | 4 | 4 | 0 |

The compact format resolved invalid output on this set for pretrained Qwen, which returned `null` on all 96 cases. The policy LoRA improved detection on the new synthetic domains but made definitive assertions on 16 of 32 undecidable cases. It remains an experimental candidate. The driver remains authoritative, and the dashboard's live logging check still runs the previously validated logging model.

| GGUF | Load-to-ready | p50 / p95 request | Prompt tok/s | Generated tok/s | Peak working set MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pretrained Qwen | 2.98 s | 617 / 647 ms | 169.40 | 103.96 | 607.41 |
| Original fine-tune | 2.93 s | 626 / 650 ms | 171.31 | 104.43 | 607.91 |
| Logging fine-tune | 2.33 s | 622 / 648 ms | 171.27 | 104.86 | 608.12 |
| Policy LoRA | 2.34 s | 617 / 647 ms | 172.92 | 105.77 | 607.93 |

The local records are `generalization-development-001/results.json` and `generalization-confirmation-001/results.json` under the experiment root. The confirmation case and prompt hash is `b01f3210e9b0d0a06af9221296dd2a2e0d08f2d4a6aba0be264a053a01fdadbf`. The frozen development report hash is `ec5053f1278a9917c84d69227af67f2b8d0b2bf66aab9dbe25b2f17551d5ef2d`.

## Windows and framework evidence

The portable `windows-research-guest-v4` bundle requires every expected source, model, and present runtime-library file to be covered by its manifest. It rejects duplicate manifest paths and checks file digests before running. On Windows 11 the bundle verified 50 files and completed the live defensive assessment. The host again reported 40 readable software entries with partial coverage and unavailable QFE results. Three reviewed OS advisories were patched based on the build evidence and two were outside catalogue coverage. Windows PowerShell 5.1 regression fixtures exercised a CIM fallback, confirmed-empty results, and unavailable inventory. The fixtures model the reported Windows 10 inventory failure; native guest results are pending.

VMware booted the existing Windows 10 Home guest and its Tools service reported running. Its console stayed black after activation and an attempted wake. VMware rejected anonymous guest operations. No guest software, hotfix, or performance results were collected in this run. Once the owner can access the normal signed-in desktop, use the existing file-transfer path and run the v4 bundle's launcher from its guest copy. Keep `assessment.json` private and return the synthetic `evaluation/results.json` for comparison.

~~~powershell
.\Run-WindowsResearchGuest.cmd --out "$env:USERPROFILE\Whetstone-research-win10-v4"
~~~

The Windows assessment uses Whetstone v0.4.0 `Action`, `Observation`, and the gate for three fixed local observations. The model proposes literals over supplied observations. The separate [off-line evaluation exchange](WINDOWS-RESEARCH-CHECKPOINT.md) is usable by another inference implementation. Kailash's exact checkpoint and native runtime were unavailable. Python 3.11 full-suite collection still stops in five modules on the multiline replacement expression at `whetstone/kernel/render.py:148`. The shared action renderer and upstream branches were left as-is. Windows AMD64 host execution is verified. Windows ARM64 and Raspberry Pi remain unverified.

On Python 3.11.9, the focused model, assessment, dashboard, bundle, and Windows adapter run passed 126 tests with seven adapter tests deselected. The new tests cover exact split balance, prompt isolation, oracle equivalence, frozen report provenance, manifest coverage, and read-only inventory parsing and fallback. `node --check training_torch/dashboard/dashboard.js` passed.

## Demonstration

~~~powershell
.\windows\Show-WhetstoneDashboard.cmd
~~~

Open **Recorded Results** and show Windows coverage and CVE evidence first. Compare the logging-only confirmation with the historical and held-out policy evaluations. Expand the driver decisions to show raw model replies, then run the optional live logging check once. The dashboard reads saved reports and runs live inference only on request. The existing command-line demonstrations remain available.

The browser smoke test loaded the saved reports without starting a model and displayed the held-out result and the original logging confirmation separately. A separate live request returned `true` against the driver's `true`. That cold request took 19.29 seconds while the alternative pretrained comparison was starting. The controlled inference measurements are the uncached confirmation timings above.
