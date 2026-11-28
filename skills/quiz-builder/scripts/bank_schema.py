"""Load and validate the canonical quiz-builder question bank.

Answers are arrays of option keys. Judge answers use ``["T"]`` or ``["F"]``;
subjective questions may use an empty answer array but require ``answerText``.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

QUESTION_TYPES = ("single", "multi", "judge", "subject")
BANK_FIELDS = (
    "title",
    "subtitle",
    "source",
    "exam_date",
    "counts",
    "questions",
    "pending_review",
)
QUESTION_FIELDS = (
    "id",
    "no",
    "type",
    "stem",
    "options",
    "answer",
    "answerText",
    "explanation",
    "source_page",
    "review_flags",
)
COUNT_FIELDS = ("total", *QUESTION_TYPES)


class _JSONObject(dict):
    """Retain duplicate-key metadata that the standard JSON decoder discards."""

    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        super().__init__()
        self.duplicate_keys: list[str] = []
        for key, value in pairs:
            if key in self:
                self.duplicate_keys.append(key)
            self[key] = value


def load_bank(path: str | Path) -> dict:
    """Read a UTF-8 JSON bank, raising a clear ValueError when it is unreadable."""
    try:
        with Path(path).open("r", encoding="utf-8-sig") as handle:
            bank = json.load(handle, object_pairs_hook=_JSONObject)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"题库 JSON 无法读取（{path}）：{exc}") from exc

    if not isinstance(bank, dict):
        raise ValueError("题库 JSON 顶层必须是对象")
    return bank


def _label(question: Any, index: int) -> str:
    if isinstance(question, dict):
        no = question.get("no")
        if isinstance(no, (str, int)) and not isinstance(no, bool):
            return f"第 {no} 题"
    return f"第 {index + 1} 题"


def _error(errors: list[str], label: str, field: str, message: str) -> None:
    errors.append(f"{label}：{field} {message}")


def validate_bank(bank: Any) -> list[str]:
    """Return deterministic, field-level validation errors; an empty list is valid."""
    errors: list[str] = []
    if not isinstance(bank, dict):
        return ["题库：bank 必须是 JSON 对象"]

    for field in BANK_FIELDS:
        if field not in bank:
            _error(errors, "题库", field, "缺失")

    for field in ("title", "subtitle", "source"):
        value = bank.get(field)
        if not isinstance(value, str) or not value.strip():
            _error(errors, "题库", field, "必须为非空字符串")

    exam_date = bank.get("exam_date")
    if exam_date is not None and (
        not isinstance(exam_date, str) or not exam_date.strip()
    ):
        _error(errors, "题库", "exam_date", "必须为非空字符串或 null")

    pending_review = bank.get("pending_review")
    if not isinstance(pending_review, list) or not all(
        isinstance(item, str) for item in pending_review
    ):
        _error(errors, "题库", "pending_review", "必须是字符串数组")

    questions = bank.get("questions")
    if not isinstance(questions, list):
        _error(errors, "题库", "questions", "必须是数组")
        questions = []

    actual_types = Counter(
        question.get("type")
        for question in questions
        if isinstance(question, dict) and question.get("type") in QUESTION_TYPES
    )
    counts = bank.get("counts")
    if not isinstance(counts, dict):
        _error(errors, "题库", "counts", "必须是对象")
    else:
        expected_counts = {"total": len(questions), **actual_types}
        for field in COUNT_FIELDS:
            value = counts.get(field)
            expected = expected_counts.get(field, 0)
            if type(value) is not int or value < 0:
                _error(errors, "题库", f"counts.{field}", "必须为非负整数")
            elif value != expected:
                _error(
                    errors,
                    "题库",
                    f"counts.{field}",
                    f"与实题不一致：应为 {expected}，当前为 {value}",
                )
        for field in counts:
            if field not in COUNT_FIELDS:
                _error(errors, "题库", f"counts.{field}", "不是已知统计字段")

    seen_ids: set[str] = set()
    seen_numbers: set[int] = set()
    for index, question in enumerate(questions):
        label = _label(question, index)
        if not isinstance(question, dict):
            _error(errors, label, "question", "必须是对象")
            continue

        for field in QUESTION_FIELDS:
            if field not in question:
                _error(errors, label, field, "缺失")

        question_id = question.get("id")
        if not isinstance(question_id, str) or not question_id.strip():
            _error(errors, label, "id", "必须为非空字符串")
        elif question_id in seen_ids:
            _error(errors, label, "id", f"重复：{question_id}")
        else:
            seen_ids.add(question_id)

        number = question.get("no")
        if type(number) is not int:
            _error(errors, label, "no", "必须是整数")
        elif number in seen_numbers:
            _error(errors, label, "no", f"重复：{number}")
        else:
            seen_numbers.add(number)

        question_type = question.get("type")
        if question_type not in QUESTION_TYPES:
            _error(
                errors,
                label,
                "type",
                f"必须是 {'/'.join(QUESTION_TYPES)} 之一",
            )

        for field in ("stem", "explanation"):
            value = question.get(field)
            if not isinstance(value, str) or not value.strip():
                _error(errors, label, field, "必须为非空字符串")

        answer_text = question.get("answerText")
        if not isinstance(answer_text, str):
            _error(errors, label, "answerText", "必须是字符串")
        elif question_type == "subject" and not answer_text.strip():
            _error(errors, label, "answerText", "主观题不能为空")

        options = question.get("options")
        options_valid = isinstance(options, dict)
        if not options_valid:
            _error(errors, label, "options", "必须是选项 key 到文本的对象")
        else:
            duplicate_keys = getattr(options, "duplicate_keys", [])
            if duplicate_keys:
                _error(
                    errors,
                    label,
                    "options",
                    f"存在重复 key：{', '.join(duplicate_keys)}",
                )
            for key, value in options.items():
                if not isinstance(key, str) or not key.strip():
                    _error(errors, label, "options", "选项 key 必须为非空字符串")
                if not isinstance(value, str) or not value.strip():
                    _error(errors, label, f"options.{key}", "选项文本必须为非空字符串")

        review_flags = question.get("review_flags")
        if not isinstance(review_flags, list) or not all(
            isinstance(flag, str) for flag in review_flags
        ):
            _error(errors, label, "review_flags", "必须是字符串数组")

        answers = question.get("answer")
        if not isinstance(answers, list):
            _error(errors, label, "answer", "必须是选项 key 数组")
            continue

        if any(not isinstance(answer, str) or not answer.strip() for answer in answers):
            _error(errors, label, "answer", "每项必须为非空字符串")
            continue
        if len(set(answers)) != len(answers):
            _error(errors, label, "answer", "不能包含重复选项 key")
        if question_type in ("single", "multi", "judge") and not answers:
            _error(errors, label, "answer", "不能为空")
        if question_type == "single" and len(answers) > 1:
            _error(errors, label, "answer", "单选题必须且只能有一个答案")
        if question_type == "judge" and answers not in (["T"], ["F"]):
            _error(errors, label, "answer", '判断题必须为 ["T"] 或 ["F"]')
        if options_valid:
            for index, answer in enumerate(answers):
                if answer not in options:
                    _error(
                        errors,
                        label,
                        f"answer[{index}]",
                        f"引用了不存在的选项 key：{answer}",
                    )

    if isinstance(pending_review, list):
        seen_pending: set[str] = set()
        for index, question_id in enumerate(pending_review):
            if not isinstance(question_id, str):
                continue
            if question_id in seen_pending:
                _error(errors, "题库", f"pending_review[{index}]", f"重复：{question_id}")
            else:
                seen_pending.add(question_id)
            if question_id not in seen_ids:
                _error(errors, "题库", f"pending_review[{index}]", f"题目 id 不存在：{question_id}")

    return errors
