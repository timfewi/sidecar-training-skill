# Local LoRA training

Export your workflow first. Three examples (one per split) can test the pipeline, not the model. For a useful comparison use real, independent held-out task groups. Train in a separate terminal when you can spare the compute; stop the job if it makes normal work slower. No schedules, uploads or deployment are set up here.

## Linux microVM

For Qwen3.5 use the [pinned CPU training and benchmark recipe](microvm.md).
The separate host recipes below retain the previous Qwen2.5 workflow.

## One-time setup

From the `sidecar-training` directory, set local paths. Replace the dataset path with the `path` returned by `export`, and use a new adapter path for each run. These examples use [Qwen2.5-Coder-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct) to keep the first run small. Record the model revision, snapshot, trainer versions and settings before comparing runs.

```sh
umask 077
ROOT="$HOME/.local/share/sidecar-training"
DATA="$ROOT/exports/test-diagnosis/v1"
MODEL="$ROOT/models/qwen2.5-coder-0.5b-instruct"
ADAPTER="$ROOT/adapters/test-diagnosis/v1-smoke"
python3 -m venv "$ROOT/trainer-venv"
. "$ROOT/trainer-venv/bin/activate"
python -m pip install huggingface_hub
hf download Qwen/Qwen2.5-Coder-0.5B-Instruct --local-dir "$MODEL"
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
```

Only package installation and the model download need network access. No step sends the dataset to a hosted trainer. If you reuse the terminal for a new download, unset the offline flags first.

## Apple Silicon (MLX)

```sh
python -m pip install 'mlx-lm[train]'
```

Run training only if `ADAPTER` does not yet exist:

```sh
test ! -e "$ADAPTER" && mlx_lm.lora --model "$MODEL" --data "$DATA" \
  --train --mask-prompt --batch-size 1 --num-layers 4 --iters 10 \
  --val-batches 1 --max-seq-length 1024 --adapter-path "$ADAPTER"
```

When you are ready for a final comparison, evaluate both on the same test split:

```sh
mlx_lm.lora --model "$MODEL" --data "$DATA" --test --mask-prompt \
  --batch-size 1 --test-batches -1 --max-seq-length 1024 --adapter-path ''
mlx_lm.lora --model "$MODEL" --data "$DATA" --test --mask-prompt \
  --batch-size 1 --test-batches -1 --max-seq-length 1024 --adapter-path "$ADAPTER"
```

Keep prompts + answers well below the sequence limit. Review MLX warnings about sample length before trusting the scores. For real runs use more validation examples and increase `--val-batches` accordingly.

## Linux (CUDA or CPU)

Install PyTorch for your platform using the [PyTorch selector](https://pytorch.org/get-started/locally/) if you need a specific CUDA or CPU wheel. Then install the rest:

```sh
python -m pip install 'trl==0.24.0' 'transformers>=4.56.1,<5' 'peft>=0.17,<1'
python scripts/train_local.py train --model "$MODEL" --data "$DATA" --adapter "$ADAPTER" --steps 10
```

The script uses one device. It uses CUDA if detected and otherwise uses CPU, which can be slow; add `--cpu` to force a CPU run. It refuses to overwrite an existing adapter directory. It uses the two-message export as a conversational prompt–completion dataset and computes loss only on the completion. For a final comparison:

```sh
python scripts/train_local.py compare --model "$MODEL" --data "$DATA" --adapter "$ADAPTER"
```

## Decide whether to use the adapter

Loss or perplexity can catch an obvious regression, but does not tell you if a generated patch works. On a fixed set of later tasks, give both models the same original prompt and compare whether the results pass the relevant tests and how much review they need. Do not run suggested code automatically. Leave the base model in place unless the adapter improves the intended workflow. Use validation, not repeated test-set checks, to choose settings.

Upstream references checked 2026-12-06: [MLX LoRA guide](https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/LORA.md), [MLX evaluation implementation](https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/lora.py), [TRL 0.24 SFT guide](https://huggingface.co/docs/trl/v0.24.0/sft_trainer) and [TRL 0.24 SFT config](https://github.com/huggingface/trl/blob/v0.24.0/trl/trainer/sft_config.py).
