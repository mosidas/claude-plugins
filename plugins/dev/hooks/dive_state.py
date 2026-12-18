"""dev の検査の hook が共有する、セッションの状態・記録・出力の処理。

状態は `${CLAUDE_PLUGIN_DATA}/<種類>/<session_id>/` の下に、1 つの事実を 1 つのファイルで置く。サブエージェントの中の
hook の入力の `session_id` は親のセッションのものなので、親とサブエージェントが同じ置き場を読み書きする。
- `dive/<session_id>/backlog`: `/dev:dive` の起動時に inject_dive_layers.py が書く Backlog.md の状態(ready・missing・
  unknown)。このファイルがあることを dive の目印とする。
- `dive/<session_id>/` のほかのファイル: 結びつけたタスク・読んだスキル・作った PR などの、hook が見た事実。
- `gate/<session_id>/`: ゲート(dev:gate)の起動の時点の作業ツリーの控えと、報告を止めた回数。dive に限らない。

検査の結果は、止めたか知らせたかだけを `${CLAUDE_PLUGIN_DATA}/checks/events.jsonl` に 1 行ずつ残す。コマンド・本文・
パスは書かない。`CLAUDE_PLUGIN_DATA` が無い・置き場を使えないときは、状態を読めないものとして何もしない。
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import time
from pathlib import Path
from typing import BinaryIO

SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
GATE_AGENT = "dev:gate"
READY, MISSING, UNKNOWN = "ready", "missing", "unknown"
TASK_ID = re.compile(r"(?i)\btask-(\d+)\b")
STATE_LIMIT = 64 * 1024


def read_payload(stdin: BinaryIO) -> dict | None:
    """標準入力を UTF-8 の JSON として読む。読めないか dict でなければ None。"""
    try:
        payload = json.loads(stdin.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def owned_dir(path: Path) -> bool:
    """path がリンクでない実際のディレクトリで、この利用者が所有するときだけ True。"""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()


def data_root() -> Path | None:
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    return Path(data) if data else None


def state_dir(payload: dict, kind: str, create: bool = False) -> Path | None:
    """`${CLAUDE_PLUGIN_DATA}/<kind>/<session_id>` を返す。使えなければ None。create なら作る。"""
    root = data_root()
    session = payload.get("session_id")
    if root is None or not isinstance(session, str) or not SESSION_ID.fullmatch(session):
        return None
    path = root / kind / session
    if create:
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            return None
    return path if owned_dir(path) else None


def dive_dir(payload: dict) -> Path | None:
    """dive の目印のあるセッションなら状態のディレクトリを、無ければ None を返す。"""
    path = state_dir(payload, "dive")
    return path if path is not None and (path / "backlog").is_file() else None


def read_state(directory: Path, name: str) -> str | None:
    """状態のファイルを読む。無い・リンク・読めないときは None。"""
    try:
        fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as f:
            data = f.read(STATE_LIMIT)
        return data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def write_state(directory: Path, name: str, text: str) -> None:
    """状態のファイルを置き換える。書けなければ何もしない。"""
    tmp = directory / f".{name}.{os.getpid()}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
        os.replace(tmp, directory / name)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def add_line(directory: Path, name: str, line: str) -> None:
    """状態のファイルに 1 行を足す。同じ行が既にあれば足さない。"""
    lines = (read_state(directory, name) or "").splitlines()
    if line not in lines:
        write_state(directory, name, "\n".join([*lines, line]) + "\n")


def transcript(payload: dict) -> list[dict] | None:
    """`transcript_path` の会話の記録を読む。無い(`--no-session-persistence`)・読めなければ None。"""
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path:
        return None
    entries = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    entries.append(entry)
    except OSError:
        return None
    return entries


def contents(entry: dict, role: str) -> list[dict]:
    """記録の 1 行が role(assistant・user)のメッセージなら、その content の要素を返す。"""
    message = entry.get("message") if entry.get("type") == role else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [c for c in content if isinstance(c, dict)] if isinstance(content, list) else []


def assistant_texts(entries: list[dict]) -> list[str]:
    return [c.get("text", "") for e in entries for c in contents(e, "assistant") if c.get("type") == "text"]


def tool_uses(entries: list[dict]) -> list[dict]:
    return [c for e in entries for c in contents(e, "assistant") if c.get("type") == "tool_use"]


def listed_skills(entries: list[dict]) -> set[str] | None:
    """記録の skill_listing の添付にあるスキルの名前を返す。添付が無ければ None。"""
    names: set[str] | None = None
    for entry in entries:
        attachment = entry.get("attachment") if entry.get("type") == "attachment" else None
        if isinstance(attachment, dict) and attachment.get("type") == "skill_listing":
            names = (names or set()) | {n for n in attachment.get("names") or [] if isinstance(n, str)}
    return names


def normalize_task(text: str) -> str | None:
    """`3`・`task-3`・`TASK-3` を `TASK-3` にする。読めなければ None。"""
    if text.isdigit():
        return f"TASK-{int(text)}"
    m = TASK_ID.fullmatch(text.strip())
    return f"TASK-{int(m.group(1))}" if m else None


def log_check(payload: dict, hook: str, check: str, decision: str) -> None:
    """止めたか知らせたかを events.jsonl に 1 行足す。コマンド・本文・パスは書かない。"""
    root = data_root()
    if root is None:
        return
    directory = root / "checks"
    session = payload.get("session_id")
    entry = {
        "time": round(time.time(), 3),
        "session": session if isinstance(session, str) and SESSION_ID.fullmatch(session) else None,
        "subagent": isinstance(payload.get("agent_id"), str),
        "hook": hook,
        "check": check,
        "decision": decision,
    }
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not owned_dir(directory):
            return
        fd = os.open(directory / "events.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write((json.dumps(entry, ensure_ascii=True) + "\n").encode("ascii"))
    except OSError:
        pass


class Finding:
    """1 つの検査の結果。decision は deny・ask・notice・block のどれか。"""

    RANK = {"notice": 0, "ask": 1, "deny": 2, "block": 2}

    def __init__(self, check: str, decision: str, message: str) -> None:
        self.check, self.decision, self.message = check, decision, message

    def __repr__(self) -> str:
        return f"Finding({self.check!r}, {self.decision!r})"


def emit_pre_tool_use(payload: dict, hook: str, findings: list[Finding]) -> None:
    """PreToolUse の結果を書く。止める > 確認 > 知らせるの強いほうにし、同じ強さの文は改行で連ねる。"""
    if not findings:
        return
    for finding in findings:
        log_check(payload, hook, finding.check, finding.decision)
    top = max(Finding.RANK[f.decision] for f in findings)
    text = "\n".join(f.message for f in findings if Finding.RANK[f.decision] == top)
    output: dict = {"hookEventName": "PreToolUse"}
    if top == 0:
        output["additionalContext"] = text
    else:
        decision = "deny" if top == 2 else "ask"
        output.update(permissionDecision=decision, permissionDecisionReason=text)
    json.dump({"hookSpecificOutput": output}, sys.stdout, ensure_ascii=True)


def emit_context(payload: dict, hook: str, event: str, findings: list[Finding]) -> None:
    """知らせる結果を additionalContext で書く(PostToolUse・SubagentStart・Stop)。"""
    if not findings:
        return
    for finding in findings:
        log_check(payload, hook, finding.check, finding.decision)
    text = "\n".join(f.message for f in findings)
    json.dump({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, sys.stdout, ensure_ascii=True)


def run(main, name: str) -> None:
    """hook の入口。想定外の例外ではツールもセッションも止めず、標準エラーに例外の型名だけを書く。"""
    try:
        main()
    except Exception as e:  # noqa: BLE001  hook 自身の不具合で作業を止めない。入力の中身は書かない
        sys.stderr.buffer.write(f"{name}: 内部エラー {type(e).__name__}\n".encode("utf-8"))
        sys.stderr.buffer.flush()
    sys.exit(0)
