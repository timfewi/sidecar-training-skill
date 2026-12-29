# Project context

Sidecar Training collects approved examples from completed coding tasks, groups
related examples into one dataset split, and exports snapshots for local LoRA
training. The optional KVM workflow runs local shadow inference, scores approved Python solutions in disposable guests and benchmarks frozen test groups.

## Source entrypoints

- [Installation and usage](../README.md)
- [Agent workflow](../sidecar-training/SKILL.md)
- [Dataset collection and export](../sidecar-training/scripts/dataset.py)
- [Local training guide](../sidecar-training/references/training.md)
- [MicroVM walkthrough](../sidecar-training/references/microvm.md)
- [Shadow, review and benchmark](../sidecar-training/scripts/assistant.py)
- [Pinned model installer](../sidecar-training/scripts/download_model.py) and [digests](../sidecar-training/vm/model.sha256)
- [VM images](../sidecar-training/vm/default.nix) and [launcher](../sidecar-training/scripts/microvm.py)
- [Python quality checks](../sidecar-training/vm/check.py)
- [VM trainer](../sidecar-training/scripts/train_vm.py) and [model worker](../sidecar-training/vm/worker.py)
- [Workflow and KVM tests](../sidecar-training/scripts/test_assistant.py)
- [Linux host trainer](../sidecar-training/scripts/train_local.py)
- [Development toolchain](../devenv.nix)
- [Project checks](../.githooks/checks/config.json)

## Local table

Run `just tabula-view` with a Tabula version that supports `view` to regenerate
and open `.tabula/index.html` in a browser. The self-contained HTML shows the
current section freshness, review assertions and caller-supplied test evidence.
It is a snapshot: run the command again after source changes. Opening the table
does not acknowledge reviews or certify test success. `tabula update .` records
new source hashes and refreshes the table; do that only when updating the
freshness baseline is intended. Generated HTML and receipts stay outside Git.
