# Python bugfixes in a microVM

Start with the [repository setup](../../README.md#local-python-assistant-in-a-microvm).
Run from the checkout root in the same shell with `umask 077`. Use a private,
non-synced location for all JSON and weights. Keep the checkout and its
`flake.lock` together. The skill folder alone supports the original collector.

## Shadow a task

Use only material you can share with both assistants. Before editing, give
Codex and the local model the same task. Start shadow in a second terminal
or as a background job. Never supply the eventual answer or hidden tests.

```sh
WORK=$(mktemp -d "$ROOT/run.XXXXXX")
echo '{"prompt":"Return only Python source for def negate(x: int) -> int. Fix the current body return x."}' > "$WORK/task.json"
just start shadow --model "$MODEL" < "$WORK/task.json" > "$WORK/shadow.json" &
pid=$!
# Work on the task independently, then collect the result.
wait "$pid"
cat "$WORK/shadow.json"
```

Repeat `--context` for explicitly selected pre-edit files such as
`.tabula/ENTRY.md`, `AGENTS.md`, a Python module, existing tests or README.
The assistant includes the paragraph with most matching words per file
(up to 800 characters). Check paths and content first. The resulting
`prompt` includes those excerpts and will be retained if you approve capture.
For another project, invoke the absolute path to `scripts/assistant.py`
from that project's root. Avoid unrelated data and private identifiers.
The credential filter only catches a few common formats.

Use `--tier simple` for the default model, `--tier medium --large-model DIR`
for a larger compatible local checkpoint or `--tier complex` for a Codex
handoff. Optional `--tier auto` uses keywords in the original task. It
routes architecture work to Codex and refactoring, migrations and
integration work to the larger model when provided, otherwise to Codex.
Other tasks use the default model. Handoff prints a recommendation and sends
nothing. Use a matching adapter directory per base model.

## Review and capture

For a single-file Python fix, add `tests` to the shadow JSON. Tests must
import `solution` and use standard-library unittest. Optionally add the
final accepted source as `answer`. This synthetic example adds a reference
solution to the previous task.

```sh
jq '. + {
  group:"negation", split:"train",
  answer:"def negate(x: int) -> int:\n    return -x",
  tests:"import unittest, solution\nclass Test(unittest.TestCase):\n    def test_sign(self):\n        self.assertEqual(solution.negate(4), -4)"
}' "$WORK/shadow.json" > "$WORK/review.json"
cat "$WORK/review.json"
```

Inspect the exact code and tests before permitting execution. A regression
test should fail on the original bug. A missing, skipped or failing test
fails the test gate. Only code in `shadow` and `answer` is evaluated.

```sh
just start review --approve-run < "$WORK/review.json"
```

A failing local answer with a passing final answer is a candidate. Add a
short `failure` slug such as `optional-type` for a more specific label.
For an operator correction include both `initial` (the first wrong proposal)
and `correction` (feedback). Review this entire record again. Use the
following command only if the final solution and local retention of all
fields are approved. It reruns checks and refuses a failing final answer.

```sh
just start review --approve-run --accept --workflow python-fix < "$WORK/review.json"
python3 -B sidecar-training/scripts/dataset.py --workflow python-fix status
```

Status shows counts of accepted training reviews, unchanged local answers
and failures by label. The denominator excludes unrecorded work. Keep
related prompts in the same group. Reserve independent `valid` and `test`
groups before training. Require reviewed tests on every benchmark task.
Never reuse held-out tasks for training, including across workflows.

## Train and evaluate

Use a fresh version and adapter path. A 1/1/1 split only exercises the
pipeline. Try 20–50 curated training examples for a pilot and aim for
200 training examples, 30 validation examples and 50 independent test tasks.
No quality targets are assumed.

```sh
python3 -B sidecar-training/scripts/dataset.py --workflow python-fix export v1
DATA="$ROOT/exports/python-fix/v1"
ADAPTER="$ROOT/adapters/v1/shared"
python3 -B sidecar-training/scripts/train_vm.py train --model "$MODEL" --data "$DATA" --adapter "$ADAPTER" --epochs 1
python3 -B sidecar-training/scripts/train_vm.py compare --model "$MODEL" --data "$DATA" --adapter "$ADAPTER"
just start predict --model "$MODEL" --data "$DATA" --adapter "$ADAPTER" > "$WORK/predictions.json"
jq . "$DATA/benchmark.jsonl" "$WORK/predictions.json"
```

Review all predictions and tests before approving execution.

```sh
just start benchmark --data "$DATA" --approve-run < "$WORK/predictions.json"
```

Only the test prompts reach generation. The report lists results per ID
and fractions of tasks passing compilation, tests, Ruff, BasedPyright,
both static checks (`rules`) and all checks (`solved`). It weights tasks
equally. Use independent groups and adequate tests. These checks do not
prove semantic correctness. Preserve the predictions with the snapshot.
The digest detects snapshot mismatches, and assumes trusted input files.

Train specialists by exporting a separate workflow per specialty and
choosing the corresponding output directory under `$ROOT/adapters/v1`.
Use `python-fix`, `nixos`, `debugging`, `unit-tests`, `refactoring` or
`code-review`. The original collector supports non-Python tasks. Compare
against a shared adapter trained on the same combined training material.
Add `--adapters "$ROOT/adapters/v1"` to shadow for keyword routing with
fallback to `shared`. Override via `--route`. Adding the same directory
to predict includes a third, routed result and requires every selected
specialist. The executable benchmark covers Python only.

## Runtime details

- The Linux CPU guest uses the pinned [Qwen checkpoint](https://huggingface.co/Qwen/Qwen3.5-0.8B/tree/2fc06364715b967f1860aea9cf38778875588b17)
  (retrieved 2026-12-11), Transformers, PyTorch and PEFT from the Nix lock.
  Generation is greedy with thinking disabled and up to 512 new tokens.
  Training uses completion-only loss, rank 8, alpha 16, AdamW at 0.0001,
  batch size one and 2,048 tokens including the template. Choose one to
  three epochs or use `--steps 1` for a smoke run. The separate
  `preferences.jsonl` contains corrected training pairs only. SFT ignores it.
- Model VMs use four virtual CPUs and 12 GiB RAM. They mount a SquashFS runtime image,
  model and required JSONL splits or adapter read-only. Only a new adapter
  output directory is writable during training. Use trusted local models.
  A model invocation times out after one hour. No guest has a network card.
- Each checked source starts a fresh two-CPU, 2 GiB VM without host shares.
  Inputs travel in a temporary initramfs outside the Nix store. Checks run
  as an unprivileged user with a 20-second limit each. The VM has a
  100-second timeout. There is no host execution fallback.
