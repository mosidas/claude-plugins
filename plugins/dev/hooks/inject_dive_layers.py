#!/usr/bin/env python3
"""`/dev:dive` の起動時に、Backlog.md の状態の行と、連携の層(track)・ドメインの層(domain)・標準と流行の層(standards)の本文を注入する UserPromptExpansion hook。

dive の playbook は backlog のタスクと PR も、対象リポジトリのドメインの文書も、有効な標準と流行のプラグインも扱わないため、起動のたびに
`skills/track/SKILL.md`・`skills/domain/SKILL.md`・`skills/standards/SKILL.md` の本文をこの順に併せて読ませる。
Backlog.md が使えるかは hook が `backlog task list` を走らせて決め、本文の前に状態の行として書く。
モデルに判定を任せると、未初期化のときに起票を省いたことを本人に伝えない経路が残るためである。

入出力の契約:
  標準入力  UTF-8 の UserPromptExpansion の JSON(`hook_event_name`・`command_name`・`cwd` を読む)
  exit 0    検査を終えたとき(注入するときもしないときも)。セッションを止めない
  exit 1    hook 自身の想定外の例外。標準エラーに例外の型名だけを 1 行書く
  標準出力  `hook_event_name` が UserPromptExpansion で `command_name` が dev:dive なら、
            `{"hookSpecificOutput": {"hookEventName": "UserPromptExpansion", "additionalContext": <PREFACE・状態の行・本文>}}`
            を ASCII の JSON で書く。本文の `${CLAUDE_PLUGIN_ROOT}` はプラグインの絶対パスに置き換える。状態は、CLI が通れば使える、CLI が非 0 で終わったか無ければ初期化されていない、
            打ち切り・想定外の出力・cwd が使えないときは確認できない、とする。
            ほかの起動・読めない入力・3 つの層の SKILL.md のどれかが読めないときは何も書かず、CLI も呼ばない
  状態      注入するときは、`${CLAUDE_PLUGIN_DATA}/dive/<session_id>/backlog` に状態(ready・missing・unknown)を書く。
            dev の検査の hook はこのファイルを dive の目印として読む(dive_state.py)
  標準エラー 状態を使えるにしなかった理由と、SKILL.md が読めなかったことを `error.type` 付きの 1 行で書く
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state  # noqa: E402
from inject_reread_notes import TRACK, NotListed, in_progress_tasks, log_not_listed, read_payload, work_dir  # noqa: E402

# plugins/respond/hooks/inject_respond.py と同じ正規表現。respond のプラグインは dev と別に導入されるので import できない
FRONTMATTER_RE = re.compile(r"^---[^\S\r\n]*\r?\n[\s\S]*?\r?\n---[^\S\r\n]*(?:\r?\n|$)")

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SKILLS = PLUGIN_ROOT / "skills"
LAYERS = (TRACK, SKILLS / "domain" / "SKILL.md", SKILLS / "standards" / "SKILL.md")

PREFACE = "dev プラグイン: /dev:dive の作業に、次の 3 つの層(連携の層 track・ドメインの層 domain・標準と流行の層 standards)を併せて適用する。\n"
READY = "Backlog.md: 使える(`backlog task list` が通った)。1. から行う。"
MISSING = "Backlog.md: 初期化されていない(`backlog task list` が失敗した)。1. の 1 の「初期化されていない」に当たる。"
UNKNOWN = "Backlog.md: hook では確認できなかった。1. の 1 を自分で行う。"
MISSING_ERRORS = frozenset({"backlog_exit", "backlog_not_found"})
MARKS = {READY: dive_state.READY, MISSING: dive_state.MISSING, UNKNOWN: dive_state.UNKNOWN}


def backlog_state(payload: dict) -> str:
    try:
        in_progress_tasks(work_dir(payload))
    except NotListed as e:
        log_not_listed(e, "inject_dive_layers: Backlog.md を使えると判定しない")
        return MISSING if e.error_type in MISSING_ERRORS else UNKNOWN
    return READY


def mark_dive(payload: dict, state: str) -> None:
    """dive の目印と Backlog.md の状態を書く。置き場を使えなければ何もしない。"""
    directory = dive_state.state_dir(payload, "dive", create=True)
    if directory is not None:
        dive_state.write_state(directory, "backlog", MARKS[state])


def main() -> int:
    payload = read_payload(sys.stdin.buffer)
    if (
        payload is None
        or payload.get("hook_event_name") != "UserPromptExpansion"
        or payload.get("command_name") != "dev:dive"
    ):
        return 0
    try:
        body = "\n\n".join(
            FRONTMATTER_RE.sub("", layer.read_text(encoding="utf-8"), count=1).strip("\r\n") for layer in LAYERS
        ).replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN_ROOT))
    except (OSError, UnicodeDecodeError):
        sys.stderr.buffer.write("inject_dive_layers: 注入しない error.type=skill_unreadable\n".encode("utf-8"))
        sys.stderr.buffer.flush()
        return 0
    state = backlog_state(payload)
    mark_dive(payload, state)
    context = PREFACE + state + "\n\n" + body
    json.dump({"hookSpecificOutput": {"hookEventName": "UserPromptExpansion", "additionalContext": context}}, sys.stdout)
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:  # noqa: BLE001  hook 自身の不具合でセッションを止めない。入力と CLI の出力は書かない
        sys.stderr.buffer.write(f"inject_dive_layers: 内部エラー {type(e).__name__}\n".encode("utf-8"))
        sys.stderr.buffer.flush()
        code = 1
    sys.exit(code)
