import copy
import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

bank_schema = importlib.import_module("skills.quiz-builder.scripts.bank_schema")
adapters = importlib.import_module("skills.quiz-builder.scripts.adapters")
load_bank = bank_schema.load_bank
validate_bank = bank_schema.validate_bank

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/quiz-builder/scripts/validate_bank.py"


def legacy_question():
    return {
        "id": "c1q1",
        "chapter": 1,
        "num": 1,
        "type": "single",
        "stem": "Q",
        "options": [{"key": "A", "text": "a"}],
        "answer": ["A"],
        "answerText": "A",
        "explanation": "e",
        "sources": "1.1",
    }


class BankSchemaTest(unittest.TestCase):
    def test_demo_bank_is_valid(self):
        bank = load_bank(ROOT / "examples/demo-bank.json")
        self.assertEqual(validate_bank(bank), [])
        self.assertEqual(bank["counts"]["total"], len(bank["questions"]))

    def test_missing_answer_is_reported(self):
        bank = load_bank(ROOT / "examples/demo-bank.json")
        bank["questions"][0]["answer"] = []
        self.assertTrue(any("answer" in e for e in validate_bank(bank)))

    def test_field_validation_matrix(self):
        cases = (
            ("missing id", lambda q: q.pop("id"), "id", "缺失"),
            ("duplicate id", lambda q: q.update(id="demo-single-002"), "id", "重复"),
            ("non-integer no", lambda q: q.update(no="1"), "no", "整数"),
            ("duplicate no", lambda q: q.update(no=2), "no", "重复"),
            ("unknown type", lambda q: q.update(type="essay"), "type", "single/multi/judge/subject"),
            ("empty stem", lambda q: q.update(stem=" "), "stem", "非空字符串"),
            ("empty explanation", lambda q: q.update(explanation=""), "explanation", "非空字符串"),
            ("non-string answer text", lambda q: q.update(answerText=1), "answerText", "字符串"),
            ("non-object options", lambda q: q.update(options=[]), "options", "对象"),
            ("empty option text", lambda q: q["options"].update(A=""), "options.A", "非空字符串"),
            ("invalid review flags", lambda q: q.update(review_flags="checked"), "review_flags", "字符串数组"),
            ("non-array answer", lambda q: q.update(answer="A"), "answer", "数组"),
            ("empty answer", lambda q: q.update(answer=[]), "answer", "不能为空"),
            ("multiple single answers", lambda q: q.update(answer=["A", "B"]), "answer", "单选题"),
            ("duplicate answer", lambda q: q.update(type="multi", answer=["A", "A"]), "answer", "重复"),
            ("unknown answer", lambda q: q.update(answer=["Z"]), "answer[0]", "不存在"),
            ("invalid judge answer", lambda q: q.update(type="judge", answer=["A"]), "answer", '["T"] 或 ["F"]'),
            ("empty subject answer text", lambda q: q.update(type="subject", answer=[], answerText=" "), "answerText", "不能为空"),
        )
        for name, mutate, field, message in cases:
            with self.subTest(name=name):
                bank = load_bank(ROOT / "examples/demo-bank.json")
                mutate(bank["questions"][0])
                errors = validate_bank(bank)
                self.assertTrue(any(field in error and message in error for error in errors), errors)

    def test_bank_level_validation_matrix(self):
        cases = (
            ("invalid pending review", lambda b: b.update(pending_review=[1]), "pending_review", "字符串数组"),
            ("unknown pending review id", lambda b: b.update(pending_review=["deleted-question"]), "pending_review", "不存在"),
            ("duplicate pending review id", lambda b: b.update(pending_review=[b["questions"][0]["id"], b["questions"][0]["id"]]), "pending_review", "重复"),
            ("wrong total", lambda b: b["counts"].update(total=99), "counts.total", "实题不一致"),
            ("boolean count", lambda b: b["counts"].update(single=True), "counts.single", "非负整数"),
            ("unknown count", lambda b: b["counts"].update(extra=1), "counts.extra", "已知统计字段"),
            ("missing title", lambda b: b.pop("title"), "title", "缺失"),
            ("blank source", lambda b: b.update(source=" "), "source", "非空字符串"),
            ("invalid exam date", lambda b: b.update(exam_date=3), "exam_date", "null"),
        )
        for name, mutate, field, message in cases:
            with self.subTest(name=name):
                bank = load_bank(ROOT / "examples/demo-bank.json")
                mutate(bank)
                errors = validate_bank(bank)
                self.assertTrue(any(field in error and message in error for error in errors), errors)


class AdapterTest(unittest.TestCase):
    def test_legacy_array_gets_string_ids_and_global_numbers(self):
        raw = [{"id":"c1q1","chapter":1,"num":1,"type":"single","stem":"Q",
                "options":[{"key":"A","text":"a"}],"answer":["A"],"answerText":"A",
                "explanation":"e","sources":"1.1"}]
        out = adapters.adapt_legacy_array(raw)
        assert out["questions"][0]["id"] == "101"
        assert out["questions"][0]["num"] == 1
        self.assertEqual(validate_bank(out), [])

    def test_legacy_array_maps_options_and_derives_counts_without_mutation(self):
        raw = [legacy_question(), {**legacy_question(), "id": "c2q3", "chapter": 2, "num": 3}]
        original = copy.deepcopy(raw)
        out = adapters.adapt_legacy_array(raw)
        self.assertEqual(raw, original)
        self.assertEqual(out["questions"][0]["options"], {"A": "a"})
        self.assertEqual(out["questions"][0]["no"], 1)
        self.assertEqual(out["questions"][1]["id"], "203")
        self.assertEqual(out["counts"], {"total": 2, "single": 2, "multi": 0, "judge": 0, "subject": 0})
        self.assertEqual(out["pending_review"], [])

    def test_wrapped_bank_preserves_review_metadata(self):
        bank = load_bank(ROOT / "examples/demo-bank.json")
        bank["questions"][0]["source_page"] = 17
        bank["questions"][0]["review_flags"] = ["核对答案"]
        bank["pending_review"] = [bank["questions"][0]["id"]]
        original = copy.deepcopy(bank)
        out = adapters.adapt_wrapped_bank(bank)
        self.assertEqual(out["questions"][0]["source_page"], 17)
        self.assertEqual(out["questions"][0]["review_flags"], ["核对答案"])
        self.assertEqual(out["pending_review"], [bank["questions"][0]["id"]])
        self.assertEqual(bank, original)
        self.assertEqual(validate_bank(out), [])

    def test_wrapped_legacy_questions_and_pending_review_ids_are_normalized(self):
        wrapped = {
            "title": "旧题库",
            "questions": [legacy_question()],
            "pending_review": ["c1q1"],
        }
        out = adapters.adapt_wrapped_bank(wrapped)
        self.assertEqual(out["questions"][0]["id"], "101")
        self.assertEqual(out["questions"][0]["options"], {"A": "a"})
        self.assertEqual(out["counts"]["total"], 1)
        self.assertEqual(out["pending_review"], ["101"])
        self.assertEqual(validate_bank(out), [])

    def test_malformed_legacy_type_is_reported_by_validator_not_counter(self):
        raw = [legacy_question()]
        raw[0]["type"] = ["single"]
        out = adapters.adapt_legacy_array(raw)
        self.assertEqual(out["counts"]["single"], 0)
        self.assertTrue(any("type" in error for error in validate_bank(out)))

    def test_unhashable_legacy_option_key_has_field_error(self):
        raw = [legacy_question()]
        raw[0]["options"] = [{"key": ["A"], "text": "a"}]
        with self.assertRaisesRegex(ValueError, r"q1 options:"):
            adapters.adapt_legacy_array(raw)


class ValidatorCliTest(unittest.TestCase):
    def run_cli(self, path, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path), *args],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def test_demo_bank_strict_success(self):
        result = self.run_cli(ROOT / "examples/demo-bank.json", "--strict")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK: 6 questions")
        self.assertEqual(result.stderr, "")

    def test_legacy_array_strict_success(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.json"
            path.write_text(json.dumps([legacy_question()], ensure_ascii=False), encoding="utf-8")
            result = self.run_cli(path, "--strict")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "OK: 1 questions")

    def test_explicit_wrapped_legacy_numeric_id_is_adapted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrapped-legacy.json"
            question = legacy_question()
            question["id"] = 101
            path.write_text(json.dumps({"title": "旧题", "questions": [question]}), encoding="utf-8")
            result = self.run_cli(path, "--strict")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.strip(), "OK: 1 questions")

    def test_canonical_missing_metadata_is_not_silently_adapted(self):
        cases = (
            ("answerText", lambda q: q.pop("answerText")),
            ("source_page", lambda q: q.pop("source_page")),
            ("review_flags", lambda q: q.pop("review_flags")),
            ("numeric id", lambda q: q.update(id=1)),
        )
        for name, mutate in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "canonical.json"
                bank = load_bank(ROOT / "examples/demo-bank.json")
                mutate(bank["questions"][0])
                path.write_text(json.dumps(bank, ensure_ascii=False), encoding="utf-8")
                result = self.run_cli(path, "--strict")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("ERROR q1", result.stdout)
            if name == "numeric id":
                self.assertIn("id: 必须为非空字符串", result.stdout)
            else:
                self.assertIn(f"{name}: 缺失", result.stdout)
            self.assertEqual(result.stderr, "")

    def test_duplicate_option_keys_are_reported_across_bank_formats(self):
        canonical = load_bank(ROOT / "examples/demo-bank.json")
        original_options = json.dumps(
            canonical["questions"][0]["options"], ensure_ascii=False, separators=(",", ":")
        )
        canonical_text = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"))
        wrapped_legacy = {
            "title": "旧题库",
            "questions": [legacy_question()],
            "pending_review": [],
        }
        wrapped_legacy["questions"][0]["options"] = [
            {"key": "A", "text": "a"},
            {"key": "A", "text": "b"},
        ]
        cases = (
            (
                "adjacent canonical keys",
                canonical_text.replace(original_options, '{"A":"a","A":"b"}', 1),
                "ERROR q1 options: 存在重复 key：A",
            ),
            (
                "separated canonical keys",
                canonical_text.replace(original_options, '{"A":"a","B":"b","A":"c"}', 1),
                "ERROR q1 options: 存在重复 key：A",
            ),
            (
                "wrapped legacy option keys",
                json.dumps(wrapped_legacy, ensure_ascii=False),
                "ERROR q1: options: 选项 key 重复：A",
            ),
        )
        for name, text, message in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "duplicate-options.json"
                path.write_text(text, encoding="utf-8")
                result = self.run_cli(path, "--strict")
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(message, result.stdout)
            self.assertEqual(result.stderr, "")

    def test_strict_errors_include_question_number_field_and_exit_one(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            bank = load_bank(ROOT / "examples/demo-bank.json")
            bank["questions"][0]["answer"] = []
            path.write_text(json.dumps(bank, ensure_ascii=False), encoding="utf-8")
            result = self.run_cli(path, "--strict")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR q1 answer:", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_non_strict_errors_do_not_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            bank = load_bank(ROOT / "examples/demo-bank.json")
            bank["questions"][0]["answer"] = []
            path.write_text(json.dumps(bank, ensure_ascii=False), encoding="utf-8")
            result = self.run_cli(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ERROR q1 answer:", result.stdout)

    def test_unreadable_json_fails_with_llm_friendly_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{", encoding="utf-8")
            result = self.run_cli(path, "--strict")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR bank:", result.stdout)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
