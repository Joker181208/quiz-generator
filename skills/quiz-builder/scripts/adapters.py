"""Adapt legacy question banks to the canonical quiz-builder shape."""

from __future__ import annotations

import copy
import re
from typing import Any

try:
    from .bank_schema import QUESTION_TYPES
except ImportError:  # Direct execution from the scripts directory.
    from bank_schema import QUESTION_TYPES

_LEGACY_ID = re.compile(r"c(\d+)q(\d+)")


def _number(question: dict) -> Any:
    return question.get("no", question.get("num", "?"))


def _counts(questions: list[dict]) -> dict:
    return {
        "total": len(questions),
        **{
            question_type: sum(q.get("type") == question_type for q in questions)
            for question_type in QUESTION_TYPES
        },
    }


def _options(value: Any, number: Any) -> dict:
    if isinstance(value, dict):
        return copy.deepcopy(value)
    if not isinstance(value, list):
        return copy.deepcopy(value)
    options = {}
    for item in value:
        if not isinstance(item, dict) or "key" not in item or "text" not in item:
            raise ValueError(f"q{number} options: 旧选项必须包含 key 和 text")
        key = item["key"]
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"q{number} options: 选项 key 必须为非空字符串")
        if key in options:
            raise ValueError(f"q{number} options: 选项 key 重复：{key}")
        options[key] = copy.deepcopy(item["text"])
    return options


def _source_page(question: dict) -> Any:
    if "source_page" in question:
        return copy.deepcopy(question["source_page"])
    sources = question.get("sources")
    if isinstance(sources, str):
        match = re.match(r"\s*(\d+)", sources)
        if match:
            return int(match.group(1))
    return None


def _adapt_question(question: Any, index: int, *, legacy_id: bool) -> dict:
    if not isinstance(question, dict):
        raise ValueError(f"q{index + 1} question: 必须是对象")
    number = _number(question)
    out = copy.deepcopy(question)
    match = _LEGACY_ID.fullmatch(str(question.get("id", "")))
    if legacy_id or match:
        chapter = question.get("chapter")
        local_number = question.get("num")
        if match:
            chapter = int(match.group(1))
            local_number = int(match.group(2))
        if type(chapter) is not int or type(local_number) is not int:
            raise ValueError(f"q{number} id: 必须是 c<章节>q<题号> 格式")
        out["id"] = str(chapter * 100 + local_number)
    if "no" not in out and "num" in out:
        out["no"] = out["num"]
    out["options"] = _options(question.get("options"), number)
    if isinstance(out.get("answer"), str):
        out["answer"] = [out["answer"]]
    out.setdefault("answerText", "")
    out.setdefault("explanation", "")
    out.setdefault("source_page", _source_page(question))
    out.setdefault("review_flags", [])
    out.pop("chapter", None)
    out.pop("sources", None)
    return out


def adapt_legacy_array(bank: Any) -> dict:
    """Map a legacy FDE array to canonical fields and derive bank counts.

    Legacy ids such as ``c1q1`` become string ids (``"101"``). The original
    ``num`` is retained alongside canonical ``no`` for compatibility.
    """
    if not isinstance(bank, list):
        raise ValueError("bank: 旧版题库必须是数组")
    questions = [_adapt_question(q, i, legacy_id=True) for i, q in enumerate(bank)]
    return {
        "title": "旧版导入题库",
        "subtitle": "由旧版题目数组自动适配",
        "source": "旧版题库导入",
        "exam_date": None,
        "counts": _counts(questions),
        "questions": questions,
        "pending_review": [],
    }


def adapt_wrapped_bank(bank: Any) -> dict:
    """Normalize wrapped questions while preserving bank review metadata."""
    if not isinstance(bank, dict):
        raise ValueError("bank: 包装题库必须是对象")
    out = copy.deepcopy(bank)
    questions = out.get("questions")
    if not isinstance(questions, list):
        raise ValueError("bank questions: 必须是数组")
    out["questions"] = [
        _adapt_question(q, i, legacy_id=False) for i, q in enumerate(questions)
    ]
    id_map = {
        question["id"]: adapted["id"]
        for question, adapted in zip(questions, out["questions"])
        if isinstance(question, dict)
        and isinstance(question.get("id"), str)
        and isinstance(adapted.get("id"), str)
    }
    pending_review = out.get("pending_review")
    if isinstance(pending_review, list):
        out["pending_review"] = [
            id_map.get(item, item) if isinstance(item, str) else item
            for item in pending_review
        ]
    out.setdefault("title", "旧版导入题库")
    out.setdefault("subtitle", "由包装题库自动适配")
    out.setdefault("source", "旧版题库导入")
    out.setdefault("exam_date", None)
    out.setdefault("counts", _counts(out["questions"]))
    out.setdefault("pending_review", [])
    return out
