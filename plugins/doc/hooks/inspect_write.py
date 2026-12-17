#!/usr/bin/env python3
"""書き込んだ直後のファイルを検査し、検出を additionalContext で返す PostToolUse hook。

- 日本語の .md は lint.py で検査する。
- .svg か .mmd は、同じ basename の対(`x.mmd` と `x.svg`)がそろっていれば draw-diagram の render.py を引数なしで走らせ、
  止める指摘(exit 1 の行)を返す。注意の行は件数と表示のコマンドだけを書く。render.py が通れば何も書かない。

検出が無いとき・対象外のとき・検査できないときは何も書かない。終了コードは常に 0 で、書き込みも完了も止めない。
入力は環境の符号化に依らず UTF-8 のバイト列として読み、出力は ASCII の JSON で書く。
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
LINT_PY = PLUGIN / "skills" / "write" / "scripts" / "lint.py"
RENDER_PY = PLUGIN / "skills" / "draw-diagram" / "scripts" / "render.py"
TOOLS = {"Write", "Edit", "MultiEdit"}
DIAGRAM_SUFFIXES = {".svg", ".mmd"}
MAX_LISTED = 5
RENDER_TIMEOUT_SECONDS = 8
NOTE_PREFIX = "注意: "


def target(payload: object) -> Path | None:
    if not isinstance(payload, dict) or payload.get("tool_name") not in TOOLS:
        return None
    tool_input = payload.get("tool_input")
    value = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(value, str) or not value.lower().endswith((".md", *DIAGRAM_SUFFIXES)):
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
    command = f"python3 {shlex.quote(str(LINT_PY))} {shlex.quote(str(path))}"
    if len(words) > MAX_LISTED:
        lines.append(f"ほか {len(words) - MAX_LISTED} 件(`{command}` で全件を表示できる)")
    if spaces:
        lines.append(f"英数字と日本語の間の半角スペース: {spaces} か所(`{command}` で位置を表示できる)")
    return "\n".join(lines)


def diagram_pair(path: Path) -> tuple[Path, Path] | None:
    """書いた .svg か .mmd と同じ basename の対が両方あれば (.mmd, .svg) を返す。"""
    if path.suffix.lower() not in DIAGRAM_SUFFIXES:
        return None
    mmd, svg = path.with_suffix(".mmd"), path.with_suffix(".svg")
    return (mmd, svg) if mmd.is_file() and svg.is_file() else None


def diagram_warning(mmd: Path, svg: Path, stderr: str) -> str | None:
    """render.py が exit 1 で返した標準エラーを、止める指摘の行と注意の件数にまとめる。"""
    lines = [line for line in stderr.splitlines() if line.strip()]
    stops = [line for line in lines if not line.startswith(NOTE_PREFIX)]
    notes = len(lines) - len(stops)
    if not stops:
        return None
    command = f"python3 {shlex.quote(str(RENDER_PY))} {shlex.quote(str(mmd))} {shlex.quote(str(svg))}"
    out = [f"{svg.name}: render.py の検査が {len(stops)} 件の指摘で通らない"]
    out += stops[:MAX_LISTED]
    if len(stops) > MAX_LISTED:
        out.append(f"ほか {len(stops) - MAX_LISTED} 件(`{command}` で全件を表示できる)")
    if notes:
        out.append(f"注意: {notes} 件(`{command}` で表示できる)")
    return "\n".join(out)


def inspect_diagram(path: Path) -> str | None:
    pair = diagram_pair(path)
    if pair is None:
        return None
    proc = subprocess.run(
        [sys.executable, str(RENDER_PY), *map(str, pair)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=RENDER_TIMEOUT_SECONDS,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if proc.returncode == 0:
        return None
    return diagram_warning(*pair, proc.stderr)


def inspect_markdown(path: Path) -> str | None:
    sys.path.insert(0, str(LINT_PY.parent))
    import lint

    body = lint.read(path)
    if not lint.JAPANESE.search(body):
        return None
    return warning(path, lint.lint_text(body))


def main() -> None:
    path = target(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    if path is None:
        return
    message = inspect_markdown(path) if path.suffix.lower() == ".md" else inspect_diagram(path)
    if message:
        json.dump({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}, sys.stdout)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001  hook の不具合と読めない入力で書き込みを止めない
        pass
    sys.exit(0)
