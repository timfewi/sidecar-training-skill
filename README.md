# Sidecar Training

Sidecar Training turns completed coding tasks into examples for fine-tuning a local model. You review each prompt and answer before it is saved. Related examples stay together when you split the dataset for training, validation, and testing. When you choose to train, a separate local process learns a small set of extra model weights (a LoRA adapter) without changing the original model. The skill does not read your session history or collect examples in the background.

## Prime Agent

Clone the repository and copy the skill folder into your personal skills directory:

```sh
git clone https://github.com/timfewi/sidecar-training-skill.git
mkdir -p ~/.prime/agent/skills
cp -R sidecar-training-skill/sidecar-training ~/.prime/agent/skills/
```

For a project-local installation, copy the folder into `.prime/agent/skills/` in that project. Run `/reload` in Prime Agent, then invoke the skill manually. After finishing a task:

```text
/skill:sidecar-training capture test-diagnosis
```

Review the proposed prompt and answer, then reply `approve` or `skip`. For the next independent validation or test task, add “reserve this group for valid” or “reserve this group for test” to the capture request. Use `/skill:sidecar-training status test-diagnosis` to see counts and `/skill:sidecar-training export test-diagnosis v1` to write the dataset.

## Without an agent

Use Python 3.10+ and run these commands from the `sidecar-training/` subdirectory. The first example is synthetic:

```sh
python3 scripts/dataset.py --workflow test-diagnosis accept <<'JSON'
{"group":"date-sort","score":"verified","evidence":"Date sort regression test passed","prompt":"Dates formatted as DD/MM/YYYY appear out of order after sorting. Explain the cause and propose a fix.","answer":"String sort compares the day first. Parse each value into a date and sort by that value. Add a regression test that crosses a month boundary."}
JSON
python3 scripts/dataset.py --workflow test-diagnosis status
```

Accept a different group with `"split":"valid"` and another with `"split":"test"` before exporting. Use one group for each issue or set of related tasks. Run `python3 scripts/dataset.py --workflow test-diagnosis export v1`. Its result contains the exact snapshot path. The collector requires only the Python standard library. The helper is an intake tool; running `accept` is your approval, and `score` is a label, not a test runner.

## Train a model

Follow the [local LoRA recipe](sidecar-training/references/training.md) for Apple Silicon or Linux. Run a small smoke test before a longer batch. Compare the adapter to the original model on held-out tasks and keep the original as the default until it has earned a switch.

SQLite, exports and (by default in the recipe) adapters live under `~/.local/share/sidecar-training/`. New files are private but **not encrypted by the skill**. Use an encrypted local volume, keep the directory out of sync and shared backups, and keep it out of Git. Do not retain material you are not allowed to use for training. If sensitive data gets in, treat database copies, exports, adapters and any original transcripts separately; removing an example from the dataset does not remove it from an existing adapter.

## Development

Run `devenv shell` to enter the pinned Linux toolchain. Run `just hooks` once per clone and `just check` before committing.

## License

[MIT](LICENSE)
