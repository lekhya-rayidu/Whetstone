"""Windows CUDA LoRA and offline, fixture-based comparison for Qwen2.5."""

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import platform
import random
import socket
import subprocess
import time
from urllib.error import URLError
from urllib.request import Request, ProxyHandler, build_opener

from training_torch.windows_boolean import (
    build_dataset, evaluated_cases, messages, read_cases, score,
)


MODEL_ID = "Qwen/Qwen2.5-0.5B-Instruct"
REVISION = "7ae557604adf67be50417f59c2c2f167def9a775"
BASE_SHA256 = "fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe"
NEW_TOKENS = 8
MAX_TRAIN_TOKENS = 256
LOOPBACK = build_opener(ProxyHandler({}))


def load_model(base, device, precision):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    source = str(base) if base else MODEL_ID
    options = {"local_files_only": True}
    if base is None:
        options["revision"] = REVISION
    elif sha256(base / "model.safetensors") != BASE_SHA256:
        raise ValueError("The local weights do not match the pinned Qwen checkpoint.")
    tokenizer = AutoTokenizer.from_pretrained(source, **options)
    model = AutoModelForCausalLM.from_pretrained(
        source, dtype=precision, use_safetensors=True, use_kernels=False, **options
    ).to(device)
    return model, tokenizer


def encode_example(tokenizer, case):
    return encode_chat(tokenizer, messages(case), json.dumps(case["gold"]), case["id"])


def encode_chat(tokenizer, chat, answer_text, example_id):
    prompt = tokenizer.apply_chat_template(chat, tokenize=False, add_generation_prompt=True)
    answer = {"role": "assistant", "content": answer_text}
    full = tokenizer.apply_chat_template([*chat, answer], tokenize=False).rstrip("\n")
    prefix = tokenizer.encode(prompt, add_special_tokens=False)
    tokens = tokenizer.encode(full, add_special_tokens=False)
    if tokens[:len(prefix)] != prefix or len(tokens) <= len(prefix):
        raise ValueError(f"Qwen template prefix mismatch for {example_id}")
    if len(tokens) > MAX_TRAIN_TOKENS or tokens[-1] != tokenizer.eos_token_id:
        raise ValueError(f"Training target length or EOS mismatch for {example_id}")
    return tokens, [-100] * len(prefix) + tokens[len(prefix):]


def batch_examples(torch, examples, pad):
    width = max(len(tokens) for tokens, _ in examples)
    ids, labels, masks = [], [], []
    for tokens, target in examples:
        padding = width - len(tokens)
        ids.append(tokens + [pad] * padding)
        labels.append(target + [-100] * padding)
        masks.append([1] * len(tokens) + [0] * padding)
    return {
        "input_ids": torch.tensor(ids, device="cuda"),
        "labels": torch.tensor(labels, device="cuda"),
        "attention_mask": torch.tensor(masks, device="cuda"),
    }


def train(args):
    import peft
    import torch
    import transformers
    from training.corpus.verify import main as verify_corpus

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported(including_emulation=False):
        raise RuntimeError("Training requires a CUDA GPU with native BF16 support.")
    if not 1 <= args.steps <= 256:
        raise ValueError("Choose between 1 and 256 optimizer updates.")
    if not args.train_file.is_file() or args.train_file.is_symlink():
        raise ValueError("Training requires a regular local corpus file.")
    if verify_corpus([str(args.train_file.parent)]) != 0:
        raise RuntimeError("The training directory failed Whetstone corpus privacy verification.")
    cases = read_cases(args.train_file)
    if len(cases) < 2:
        raise ValueError("At least two training cases are required.")

    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    args.out.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    torch.cuda.reset_peak_memory_stats()
    model, tokenizer = load_model(args.base, "cuda", torch.bfloat16)
    model = peft.get_peft_model(model, peft.LoraConfig(
        task_type="CAUSAL_LM", r=8, lora_alpha=16, lora_dropout=0.0,
        target_modules=["q_proj", "v_proj"],
    ))
    model.train()
    trainable = [param for param in model.parameters() if param.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=3e-4)
    encoded = [encode_example(tokenizer, case) for case in cases]
    steps = []
    while len(steps) < args.steps:
        rng.shuffle(encoded)
        for start in range(0, len(encoded), 2):
            batch = batch_examples(torch, encoded[start:start + 2], tokenizer.pad_token_id)
            optimizer.zero_grad(set_to_none=True)
            loss = model(**batch, use_cache=False).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable, 1.0, error_if_nonfinite=True)
            optimizer.step()
            steps.append(loss.detach().item())
            if len(steps) == 1 or len(steps) % 20 == 0 or len(steps) == args.steps:
                print(f"Step {len(steps)}/{args.steps}, loss {steps[-1]:.4f}", flush=True)
            if len(steps) == args.steps:
                break
    # Record the canonical base ID instead of a machine-specific snapshot path.
    model.peft_config["default"].base_model_name_or_path = MODEL_ID
    model.peft_config["default"].revision = REVISION
    model.save_pretrained(
        args.out / "adapter", safe_serialization=True, save_embedding_layers=False,
    )
    write_report(args.out / "training.json", {
        "base": MODEL_ID, "revision": REVISION, "seed": args.seed, "steps": steps,
        "examples": len(cases), "train_sha256": sha256(args.train_file),
        "trainable_parameters": sum(param.numel() for param in trainable),
        "total_parameters": sum(param.numel() for param in model.parameters()),
        "rank": 8, "alpha": 16, "batch_size": 2, "learning_rate": 3e-4,
        "device": torch.cuda.get_device_name(), "os": platform.platform(),
        "torch": torch.__version__, "transformers": transformers.__version__,
        "peft": peft.__version__, "precision": "BF16 base / FP32 LoRA",
        "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 1),
        "peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 1),
        "seconds": round(time.perf_counter() - started, 1),
    })


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
        output.write("\n")


def hf_predict(model, tokenizer, device):
    import torch

    model.eval()

    @torch.inference_mode()
    def predict(chat):
        inputs = tokenizer.apply_chat_template(
            chat, tokenize=True, add_generation_prompt=True,
            return_dict=True, return_tensors="pt",
        ).to(device)
        generated = model.generate(
            **inputs, max_new_tokens=NEW_TOKENS, do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
        )
        return tokenizer.decode(generated[0, inputs.input_ids.shape[-1]:], skip_special_tokens=True)

    return predict


def evaluate(args):
    cases = evaluated_cases(args.eval_file)
    report = {
        "os": platform.platform(), "eval_sha256": sha256(args.eval_file),
        "max_new_tokens": NEW_TOKENS,
    }
    if args.server:
        report["gguf_sha256"] = sha256(args.gguf)
        report["llama_server_sha256"] = sha256(args.server)
        report["gguf"] = evaluate_gguf(args, cases)
    else:
        import torch
        from peft import PeftModel

        report.update(base=MODEL_ID, revision=REVISION, precision="BF16")
        model, tokenizer = load_model(args.base, "cuda", torch.bfloat16)
        report["baseline"] = score(cases, hf_predict(model, tokenizer, "cuda"))
        if args.adapter:
            report["adapter_sha256"] = sha256(args.adapter / "adapter_model.safetensors")
            adapted = PeftModel.from_pretrained(model, args.adapter, is_trainable=False)
            report["lora"] = score(cases, hf_predict(adapted, tokenizer, "cuda"))
            pairs = zip(report["baseline"]["cases"], report["lora"]["cases"], strict=True)
            transitions = [(base["correct"], lora["correct"]) for base, lora in pairs]
            report["paired"] = {
                "fixed": transitions.count((False, True)),
                "regressed": transitions.count((True, False)),
                "both_correct": transitions.count((True, True)),
                "both_wrong": transitions.count((False, False)),
            }
    write_report(args.out, report)
    for name in ("baseline", "lora", "gguf"):
        if name in report:
            result = report[name]
            print(f"{name}: {result['correct']}/{result['total']} ({result['invalid']} invalid)")


def llama_predict(port, chat):
    return llama_completion(port, chat)[0]


def llama_completion(port, chat, *, cache_prompt=None, grammar=None):
    parameters = {"messages": chat, "temperature": 0, "max_tokens": NEW_TOKENS, "stream": False}
    if cache_prompt is not None:
        parameters["cache_prompt"] = cache_prompt
    if grammar is not None:
        parameters["grammar"] = grammar
    request = Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(parameters).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with LOOPBACK.open(request, timeout=60) as response:
        payload = json.load(response)
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("llama-server returned no chat completion message.") from exc
    if not isinstance(content, str):
        raise RuntimeError("llama-server returned non-text chat completion content.")
    return content, payload.get("timings", {})


def evaluate_gguf(args, cases):
    with gguf_predictor(args.server, args.gguf, args.out.with_suffix(".server.log")) as predict:
        return score(cases, predict)


@contextmanager
def gguf_predictor(server_path, model_path, log, *, inspect=None):
    with gguf_server(server_path, model_path, log) as (port, _):
        if inspect is not None:
            inspect(port)
        yield lambda chat: llama_predict(port, chat)


@contextmanager
def gguf_server(server_path, model_path, log, *, gpu_layers=0):
    """Run one loopback model, with CPU inference by default."""
    with socket.socket() as local:
        local.bind(("127.0.0.1", 0))
        port = local.getsockname()[1]
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(server_path.resolve()), "-m", str(model_path.resolve()), "--host", "127.0.0.1",
        "--port", str(port), "-ngl", str(gpu_layers), "-c", "512", "-np", "1", "-t", "2",
        "--jinja", "--no-webui",
    ]
    with log.open("xb") as output:
        server = subprocess.Popen(
            command, stdout=output, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and server.poll() is None:
                try:
                    with LOOPBACK.open(f"http://127.0.0.1:{port}/health", timeout=2) as response:
                        ready = json.load(response)["status"] == "ok"
                except URLError:
                    time.sleep(0.3)
                    continue
                if ready:
                    yield port, server
                    return
            raise RuntimeError(f"llama-server failed to become ready. See {log}.")
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def merge(args):
    import torch
    from peft import PeftModel

    args.out.mkdir(parents=True, exist_ok=False)
    model, tokenizer = load_model(args.base, "cpu", torch.float32)
    adapted = PeftModel.from_pretrained(model, args.adapter, is_trainable=False)
    merged = adapted.merge_and_unload(safe_merge=True).to(dtype=torch.float16)
    merged.save_pretrained(args.out, safe_serialization=True)
    tokenizer.save_pretrained(args.out)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("--out", type=Path, required=True)
    fit = commands.add_parser("train")
    fit.add_argument("--base", type=Path)
    fit.add_argument("--train-file", type=Path, required=True)
    fit.add_argument("--out", type=Path, required=True)
    fit.add_argument("--steps", type=int, default=100)
    fit.add_argument("--seed", type=int, default=2026)
    test = commands.add_parser("evaluate")
    test.add_argument("--base", type=Path)
    test.add_argument("--adapter", type=Path)
    test.add_argument("--server", type=Path, help="Path to the Windows llama-server executable.")
    test.add_argument("--gguf", type=Path, help="Evaluate this local GGUF on CPU with llama-server.")
    test.add_argument("--eval-file", type=Path, required=True)
    test.add_argument("--out", type=Path, required=True)
    export = commands.add_parser("merge")
    export.add_argument("--base", type=Path)
    export.add_argument("--adapter", type=Path, required=True)
    export.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.command == "prepare":
        train_cases, holdout = build_dataset(args.out)
        print(f"{len(train_cases)} training examples and {len(holdout)} held-out examples")
    elif args.command == "evaluate":
        if bool(args.server) != bool(args.gguf) or (args.server and (args.base or args.adapter)):
            test.error("--server and --gguf are required together and exclude --base and --adapter")
        evaluate(args)
    else:
        {"train": train, "merge": merge}[args.command](args)


if __name__ == "__main__":
    main()
