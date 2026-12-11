# Local Whetstone dashboard

From the repository root, run:

~~~powershell
.\windows\Show-WhetstoneDashboard.cmd
~~~

The command starts a loopback web server and opens the dashboard in the default browser. Leave the console open during the demo. Press Ctrl+C to stop the server. Use `--port 8766` if the default port is already in use, or add `--no-browser` to open the printed URL manually.

The Recorded Results view reads the existing reports from the local experiment directory. Its timestamps are source-file modification times displayed in Eastern Time. Opening the dashboard does not run inference, collect host inventory, retrain, or repeat an evaluation. It displays aggregate host inventory and retains the original reports in place.

**Run live check** loads the pinned improved GGUF and submits a single question about a synthetic logging observation. It displays the actual raw response, independent Boolean verdict, and match status. It saves a separate llama.cpp log under `data/windows_model/windows-qwen-001/dashboard-live`. The live check does not change an assessment report.

The dashboard distinguishes the two Windows 11 model runs and the cached VMware guest identity. The original fine-tuned model was verified on Windows 10, as confirmed by the project owner. The improved reasoning model awaits guest validation. See the [OS applicability and QA runbook](WINDOWS-OS-APPLICABILITY.md) and [reasoning evaluation](WINDOWS-REASONING-EVALUATION.md) for experimental scope and checks.
