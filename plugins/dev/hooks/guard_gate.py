#!/usr/bin/env python3
"""ゲート(dev:gate)の起動の入力と、ゲートの報告の形を検査する hook。dive の目印に依らない。

入口:
  PreToolUse(Agent)             subagent_type が dev:gate の起動を見る。
    - gate-background: run_in_background が true なら止める。
    - gate-input: prompt に、git の作業ツリーの絶対パスと、通常のファイルの絶対パスが無ければ止める。
    - gate-head: 作業ツリーの HEAD が PR の head と違えば止める。
    - gate-body: prompt のファイルのどれも PR の本文と同じ内容(merge_gate.py の body_digest)でなければ止める。
      gate-head と gate-body は、origin が github.com で `gh pr view` が今のブランチの PR を返したときだけ見る。
    - 通すときは作業ツリーの控え(`git status --porcelain`・HEAD・refs・worktree の一覧)を残す。dive のセッションなら
      ゲートを起動したことも残す(record_dive.py が書く pr-created を gated にする。guard_dive_reply.py が読む)。
  PreToolUse(SubagentHandback)  agent_type が dev:gate の報告を見る。auto モードの報告はここを通る。
  SubagentStop(^dev:gate$)      `last_assistant_message` に報告があるときだけ同じく見る(default モード)。
    - gate-report: 「## 判定」の 3 行(merge_gate.py の parse_verdict)、見出しの順、指摘の `<ファイル>:<行>`、
      空の節の「なし」、「## 作業の置き場所」の行、判定の語と指摘の件数、`- 点検:` の行と Codex の段の記録の一致、
      Codex の段の起動の後の claude-findings.md の変更を見て、違えば止める。同じゲートを 2 回止めた後は通す。
      報告を失わないためである。
    - gate-tree: 作業ツリーが起動の時点の控えと違えば知らせる。並行する別の作業の変更も拾いうるので止めない。
    - 通すときは、dive のセッションなら判定の語と `- 点検:` の行を残す(guard_dive_reply.py が読む)。

入出力の契約:
  標準入力  UTF-8 の hook の JSON
  exit 0    常に
  標準出力  PreToolUse では止める・知らせるときだけ `permissionDecision: deny` か `additionalContext` の JSON を、
            SubagentStop では止めるときだけ `{"decision": "block", "reason": …}` を ASCII で 1 つ書く
  標準エラー hook 自身の想定外の例外のときだけ、例外の型名を 1 行書く
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state as ds  # noqa: E402

HOOK = "guard_gate"
GH_TIMEOUT = 15
GIT_TIMEOUT = 5
DENY_LIMIT = 2
PATH_RE = re.compile(r"(?<![\w.~/-])/[^\s`'\"、。,，()()「」<>\[\]{}]+")
HEADINGS = ("## 判定", "## 意図", "## 指摘", "### 両方が挙げた指摘", "### Claude だけが挙げた指摘",
            "### Codex CLI だけが挙げた指摘", "## 落とした指摘", "## 作業の置き場所")
FINDING_HEADINGS = HEADINGS[3:6]
ITEM_RE = re.compile(r"^[0-9]+\.\s+`?[^`\s:][^`\s]*:[0-9]+")
NONE_WORD = "なし"
TWO_SEATS = re.compile(r"^- 点検: ?Claude ?と ?Codex ?CLI$")
ONE_SEAT = re.compile(r"^- 点検: ?Claude ?だけ ?[((]Codex ?CLI ?を使えなかった: ?.+[))]$")
PLACE_RE = re.compile(r"^- `?(/[^\s`]+)`?$")
CODEX_START = "codex-start.json"
CODEX_END = "codex-end.json"

BACKGROUND = "gate: ゲートの判定を待ってからマージを決めるので、dev:gate は run_in_background を false にして起動し直す。"
INPUT = (
    "gate: 起動の prompt に、対象リポジトリの作業ツリーの絶対パスと、PR 本文のファイルの絶対パス"
    "(`gh pr view <番号> --json body -q .body` で書く)を書いて起動し直す。足りないもの: {missing}。"
)
HEAD = (
    "gate: 作業ツリー {repo} の HEAD({head})が PR の head({pr_head})と違う。push し忘れか別のブランチである。"
    "作業ツリーを PR の head に合わせてから起動し直す。"
)
BODY = (
    "gate: prompt のファイルのどれも PR の本文と内容が違う。`gh pr view <番号> --json body -q .body > <ファイル>` で"
    "書き直してから起動し直す。"
)
REPORT = "gate: 報告が判定形式と違う。次を直して SubagentHandback をやり直す。\n{problems}"
TREE = (
    "gate: 作業ツリーか .git が、ゲートの起動の時点と違う({items})。ゲートが変えたなら元に戻し、報告に書く。"
)


class Lookup:
    """git と gh への問い合わせ。テストで差し替える。失敗は None で返す。"""

    def git(self, cwd: str, *args: str) -> str | None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        try:
            proc = subprocess.run(["git", "--no-replace-objects", "-C", cwd, *args], capture_output=True, text=True,
                                  timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL, env=env)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        return proc.stdout if proc.returncode == 0 else None

    def worktree(self, path: str) -> bool:
        return (self.git(path, "rev-parse", "--is-inside-work-tree") or "").strip() == "true"

    def head(self, repo: str) -> str | None:
        return (self.git(repo, "rev-parse", "HEAD") or "").strip() or None

    def pr(self, repo: str) -> tuple[str, str] | None:
        """今のブランチの PR の (head, 本文) を返す。origin が github.com でないか引けなければ None。"""
        from merge_gate import repo_key

        origin = (self.git(repo, "remote", "get-url", "origin") or "").strip()
        key = repo_key(origin) if origin else None
        if key is None or not key.startswith("github.com/"):
            return None
        try:
            proc = subprocess.run(["gh", "pr", "view", "--json", "headRefOid,body"], cwd=repo, capture_output=True,
                                  text=True, timeout=GH_TIMEOUT, stdin=subprocess.DEVNULL,
                                  env={**os.environ, "GH_PROMPT_DISABLED": "1"})
            data = json.loads(proc.stdout) if proc.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("headRefOid"), str) or not isinstance(data.get("body"), str):
            return None
        return data["headRefOid"], data["body"]

    def snapshot(self, repo: str) -> dict[str, str | None]:
        return {
            "status": self.git(repo, "status", "--porcelain"),
            "head": self.git(repo, "rev-parse", "HEAD"),
            "refs": self.git(repo, "show-ref"),
            "worktrees": self.git(repo, "worktree", "list", "--porcelain"),
        }


def prompt_paths(prompt: str) -> list[str]:
    return [m.group(0).rstrip(".:;,") for m in PATH_RE.finditer(prompt)]


def launch_findings(tool_input: dict, lookup: Lookup) -> tuple[list[ds.Finding], str | None]:
    """ゲートの起動の検査の結果と、控えを取る作業ツリーを返す。"""
    from merge_gate import body_digest, read_body

    if tool_input.get("run_in_background") is True:
        return [ds.Finding("gate-background", "deny", BACKGROUND)], None
    prompt = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else ""
    paths = prompt_paths(prompt)
    repos = [p for p in paths if os.path.isdir(p) and lookup.worktree(p)]
    files = [p for p in paths if os.path.isfile(p)]
    missing = [name for name, found in (("作業ツリーの絶対パス", repos), ("PR 本文のファイルの絶対パス", files)) if not found]
    if missing:
        return [ds.Finding("gate-input", "deny", INPUT.format(missing="・".join(missing)))], None
    repo = repos[0]
    pr = lookup.pr(repo)
    if pr is None:
        return [], repo
    pr_head, pr_body = pr
    head = lookup.head(repo)
    if head is not None and head != pr_head:
        return [ds.Finding("gate-head", "deny", HEAD.format(repo=repo, head=head[:12], pr_head=pr_head[:12]))], None
    digest = body_digest(pr_body)
    if not any((text := read_body(Path(f))) is not None and body_digest(text) == digest for f in files):
        return [ds.Finding("gate-body", "deny", BODY)], None
    return [], repo


def snapshot_name(repo: str) -> str:
    return "snapshot-" + hashlib.sha256(os.path.realpath(repo).encode("utf-8", "surrogatepass")).hexdigest()[:16] + ".json"


def sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """見出しの並びと、見出しごとの本文の行(空行を除く)を返す。"""
    order: list[str] = []
    body: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        stripped = line.rstrip()
        if re.match(r"^#{1,6}\s", stripped):
            current = stripped
            order.append(current)
            body.setdefault(current, [])
        elif current is not None and stripped.strip():
            body[current].append(stripped)
    return order, body


def file_digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def report_problems(text: str) -> tuple[list[str], object | None, str | None]:
    """報告の形の問題の一覧と、読めた判定(merge_gate.Verdict)と、`- 点検:` の行を返す。"""
    from merge_gate import NotRecorded, parse_verdict, unwrap, verdict_section

    problems: list[str] = []
    verdict = None
    inspect_line = None
    section = verdict_section(text)
    if section is None:
        problems.append("「## 判定」の見出しが無い。")
    else:
        try:
            verdict = parse_verdict(section)
        except NotRecorded:
            problems.append("「## 判定」の 1 行目を `<マージ可 / 差し戻し> <head の SHA(40 桁)>`、続く行を "
                            "`- リポジトリ: <絶対パス>`・`- PR 本文案: <絶対パス>` の形にする。")
        inspect_line = next((line for line in section if line.startswith("- 点検:")), None)
    order, body = sections(text)
    known = [h for h in order if h in HEADINGS]
    if known != list(HEADINGS):
        problems.append("見出しを判定形式の順(" + "・".join(h.lstrip("# ") for h in HEADINGS) + ")に 1 つずつ書く。")
    count = 0
    for heading in FINDING_HEADINGS:
        lines = body.get(heading, [])
        items = [line for line in lines if not line.startswith((" ", "\t"))]
        if not lines:
            problems.append(f"「{heading.lstrip('# ')}」が空である。0 件なら「{NONE_WORD}」と書く。")
        elif items != [NONE_WORD]:
            bad = [line for line in items if not ITEM_RE.match(line)]
            if bad:
                problems.append(f"「{heading.lstrip('# ')}」の指摘は `1. \\`<ファイル>:<行>\\`: <題>` の形で始める"
                                f"(0 件なら「{NONE_WORD}」だけを書く)。")
            count += len(items) - len(bad)
    if "## 落とした指摘" in body and not body["## 落とした指摘"]:
        problems.append("「落とした指摘」が空である。席ごとに件数と理由を書く。")
    if verdict is not None and verdict.approved != (count == 0):
        word = "マージ可" if verdict.approved else "差し戻し"
        problems.append(f"判定が「{word}」なのに、3 つの指摘の節の指摘が {count} 件である。1 件以上なら「差し戻し」、"
                        "0 件なら「マージ可」にする。")
    if inspect_line is None:
        problems.append("「## 判定」に `- 点検:` の行が無い。")
    elif not (TWO_SEATS.match(inspect_line) or ONE_SEAT.match(inspect_line)):
        problems.append("`- 点検:` の行を `Claude と Codex CLI` か `Claude だけ(Codex CLI を使えなかった: <理由>)` の形にする。")
    places = body.get("## 作業の置き場所", [])
    work = None
    for line in places:
        m = PLACE_RE.match(line.strip())
        if m is None or not os.path.isdir(unwrap(m.group(1))):
            problems.append("「作業の置き場所」の行は、実在するディレクトリの絶対パスだけを `- <パス>` の形で書く"
                            "(中のファイルの一覧や注釈を付けない)。")
            break
        if (Path(m.group(1)) / "claude-findings.md").is_file():
            work = Path(m.group(1))
    else:
        if places and work is None:
            problems.append("「作業の置き場所」に claude-findings.md を持つディレクトリ(W)が無い。")
    if work is not None and inspect_line is not None:
        problems += seat_problems(work, inspect_line)
    return problems, verdict, inspect_line


def seat_problems(work: Path, inspect_line: str) -> list[str]:
    """`- 点検:` の行と、gate のスクリプトの Codex の段が W に残した記録を照らす。"""
    problems = []
    start = read_json(work / CODEX_START)
    if start is not None and start.get("sha256") != file_digest(work / "claude-findings.md"):
        problems.append("claude-findings.md が Codex の段を起動した後に変わった。2 席の独立が崩れたので、"
                        "gate のスクリプトの Codex の段を実行し直し、出力の `- 点検:` の行を写す。")
        return problems
    end = read_json(work / CODEX_END)
    expected = end.get("line") if end is not None else None
    if isinstance(expected, str):
        if inspect_line.replace(" ", "") != expected.replace(" ", ""):
            problems.append(f"`- 点検:` の行を、Codex の段が出力した行 `{expected}` のとおりに書く。")
    elif TWO_SEATS.match(inspect_line):
        problems.append("Codex の段の結果が無いのに `Claude と Codex CLI` と書いている。"
                        "`Claude だけ(Codex CLI を使えなかった: <理由>)` の形にする。")
    return problems


def tree_changes(before: dict, after: dict) -> list[str]:
    names = {"status": "変更", "head": "HEAD", "refs": "refs", "worktrees": "worktree"}
    return [names[key] for key in names if before.get(key) != after.get(key)]


def check_report(payload: dict, text: str, lookup: Lookup) -> tuple[list[ds.Finding], object | None, str | None]:
    problems, verdict, inspect_line = report_problems(text)
    findings = []
    if problems:
        findings.append(ds.Finding("gate-report", "deny", REPORT.format(problems="\n".join(f"- {p}" for p in problems))))
    if verdict is not None:
        directory = ds.state_dir(payload, "gate")
        before = read_json(directory / snapshot_name(str(verdict.repo_path))) if directory else None
        if before is not None:
            changed = tree_changes(before, lookup.snapshot(str(verdict.repo_path)))
            if changed:
                findings.append(ds.Finding("gate-tree", "notice", TREE.format(items="・".join(changed))))
    return findings, verdict, inspect_line


def over_limit(payload: dict) -> bool:
    """同じゲートの報告を DENY_LIMIT 回止めたかを返し、止めた回数を 1 つ数える。"""
    directory = ds.state_dir(payload, "gate", create=True)
    agent = payload.get("agent_id")
    if directory is None or not isinstance(agent, str) or not ds.SESSION_ID.fullmatch(agent):
        return False
    name = f"denied-{agent}"
    count = int((ds.read_state(directory, name) or "0").strip() or 0)
    if count >= DENY_LIMIT:
        return True
    ds.write_state(directory, name, str(count + 1))
    return False


def remember_report(payload: dict, verdict: object | None, inspect_line: str | None) -> None:
    directory = ds.dive_dir(payload)
    if directory is None or verdict is None or inspect_line is None:
        return
    ds.write_state(directory, "gate-report", json.dumps({"merge": verdict.approved, "line": inspect_line}, ensure_ascii=False))


def on_launch(payload: dict, tool_input: dict, lookup: Lookup) -> None:
    findings, repo = launch_findings(tool_input, lookup)
    if findings:
        ds.emit_pre_tool_use(payload, HOOK, findings)
        return
    directory = ds.state_dir(payload, "gate", create=True)
    if directory is not None and repo is not None:
        ds.write_state(directory, snapshot_name(repo), json.dumps(lookup.snapshot(repo)))
    if (dive := ds.dive_dir(payload)) is not None:
        ds.write_state(dive, "pr-created", "gated")


def on_handback(payload: dict, text: str, lookup: Lookup) -> None:
    findings, verdict, inspect_line = check_report(payload, text, lookup)
    if any(f.decision == "deny" for f in findings) and over_limit(payload):
        ds.log_check(payload, HOOK, "gate-report", "pass-after-limit")
        findings = [f for f in findings if f.decision != "deny"]
    if not any(f.decision == "deny" for f in findings):
        remember_report(payload, verdict, inspect_line)
    ds.emit_pre_tool_use(payload, HOOK, findings)


def on_subagent_stop(payload: dict, text: str, lookup: Lookup) -> None:
    findings, verdict, inspect_line = check_report(payload, text, lookup)
    denied = [f for f in findings if f.decision == "deny"]
    if denied and not payload.get("stop_hook_active") and not over_limit(payload):
        for finding in denied:
            ds.log_check(payload, HOOK, finding.check, "block")
        reason = "\n".join(f.message for f in denied).replace("SubagentHandback をやり直す", "報告を書き直す")
        json.dump({"decision": "block", "reason": reason}, sys.stdout, ensure_ascii=True)
        return
    remember_report(payload, verdict, inspect_line)


def main(lookup: Lookup | None = None) -> None:
    payload = ds.read_payload(sys.stdin.buffer)
    if payload is None:
        return
    lookup = lookup or Lookup()
    event, tool = payload.get("hook_event_name"), payload.get("tool_name")
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if event == "PreToolUse" and tool == "Agent":
        if tool_input.get("subagent_type") == ds.GATE_AGENT:
            on_launch(payload, tool_input, lookup)
        return
    if payload.get("agent_type") != ds.GATE_AGENT:
        return
    if event == "PreToolUse" and tool == "SubagentHandback" and isinstance(tool_input.get("message"), str):
        on_handback(payload, tool_input["message"], lookup)
    elif event == "SubagentStop" and isinstance(payload.get("last_assistant_message"), str):
        on_subagent_stop(payload, payload["last_assistant_message"], lookup)


if __name__ == "__main__":
    ds.run(main, HOOK)
