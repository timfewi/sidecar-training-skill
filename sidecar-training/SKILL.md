---
name: sidecar-training
description: Turn approved everyday coding tasks into a private training dataset and batch-train a small local LoRA adapter. Use when asked to capture, score, or train on a completed coding task, or to fine-tune a local model alongside daily work.
disable-model-invocation: true
compatibility: Python 3.10+ for collection. Training recipes for Apple Silicon (MLX) or Linux (CUDA or slow CPU smoke run).
---

# Sidecar Training

Collect during normal coding; train only on request, in a separate local process. No background logging, telemetry changes, or extra model calls during coding. For a first use, suggest one narrow workflow, such as `test-diagnosis` or `small-refactors`.

## Commands the operator can ask for

- **`capture <workflow>`** — Draft one example from the current completed task. Show the exact safe draft and ask for approval. `approve` saves that draft only; `skip` discards it. No pending queue, raw log import, or filesystem sweep. Ask before using code whose training rights or project permission are unclear.
- **`status <workflow>`** — Show local counts by split and score, no prompt or response text.
- **`export <workflow> <version>`** — Write an immutable-by-convention JSONL snapshot. It needs one approved example in each split. A 1/1/1 split only tests the pipeline. Aim for 20–50 good training examples and enough independent validation/test groups to make a useful comparison.
- **`train <workflow> <version>`** — Choose the local trainer with the operator, agree on the model, step limit and timing, then follow [local training](references/training.md). Do not install dependencies, download weights, schedule jobs or start compute without permission. Never replace the coding model automatically.

## Decide what to keep

1. **Gate:** Only approved material for regular engineering tasks such as refactors, tests, documentation or error diagnosis. Do not copy secrets, customer or personal data, exploit development, raw session logs, tool traces, or unnecessary code. A known-secret check is a backup, not a redactor. If you cannot make the example both safe and useful, skip it. The coding agent's normal transcript behavior is unchanged.
2. **Draft:** Use `group` (a short slug shared by related tasks, e.g. one issue, branch or session), `prompt` (task and minimum pre-solution context), `answer` (the actually accepted patch or final answer), `score`, and short `evidence`. Prefer the user's corrected result over the initial model output. Use `verified` only when relevant checks actually passed, otherwise `reviewed` if the result was explicitly reviewed and accepted. Don't infer acceptance from the model's confidence. No answer or later tool output in the prompt.
3. **Split:** For new groups, use `split: train` unless the operator reserves them as `valid` or `test`; omit `split` to inherit an existing group's assignment. Keep related tasks and near-duplicates together. Reserve genuinely fresh groups for testing and keep those groups frozen across runs. Don't tune on the test set.
4. **Save only after approval:** Run the bundled helper with one JSON object on stdin. Never put its content in shell arguments, the repo, Grafana, or a new hosted model call. If your runner cannot pipe stdin, use a temporary private file and remove it immediately. Print only the example ID, split and score.

Resolve the script paths relative to this `SKILL.md`. For standalone CLI usage, run `python3 scripts/dataset.py --help` from the skill directory. For more automation, first collect evidence that the manual workflow helps. An optional local shadow model must see only the pre-solution prompt and must not edit files or run tools. This version does not implement a socket, shadow inference, a model-based Scorer, or unattended capture.
