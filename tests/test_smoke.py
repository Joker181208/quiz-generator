import importlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

build_quiz = importlib.import_module("skills.quiz-builder.scripts.build_quiz")
bank_schema = importlib.import_module("skills.quiz-builder.scripts.bank_schema")

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "skills/quiz-builder/scripts/smoke_test.mjs"
BANK_PATH = ROOT / "examples/demo-bank.json"
CONFIG_PATH = ROOT / "examples/demo-config.json"
DEMO_IDS = [
    "demo-single-001",
    "demo-single-002",
    "demo-multi-001",
    "demo-judge-001",
    "demo-judge-002",
    "demo-subject-001",
]
DEMO_TYPES = {"single": 2, "multi": 1, "judge": 2, "subject": 1}


def find_chrome():
    configured = os.environ.get("CHROME_PATH")
    candidates = [
        Path(configured) if configured else None,
        Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
        Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    ]
    return next((str(path) for path in candidates if path and path.is_file()), None)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(shutil.which("node"), "Node.js is required for smoke runner tests")
class SmokeExpectationValidationTest(unittest.TestCase):
    def test_invalid_expectations_fail_before_browser_startup(self):
        invalid_values = [
            "{",
            json.dumps({"total": 6}),
            json.dumps({"total": 6, "types": {"single": 2}}),
            json.dumps({
                "total": 2,
                "types": {"single": 2},
                "ids": ["duplicate", "duplicate"],
            }),
        ]
        for raw in invalid_values:
            with self.subTest(raw=raw):
                result = subprocess.run(
                    [
                        shutil.which("node"),
                        str(RUNNER),
                        "--html",
                        "unused.html",
                        "--chrome",
                        "unused.exe",
                        "--expect",
                        raw,
                    ],
                    cwd=ROOT,
                    text=True,
                    encoding="utf-8",
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                output = json.loads(result.stdout)
                self.assertEqual(result.returncode, 1, output)
                self.assertEqual(output["error"]["code"], "invalid_expect", output)
                self.assertEqual(output["expect_source"], "cli", output)
                self.assertEqual(output["assertions"], [], output)


@unittest.skipUnless(
    shutil.which("node") and find_chrome(),
    "Node.js and Chrome are required for browser smoke runner tests",
)
class BrowserSmokeRunnerTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        bank = bank_schema.load_bank(BANK_PATH)
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.html = self.root / "quiz.html"
        self.html.write_text(build_quiz.build(bank, config, "local"), encoding="utf-8")

    def run_runner(self, runner=RUNNER, extra_args=(), cwd=None):
        result = subprocess.run(
            [
                shutil.which("node"),
                str(runner),
                "--html",
                str(self.html),
                "--chrome",
                find_chrome(),
                "--port",
                str(free_port()),
                *extra_args,
            ],
            cwd=cwd or ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=45,
            check=False,
        )
        self.assertEqual(result.stderr, "", result.stderr)
        try:
            output = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            self.fail(f"runner did not return JSON: {result.stdout!r} ({exc})")
        return result.returncode, output

    def test_repository_runner_uses_explicit_demo_defaults(self):
        code, output = self.run_runner()

        self.assertEqual(code, 0, output)
        self.assertTrue(output["ok"], output)
        self.assertEqual(output["expect_source"], "demo_default")
        count = next(item for item in output["assertions"] if item["name"] == "question_count")
        self.assertEqual(count["expected"]["questions"], 6)
        self.assertTrue(count["ok"], count)

    def test_cloud_preview_uses_cache_for_functional_smoke_without_backend(self):
        bank = bank_schema.load_bank(BANK_PATH)
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.html.write_text(build_quiz.build(bank, config, "cloud"), encoding="utf-8")
        expected = {"total": 6, "types": DEMO_TYPES, "ids": DEMO_IDS}
        code, output = self.run_runner(extra_args=("--expect", json.dumps(expected)))

        self.assertEqual(code, 1, output)
        functional = [item for item in output["assertions"] if item["name"] != "browser_no_errors"]
        self.assertTrue(functional)
        self.assertTrue(all(item["ok"] for item in functional), output)
        self.assertTrue(all("404" in error for error in output["browser_errors"]), output)

    def test_relocated_skill_finds_its_bundled_assertions(self):
        installed = self.root / "user-skills/quiz-builder"
        shutil.copytree(
            ROOT / "skills/quiz-builder",
            installed,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        code, output = self.run_runner(
            runner=installed / "scripts/smoke_test.mjs",
            cwd=self.root,
        )

        self.assertEqual(code, 0, output)
        self.assertTrue(output["ok"], output)
        self.assertEqual(output["expect_source"], "demo_default")
        self.assertTrue(all(item["ok"] for item in output["assertions"]), output)

    def test_explicit_expectation_controls_count_types_and_ids(self):
        expected = {"total": 6, "types": DEMO_TYPES, "ids": DEMO_IDS}
        code, output = self.run_runner(extra_args=("--expect", json.dumps(expected)))

        self.assertEqual(code, 0, output)
        self.assertTrue(output["ok"], output)
        self.assertEqual(output["expect_source"], "cli")
        count = next(item for item in output["assertions"] if item["name"] == "question_count")
        self.assertEqual(count["expected"]["ids"], DEMO_IDS)
        self.assertTrue(count["ok"], count)
        types = next(item for item in output["assertions"] if item["name"] == "question_types")
        self.assertEqual(types["expected"]["counts"], DEMO_TYPES)
        self.assertTrue(types["ok"], types)

    def test_explicit_expectation_allows_omitting_ids(self):
        expected = {"total": 6, "types": DEMO_TYPES}
        code, output = self.run_runner(extra_args=("--expect", json.dumps(expected)))

        self.assertEqual(code, 0, output)
        self.assertTrue(output["ok"], output)
        count = next(item for item in output["assertions"] if item["name"] == "question_count")
        self.assertNotIn("ids", count["expected"])
        self.assertTrue(count["ok"], count)

    def test_custom_five_question_bank_uses_supplied_expectation(self):
        bank = bank_schema.load_bank(BANK_PATH)
        bank["questions"] = bank["questions"][:5]
        custom_ids = []
        for index, question in enumerate(bank["questions"], start=1):
            question["id"] = f"custom-{index:03d}"
            custom_ids.append(question["id"])
        bank["counts"].update(total=5, subject=0)
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.html.write_text(build_quiz.build(bank, config, "local"), encoding="utf-8")
        expected = {
            "total": 5,
            "types": {"single": 2, "multi": 1, "judge": 2},
            "ids": custom_ids,
        }
        code, output = self.run_runner(extra_args=("--expect", json.dumps(expected)))

        self.assertEqual(code, 0, output)
        self.assertTrue(output["ok"], output)
        count = next(item for item in output["assertions"] if item["name"] == "question_count")
        self.assertEqual(count["expected"]["questions"], 5)
        self.assertEqual(count["expected"]["ids"], custom_ids)
        self.assertTrue(count["ok"], count)
        practice = next(
            item for item in output["assertions"]
            if item["name"] == "practice_correct_answer_grades_and_logs"
        )
        self.assertEqual(practice["actual"]["latest"]["id"], "custom-001")
        self.assertTrue(practice["ok"], practice)

    def test_different_valid_expectation_fails_instead_of_using_demo_defaults(self):
        expected = {"total": 7, "types": {**DEMO_TYPES, "single": 3}}
        code, output = self.run_runner(extra_args=("--expect", json.dumps(expected)))

        self.assertEqual(code, 1, output)
        self.assertFalse(output["ok"], output)
        self.assertEqual(output["expect_source"], "cli")
        count = next(item for item in output["assertions"] if item["name"] == "question_count")
        self.assertEqual(count["expected"]["questions"], 7)
        self.assertFalse(count["ok"], count)
        types = next(item for item in output["assertions"] if item["name"] == "question_types")
        self.assertEqual(types["expected"]["counts"]["single"], 3)
        self.assertFalse(types["ok"], types)


if __name__ == "__main__":
    unittest.main()
