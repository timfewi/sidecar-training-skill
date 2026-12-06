# Project context

Sidecar Training collects approved examples from completed coding tasks, groups
related examples into one dataset split, and exports snapshots for local LoRA
training.

## Source entrypoints

- [Installation and usage](../README.md)
- [Agent workflow](../sidecar-training/SKILL.md)
- [Dataset collection and export](../sidecar-training/scripts/dataset.py)
- [Local training guide](../sidecar-training/references/training.md)
- [Linux trainer](../sidecar-training/scripts/train_local.py)
- [Development toolchain](../devenv.nix)
- [Project checks](../.project-checks.json)

## Local table

Run `just tabula-view` with a Tabula version that supports `view` to regenerate
and open `.tabula/index.html` in a browser. The self-contained HTML shows the
current section freshness, review assertions and caller-supplied test evidence.
It is a snapshot: run the command again after source changes. Opening the table
does not acknowledge reviews or certify test success. `tabula update .` records
new source hashes and refreshes the table; do that only when updating the
freshness baseline is intended. Generated HTML and receipts stay outside Git.
