#!/usr/bin/env python3
import argparse
import json
import os
from pathlib import Path


def load_examples(path, tokenizer, max_tokens):
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            messages = json.loads(line)["messages"]
            length = len(tokenizer.apply_chat_template(messages, tokenize=True))
            if length > max_tokens:
                raise ValueError(
                    f"{path.name} line {number}: {length} tokens, limit {max_tokens}."
                )
            yield {"prompt": messages[:1], "completion": messages[1:]}


def main():
    cli = argparse.ArgumentParser(
        description="Train or compare an offline TRL LoRA adapter."
    )
    cli.add_argument("action", choices=("train", "compare"))
    cli.add_argument(
        "--model",
        type=Path,
        required=True,
        help="An already downloaded model directory.",
    )
    cli.add_argument(
        "--data", type=Path, required=True, help="A dataset snapshot from dataset.py."
    )
    cli.add_argument("--adapter", type=Path, required=True)
    cli.add_argument("--steps", type=int, default=10)
    cli.add_argument("--max-tokens", type=int, default=1024)
    cli.add_argument(
        "--cpu", action="store_true", help="Use CPU even if a GPU is available."
    )
    args = cli.parse_args()
    if not args.model.is_dir() or not (args.data / "manifest.json").is_file():
        cli.error(
            "Provide a downloaded model directory and an exported dataset snapshot."
        )
    if args.steps < 1 or args.max_tokens < 1:
        cli.error("Steps and max tokens must be positive.")
    if args.action == "train" and args.adapter.exists():
        cli.error("Choose a new adapter path; an existing run is never overwritten.")
    if (
        args.action == "compare"
        and not (args.adapter / "adapter_config.json").is_file()
    ):
        cli.error(
            "The adapter path must contain trained weights and adapter_config.json."
        )

    os.umask(0o077)
    os.environ.update(
        HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1"
    )
    import torch  # pyright: ignore[reportMissingImports]
    from datasets import Dataset  # pyright: ignore[reportMissingImports]
    from peft import LoraConfig  # pyright: ignore[reportMissingImports]
    from transformers import AutoModelForCausalLM, AutoTokenizer  # pyright: ignore[reportMissingImports]
    from trl import SFTConfig, SFTTrainer  # pyright: ignore[reportMissingImports]

    tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    train = args.action == "train"
    split = "valid" if train else "test"
    eval_data = Dataset.from_list(
        list(load_examples(args.data / f"{split}.jsonl", tokenizer, args.max_tokens))
    )
    train_data = (
        Dataset.from_list(
            list(load_examples(args.data / "train.jsonl", tokenizer, args.max_tokens))
        )
        if train
        else None
    )
    if train:
        args.adapter.mkdir(parents=True, mode=0o700)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, local_files_only=True, use_safetensors=True
    )
    config = SFTConfig(
        output_dir=str(args.adapter),
        report_to="none",
        use_cpu=args.cpu or not torch.cuda.is_available(),
        bf16=False,
        fp16=False,
        completion_only_loss=True,
        max_length=None,
        gradient_checkpointing=False,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        max_steps=args.steps,
        eval_strategy="steps" if train else "no",
        eval_steps=min(10, args.steps),
        save_strategy="no",
        seed=42,
        learning_rate=1e-4,
    )
    lora = (
        LoraConfig(
            task_type="CAUSAL_LM",
            r=8,
            lora_alpha=16,
            target_modules=["q_proj", "v_proj"],
        )
        if train
        else None
    )
    trainer = SFTTrainer(
        model=model,
        args=config,
        processing_class=tokenizer,
        train_dataset=train_data,
        eval_dataset=eval_data,
        peft_config=lora,
    )
    if train:
        trainer.train()
        trainer.save_model(args.adapter)
        return
    base = trainer.evaluate()["eval_loss"]
    model.load_adapter(str(args.adapter), local_files_only=True)
    tuned = trainer.evaluate()["eval_loss"]
    print(
        json.dumps(
            {
                "test_examples": len(eval_data),
                "base_test_loss": base,
                "adapter_test_loss": tuned,
            }
        )
    )


if __name__ == "__main__":
    main()
