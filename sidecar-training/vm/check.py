"""One disposable VM per candidate. Only the supervisor can write the console."""

import json
import os
import subprocess
from pathlib import Path

TEST = """
import sys, unittest
sys.path.insert(0, '/work')
suite = unittest.defaultTestLoader.discover('.', 'test_solution.py')
result = unittest.TextTestRunner().run(suite)
sys.exit(42 if result.testsRun and result.wasSuccessful() and not result.skipped else 1)
"""


def passed(*args, expected=0):
    try:
        result = subprocess.run(
            args,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
            user=65534,
            group=65534,
            extra_groups=[],
        )
        return result.returncode == expected
    except subprocess.TimeoutExpired:
        return False


os.chmod("/dev/console", 0o600)
task = json.loads(Path("/request").read_text())
Path("solution.py").write_text(task["answer"])
Path("test_solution.py").write_text(task["tests"])
checks = {
    "syntax": passed(
        "python3",
        "-I",
        "-c",
        "compile(open('solution.py').read(), 'solution.py', 'exec')",
    ),
    "ruff": passed("ruff", "check", "--no-cache", "solution.py"),
    "basedpyright": passed("basedpyright", "--level", "error", "solution.py"),
    "tests": passed("python3", "-IB", "-c", TEST, expected=42),
}
print("SIDECAR " + json.dumps(checks), flush=True)
