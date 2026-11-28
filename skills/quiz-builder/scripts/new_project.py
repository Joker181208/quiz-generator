"""Scaffold a portable quiz project from a canonical bank and JSON config."""

from __future__ import annotations

import json
from pathlib import Path

if __package__:
    from . import build_quiz
else:  # Allow importing this file from a relocated skill's scripts directory.
    import build_quiz

BACKEND_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "backend"


def scaffold(
    target: str | Path,
    bank: dict,
    config: dict,
    with_backend: bool = True,
) -> list[Path]:
    """Validate inputs, then write a local quiz and optional backend project.

    The root HTML is always self-contained. With a backend, the same cloud-mode
    page is also written under ``site/web`` alongside owner-scoped state routes.
    Invalid bank/config data raises before the target directory is created.
    """
    target = Path(target)
    mode = "cloud" if with_backend else "local"
    page = build_quiz.build(bank, config, mode)

    # Serialize and read every input before writing so malformed data or missing
    # packaged assets cannot leave a partially scaffolded project.
    bank_json = json.dumps(bank, ensure_ascii=False, indent=2) + "\n"
    config_json = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    outputs: list[tuple[Path, str | bytes]] = [
        (target / "bank.json", bank_json),
        (target / "config.json", config_json),
        (target / "互动刷题页.html", page),
    ]
    if with_backend:
        backend_files = {
            "index.ts": target / "site/function/index.ts",
            "routes.mjs": target / "site/function/routes.mjs",
            "schema.sql": target / "site/schema.sql",
        }
        backend_content = {
            name: (BACKEND_ASSETS / name).read_bytes() for name in backend_files
        }
        outputs.append((target / "site/web/index.html", page))
        outputs.extend(
            (destination, backend_content[name])
            for name, destination in backend_files.items()
        )

    for destination, content in outputs:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            destination.write_bytes(content)
        else:
            destination.write_text(content, encoding="utf-8")
    return [destination for destination, _ in outputs]


__all__ = ["scaffold"]
