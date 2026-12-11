"""Offline text generation and completion-only LoRA inside the model VM."""

import json
import math
import os
from pathlib import Path

os.environ.update(
    USER="sidecar",
    NO_COLOR="1",
    HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    HF_HUB_DISABLE_PROGRESS_BARS="1",
    TOKENIZERS_PARALLELISM="false",
)
import torch  # pyright: ignore[reportMissingImports]
from peft import LoraConfig, PeftModel, get_peft_model  # pyright: ignore[reportMissingImports]
from transformers import AutoModelForCausalLM, AutoTokenizer  # pyright: ignore[reportMissingImports]

torch.manual_seed(42)
torch.set_num_threads(4)
job = json.loads(Path("/request").read_text())
tokenizer = AutoTokenizer.from_pretrained("/model", local_files_only=True)
base, info = AutoModelForCausalLM.from_pretrained(
    "/model",
    local_files_only=True,
    use_safetensors=True,
    # Avoid concurrent memory-mapped page faults over the read-only 9p share.
    disable_mmap=True,
    dtype=torch.float32,
    output_loading_info=True,
)
if info["missing_keys"] or info["mismatched_keys"]:
    raise ValueError("Incomplete language model")
limit = job.get("max_tokens", 2048)


def prefix(prompt):
    text = tokenizer.apply_chat_template(
        [{"role": "user", "content": prompt}],
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False,
    )
    return tokenizer.encode(text, add_special_tokens=False)


def examples(split):
    rows = []
    for line in Path(f"/data/{split}.jsonl").read_text().splitlines():
        user, assistant = json.loads(line)["messages"]
        tokens = prefix(user["content"])
        target = tokenizer.encode(assistant["content"], add_special_tokens=False) + [
            tokenizer.eos_token_id
        ]
        if len(tokens) + len(target) > limit:
            raise ValueError(f"{split} row {len(rows) + 1} exceeds context")
        rows.append((torch.tensor([tokens + target]), torch.tensor([target])))
    if not rows:
        raise ValueError("Empty split")
    return rows


def loss(model, row):
    inputs, target = row
    count = target.size(1)
    logits = model(input_ids=inputs, use_cache=False, logits_to_keep=count + 1).logits
    return torch.nn.functional.cross_entropy(logits[0, :-1], target[0])


@torch.no_grad()
def evaluate(model, rows):
    model.eval()
    return sum(loss(model, r).item() for r in rows) / len(rows)


def train():
    rows = examples("train")
    valid = examples("valid")
    targets = ["q_proj", "v_proj"]
    if base.config.model_type.startswith("qwen3_5"):
        targets.append("in_proj_qkv")
    names = {
        name.split(".")[-1]
        for name, module in base.named_modules()
        if isinstance(module, torch.nn.Linear)
    }
    if not names.issuperset(targets):
        raise ValueError("Unsupported attention projections")
    model = get_peft_model(
        base,
        LoraConfig(task_type="CAUSAL_LM", r=8, lora_alpha=16, target_modules=targets),
    )
    model.train()
    optimizer = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad), lr=1e-4
    )
    steps = job.get("steps") or len(rows) * job["epochs"]
    for i in range(steps):
        optimizer.zero_grad()
        value = loss(model, rows[i % len(rows)])
        if not math.isfinite(value.item()):
            raise ValueError("Non-finite training loss")
        value.backward()
        optimizer.step()
    validation = evaluate(model, valid)
    if not math.isfinite(validation):
        raise ValueError("Non-finite validation loss")
    model.save_pretrained("/output", safe_serialization=True)
    return {"steps": steps, "validation_loss": validation, "targets": targets}


@torch.no_grad()
def generate(model, prompt):
    tokens = prefix(prompt)
    if len(tokens) >= limit:
        raise ValueError("Prompt exceeds context")
    inputs = torch.tensor([tokens])
    output = model.generate(
        input_ids=inputs,
        attention_mask=torch.ones_like(inputs),
        max_new_tokens=min(512, limit - len(tokens)),
        do_sample=False,
        pad_token_id=tokenizer.eos_token_id,
    )
    return tokenizer.decode(output[0, len(tokens) :], skip_special_tokens=True).strip()


def main():
    if job["action"] == "train":
        return train()
    if job["action"] == "compare":
        rows = examples("test")
        original = evaluate(base, rows)
        return {
            "test_examples": len(rows),
            "base_test_loss": original,
            "adapter_test_loss": evaluate(
                PeftModel.from_pretrained(base, "/adapter"), rows
            ),
        }
    model = (
        PeftModel.from_pretrained(base, "/adapter")
        if Path("/adapter").exists()
        else base
    )
    model.eval()
    return [generate(model, p) for p in job["prompts"]]


print("SIDECAR " + json.dumps(main(), allow_nan=False), flush=True)
