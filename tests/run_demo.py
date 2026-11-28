"""Generate the local, self-contained demo used by the browser smoke runner."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

bank_schema = importlib.import_module("skills.quiz-builder.scripts.bank_schema")
new_project = importlib.import_module("skills.quiz-builder.scripts.new_project")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    bank_path = ROOT / "examples" / "demo-bank.json"
    config_path = ROOT / "examples" / "demo-config.json"
    target = ROOT / "output" / "demo"
    try:
        bank = bank_schema.load_bank(bank_path)
        config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        paths = new_project.scaffold(target, bank, config, with_backend=False)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    page = target / "互动刷题页.html"
    if page not in paths or not page.is_file():
        print(f"ERROR: demo page was not generated: {page}", file=sys.stderr)
        return 1
    print(f"OK: {len(bank['questions'])} questions -> {page}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
