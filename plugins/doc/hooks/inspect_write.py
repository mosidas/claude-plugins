#!/usr/bin/env python3
"""日本語の .md を書き込んだ直後に lint.py で検査し、検出を additionalContext で返す PostToolUse hook。

検出が無いとき・対象外のとき・検査できないときは何も書かない。終了コードは常に 0 で、書き込みも完了も止めない。
入力は環境の符号化に依らず UTF-8 のバイト列として読み、出力は ASCII の JSON で書く。
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

LINT_PY = Path(__file__).resolve().parent.parent / "skills" / "write" / "scripts" / "lint.py"
TOOLS = {"Write", "Edit", "MultiEdit"}
MAX_LISTED = 5


def target(payload: object) -> Path | None:
    if not isinstance(payload, dict) or payload.get("tool_name") not in TOOLS:
        return None
    tool_input = payload.get("tool_input")
    value = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(value, str) or not value.lower().endswith(".md"):
        return None
    path = Path(value)
    cwd = payload.get("cwd")
    if not path.is_absolute() and isinstance(cwd, str):
        path = Path(cwd) / path
    return path


def warning(path: Path, findings: list) -> str | None:
    if not findings:
        return None
    words = [f for f in findings if f.category != "space"]
    spaces = len(findings) - len(words)
    lines = [f"{path.name}: slop の候補の語が {len(words)} 件"]
    lines += [f"L{f.line}: 「{f.ng}」→ {f.ok}" for f in words[:MAX_LISTED]]
    script = shlex.quote(str(LINT_PY))
    if len(words) > MAX_LISTED:
        lines.append(f"ほか {len(words) - MAX_LISTED} 件(`python3 {script} {shlex.quote(str(path))}` で全件を表示できる)")
    if spaces:
        lines.append(
            f"英数字と日本語の間の半角スペース: {spaces} か所(`uv run {script} --fix {shlex.quote(str(path))}` で削除できる)"
        )
    return "\n".join(lines)


def main() -> None:
    path = target(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    if path is None:
        return
    sys.path.insert(0, str(LINT_PY.parent))
    import lint

    _, body = lint.read(path)
    if not lint.JAPANESE.search(body):
        return
    message = warning(path, lint.lint_text(body))
    if message:
        json.dump({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}, sys.stdout)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001  hook の不具合と読めない入力で書き込みを止めない
        pass
    sys.exit(0)
