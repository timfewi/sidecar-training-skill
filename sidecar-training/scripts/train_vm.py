"""Train or compare an offline text LoRA in a private CPU microVM."""

import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

import microvm


def launch(args, job, **shares):
    # The trainer never mounts the original snapshot or its held-out answers.
    splits = ("train", "valid") if args.action == "train" else ("test",)
    with tempfile.TemporaryDirectory() as temp:
        for split in splits:
            source = args.data / f"{split}.jsonl"
            shutil.copyfile(source, Path(temp) / source.name)
        return microvm.run(job, model=args.model, data=Path(temp), **shares)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("train", "compare"))
    for name in ("model", "data", "adapter"):
        cli.add_argument("--" + name, type=Path, required=True)
    duration = cli.add_mutually_exclusive_group()
    duration.add_argument("--epochs", type=int, choices=(1, 2, 3), default=1)
    duration.add_argument("--steps", type=int)
    args = cli.parse_args()
    if args.steps is not None and args.steps < 1:
        cli.error("Use positive steps")
    if not (args.data / "manifest.json").is_file():
        cli.error("Provide an exported snapshot")
    job = {"action": args.action, "epochs": args.epochs, "steps": args.steps}
    os.umask(0o077)
    if args.action == "train":
        args.adapter.parent.mkdir(parents=True, exist_ok=True)
        if args.adapter.exists() or args.adapter.is_symlink():
            cli.error("Choose a new adapter path")
        with tempfile.TemporaryDirectory(dir=args.adapter.parent) as temp:
            output = Path(temp) / "adapter"
            output.mkdir()
            result = launch(args, job, output=output)
            for name in ("adapter_config.json", "adapter_model.safetensors"):
                if not (output / name).is_file():
                    raise RuntimeError("Missing trained adapter")
            output.rename(args.adapter)
    else:
        result = launch(args, job, adapter=args.adapter)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
