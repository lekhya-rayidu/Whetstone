"""Stage and run a standalone Windows lab bundle using the existing artifacts."""

import argparse
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from training_torch.windows_dashboard import IMPROVED_HASH
from training_torch.windows_demo import ARTIFACTS, verify_file
from training_torch.windows_qwen import sha256


SOURCE_FILES = (
    "training_torch/__init__.py", "training_torch/windows_assessment.py",
    "training_torch/windows_boolean.py", "training_torch/windows_dashboard.py",
    "training_torch/windows_demo.py", "training_torch/windows_guest_research.py",
    "training_torch/windows_lab.py", "training_torch/windows_os_cve.py",
    "training_torch/windows_qwen.py", "training_torch/windows_reasoning_eval.py",
    "training_torch/windows_research_eval.py", "whetstone/__init__.py",
    "whetstone/actions.py", "whetstone/verbs.py", "whetstone/version.py",
    "whetstone/adapters/__init__.py", "whetstone/adapters/base.py", "whetstone/adapters/windows.py",
    "whetstone/gate/__init__.py", "whetstone/gate/audit.py", "whetstone/gate/engagement.py",
    "whetstone/gate/policy.py", "windows/Run-WindowsResearchGuest.cmd",
)
LICENSE_FILES = ("LLAMA-CPP-LICENSE.txt", "WHETSTONE-LICENSE.txt")


def bundle_path(relative):
    return Path(relative).name if relative.endswith(".cmd") else relative


def prepare(args):
    repo = Path(__file__).resolve().parents[1]
    for name, digest in ARTIFACTS.items():
        verify_file(args.bundle / name, digest)
    verify_file(args.improved, IMPROVED_HASH)
    args.out.mkdir(parents=True, exist_ok=False)
    for relative in SOURCE_FILES:
        source = repo / relative
        target = args.out / bundle_path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    shutil.copytree(args.bundle / "llama", args.out / "llama")
    for filename in ("qwen-pretrained-q8_0.gguf", "windows-qwen-q8_0.gguf", *LICENSE_FILES):
        shutil.copyfile(args.bundle / filename, args.out / filename)
    shutil.copyfile(args.improved, args.out / "reasoning-q8_0.gguf")
    files = sorted(path for path in args.out.rglob("*") if path.is_file())
    manifest = "".join(f"{sha256(path)}  {path.relative_to(args.out).as_posix()}\n" for path in files)
    (args.out / "SHA256SUMS.txt").write_text(manifest, encoding="ascii")
    print(f"Prepared {len(files)} verified-input files at {args.out}")


def verify_bundle(bundle):
    bundle = bundle.resolve()
    manifest = (bundle / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
    entries = {}
    canonical = set()
    for line in manifest:
        digest, separator, relative = line.partition("  ")
        path = (bundle / relative).resolve()
        if (not separator or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or not path.is_relative_to(bundle) or path == bundle
                or relative != path.relative_to(bundle).as_posix() or relative.casefold() in canonical):
            raise ValueError("The bundle has an invalid or duplicate manifest entry.")
        entries[relative] = digest
        canonical.add(relative.casefold())
    required = {*map(bundle_path, SOURCE_FILES), *ARTIFACTS, *LICENSE_FILES, "reasoning-q8_0.gguf"}
    required.update(path.relative_to(bundle).as_posix() for path in (bundle / "llama").rglob("*")
                    if path.is_file())
    missing = required.difference(entries)
    if missing:
        raise ValueError(f"The manifest does not list these required files: {', '.join(sorted(missing))}")
    for relative, digest in entries.items():
        verify_file(bundle / relative, digest)
    return len(entries)


def run(args):
    bundle = Path.cwd().resolve()
    count = verify_bundle(bundle)
    print(f"Verified {count} files in the Windows research bundle", flush=True)
    if platform.system() != "Windows":
        raise ValueError("The bundled collection and runtime require Windows.")
    args.out.mkdir(parents=True, exist_ok=False)
    model = bundle / "reasoning-q8_0.gguf"
    subprocess.run([
        sys.executable, "-B", "-m", "training_torch.windows_lab", "--bundle", str(bundle),
        "--reasoning-model", str(model), "--reasoning-sha256", IMPROVED_HASH, "--reasoning-prompt", "direct",
        "--out", str((args.out / "assessment.json").resolve()),
        *(["--fixture-only"] if args.fixture_only else []),
    ], check=True)
    if not args.assessment_only:
        subprocess.run([
            sys.executable, "-B", "-m", "training_torch.windows_research_eval", "--bundle", str(bundle),
            "--improved", str(model), "--out", str((args.out / "evaluation").resolve()),
        ], check=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(required=True)
    stage = commands.add_parser("prepare")
    stage.add_argument("--bundle", type=Path, required=True)
    stage.add_argument("--improved", type=Path, required=True)
    stage.add_argument("--out", type=Path, required=True)
    stage.set_defaults(task=prepare)
    guest = commands.add_parser("run")
    guest.add_argument("--out", type=Path, required=True)
    guest.add_argument("--fixture-only", action="store_true")
    guest.add_argument("--assessment-only", action="store_true")
    guest.set_defaults(task=run)
    args = cli.parse_args()
    try:
        args.task(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        cli.exit(1, f"Windows research bundle incomplete: {exc}\n")


if __name__ == "__main__":
    main()
