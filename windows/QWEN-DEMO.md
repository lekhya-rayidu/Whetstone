# Whetstone live demo

## 5 PM meeting

Run this from the repository root on Windows 11 or double-click `windows/Show-QwenDemo.cmd`.

~~~powershell
.\windows\Show-QwenDemo.cmd --live
~~~

The launcher runs both saved GGUFs on CPU with llama.cpp b8874. It uses the same 28 held-out cases, Windows runtime, chat template family, and greedy decoding settings for both models. It saves the complete case results and both server logs in a new temporary directory and prints its path. Use `--out` with a new absolute JSON path to save the evidence elsewhere.

1. Show the driver check. The driver evaluates Boolean rules directly from the supplied telemetry flags and verifies the hand-labeled answers before calling either model.
2. Walk through the selected examples. Each shows the telemetry facts, question, driver Boolean, both raw outputs, and the validation verdict. The launcher selects the first correction, first regression, and first error shared by both models when those outcomes occur.
3. End with all 28 cases. Point out the results on rule families seen during training and on withheld families. Explain that these are saved synthetic telemetry fixtures with fixed wording. The experiment only tests short Boolean responses about supplied facts.

## Windows 11 rehearsal

| Same llama.cpp CPU runtime | Correct | Seen rules | Withheld rules | Invalid |
| --- | ---: | ---: | ---: | ---: |
| Pretrained Q8_0 | 14/28 | 7/16 | 7/12 | 0 |
| Fine-tuned Q8_0 | 18/28 | 12/16 | 6/12 | 0 |

Seven cases improved and three regressed. On `both-100111`, the driver returned `false`, the baseline returned `true`, and the fine-tuned model returned `false`. On `either-000010`, the driver and baseline returned `false` and the fine-tuned model returned `true`. The fine-tuned model scored one case lower on withheld rule families. These figures use the Q8_0 baseline. The earlier BF16 CUDA baseline scored 13/28.

## Windows 10 deployment

Copy the entire `data/windows_model/windows-qwen-001/meeting-demo` directory to a local folder on the Windows 10 x64 lab guest once the installed desktop is available. Keep `llama-server.exe` and the accompanying DLLs together. The bundle needs Python 3.11 available as `py -3.11` or through an absolute `WHETSTONE_PYTHON` override. Run this from the copied directory.

~~~powershell
py -3.11 --version
.\Show-QwenDemo.cmd --live
~~~

The script checks both models, the held-out data, and the server executable against their Windows 11 SHA-256 values. The full bundle manifest is `SHA256SUMS.txt`. For a parity check, compare each model's raw outputs by case ID in the new results JSON with `rehearsal.json`. The Windows 10 execution is pending a usable guest. The previous startup reached the installation-media screen without reaching a desktop.

## Windows 11 fallbacks

If the guest is unavailable, run the same live command on the Windows 11 host. If live inference is also unavailable, replay the captured rehearsal.

~~~powershell
.\windows\Show-QwenDemo.cmd --replay
~~~

Replay labels the outputs as recorded, recomputes the Boolean driver checks locally, and displays both models' captured raw outputs. If Python is also unavailable, open `data/windows_model/windows-qwen-001/meeting-rehearsal/console.txt`.

## Reproducing the model inputs

The fine-tuned model is the existing `windows-qwen-q8_0.gguf`. The demonstration baseline was converted from Qwen2.5-0.5B-Instruct revision `7ae557604adf67be50417f59c2c2f167def9a775` using the same b8874 converter. The source weights were already cached. No training step is required. See the [experiment runbook](QWEN-EXPERIMENT.md) for the baseline snapshot and converter setup.

~~~powershell
& .\.venv\Scripts\python.exe data/windows_model/llama.cpp/convert_hf_to_gguf.py $base --outtype q8_0 --model-name Qwen2.5-0.5B-Instruct-Pretrained --outfile "data/windows_model/qwen-pretrained-reproduction.gguf"
~~~
