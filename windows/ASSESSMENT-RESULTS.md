# Sanitized Windows assessment results

The checkpoint was verified on Windows 11 with the saved fine-tuned Qwen2.5-0.5B-Instruct Q8_0 model running on CPU through llama.cpp b8874. Model SHA-256 `10150b288e34b5258e30eb9f818b5df84c0800a98e6a48a1b3a26c7351e768b6`. The server recorded loading that model and completing three local chat requests in the synthetic assessment.

| Synthetic finding | Independent driver | Model output | Result |
| --- | --- | --- | --- |
| Firefox 131.0.1 and CVE-2024-9680 | `true` | `true` | Match |
| Disabled Security event log | `true` | `false` | Mismatch. Driver retained high priority. |
| Script-block logging machine policy off | `false` | `false` | Match |

The fixture also checked the fixed Firefox 117.0.1 boundary and kept a missing policy observation unknown. All three findings included sourced remediation recommendations. The live Windows 11 check completed with two logging policy findings and left the Security channel state unknown. The two curated advisories produced zero matches in that run.

| Held-out benchmark on the same CPU runtime | Correct | Seen rule families | Withheld rule families |
| --- | ---: | ---: | ---: |
| Pretrained Q8_0 | 14/28 | 7/16 | 7/12 |
| Fine-tuned Q8_0 | 18/28 | 12/16 | 6/12 |

The fine-tune corrected seven cases and regressed on three. The held-out data uses synthetic Boolean facts and fixed prompts. The score on withheld rule families does not establish transfer. Advisory coverage is limited to two historical Firefox release ranges. The driver supplies the final risk classification.

The focused Windows, gate, and PyTorch selection had 181 passes, two expected failures, and one deselection for unavailable Windows symlink privilege. Full-suite collection reached six existing errors involving a Python 3.11 syntax incompatibility and a test using `os.getuid` on Windows. The portable deployment bundle was exercised on Windows 11. Execution on Windows 10 is pending an available installed guest.
