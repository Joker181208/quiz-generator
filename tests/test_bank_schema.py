import importlib, json, unittest
from pathlib import Path

bank_schema = importlib.import_module("skills.quiz-builder.scripts.bank_schema")
load_bank = bank_schema.load_bank
validate_bank = bank_schema.validate_bank

ROOT = Path(__file__).resolve().parents[1]

class BankSchemaTest(unittest.TestCase):
    def test_demo_bank_is_valid(self):
        bank = load_bank(ROOT / "examples/demo-bank.json")
        self.assertEqual(validate_bank(bank), [])
        self.assertEqual(bank["counts"]["total"], len(bank["questions"]))

    def test_missing_answer_is_reported(self):
        bank = load_bank(ROOT / "examples/demo-bank.json")
        bank["questions"][0]["answer"] = []
        self.assertTrue(any("answer" in e for e in validate_bank(bank)))
