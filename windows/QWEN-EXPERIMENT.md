# Windows Qwen defensive telemetry experiment

The model answers Boolean questions about six synthetic Windows telemetry flags. Fixtures are built through Whetstone's `assess_telemetry` helper and use the `detect.telemetry` payload schema. The training entry point runs Whetstone's corpus privacy verifier before reading training examples. Model calls consume saved fixture data and return text.

## Experimental design

- The base is Qwen2.5-0.5B-Instruct at `7ae557604adf67be50417f59c2c2f167def9a775`. [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
- Training has 144 examples from 36 telemetry states and four rules. The holdout has 28 different states with 14 true and 14 false answers. It covers 16 cases from rule families seen during training and 12 cases from three withheld compositions.
- The evaluator verifies the hand-labeled holdout against executable rules before inference. Greedy decoding allows up to eight new tokens. Accuracy requires a bare JSON Boolean matching the verified label. Reports retain raw outputs, invalid counts, per-rule scores, and paired baseline-versus-adapter changes.
- LoRA trains rank-8 query and value projections over 100 AdamW updates with seed 2026, batch size 2, learning rate 0.0003, a BF16 frozen base, and FP32 adapter parameters. The loss covers the assistant answer and end-of-turn token.

The benchmark uses a small Boolean state space and fixed prompt wording. It measures fixture-based rule application. Live telemetry completeness, robustness to paraphrases, and general defensive security reasoning require separate evaluation.

## Windows 11 results

Windows 11 build 26300 completed all 100 CUDA updates in 43.6 seconds, including model load and adapter save. Peak CUDA allocation was 1,597.6 MiB and peak reservation was 2,032 MiB. The adapter trained 540,672 parameters. Mean loss over updates 1–20 was 0.409 and over updates 81–100 was 0.110. The corpus verifier reported zero leaks.

| Model | All cases | Seen rule families | Withheld rule families | Invalid outputs |
| --- | ---: | ---: | ---: | ---: |
| Pretrained Qwen | 13/28 | 7/16 | 6/12 | 0 |
| Reloaded LoRA | 18/28 | 12/16 | 6/12 | 0 |
| Merged Q8_0 GGUF on llama.cpp CPU | 18/28 | 12/16 | 6/12 | 0 |

The adapter corrected seven baseline errors and regressed on two cases. Both models answered 11 cases correctly and missed eight. The equal scores on withheld rules leave transfer to new rules unproven in this run.

Local run artifacts are under `data/windows_model/windows-qwen-001`. See `fit-retry/training.json`, `fit-retry/adapter/adapter_model.safetensors`, and `paired.json` for the training trace, adapter, and case-level scores.

llama.cpp loaded the 531,067,680-byte GGUF and reproduced all 28 PyTorch LoRA answers on the Windows 11 host. The bundled copy reproduced the same answers. The GGUF SHA-256 is `10150b288e34b5258e30eb9f818b5df84c0800a98e6a48a1b3a26c7351e768b6`. See `windows11-gguf.json`, `windows11-bundle-check.json`, and `windows11-gguf.server.log`.

The focused PyTorch and Windows adapter tests passed (79 tests). The full suite stopped during collection on existing Python 3.11 syntax and Windows `os.getuid` compatibility errors. A separate broader run reached a symlink test that requires a Windows privilege unavailable in the test sandbox.

## Windows 11 training

Run from the repository root with Python 3.11 and a CUDA-enabled PyTorch installation. The tested environment used Python 3.11.9, PyTorch 2.11.0+cu128, Transformers 5.27.0, and PEFT 0.22.0. The NVIDIA RTX 5060 Laptop GPU supported native BF16.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$run = "data/windows_model/windows-qwen-reproduction"
$base = "data/windows_model/qwen-base-pinned"
$rev = "7ae557604adf67be50417f59c2c2f167def9a775"
.\.venv\Scripts\hf.exe download Qwen/Qwen2.5-0.5B-Instruct config.json generation_config.json merges.txt model.safetensors tokenizer.json tokenizer_config.json vocab.json LICENSE --revision $rev --local-dir $base
& $py -m training_torch.windows_qwen prepare --out $run
& $py -m training_torch.windows_qwen train --base $base --train-file "$run/train/defensive.jsonl" --out "$run/fit" --steps 100 --seed 2026
& $py -m training_torch.windows_qwen evaluate --base $base --adapter "$run/fit/adapter" --eval-file "$run/eval/defensive.jsonl" --out "$run/paired.json"
~~~

Set `$base` to the pinned Hugging Face snapshot directory if it is already cached. The baseline and adapter are evaluated in a fresh process from the saved weights. Use a fresh run directory for each repetition. The adapter is a separate safetensors checkpoint requiring the pinned base.

## GGUF deployment

Use the converter and Windows x86-64 CPU runtime from llama.cpp b8874 (`84652b80cfd165c1b6f8c0541803e1967e5c4c34`). Keep the runtime EXE and DLLs together. Run the merger with the trained adapter, then convert the merged Hugging Face model to Q8_0. [llama.cpp b8874 release](https://github.com/ggml-org/llama.cpp/releases/tag/b8874), [Qwen llama.cpp guide](https://qwen.readthedocs.io/en/latest/run_locally/llama.cpp.html)

~~~powershell
git clone --depth 1 --branch b8874 https://github.com/ggml-org/llama.cpp.git data/windows_model/llama.cpp
& $py -m pip install sentencepiece==0.2.1
& $py -m training_torch.windows_qwen merge --base $base --adapter "$run/fit/adapter" --out "$run/merged"
& $py data/windows_model/llama.cpp/convert_hf_to_gguf.py "$run/merged" --outtype q8_0 --model-name Whetstone-Qwen-Windows-LoRA --outfile "$run/windows-qwen-q8_0.gguf"
~~~

On Windows 10, copy the local `data/windows_model/windows-qwen-001/windows10-bundle` directory to the lab guest. The bundle contains the GGUF, evaluation cases, evaluator modules, runtime, and SHA-256 manifest. The inference path uses the Python 3.11 standard library and the bundled native runtime. For a new run, assemble the same bundle with the new GGUF and `eval/defensive.jsonl`.

~~~powershell
Set-Location "C:/WhetstoneQwen/windows10-bundle"
Get-FileHash "windows-qwen-q8_0.gguf"
Get-Content "SHA256SUMS.txt" | Select-String "windows-qwen-q8_0.gguf"
py -3.11 -B -m training_torch.windows_qwen evaluate --server "llama/llama-server.exe" --gguf "windows-qwen-q8_0.gguf" --eval-file "defensive.jsonl" --out "$env:TEMP/windows10-gguf.json"
~~~

The evaluator launches a temporary CPU-only server bound to loopback, uses the bundled Qwen chat template, and shuts the server down after scoring. Record the Windows build, report, server log, and model hash. Compare per-case answers with the Windows 11 GGUF run to check deployment parity. The PyTorch versus GGUF comparison also includes differences from merging, precision, and the inference runtime.

Windows 10 inference for this artifact is pending. VirtualBox booted the available guest from its attached Windows installation ISO. The guest remained at “Just a moment…” and stayed running after an ACPI shutdown request. The deployment test requires a usable Windows 10 desktop booted from the installed disk.
