"""Validate canonical, legacy-array, or wrapped quiz banks from the command line."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if __package__:
    from . import adapters, bank_schema
else:  # Allow ``python skills/quiz-builder/scripts/validate_bank.py``.
    import adapters
    import bank_schema

_SCHEMA_ERROR = re.compile(r"^(?:第 (.+?) 题|题库)：(.+?) (.+)$")


def _read_bank(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            bank = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"题库 JSON 无法读取（{path}）：{exc}") from exc
    if isinstance(bank, dict):
        # Reuse the schema loader so duplicate option keys remain observable.
        return bank_schema.load_bank(path)
    return bank


def _adapt(bank: Any) -> Any:
    if isinstance(bank, list):
        return adapters.adapt_legacy_array(bank)
    if not isinstance(bank, dict):
        return bank
    questions = bank.get("questions")
    # Canonical objects must reach the validator unchanged. Only a wrapped
    # legacy bank (old ``num`` field, no canonical ``no`` field) is adapted.
    if (
        isinstance(questions, list)
        and questions
        and all(
            isinstance(question, dict)
            and "num" in question
            and "no" not in question
            for question in questions
        )
    ):
        adapted = adapters.adapt_wrapped_bank(bank)
        id_map = {
            question["id"]: str(question["id"])
            for question in adapted["questions"]
            if type(question.get("id")) is int
        }
        for question in adapted["questions"]:
            if type(question.get("id")) is int:
                question["id"] = str(question["id"])
        if isinstance(adapted.get("pending_review"), list):
            adapted["pending_review"] = [
                id_map.get(item, item) if isinstance(item, str) or type(item) is int else item
                for item in adapted["pending_review"]
            ]
        return adapted
    return bank


def _format_error(error: str) -> str:
    if error.startswith("q") and " " in error:
        return f"ERROR {error.replace(' ', ': ', 1)}"
    match = _SCHEMA_ERROR.match(error)
    if match:
        number, field, message = match.groups()
        label = f"q{number}" if number != "题库" else "bank"
        return f"ERROR {label} {field}: {message}"
    return f"ERROR bank: {error}"


def main(argv: list[str] | None = None) -> int:
    # Keep machine-readable output UTF-8 even when Windows uses a GBK console.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="校验 quiz-builder 题库 JSON")
    parser.add_argument("bank", type=Path, help="题库 JSON 路径")
    parser.add_argument("--strict", action="store_true", help="存在校验错误时退出码为 1")
    args = parser.parse_args(argv)

    try:
        bank = _adapt(_read_bank(args.bank))
    except ValueError as exc:
        for line in str(exc).splitlines():
            print(_format_error(line))
        return 1

    errors = bank_schema.validate_bank(bank)
    if errors:
        for error in errors:
            print(_format_error(error))
        return 1 if args.strict else 0

    print(f"OK: {len(bank['questions'])} questions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
