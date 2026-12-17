#!/usr/bin/env python3
"""dive のセッションで、ツールを呼ぶ前に track 1.・domain 1. 4.・standards 1. の決まりを見る PreToolUse hook(全ツール)。

見ること:
- skip-first: Backlog.md が初期化されていない(dive の目印の状態が missing)とき、統括のツールの前に、起票を飛ばす文
  (「Backlog.mdが初期化されていないため、タスクの起票を飛ばし、PRだけで進めます。」)が会話の記録の統括の文に無ければ
  1 回だけ知らせる。止めないのは、同じ応答でツールより前に書いた文が PreToolUse の時点の記録にまだ無いことがあるため
  である(Claude Code 2.1.349 で確かめた)。文を見つけたか知らせたら以後は見ない。記録が無い(`--no-session-persistence`)・
  読めないときは見ない。
- domain-write: Write・Edit・MultiEdit の書く先が、git のルートの `docs/domain/` の下なら、本人の確認を求める。
  Bash の書き込みは見ない。
- first-write: 統括の最初の Write・Edit・MultiEdit のとき、次を 1 回だけ知らせる。
  - domain-unread: 書く先の git のルートに `docs/domain/README.md` があるのに、読んでいない。
  - standards-unread: 標準と流行のスキルのうち、セッションのスキルの一覧(記録の skill_listing)にあって Skill ツールで
    読んでいないものがある。記録が無ければ見ない。
  - task-unlinked: Backlog.md が使えるのに、In Progress にしたタスクが無い。
  読んだか・結びつけたかは record_dive.py が残した事実で見る。

入出力の契約:
  標準入力  UTF-8 の PreToolUse の JSON(`tool_name`・`tool_input`・`session_id`・`agent_id`・`transcript_path` を読む)
  exit 0    常に
  標準出力  止める・確認を求める・知らせるときだけ、`permissionDecision`(deny・ask)か `additionalContext` の JSON を書く
  標準エラー hook 自身の想定外の例外のときだけ、例外の型名を 1 行書く

全ツールで発火するので、dive の目印の無いセッションでは状態のファイルを 1 つ確かめるだけで終わる。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state as ds  # noqa: E402

HOOK = "guard_dive_tools"
WRITES = ("Write", "Edit", "MultiEdit")
SKIPPED = re.compile(r"Backlog\.md ?が初期化されていな(い|かった)ため、タスクの起票を飛ばし")
SKIPPED_TEXT = "Backlog.mdが初期化されていないため、タスクの起票を飛ばし、PRだけで進めます。"
STANDARDS = ("secure:secure", "a11y:a11y", "http-api:http-api", "observe:observe", "design-ui:design-ui", "tooling:tooling")

SKIP_FIRST = (
    "track: Backlog.md が初期化されていない。まだ書いていなければ、本人への応答の 1 行目に「{text}」と書く。"
)
DOMAIN_WRITE = (
    "domain: `docs/domain/` は本人が頼んだときだけ書き換える。頼まれていなければ書かず、直す案(ファイル・今の記述・"
    "直した記述)を最後の報告に書く。"
)
DOMAIN_UNREAD = "domain: 書く前に `{path}` を読み、そこから指すファイルのうち作業に関わるものも読む。"
STANDARDS_UNREAD = "standards: 書く前に、次のスキルを Skill ツールで読む(作業に当てはまりそうかを問わない): {names}"
TASK_UNLINKED = (
    "track: In Progress にしたタスクが無い。`backlog task list --plain` で同じ作業のタスクを探し、あれば "
    "`backlog task edit <id> -s \"In Progress\"`、無ければ `backlog task create \"<題>\" -d \"<目的と完了条件>\" "
    "-s \"In Progress\" --plain` で結びつける。"
)


def toplevel(directory: str) -> str | None:
    here = directory
    while here and not os.path.isdir(here):
        parent = os.path.dirname(here)
        here = parent if parent != here else ""
    if not here:
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        proc = subprocess.run(["git", "-C", here, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                              timeout=5, stdin=subprocess.DEVNULL, env=env)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return os.path.realpath(proc.stdout.strip()) if proc.returncode == 0 and proc.stdout.strip() else None


def skip_first(payload: dict, directory: Path) -> list[ds.Finding]:
    if ds.read_state(directory, "skip-announced") is not None:
        return []
    entries = ds.transcript(payload)
    if entries is None:
        return []
    if any(SKIPPED.search(text) for text in ds.assistant_texts(entries)):
        ds.write_state(directory, "skip-announced", "1")
        return []
    ds.write_state(directory, "skip-announced", "notified")
    return [ds.Finding("skip-first", "notice", SKIP_FIRST.format(text=SKIPPED_TEXT))]


def domain_write(path: str, top: str | None) -> list[ds.Finding]:
    if top is None:
        return []
    rel = os.path.relpath(os.path.realpath(path), top)
    return [ds.Finding("domain-write", "ask", DOMAIN_WRITE)] if rel.startswith("docs" + os.sep + "domain" + os.sep) else []


def first_write(payload: dict, directory: Path, top: str | None, state: str) -> list[ds.Finding]:
    ds.write_state(directory, "first-write", "1")
    findings = []
    read = (ds.read_state(directory, "domain-read") or "").splitlines()
    if top is not None:
        readme = Path(top) / "docs" / "domain" / "README.md"
        if readme.is_file() and not read:
            findings.append(ds.Finding("domain-unread", "notice", DOMAIN_UNREAD.format(path=readme)))
    entries = ds.transcript(payload)
    listed = ds.listed_skills(entries) if entries is not None else None
    if listed is not None:
        done = set((ds.read_state(directory, "skills") or "").splitlines())
        unread = [name for name in STANDARDS if name in listed and name not in done]
        if unread:
            findings.append(ds.Finding("standards-unread", "notice", STANDARDS_UNREAD.format(names="・".join(unread))))
    if state == ds.READY and not (ds.read_state(directory, "task") or "").strip():
        findings.append(ds.Finding("task-unlinked", "notice", TASK_UNLINKED))
    return findings


def main() -> None:
    payload = ds.read_payload(sys.stdin.buffer)
    if payload is None or payload.get("hook_event_name") != "PreToolUse":
        return
    directory = ds.dive_dir(payload)
    if directory is None:
        return
    state = (ds.read_state(directory, "backlog") or "").strip()
    main_agent = not isinstance(payload.get("agent_id"), str)
    findings: list[ds.Finding] = []
    if main_agent and state == ds.MISSING:
        findings += skip_first(payload, directory)
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    path = tool_input.get("file_path")
    if payload.get("tool_name") in WRITES and isinstance(path, str) and os.path.isabs(path):
        top = toplevel(os.path.dirname(path)) if "docs" in path or ds.read_state(directory, "first-write") is None else None
        if "/docs/domain/" in path:
            findings += domain_write(path, top)
        if main_agent and ds.read_state(directory, "first-write") is None:
            findings += first_write(payload, directory, top, state)
    ds.emit_pre_tool_use(payload, HOOK, findings)


if __name__ == "__main__":
    ds.run(main, HOOK)
