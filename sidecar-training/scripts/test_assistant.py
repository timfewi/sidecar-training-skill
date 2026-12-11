import io
import json
import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import assistant
import dataset
import train_vm

TESTS = """import unittest
import solution
class Test(unittest.TestCase):
    def test_answer(self):
        self.assertEqual(solution.x, 1)
"""
GOOD = {"syntax": True, "tests": True, "ruff": True, "basedpyright": True}
BAD = {**GOOD, "tests": False}


class Workflow(unittest.TestCase):
    def __init__(self, methodName="runTest"):
        super().__init__(methodName)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.args = SimpleNamespace(
            store=self.store, workflow="fix", approve_run=True, accept=True
        )
        self.item = {
            "group": "one",
            "prompt": "Return x",
            "shadow": "x=0",
            "answer": "x=1",
            "tests": TESTS,
        }

    def setUp(self):
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)

    def test_training_mounts(self):
        for split in (*dataset.SPLITS, "preferences", "benchmark"):
            (self.store / f"{split}.jsonl").write_text(split)
        for action, expected in [("train", {"train", "valid"}), ("compare", {"test"})]:
            args = SimpleNamespace(action=action, model=self.store, data=self.store)
            with patch(
                "microvm.run",
                side_effect=lambda job, model, data: {
                    p.read_text() for p in data.iterdir()
                },
            ):
                self.assertEqual(train_vm.launch(args, {}), expected)

    @patch("microvm.run", return_value=["x=1"])
    def test_specialist_and_fallback(self, run):
        args = SimpleNamespace(
            model="base",
            tier="medium",
            large_model="large",
            adapters=self.store,
            context=[],
            route=None,
        )
        task = {"prompt": "Review this diff"}
        self.assertEqual(assistant.shadow(args, task)["adapter"], "shared")
        (self.store / "code-review").mkdir()
        self.assertEqual(assistant.shadow(args, task)["adapter"], "code-review")
        self.assertEqual(run.call_args.kwargs["model"], "large")

    @patch("microvm.run", return_value=["answer"])
    def test_automatic_tier(self, run):
        args = SimpleNamespace(
            model="base",
            tier="auto",
            large_model="large",
            adapters=None,
            context=[],
            route=None,
        )
        for task, model in [("Fix Ruff", "base"), ("Refactor multiple files", "large")]:
            assistant.shadow(args, {"prompt": task})
            self.assertEqual(run.call_args.kwargs["model"], model)
        args.large_model = None
        for task in ("Integration tests", "Neue Architektur"):
            self.assertEqual(
                assistant.shadow(args, {"prompt": task})["handoff"], "codex"
            )
        self.assertEqual(run.call_count, 2)

    def test_router(self):
        tasks = ["NixOS", "git diff", "pytest", "Refactor", "Traceback", "fix python"]
        self.assertEqual(
            [assistant.route(t) for t in tasks], [*assistant.ROUTES, "python-fix"]
        )

    @patch("microvm.run", return_value=["x=0"])
    def test_shadow(self, run):
        args = SimpleNamespace(
            model="base", tier="simple", adapters=None, context=[], route=None
        )
        with self.assertRaises(ValueError):
            assistant.shadow(args, self.item)
        run.assert_not_called()
        assistant.shadow(args, {"prompt": "fix"})
        run.assert_called_once_with(
            {"action": "generate", "prompts": ["fix"]}, model="base", adapter=None
        )
        args.tier = "complex"
        self.assertEqual(assistant.shadow(args, {"prompt": "fix"})["handoff"], "codex")
        self.assertEqual(run.call_count, 1)

    def test_context(self):
        self.assertIn("Ruff", assistant.context("Ruff", [Path("AGENTS.md")]))
        with self.assertRaises(ValueError):
            assistant.context("test", [self.store / "foo.py"])

    @patch("microvm.run", return_value=BAD)
    def test_gates(self, run):
        self.args.approve_run = False
        with self.assertRaises(ValueError):
            assistant.review(self.args, self.item)
        self.args.approve_run = True
        with self.assertRaises(ValueError):
            assistant.review(self.args, {**self.item, "tests": "sk-" + "a" * 32})
        run.assert_not_called()
        with self.assertRaises(ValueError):
            assistant.review(self.args, self.item)
        self.args.accept = False
        self.assertFalse(assistant.review(self.args, self.item)["accepted"])
        self.assertEqual(list(self.store.iterdir()), [])

    @patch("microvm.run", side_effect=[BAD, GOOD] * 4)
    def test_feedback_and_split(self, run):
        for split in dataset.SPLITS:
            result = assistant.review(
                self.args,
                {
                    **self.item,
                    "group": split,
                    "prompt": split + " issue",
                    "split": split,
                    "initial": "x=2",
                    "correction": "try " + split,
                },
            )
            self.assertTrue(result["candidate"])
        with self.assertRaises(ValueError):
            assistant.review(
                self.args, {**self.item, "group": "test", "split": "train"}
            )
        with closing(dataset.open_store(self.store)) as db:
            stats = dataset.status(db, "fix")["training_reviews"]
            self.assertEqual(
                stats,
                {
                    "total": 1,
                    "shadow_passed": 0,
                    "accepted_unchanged": 0,
                    "failures": {"tests": 1},
                },
            )
            data = Path(str(dataset.export(db, self.store, "fix", "v1")["path"]))
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0], 3
            )
        self.assertEqual(
            json.loads((data / "preferences.jsonl").read_text())["correction"],
            "try train",
        )
        self.assertNotIn("x=2", (data / "train.jsonl").read_text())
        self.assertEqual(
            assistant.cases(data),
            [{"id": 3, "group": "test", "prompt": "test issue", "tests": TESTS}],
        )
        self.assertEqual(run.call_count, 8)

    @patch(
        "assistant.cases",
        return_value=[{"id": 3, "prompt": "fix", "tests": TESTS, "group": "test"}],
    )
    @patch("microvm.run", side_effect=[["x=0"], ["x=1"], BAD, GOOD])
    def test_benchmark(self, run, cases):
        args = SimpleNamespace(
            data=self.store,
            command="predict",
            model="model",
            adapter="adapter",
            adapters=None,
            approve_run=True,
        )
        predictions = assistant.benchmark(args)
        self.assertEqual(run.call_args_list[0].args[0]["prompts"], ["fix"])
        args.command = "benchmark"
        with patch("sys.stdin", io.StringIO(json.dumps(predictions))):
            results = assistant.benchmark(args)["models"]
        self.assertEqual(results["shared"]["rates"]["solved"], 1)
        self.assertEqual(results["base"]["rates"]["solved"], 0)
        predictions["snapshot"] = "wrong"
        with (
            patch("sys.stdin", io.StringIO(json.dumps(predictions))),
            self.assertRaises(ValueError),
        ):
            assistant.benchmark(args)


@unittest.skipUnless(os.environ.get("SIDECAR_VM_TEST") == "1", "requires KVM")
class Guest(unittest.TestCase):
    def test_real_tools(self):
        self.assertTrue(assistant.check("x=1", TESTS)["solved"])
        failed = assistant.check("import math\nx: str=2", TESTS)
        self.assertTrue(failed["syntax"])
        for key in ("tests", "ruff", "basedpyright", "solved"):
            self.assertFalse(failed[key])
        self.assertFalse(assistant.check("x =", TESTS)["syntax"])
        self.assertFalse(assistant.check("x=1", "import solution")["tests"])
