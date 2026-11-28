import copy
import importlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

new_project = importlib.import_module("skills.quiz-builder.scripts.new_project")
bank_schema = importlib.import_module("skills.quiz-builder.scripts.bank_schema")

ROOT = Path(__file__).resolve().parents[1]
BANK_PATH = ROOT / "examples/demo-bank.json"
CONFIG_PATH = ROOT / "examples/demo-config.json"


def load_fixtures():
    bank = bank_schema.load_bank(BANK_PATH)
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return bank, config


class ScaffoldTest(unittest.TestCase):
    def test_scaffold_creates_local_and_backend_outputs(self):
        bank, config = load_fixtures()
        original_bank = copy.deepcopy(bank)
        original_config = copy.deepcopy(config)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "my-quiz"
            paths = new_project.scaffold(target, bank, config, with_backend=True)
            relative = {path.relative_to(target).as_posix() for path in paths}

            self.assertEqual(
                relative,
                {
                    "bank.json",
                    "config.json",
                    "互动刷题页.html",
                    "site/web/index.html",
                    "site/function/index.ts",
                    "site/function/routes.mjs",
                    "site/schema.sql",
                },
            )
            self.assertTrue(all(path.is_file() for path in paths))
            self.assertEqual(
                json.loads((target / "bank.json").read_text(encoding="utf-8")), bank
            )
            self.assertEqual(
                json.loads((target / "config.json").read_text(encoding="utf-8")), config
            )
            page = (target / "互动刷题页.html").read_text(encoding="utf-8")
            self.assertEqual((target / "site/web/index.html").read_text(encoding="utf-8"), page)
            self.assertIn("示例认证", page)
            self.assertIn("fetch('/functions/v1/app/api/state')", page)
            self.assertNotIn("__QUESTIONS__", page)
            self.assertEqual(bank, original_bank)
            self.assertEqual(config, original_config)

    def test_scaffold_without_backend_creates_only_local_outputs(self):
        bank, config = load_fixtures()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "local-quiz"
            paths = new_project.scaffold(target, bank, config, with_backend=False)
            relative = {path.relative_to(target).as_posix() for path in paths}

            self.assertEqual(relative, {"bank.json", "config.json", "互动刷题页.html"})
            self.assertFalse((target / "site").exists())
            page = (target / "互动刷题页.html").read_text(encoding="utf-8")
            self.assertIn("localStorage.getItem(LS)", page)
            self.assertNotIn("/functions/v1/app/api/state", page)

    def test_invalid_bank_is_rejected_before_any_files_are_written(self):
        bank, config = load_fixtures()
        bank["questions"][0]["answer"] = []
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "invalid-bank"
            with self.assertRaisesRegex(ValueError, "answer"):
                new_project.scaffold(target, bank, config)
            self.assertFalse(target.exists())

    def test_invalid_config_is_rejected_before_any_files_are_written(self):
        bank, config = load_fixtures()
        config["site_url"] = "javascript:alert(1)"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "invalid-config"
            with self.assertRaisesRegex(ValueError, "site_url"):
                new_project.scaffold(target, bank, config)
            self.assertFalse(target.exists())

    def test_generated_schema_is_one_complete_create_table_statement(self):
        bank, config = load_fixtures()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            new_project.scaffold(target, bank, config)
            sql = (target / "site/schema.sql").read_text(encoding="utf-8").strip()
            self.assertEqual(len(sql.splitlines()), 1)
            self.assertEqual(
                sql,
                "CREATE TABLE app.quiz_state ( owner_id text PRIMARY KEY, "
                "state jsonb NOT NULL, version integer NOT NULL DEFAULT 1, "
                "updated_at timestamptz NOT NULL DEFAULT now() );",
            )

    def test_generated_backend_has_no_cloud_ids_descriptors_or_personal_paths(self):
        bank, config = load_fixtures()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            new_project.scaffold(target, bank, config)
            backend_files = [
                target / "site/function/index.ts",
                target / "site/function/routes.mjs",
                target / "site/schema.sql",
            ]
            for path in backend_files:
                with self.subTest(path=path.name):
                    content = path.read_text(encoding="utf-8")
                    self.assertIsNone(re.search(r"app-[0-9a-f]{32}", content))
                    self.assertIsNone(re.search(r"[A-Za-z]:[\\/]", content))
            self.assertEqual(list(target.rglob(".qoder.site")), [])

    def test_scaffolder_runs_from_a_relocated_skill_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            portable = Path(directory) / "portable"
            skill = portable / "skills/quiz-builder"
            shutil.copytree(
                ROOT / "skills/quiz-builder",
                skill,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            target = Path(directory) / "output"
            program = """
import importlib
import json
import sys
from pathlib import Path
module = importlib.import_module(sys.argv[1])
bank = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
config = json.loads(Path(sys.argv[4]).read_text(encoding='utf-8'))
paths = module.scaffold(Path(sys.argv[2]), bank, config, with_backend=False)
print(len(paths))
"""
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    program,
                    "skills.quiz-builder.scripts.new_project",
                    str(target),
                    str(BANK_PATH),
                    str(CONFIG_PATH),
                ],
                cwd=portable,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "3")
            self.assertTrue((target / "互动刷题页.html").is_file())


@unittest.skipUnless(shutil.which("node"), "Node.js is required for backend route tests")
class BackendRoutesTest(unittest.TestCase):
    def test_generated_routes_enforce_owner_scope_and_conditional_versions(self):
        bank, config = load_fixtures()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            new_project.scaffold(target, bank, config)
            program = r"""
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
const { application } = await import(pathToFileURL(process.argv[2]).href);
class BackendError extends Error {
  constructor(code, status) { super(code); this.code = code; this.status = status; }
}
class Database {
  constructor() { this.rows = []; }
  from(table) {
    assert.equal(table, 'quiz_state');
    return {
      select: () => ({
        eq: (field, value) => ({
          limit: async () => ({ data: this.rows.filter(row => row[field] === value).map(row => ({...row})) })
        })
      }),
      insert: values => {
        this.rows.push({...values});
        return { select: async () => ({ data: [{version: values.version}] }) };
      },
      update: values => ({
        eq: (field, value) => ({
          eq: (otherField, otherValue) => ({
            select: async () => {
              const row = this.rows.find(item => item[field] === value && item[otherField] === otherValue);
              if (!row) return {data: []};
              Object.assign(row, values);
              return {data: [{version: row.version}]};
            }
          })
        })
      })
    };
  }
}
const db = new Database();
const handle = application({db, requireUser: ctx => ctx.user, BackendError});
const state = {log: [], marks: [], sessions: [], coach: {}, sched: {}};
function context(method, body, user, version = 0) {
  return {
    user,
    request: new Request('https://quiz.example/functions/v1/app/api/state', {
      method,
      headers: {'content-type': 'application/json'},
      ...(body === undefined ? {} : {body: JSON.stringify({state: body, version})})
    })
  };
}
const alice = {id: 'owner-alice'};
const bob = {id: 'owner-bob'};
let response = await handle(context('GET', undefined, alice));
assert.deepEqual(await response.json(), {state: null, version: 0});
response = await handle(context('PUT', state, alice));
assert.equal(response.status, 200);
assert.deepEqual(await response.json(), {version: 1});
response = await handle(context('GET', undefined, bob));
assert.deepEqual(await response.json(), {state: null, version: 0});
response = await handle(context('PUT', state, bob));
assert.deepEqual(await response.json(), {version: 1});
await assert.rejects(
  () => handle(context('PUT', state, alice)),
  error => error.code === 'write_conflict' && error.status === 409
);
const updated = {...state, marks: ['demo-single-001']};
response = await handle(context('PUT', updated, alice, 1));
assert.deepEqual(await response.json(), {version: 2});
response = await handle(context('GET', undefined, alice));
const saved = await response.json();
assert.equal(saved.version, 2);
assert.deepEqual(saved.state, updated);
response = await handle(context('GET', undefined, bob));
assert.deepEqual((await response.json()).state, state);
"""
            result = subprocess.run(
                [shutil.which("node"), "--input-type=module", "-", str(target / "site/function/routes.mjs")],
                input=program,
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")


if __name__ == "__main__":
    unittest.main()
