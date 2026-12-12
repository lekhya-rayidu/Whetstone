"""Bounded continuation of the Windows LoRA on balanced, synthetic observations."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
from time import perf_counter

from training_torch.windows_reasoning_eval import LABELS, VALUES, prompt
from training_torch.windows_qwen import (
    MODEL_ID, REVISION, batch_examples, encode_chat, load_model, sha256, write_report,
)


TRAIN_ORBITS = ((0, 2, 0), (0, 2, 1))
FIELD_SETS = (
    ("security_log_enabled", "command_line_policy", "script_block_policy"),
    ("process_creation_audit", "module_logging", "log_forwarding"),
    ("firewall_logging", "time_sync_logging", "object_access_audit"),
    ("service_change_monitoring", "event_retention", "authentication_audit"),
)


def training_rows(prompt_aligned=False):
    statements = (
        "Check whether the requested setting is off.",
        "Determine whether the named control is disabled.",
    )
    rows = []
    for names in FIELD_SETS:
        for vector in TRAIN_ORBITS:
            for shift in range(3):
                values = tuple(VALUES[(value + shift) % 3] for value in vector)
                for field, value in zip(names, values, strict=True):
                    for variant, statement in enumerate(statements):
                        evidence = dict(zip(names, values))
                        if variant:
                            states = {False: "disabled", True: "enabled", None: "unobserved"}
                            evidence = {key: states[flag] for key, flag in evidence.items()}
                        if prompt_aligned:
                            chat = prompt({
                                "evidence": dict(zip(names, values)), "field": field,
                                "descriptions": {name: name.replace("_", " ") + " enabled" for name in names},
                            }, "direct" if variant == 0 else "state-readback")
                            answer = LABELS[value] if variant == 0 else json.dumps(value)
                        else:
                            chat = [
                                {"role": "system", "content": "Classify the supplied synthetic control snapshot."},
                                {"role": "user", "content": (
                                    f"Snapshot: {json.dumps(evidence)}\nControl: {field}\n{statement} "
                                    "Give the JSON Boolean for the claim, or null when evidence is missing."
                                )},
                            ]
                            answer = LABELS[value]
                        rows.append({
                            "id": len(rows), "answer": answer, "values": values, "messages": chat,
                        })
    return rows


def main():
    import torch
    from peft import PeftModel
    from training.corpus.verify import main as verify_corpus

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base", type=Path, required=True)
    cli.add_argument("--adapter", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--steps", type=int, default=72)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--prompt-aligned", action="store_true")
    mode.add_argument("--generalization", action="store_true")
    args = cli.parse_args()
    if not 1 <= args.steps <= (288 if args.generalization else 96):
        cli.error("Step count exceeds the bounded experiment range.")
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported(including_emulation=False):
        cli.error("CUDA with native BF16 is required.")
    args.out.mkdir(parents=True, exist_ok=False)
    corpus = args.out / "train"
    corpus.mkdir()
    if args.generalization:
        from training_torch.windows_generalization_data import cases, prompt as generalization_prompt

        rows = [{"id": row["id"], "answer": row["expected"], "messages": generalization_prompt(row)}
                for row in cases("train")]
    else:
        rows = training_rows(args.prompt_aligned)
    path = corpus / "synthetic.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    if verify_corpus([str(corpus)]) != 0:
        raise RuntimeError("Training data did not pass Whetstone corpus verification.")
    started = perf_counter()
    torch.manual_seed(2027)
    rng = random.Random(2027)
    base, tokenizer = load_model(args.base, "cuda", torch.bfloat16)
    model = PeftModel.from_pretrained(base, args.adapter, is_trainable=True)
    model.train()
    parameters = [param for param in model.parameters() if param.requires_grad]
    if not parameters:
        raise RuntimeError("The adapter has no trainable parameters.")
    optimizer = torch.optim.AdamW(parameters, lr=3e-4)
    encoded = [encode_chat(tokenizer, row["messages"], row["answer"], row["id"]) for row in rows]
    losses = []
    while len(losses) < args.steps:
        rng.shuffle(encoded)
        for index in range(0, len(encoded), 2):
            batch = batch_examples(torch, encoded[index:index + 2], tokenizer.pad_token_id)
            optimizer.zero_grad(set_to_none=True)
            loss = model(**batch, use_cache=False).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(parameters, 1.0, error_if_nonfinite=True)
            optimizer.step()
            losses.append(loss.detach().item())
            if len(losses) == 1 or len(losses) % 12 == 0 or len(losses) == args.steps:
                print(f"Step {len(losses)}/{args.steps}, loss {losses[-1]:.4f}", flush=True)
            if len(losses) == args.steps:
                break
    model.peft_config["default"].base_model_name_or_path = MODEL_ID
    model.peft_config["default"].revision = REVISION
    model.save_pretrained(args.out / "adapter", save_embedding_layers=False, safe_serialization=True)
    write_report(args.out / "training.json", {
        "labels": dict(Counter(row["answer"] for row in rows)), "loss": losses,
        "train_sha256": sha256(path), "seconds": round(perf_counter() - started, 1),
        "parent_adapter_sha256": sha256(args.adapter / "adapter_model.safetensors"),
        "prompt_aligned": args.prompt_aligned,
        "generalization": args.generalization,
    })


if __name__ == "__main__":
    main()
