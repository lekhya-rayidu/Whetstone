# Windows defensive reasoning evaluation

This experiment compares the existing Q8_0 models using the same llama.cpp binary, CPU settings, temperature 0, eight-token budget and exact-literal parser. Each split contains six positives, six negatives and six unknowns. Full observation vectors and prompts are disjoint across development, the first final evaluation, and the reserved confirmation split. The original seeded fixtures are excluded. Labels stay with the scoring driver.

The runtime probes `/apply-template` and `/tokenize`. Both original GGUFs rendered identical prompts and token IDs for the inspected cases. The illustrative original, direct, and structured prompts encoded to 95, 86, and 85 tokens. The literals `true`, `false`, and `null` each encoded as one token in both models. The parser strips surrounding whitespace and requires one exact literal.

Development selection maximizes sensitivity plus specificity, then accuracy, then minimizes unsupported assertions and invalid outputs. Exact ties use the listed order. Sensitivity and specificity include abstentions in their denominators. Accuracy requires the correct literal across all three labels. False negatives count explicit `false` on positives. Missed weaknesses also include abstentions and invalid outputs on positives.

~~~powershell
.\.venv\Scripts\python.exe -B -m training_torch.windows_reasoning_eval --bundle data/windows_model/windows-qwen-001/meeting-demo --out data/windows_model/windows-qwen-001/reasoning-reproduction
~~~

The direct prompt with the original fine-tune won development with 6/6 sensitivity, 3/6 specificity and 13/18 accuracy. The same configuration dropped to 3/6 sensitivity, 0/6 specificity and 4/18 accuracy on the first final split. The pretrained model with the same prompt scored 4/6, 0/6 and 8/18. The original fine-tuned model and original prompt scored 0/6, 0/6 and 6/18. Prompt changes alone did not deliver reliable performance.

The continuation was initialized from the existing LoRA and trained on 144 fresh synthetic examples with 48 targets per class across four groups of controls. The corpus verifier found zero leaks. Training used 72 CUDA updates and saved a separate adapter and Q8_0 export. The continuation uses the development-winning direct prompt. Selection is frozen before inference on the reserved confirmation split.

| Reserved confirmation, direct question | Sensitivity | Specificity | Accuracy | Abstentions | Explicit false negatives |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pretrained | 3/6 | 0/6 | 9/18 | 14 | 0 |
| Original LoRA | 6/6 | 1/6 | 10/18 | 7 | 0 |
| LoRA continuation | 3/6 | 5/6 | 8/18 | 1 | 3 |

The original LoRA won development selection. The continuation made unsupported assertions on all six unknown cases in confirmation. The candidate remains local for research and the original weights remain in use.

The targeted question presents the requested control first, keeps the other observations in a separate object, and encodes the observed states as ON, OFF, or UNOBSERVED. This tests whether reducing the scope of the question helps the model apply the Boolean mapping. Comparisons use the same prompt and inference settings for both original models. The reserved transfer fixtures introduce six different control names and are used only after development selection.

The targeted and state-readback prompts did not beat the direct prompt on development with either original model. State-readback asks the model to return the observed enabled flag. The evaluator then inverts valid Booleans when assessing the weakness claim. It preserves unknown and malformed outputs. This distinction is also recorded when the lab launcher uses that prompt.

A second continuation used the same balanced observation split with inference-matched direct and state-readback questions for 96 CUDA steps. Its candidate is evaluated against the prior development winner and checked on a fresh group of controls. Both continuations start from the original adapter and write separate outputs.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$root = "data/windows_model/windows-qwen-001"
$fit = "$root/reasoning-aligned-reproduction"
# Set $base to the local pinned Qwen snapshot used in QWEN-EXPERIMENT.md.
& $py -B -m training_torch.windows_reasoning_train --base $base --adapter "$root/fit-retry/adapter" --out $fit --steps 96 --prompt-aligned
& $py -B -m training_torch.windows_qwen merge --base $base --adapter "$fit/adapter" --out "$fit/merged"
& $py data/windows_model/llama.cpp/convert_hf_to_gguf.py "$fit/merged" --outtype q8_0 --model-name Whetstone-Qwen-Reasoning-Prompt-Aligned --outfile "$fit/reasoning-q8_0.gguf"
$digest = (Get-FileHash "$fit/reasoning-q8_0.gguf").Hash.ToLowerInvariant()
& $py -B -m training_torch.windows_reasoning_eval --bundle "$root/meeting-demo" --out "$fit/eval" --development-report "$root/reasoning-002/development.json" --candidate "$fit/reasoning-q8_0.gguf" --candidate-sha256 $digest --aligned-confirmation
~~~

## Selected reasoning configuration

The prompt-aligned continuation with the direct question scored 18/18 on development and was selected before inference on the fresh confirmation cases. All three models saw the same cases and prompt in confirmation.

| Fresh confirmation, direct question | Sensitivity | Specificity | Accuracy | Abstentions | Explicit false negatives |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pretrained | 5/6 | 0/6 | 5/18 | 3 | 0 |
| Original LoRA | 6/6 | 0/6 | 6/18 | 2 | 0 |
| Prompt-aligned continuation | 6/6 | 6/6 | 18/18 | 6 | 0 |

All six candidate abstentions were appropriate for missing evidence. It produced zero false positives and zero invalid outputs. The model's use of a fixed observed flag and the limited synthetic case count do not establish broad defensive reasoning capability.

As a separate diagnostic after selection, the candidate found all three weaknesses in the original presentation fixture, correctly rejected all three known negatives, and abstained on all three unreadable controls. The original model with the direct prompt found two weaknesses and produced two false positives on that fixture. The fixture was excluded from candidate selection.

~~~powershell
.\windows\Show-WindowsReasoningDemo.cmd
~~~

Add `--fixture-only` to omit live inventory. The new launcher uses the pinned experimental GGUF for seeded weakness predictions. Existing model weights and the default launchers remain available. The independent driver continues to own findings and recommendations. Per-case experimental reports are written under `data/windows_model/windows-qwen-001`.
