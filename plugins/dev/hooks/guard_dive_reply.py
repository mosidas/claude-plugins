#!/usr/bin/env python3
"""dive のセッションで、統括の応答の終わりに track 1.・3. の応答の決まりを見る Stop hook。

見ること(応答は入力の `last_assistant_message`):
- gate-inspect: ゲート(dev:gate)が「マージ可」を返した後の最初の応答に、ゲートの判定の `- 点検:` の行
  (guard_gate.py が報告から残す)が字句どおり(空白の有無は問わない)に無ければ止め、写す行を示す。止めるのは
  1 回だけで、続きの応答(`stop_hook_active`)では止めない。
- task-announce: 結びつけたタスク(record_dive.py が残す)の id が、結びつけた後の最初の応答に無ければ知らせる。
- skip-final: Backlog.md が初期化されていないセッションで、応答に起票を飛ばす文(「いない」「いなかった」のどちらの
  時制も当たる)が無ければ知らせる。どの応答が最後の報告かは hook に分からないので知らせるにとどめる。
- gate-missing: `gh pr create` が成功した後、ゲートを起動しないまま応答を終えるとき、1 回だけ知らせる。

入出力の契約:
  標準入力  UTF-8 の Stop の JSON(`last_assistant_message`・`stop_hook_active`・`session_id` を読む)
  exit 0    常に
  標準出力  止めるときは `{"decision": "block", "reason": …}` を、知らせるだけのときは
            `{"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": …}}` を ASCII で 1 つ書く
  標準エラー hook 自身の想定外の例外のときだけ、例外の型名を 1 行書く

dive の目印の無いセッションでは何もしない。知らせる・止めるのどちらも、同じターンの続きの応答を書かせる。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state as ds  # noqa: E402

HOOK = "guard_dive_reply"
SKIPPED = re.compile(r"Backlog\.md ?が初期化されていな(い|かった)ため、タスクの起票を飛ばし")
SKIPPED_TEXT = "Backlog.mdが初期化されていないため、タスクの起票を飛ばし、PRだけで進めました。"

GATE_INSPECT = (
    "track: ゲートが「マージ可」を返した。承認を求める報告(承認とみなしたときはマージの後の報告)に、ゲートの判定の "
    "`- 点検:` の行を書き換えずに写す: {line}"
)
TASK_ANNOUNCE = "track: 結びつけたタスクの id を、タスクの題と並べて本人への返答に書く: {task}"
SKIP_FINAL = "track: 最後の報告にも「{text}」と書く。"
GATE_MISSING = (
    "track: PR を作った後、マージの前に、サブエージェント dev:gate を run_in_background: false で起動する。"
    "渡すのは、リポジトリの絶対パス・base の ref・PR 本文のファイルである。"
)


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def check(payload: dict, directory: Path, message: str) -> list[ds.Finding]:
    findings = []
    active = payload.get("stop_hook_active") is True
    report = ds.read_state(directory, "gate-report")
    if report:
        try:
            data = json.loads(report)
        except ValueError:
            data = {}
        line = data.get("line") if isinstance(data.get("line"), str) else None
        if data.get("merge") is True and line and not data.get("acknowledged"):
            if squeeze(line) in squeeze(message) or active:
                data["acknowledged"] = True
                ds.write_state(directory, "gate-report", json.dumps(data, ensure_ascii=False))
            else:
                findings.append(ds.Finding("gate-inspect", "block", GATE_INSPECT.format(line=line)))
    task = (ds.read_state(directory, "task") or "").strip()
    if task and not (ds.read_state(directory, "task-announced") or "").strip():
        ds.write_state(directory, "task-announced", "1")
        if not re.search(rf"(?i){re.escape(task)}(?!\d)", message):
            findings.append(ds.Finding("task-announce", "notice", TASK_ANNOUNCE.format(task=task)))
    state = (ds.read_state(directory, "backlog") or "").strip()
    if state == ds.MISSING and not active and not SKIPPED.search(message):
        findings.append(ds.Finding("skip-final", "notice", SKIP_FINAL.format(text=SKIPPED_TEXT)))
    if (ds.read_state(directory, "pr-created") or "").strip() == "pending":
        ds.write_state(directory, "pr-created", "notified")
        findings.append(ds.Finding("gate-missing", "notice", GATE_MISSING))
    return findings


def main() -> None:
    payload = ds.read_payload(sys.stdin.buffer)
    if payload is None or payload.get("hook_event_name") != "Stop":
        return
    directory = ds.dive_dir(payload)
    message = payload.get("last_assistant_message")
    if directory is None or not isinstance(message, str):
        return
    findings = check(payload, directory, message)
    if any(f.decision == "block" for f in findings):
        for finding in findings:
            ds.log_check(payload, HOOK, finding.check, finding.decision)
        json.dump({"decision": "block", "reason": "\n".join(f.message for f in findings)}, sys.stdout, ensure_ascii=True)
        return
    ds.emit_context(payload, HOOK, "Stop", findings)


if __name__ == "__main__":
    ds.run(main, HOOK)
