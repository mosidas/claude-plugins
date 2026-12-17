#!/usr/bin/env python3
"""dive のセッションで、ツールが成功した後に、検査の hook が使う事実を残し、経過を書く節目を知らせる PostToolUse hook
(Bash・Skill・Read)。

残す事実(dive_state.py の置き場):
- task: `backlog task create … -s "In Progress"` の出力か、`backlog task edit <id> -s "In Progress"` の id。結びつけた
  タスクとして guard_bash.py・guard_dive_reply.py・guard_dive_tools.py が読む。タスクが変われば task-announced を消す。
- skills: Skill ツールで読んだ標準と流行のスキルの名前(inject_kickoff.py・guard_dive_tools.py が読む)。
- domain-read: Read か Bash で読んだ `docs/domain/README.md`(guard_dive_tools.py が読む)。
- pr-created: `gh pr create` が成功したら pending にする。ゲートを起動すると guard_gate.py が gated にする。

知らせること(notes-milestone): 結びつけたタスクがあり、`git checkout -b`・`git switch -c`・`git worktree add -b`・
`gh pr create`・`gh pr merge` が成功した後に、同じコマンドで `--append-notes` していなければ、Notes への追記を促す。
設計を決めた・中断した節目と、ゲートの判定が出た節目は、コマンドから分からないので見ない。

入出力の契約:
  標準入力  UTF-8 の PostToolUse の JSON(`tool_name`・`tool_input`・`tool_response`・`session_id` を読む)
  exit 0    常に
  標準出力  知らせるときだけ `{"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": …}}` を書く
  標準エラー hook 自身の想定外の例外のときだけ、例外の型名を 1 行書く

dive の目印の無いセッションと、対象外のツールでは何もしない。PostToolUse は成功したツールの後にだけ発火する。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state as ds  # noqa: E402

HOOK = "record_dive"
STANDARDS = ("secure:secure", "a11y:a11y", "http-api:http-api", "observe:observe", "design-ui:design-ui", "tooling:tooling")
DOMAIN_README = "docs/domain/README.md"
CREATED = re.compile(r"^(?:Task|Created task) (TASK-[0-9]+)\b", re.M | re.I)
MILESTONES = (
    (re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:checkout\s+-b|switch\s+-c|worktree\s+add\b[^\n;&|]*\s-b)\b"), "ブランチを切った"),
    (re.compile(r"\bgh\s+pr\s+create\b"), "PR を作った"),
    (re.compile(r"\bgh\s+pr\s+merge\b"), "マージした"),
)
NOTES = (
    "track: 節目({what})である。`backlog task edit {task} --append-notes \"<したこと・決めたこと・所在>\"` で"
    "Notes に 1 件追記する。所在には、コミットの SHA・PR の URL・ファイルを書く。"
)


def statuses(words: list[str]) -> list[str]:
    from guard_bash import flag_values

    return [s.strip().lower() for s in flag_values(words, "-s", "--status")]


def on_bash(payload: dict, directory: Path, command: str) -> list[ds.Finding]:
    import shell_words as sw

    response = payload.get("tool_response")
    stdout = response.get("stdout") if isinstance(response, dict) else None
    try:
        commands = [sw.strip_prefix(c.words)[0] for c in sw.simple_commands(sw.Scanner(command).words())]
    except ValueError:
        commands = []
    for words in commands:
        if words[:3] == ["backlog", "task", "create"] and "in progress" in statuses(words[3:]):
            m = CREATED.search(stdout) if isinstance(stdout, str) else None
            if m:
                link(directory, m.group(1))
        elif words[:3] == ["backlog", "task", "edit"] and len(words) > 3 and "in progress" in statuses(words[4:]):
            if task := ds.normalize_task(words[3]):
                link(directory, task)
    if DOMAIN_README in command:
        ds.add_line(directory, "domain-read", DOMAIN_README)
    if re.search(r"\bgh\s+pr\s+create\b", command):
        ds.write_state(directory, "pr-created", "pending")
    task = (ds.read_state(directory, "task") or "").strip()
    if not task or "--append-notes" in command:
        return []
    done = [what for pattern, what in MILESTONES if pattern.search(command)]
    return [ds.Finding("notes-milestone", "notice", NOTES.format(what="・".join(done), task=task))] if done else []


def link(directory: Path, task: str) -> None:
    if (ds.read_state(directory, "task") or "").strip() != task:
        ds.write_state(directory, "task", task)
        ds.write_state(directory, "task-announced", "")


def main() -> None:
    payload = ds.read_payload(sys.stdin.buffer)
    if payload is None or payload.get("hook_event_name") != "PostToolUse":
        return
    tool = payload.get("tool_name")
    if tool not in ("Bash", "Skill", "Read"):
        return
    directory = ds.dive_dir(payload)
    if directory is None:
        return
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if tool == "Skill":
        skill = tool_input.get("skill")
        if skill in STANDARDS:
            ds.add_line(directory, "skills", skill)
    elif tool == "Read":
        path = tool_input.get("file_path")
        if isinstance(path, str) and path.endswith("/" + DOMAIN_README):
            ds.add_line(directory, "domain-read", path)
    elif isinstance(tool_input.get("command"), str):
        ds.emit_context(payload, HOOK, "PostToolUse", on_bash(payload, directory, tool_input["command"]))


if __name__ == "__main__":
    ds.run(main, HOOK)
