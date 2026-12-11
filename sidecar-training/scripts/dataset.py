#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

SPLITS = ("train", "valid", "test")
SCORES = ("reviewed", "verified")
FIELDS = {"group", "split", "score", "evidence", "prompt", "answer"}
SECRET = re.compile(
    r"-----BEGIN [^-\n]*PRIVATE KEY-----|\b(?:gh[pousr]_|github_pat_|sk-)[\w-]{20,}"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bbearer\s+[\w./+\-]{20,}",
    re.IGNORECASE,
)


def slug(value):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value) or len(value) > 80:
        raise ValueError(
            "Use a slug of up to 80 lowercase letters, digits and hyphens."
        )
    return value


def open_store(store):
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    if store.is_symlink() or store.stat().st_mode & 0o077:
        raise ValueError(
            "The store must be a private, non-symlink directory (mode 0700)."
        )
    db_path = store / "examples.sqlite3"
    if db_path.is_symlink() or (db_path.exists() and db_path.stat().st_mode & 0o077):
        raise ValueError(
            "The database must be a private, non-symlink file (mode 0600)."
        )
    db = sqlite3.connect(db_path)
    with db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS examples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow TEXT NOT NULL,
                task_group TEXT NOT NULL,
                split TEXT NOT NULL,
                score TEXT NOT NULL,
                evidence TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                prompt TEXT NOT NULL,
                answer TEXT NOT NULL,
                UNIQUE (workflow, fingerprint)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                example_id INTEGER PRIMARY KEY REFERENCES examples(id),
                details TEXT NOT NULL
            )
        """)
    return db


def read_example(source):
    payload = source.read(65537)
    if len(payload) > 65536:
        raise ValueError(
            "Example is too large; provide one short, self-contained task."
        )
    example = json.loads(payload)
    if not isinstance(example, dict) or set(example) not in (
        FIELDS,
        FIELDS - {"split"},
    ):
        raise ValueError(
            "Expected group, score, evidence, prompt, answer and optional split."
        )
    if any(
        not isinstance(value, str) or not value.strip() for value in example.values()
    ):
        raise ValueError("Example fields must be non-empty strings.")
    slug(example["group"])
    if "split" in example and example["split"] not in SPLITS:
        raise ValueError("Split must be train, valid or test.")
    if example["score"] not in SCORES:
        raise ValueError("Score must be reviewed or verified.")
    if len(example["evidence"]) > 300:
        raise ValueError("Use a short evidence summary, not a test log.")
    if any(SECRET.search(value) for value in example.values()):
        raise ValueError(
            "Possible credential detected. Nothing was added; review the example."
        )
    return example


def accept(db, workflow, example, review=None):
    workflow_group = (workflow, example["group"])
    prompt = example["prompt"]
    fingerprint = hashlib.sha256(" ".join(prompt.split()).encode()).hexdigest()
    with db:
        db.execute("BEGIN IMMEDIATE")
        assigned = db.execute(
            "SELECT split FROM examples WHERE workflow = ? AND task_group = ? LIMIT 1",
            workflow_group,
        ).fetchone()
        split = example.get("split", assigned[0] if assigned else "train")
        if assigned and assigned[0] != split:
            raise ValueError(f"This group is already assigned to {assigned[0]}.")
        if db.execute(
            "SELECT 1 FROM examples WHERE workflow = ? AND fingerprint = ?",
            (workflow, fingerprint),
        ).fetchone():
            raise ValueError(
                "A prompt with the same normalized text already exists in this workflow."
            )
        row = db.execute(
            "INSERT INTO examples (workflow, task_group, split, score, evidence, fingerprint, prompt, answer) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                *workflow_group,
                split,
                example["score"],
                example["evidence"],
                fingerprint,
                prompt,
                example["answer"],
            ),
        )
        if review is not None:
            db.execute(
                "INSERT INTO reviews VALUES (?, ?)", (row.lastrowid, json.dumps(review))
            )
    return {
        "id": row.lastrowid,
        "workflow": workflow,
        "split": split,
        "score": example["score"],
    }


def status(db, workflow):
    counts = {split: dict.fromkeys(SCORES, 0) for split in SPLITS}
    for split, score, count in db.execute(
        "SELECT split, score, COUNT(*) FROM examples WHERE workflow = ? GROUP BY split, score",
        (workflow,),
    ):
        counts[split][score] = count
    failures = Counter()
    solved = accepted_local = reviewed = 0
    for details, answer in db.execute(
        "SELECT details, answer FROM examples JOIN reviews ON example_id=id WHERE workflow=? AND split='train'",
        (workflow,),
    ):
        review = json.loads(details)
        report = review["report"]
        reviewed += 1
        if report["shadow"]["solved"]:
            solved += 1
            accepted_local += int(answer == review["prediction"])
        else:
            failures[report["failure"]] += 1
    return {
        "workflow": workflow,
        "counts": counts,
        "training_reviews": {
            "total": reviewed,
            "shadow_passed": solved,
            "accepted_unchanged": accepted_local,
            "failures": failures,
        },
    }


def export(db, store, workflow, version):
    examples = {split: [] for split in SPLITS}
    benchmark = []
    preferences = []
    rows = db.execute(
        "SELECT id,split,task_group,prompt,answer,details FROM examples LEFT JOIN reviews ON example_id=id WHERE workflow=? ORDER BY id",
        (workflow,),
    )
    for example_id, split, group, prompt, answer, details in rows:
        examples[split].append(
            (
                example_id,
                {
                    "messages": [
                        {"role": "user", "content": prompt},
                        {"role": "assistant", "content": answer},
                    ]
                },
            )
        )
        if details is None:
            continue
        review = json.loads(details)
        if split == "test":
            benchmark.append(
                {
                    "id": example_id,
                    "group": group,
                    "prompt": prompt,
                    "tests": review["tests"],
                }
            )
        elif split == "train" and "correction" in review:
            preferences.append(
                {
                    "prompt": prompt,
                    "chosen": answer,
                    "rejected": review["initial"],
                    "correction": review["correction"],
                }
            )
    missing = [split for split, records in examples.items() if not records]
    if missing:
        raise ValueError(
            f"Add at least one approved example in each missing split: {', '.join(missing)}."
        )
    parent = store / "exports" / workflow
    parent.mkdir(parents=True, exist_ok=True)
    destination = parent / version
    if destination.exists():
        raise ValueError("That export already exists. Choose a new version.")
    manifest = {
        "workflow": workflow,
        "version": version,
        "splits": {
            split: [example_id for example_id, _ in records]
            for split, records in examples.items()
        },
    }
    with tempfile.TemporaryDirectory(dir=parent) as temporary:
        staging = Path(temporary) / "snapshot"
        staging.mkdir()
        for split, records in examples.items():
            with (staging / f"{split}.jsonl").open("w", encoding="utf-8") as handle:
                for _, record in records:
                    print(json.dumps(record, ensure_ascii=False), file=handle)
        for name, items in [("benchmark", benchmark), ("preferences", preferences)]:
            if items:
                with (staging / f"{name}.jsonl").open("w", encoding="utf-8") as handle:
                    for item in items:
                        print(json.dumps(item), file=handle)
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        staging.rename(destination)
    return {
        "path": str(destination),
        "counts": {split: len(records) for split, records in examples.items()},
    }


def main():
    default_store = Path.home() / ".local" / "share" / "sidecar-training"
    cli = argparse.ArgumentParser(
        description="Collect explicitly approved examples for local fine-tuning."
    )
    cli.add_argument("--store", type=Path, default=default_store)
    cli.add_argument(
        "--workflow", required=True, help="A slug for one narrow task type."
    )
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("accept", help="Store one approved JSON example from stdin.")
    commands.add_parser("status", help="Show counts without printing the examples.")
    commands.add_parser(
        "export", help="Create a versioned train/valid/test snapshot."
    ).add_argument("version")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        workflow = slug(args.workflow)
        store = args.store.expanduser().absolute()
        example = read_example(sys.stdin) if args.command == "accept" else None
        with closing(open_store(store)) as db:
            if args.command == "accept":
                result = accept(db, workflow, example)
            elif args.command == "status":
                result = status(db, workflow)
            else:
                result = export(db, store, workflow, slug(args.version))
    except (ValueError, sqlite3.Error, OSError) as exc:
        cli.exit(1, f"sidecar-training: {exc}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
