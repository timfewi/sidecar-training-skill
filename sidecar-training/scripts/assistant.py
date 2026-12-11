"""Generate offline suggestions, review Python fixes and benchmark frozen test groups."""

import argparse
import hashlib
import io
import json
import os
import re
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import dataset
import microvm

ROUTES = {
    "nixos": r"nixos|\.nix\b|flake",
    "code-review": r"review|git diff",
    "unit-tests": r"unit.?tests?|pytest|tests? (?:generieren|schreiben)",
    "refactoring": r"refactor|umstruktur",
    "debugging": r"traceback|debug|diagnos|compiler",
}
CHECKS = ("syntax", "tests", "ruff", "basedpyright")


def route(prompt):
    return next(
        (
            name
            for name, pattern in ROUTES.items()
            if re.search(pattern, prompt, re.IGNORECASE)
        ),
        "python-fix",
    )


def difficulty(prompt):
    if re.search(
        r"architectur|architektur|system design|cross.repository|repo.weite",
        prompt,
        re.IGNORECASE,
    ):
        return "complex"
    if re.search(
        r"refactor|migration|multi.file|mehrere dateien|integration",
        prompt,
        re.IGNORECASE,
    ):
        return "medium"
    return "simple"


def safe(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 32768
        or dataset.SECRET.search(value)
    ):
        raise ValueError("Empty, oversized or potentially sensitive text")
    return value


def context(prompt, paths):
    # Only explicitly selected project files. Rank short passages by task terms.
    terms = set(re.findall(r"\w{3,}", prompt.lower()))
    result = [prompt]
    for path in paths:
        path = path.resolve().relative_to(Path.cwd())
        if (
            path.suffix not in (".md", ".py", ".nix", ".toml", ".txt")
            or path.stat().st_size > 131072
        ):
            raise ValueError("Select small project source or documentation files")
        blocks = re.split(r"\n\s*\n", safe(path.read_text(encoding="utf-8")))
        best = max(
            blocks,
            key=lambda block: len(
                terms.intersection(re.findall(r"\w{3,}", block.lower()))
            ),
        )
        result.append(f"{path}\n{best[:800]}")
    return safe("\n\n".join(result))


def generate(model, prompts, adapter=None):
    answers = microvm.run(
        {"action": "generate", "prompts": prompts}, model=model, adapter=adapter
    )
    if len(answers) != len(prompts):
        raise ValueError("Missing model output")
    return [
        re.sub(
            r"^\x60{3}(?:python|py)?\s*\n(.*?)\n\x60{3}$",
            r"\1",
            answer.strip(),
            flags=re.DOTALL,
        )
        for answer in answers
    ]


def shadow(args, task):
    if not isinstance(task, dict) or set(task) != {"prompt"}:
        raise ValueError("Shadow accepts only the starting prompt")
    prompt = safe(task["prompt"])
    name = args.route or route(prompt)
    tier = difficulty(prompt) if args.tier == "auto" else args.tier
    if tier == "medium" and args.tier == "auto" and not args.large_model:
        tier = "complex"
    prompt = context(prompt, args.context)
    if tier == "complex":
        return {"prompt": prompt, "handoff": "codex"}
    if tier == "medium" and not args.large_model:
        raise ValueError("Medium tier requires --large-model")
    model = args.large_model if tier == "medium" else args.model
    adapter = args.adapters / name if args.adapters else None
    if adapter and not adapter.is_dir():
        adapter = args.adapters / "shared"
    answer = generate(model, [prompt], adapter)[0]
    return {
        "prompt": prompt,
        "shadow": answer,
        "route": name,
        "adapter": adapter.name if adapter else "base",
        "tier": tier,
    }


def check(answer, tests):
    result = microvm.run({"answer": answer, "tests": tests})
    if set(result) != set(CHECKS) or any(type(v) is not bool for v in result.values()):
        raise ValueError("Invalid checker result")
    return {
        **result,
        "rules": result["ruff"] and result["basedpyright"],
        "solved": all(result.values()),
    }


def review(args, item):
    if not args.approve_run:
        raise ValueError("Review all code and tests before --approve-run")
    if ("initial" in item) != ("correction" in item):
        raise ValueError("Provide both initial and correction")
    if "failure" in item:
        dataset.slug(item["failure"])
    for value in item.values():
        safe(value)
    if "initial" in item and item["initial"] == item.get("answer"):
        raise ValueError("A correction must change the answer")
    tests = item["tests"]
    local = check(item["shadow"], tests)
    report = {
        "shadow": local,
        "handoff": None if local["solved"] else "codex",
        "accepted": False,
    }
    if "answer" not in item:
        if args.accept:
            raise ValueError("Supply the accepted answer")
        return report
    final = local if item["answer"] == item["shadow"] else check(item["answer"], tests)
    failure = item.get("failure", next((k for k in CHECKS if not local[k]), "none"))
    report.update(
        final=final, failure=failure, candidate=final["solved"] and not local["solved"]
    )
    if args.accept:
        if not final["solved"]:
            raise ValueError("Final answer failed checks")
        payload = {
            k: item[k] for k in ("group", "prompt", "answer", "split") if k in item
        }
        payload.update(
            score="verified",
            evidence="MicroVM compile, unittest, Ruff, BasedPyright passed. Operator accepted.",
        )
        example = dataset.read_example(io.StringIO(json.dumps(payload)))
        report["accepted"] = True
        details = {
            k: item[k]
            for k in ("tests", "initial", "correction", "route", "adapter", "tier")
            if k in item
        }
        details.update(report=report, prediction=item["shadow"])
        with closing(dataset.open_store(args.store)) as db:
            report["saved"] = dataset.accept(
                db, dataset.slug(args.workflow), example, details
            )
    return report


def cases(data):
    manifest = json.loads((data / "manifest.json").read_text())["splits"]
    rows = [
        json.loads(line) for line in (data / "benchmark.jsonl").read_text().splitlines()
    ]
    if (
        not rows
        or [row["id"] for row in rows] != manifest["test"]
        or set(manifest["test"]).intersection(manifest["train"] + manifest["valid"])
    ):
        raise ValueError("Every independent test example needs reviewed tests")
    return rows


def benchmark(args) -> dict[str, Any]:
    rows = cases(args.data)
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    prompts = [row["prompt"] for row in rows]
    if args.command == "predict":
        models = {
            "base": generate(args.model, prompts),
            "shared": generate(args.model, prompts, args.adapter),
        }
        if args.adapters:
            routed = [""] * len(rows)
            names = [route(p.split("\n\n")[0]) for p in prompts]
            for name in sorted(set(names)):
                indices = [i for i, n in enumerate(names) if n == name]
                answers = generate(
                    args.model, [prompts[i] for i in indices], args.adapters / name
                )
                for i, answer in zip(indices, answers, strict=True):
                    routed[i] = answer
            models["routed"] = routed
        return {"snapshot": digest, "models": models}
    if not args.approve_run:
        raise ValueError("Review predictions and tests before --approve-run")
    predictions = json.load(sys.stdin)
    if predictions["snapshot"] != digest or set(predictions["models"]) not in (
        {"base", "shared"},
        {"base", "shared", "routed"},
    ):
        raise ValueError("Wrong benchmark predictions")
    report = {}
    for name, answers in predictions["models"].items():
        if not isinstance(answers, list) or len(answers) != len(rows):
            raise ValueError("Missing predictions")
        scores = [
            check(answer, row["tests"])
            for answer, row in zip(answers, rows, strict=True)
        ]
        report[name] = {
            "rates": {
                key: sum(score[key] for score in scores) / len(rows)
                for key in scores[0]
            },
            "tasks": {
                str(row["id"]): score for row, score in zip(rows, scores, strict=True)
            },
        }
    return {
        "tasks": len(rows),
        "groups": len({r["group"] for r in rows}),
        "models": report,
    }


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    start = commands.add_parser("shadow")
    start.add_argument("--model", type=Path, required=True)
    start.add_argument("--large-model", type=Path)
    start.add_argument(
        "--tier", choices=("auto", "simple", "medium", "complex"), default="simple"
    )
    start.add_argument("--route", choices=[*ROUTES, "python-fix"])
    start.add_argument("--adapters", type=Path)
    start.add_argument("--context", type=Path, action="append", default=[])
    compare = commands.add_parser("review")
    compare.add_argument("--approve-run", action="store_true")
    compare.add_argument("--accept", action="store_true")
    compare.add_argument(
        "--store", type=Path, default=Path.home() / ".local/share/sidecar-training"
    )
    compare.add_argument("--workflow", default="python-fix")
    predict = commands.add_parser("predict")
    predict.add_argument("--data", type=Path, required=True)
    predict.add_argument("--model", type=Path, required=True)
    predict.add_argument("--adapter", type=Path, required=True)
    predict.add_argument("--adapters", type=Path)
    score = commands.add_parser("benchmark")
    score.add_argument("--data", type=Path, required=True)
    score.add_argument("--approve-run", action="store_true")
    args = cli.parse_args()
    try:
        if args.command == "shadow":
            result = shadow(args, json.load(sys.stdin))
        elif args.command == "review":
            result = review(args, json.load(sys.stdin))
        else:
            result = benchmark(args)
    except (ValueError, OSError, KeyError, RuntimeError) as error:
        cli.error(str(error))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
