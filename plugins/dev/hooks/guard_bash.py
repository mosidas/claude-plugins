#!/usr/bin/env python3
"""ゲート(dev:gate)の中の Bash と、dive のセッションの backlog・git・gh の Bash を実行前に検査する PreToolUse hook(Bash)。

ゲートの中(入力の `agent_type` が dev:gate)で見ること。dive の目印に依らない:
- gate-var: 同じコマンドで代入していない `$W`・`$C`(`${W}`・`${C}`)の参照を止める。シェル変数は Bash の呼び出しを
  またいで残らず、空の変数のパスは `/claude` のような別の場所を指す。
- gate-timeout: `codex exec` か gate のスクリプトの Codex の段を、timeout 600000 未満か背景で走らせるのを止める。

dive の目印(dive_state.py)のあるセッションで見ること:
- backlog-place: backlog のコマンドを、セッションを始めたディレクトリ(`CLAUDE_PROJECT_DIR`)と別のリポジトリか、
  linked worktree で実行するのを止める。
- backlog-missing: Backlog.md が初期化されていないセッションの `backlog task create`・`backlog task edit` を止める。
- backlog-notes: `backlog task edit` の `--notes` を止める。既存の Notes を置き換えるためである。
- backlog-commit: 既定のブランチでないブランチの `git commit` に `backlog/` の下の変更が入るなら止める。
- branch-name: `gh pr create` の head のブランチが `<type>/<TASK-id>-<slug>`(タスクが無ければ `<type>/<slug>`)の形で
  ないか、結びつけたタスクの id を持たなければ止める。
- pr-task: 結びつけたタスクがあるとき、`gh pr create`・`gh pr edit` の本文に `タスク: <TASK-id>` の行が無ければ止める。
  `gh pr create` の本文を読めない(`--fill`・エディタ)ときは知らせる。
- merge-route: `gh api` の `pulls/<n>/merge` と、既定のブランチへの `git push` を知らせる。
- task-done: `backlog task edit <id> -s Done` で、ブランチ名に id を持つ PR が MERGED でなければ止め、PR が見つからない・
  引けないときは確認を求める。

入出力の契約:
  標準入力  UTF-8 の PreToolUse の JSON(`tool_name`・`tool_input`・`cwd`・`session_id`・`agent_type` を読む)
  exit 0    常に
  標準出力  止める・確認を求める・知らせるときだけ、`permissionDecision`(deny・ask)か `additionalContext` の
            ASCII の JSON を 1 つ書く。止める > 確認 > 知らせるの強いほうにする
  標準エラー hook 自身の想定外の例外のときだけ、例外の型名を 1 行書く

Bash 以外のツールと、ゲートの外で dive の目印の無いセッションでは、コマンドを読まずに終わる。
コマンドの読み取りは shell_words.py に、本文のファイルの読み取りは guard_session_url.py に拠る。
脅威の範囲は merge_gate.py と同じで、hook を避けるために組んだコマンドは範囲の外とする。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state as ds  # noqa: E402

HOOK = "guard_bash"
GATE_TIMEOUT = 600000
CODEX_RE = re.compile(r"\bcodex\s+exec\b|\bgate\.py['\"]?\s+codex\b")
GATE_VAR_RE = re.compile(r"\$(?:\{([WC])\}|([WC])(?![A-Za-z0-9_]))")
SINGLE_QUOTED = re.compile(r"'[^']*'")
BRANCH_RE = re.compile(r"[a-z]+/(?:TASK-[0-9]+-)?[A-Za-z0-9._-]+")
TASK_LINE = "タスク: {id}"
IN_PROGRESS = "in progress"
GIT_TIMEOUT = 5
GH_TIMEOUT = 15
COMMIT_VALUE_FLAGS = {"-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message", "--author",
                      "--date", "-t", "--template", "--fixup", "--squash", "--cleanup", "--trailer", "-S", "--gpg-sign"}
GIT_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
ADD_ALL = {"-A", "--all", ".", ":/", "*", "--update", "-u"}

GATE_VAR = (
    "gate: シェル変数は Bash の呼び出しをまたいで残らない。このコマンドの `${names}` は空になり、パスが別の場所"
    "(`/claude` など)を指す。gate のスクリプトの prepare の段が出力した絶対パスで書き直して実行する。"
)
GATE_TIMEOUT_MSG = (
    "gate: Codex の段は 10 分近くかかる。Bash の timeout を 600000 にし、run_in_background を付けずに前景で実行し直す。"
)
BACKLOG_PLACE = (
    "track: backlog のコマンドは、セッションを始めたディレクトリ {project} で実行する。worktree やほかのリポジトリでは、"
    "その場所の別の backlog/ を読み書きする。`cd {project} && backlog …` の形で実行し直す。"
)
BACKLOG_MISSING = (
    "track: このリポジトリの Backlog.md は初期化されていない(/dev:dive の起動時の確認)。タスクの起票と操作を省き、"
    "PR だけで進める。"
)
BACKLOG_NOTES = "track: `backlog task edit` の `--notes` は既存の Notes を置き換える。`--append-notes` で追記する。"
BACKLOG_COMMIT = (
    "track: backlog/ の下の変更({files})を、PR のブランチ {branch} のコミットに入れない。"
    "`git restore --staged backlog/` で外してからコミットし直す。"
)
BRANCH_NAME = (
    "track: PR のブランチの名前を `<type>/<TASK-id>-<slug>`(例: `feat/TASK-12-export-csv`)にする。"
    "タスクが無ければ `<type>/<slug>` にする。今のブランチは {branch} である。"
    "`git branch -m <新しい名前>` で直して push し直してから、PR を作る。"
)
BRANCH_TASK = (
    "track: 結びつけたタスク {task} の PR のブランチは、名前に `/{task}-` を持つ形(`<type>/{task}-<slug>`)にする。"
    "今のブランチは {branch} である。`git branch -m <新しい名前>` で直して push し直してから、PR を作る。"
)
PR_TASK = "track: 結びつけたタスクがあるので、PR の本文に `タスク: {task}` の行を書いて実行し直す。"
PR_TASK_UNREAD = (
    "track: PR の本文をコマンドから読めないので、`タスク: {task}` の行を確かめていない。本文にこの行が無ければ、"
    "`gh pr edit --body-file <ファイル>` で足す。"
)
MERGE_API = (
    "track: マージは `gh pr merge` だけで行う。`gh api` の merge はゲートの記録との照合(merge_gate.py)を通らない。"
)
PUSH_BASE = (
    "track: 既定のブランチ {branch} への直接の push は PR とゲートを通らない。dive の作業の変更はブランチを切って PR にし、"
    "`gh pr merge` でマージする。"
)
TASK_DONE_OPEN = (
    "track: {task} の PR({prs})がまだマージされていない。`gh pr view <番号> --json state -q .state` が MERGED を返してから"
    " Done にする。"
)
TASK_DONE_UNKNOWN = "track: {task} のマージされた PR を確かめられなかった({why})。Done にしてよいか確認する。"


class Lookup:
    """git と gh への問い合わせ。テストと記録の当て直しで差し替える。失敗は None で返す。"""

    def git(self, cwd: str, *args: str, raw: bool = False) -> str | None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        try:
            proc = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT,
                                  stdin=subprocess.DEVNULL, env=env)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        if proc.returncode != 0:
            return None
        return proc.stdout if raw else proc.stdout.strip()

    def toplevel(self, cwd: str) -> str | None:
        top = self.git(cwd, "rev-parse", "--show-toplevel")
        return os.path.realpath(top) if top else None

    def branch(self, cwd: str) -> str | None:
        return self.git(cwd, "symbolic-ref", "--quiet", "--short", "HEAD") or None

    def default_branch(self, cwd: str) -> str | None:
        ref = self.git(cwd, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
        return ref.split("/", 1)[1] if ref and "/" in ref else None

    def staged(self, cwd: str) -> list[str] | None:
        out = self.git(cwd, "diff", "--cached", "--name-only", "-z")
        return None if out is None else [p for p in out.split("\0") if p]

    def changed(self, cwd: str, tracked_only: bool) -> list[str] | None:
        args = ["status", "--porcelain", "-z", "--untracked-files=" + ("no" if tracked_only else "all")]
        out = self.git(cwd, *args, raw=True)
        if out is None:
            return None
        return [entry[3:] for entry in out.split("\0") if len(entry) > 3]

    def pr_states(self, cwd: str, task: str) -> list[tuple[int, str]] | None:
        """ブランチ名に `/<task>-` を持つ PR の (番号, 状態) を返す。引けなければ None。"""
        try:
            proc = subprocess.run(
                ["gh", "pr", "list", "--state", "all", "--limit", "200", "--json", "number,state,headRefName"],
                cwd=cwd, capture_output=True, text=True, timeout=GH_TIMEOUT, stdin=subprocess.DEVNULL,
                env={**os.environ, "GH_PROMPT_DISABLED": "1"},
            )
            data = json.loads(proc.stdout) if proc.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        if not isinstance(data, list):
            return None
        marker = f"/{task.lower()}-"
        return [(pr.get("number"), str(pr.get("state"))) for pr in data
                if isinstance(pr, dict) and marker in str(pr.get("headRefName", "")).lower()]


@dataclass
class Context:
    cwd: str
    project: str | None = None
    gate: bool = False
    dive: str | None = None
    task: str | None = None
    timeout: int | None = None
    background: bool = False
    lookup: Lookup = field(default_factory=Lookup)


@dataclass
class Step:
    """単純コマンド 1 つ。cwd は cd を追えた作業ディレクトリで、追えなければ None。"""

    words: list[str]
    cwd: str | None


def steps(command: str, cwd: str) -> list[Step] | None:
    """コマンドを単純コマンドの列に読む。読めなければ None。"""
    import shell_words as sw

    try:
        tokens = sw.Scanner(command).words()
    except ValueError:
        return None
    result = []
    here: str | None = cwd
    for cmd in sw.simple_commands(tokens):
        words, _, opened, _ = sw.strip_prefix(cmd.words)
        if not words:
            continue
        if words[0] in ("cd", "pushd", "popd"):
            target = words[1] if len(words) == 2 else None
            if (here is not None and target and not opened and cmd.before in (None, "&&", ";", "\n")
                    and not re.search(r"[$`~]", target)):
                dest = os.path.normpath(os.path.join(here, target))
                here = dest if os.path.isdir(dest) else None
            else:
                here = None
            continue
        result.append(Step(words, here))
    return result


def git_args(words: list[str], cwd: str | None) -> tuple[str | None, list[str]]:
    """`git` の後の大域のオプションを読み、(作業ディレクトリ, サブコマンドからの語) を返す。"""
    i, here = 1, cwd
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            here = os.path.normpath(os.path.join(here, words[i + 1])) if here else None
        if words[i] in GIT_VALUE_FLAGS:
            i += 1
        i += 1
    return here, words[i:]


def flag_values(words: list[str], *names: str) -> list[str]:
    """`--name value`・`--name=value`・`-x value`・`-xvalue` の値を集める。"""
    values = []
    for i, word in enumerate(words):
        for name in names:
            if word == name and i + 1 < len(words):
                values.append(words[i + 1])
            elif name.startswith("--") and word.startswith(name + "="):
                values.append(word[len(name) + 1 :])
            elif not name.startswith("--") and word.startswith(name) and len(word) > len(name) and word[1] != "-":
                values.append(word[len(name) :])
    return values


def short_flag(word: str) -> str | None:
    """`-am` のような短いオプションの束で、値を取るオプションより前に a があれば "a" を、値を取るもので終われば
    その文字を返す。束でなければ None。"""
    if not word.startswith("-") or word.startswith("--") or len(word) < 2:
        return None
    for ch in word[1:]:
        if ch == "a":
            return "a"
        if ch in "mFCctS":
            return ch
    return None


def takes_value(word: str) -> bool:
    """`git commit` の引数で、次の語を値として取るオプションか。"""
    if word in COMMIT_VALUE_FLAGS:
        return True
    ch = short_flag(word)
    return ch is not None and ch != "a" and word.endswith(ch) or (ch == "a" and word[-1] in "mFCctS")


def check_gate(command: str, ctx: Context) -> list[ds.Finding]:
    findings = []
    plain = SINGLE_QUOTED.sub("''", command)
    used = {m.group(1) or m.group(2) for m in GATE_VAR_RE.finditer(plain)}
    assigned = {m.group(1) for m in re.finditer(r"(?:^|[\s;&|(])(?:export\s+|local\s+)?([WC])=", plain)}
    assigned |= {m.group(1) for m in re.finditer(r"\b(?:for|read)\s+([WC])\b", plain)}
    if missing := sorted(used - assigned):
        findings.append(ds.Finding("gate-var", "deny", GATE_VAR.replace("${names}", "`・`".join("$" + n for n in missing))))
    if CODEX_RE.search(plain) and (ctx.background or ctx.timeout is None or ctx.timeout < GATE_TIMEOUT):
        findings.append(ds.Finding("gate-timeout", "deny", GATE_TIMEOUT_MSG))
    return findings


def check_backlog(step: Step, ctx: Context) -> list[ds.Finding]:
    words = step.words
    findings = []
    if step.cwd is not None and ctx.project:
        findings += check_place(step.cwd, ctx)
    sub = words[1:3]
    if sub in (["task", "create"], ["task", "edit"]) and ctx.dive == ds.MISSING:
        findings.append(ds.Finding("backlog-missing", "deny", BACKLOG_MISSING))
    if sub == ["task", "edit"]:
        if any(w == "--notes" or w.startswith("--notes=") for w in words[3:]):
            findings.append(ds.Finding("backlog-notes", "deny", BACKLOG_NOTES))
        statuses = flag_values(words[3:], "-s", "--status")
        task = ds.normalize_task(words[3]) if len(words) > 3 else None
        if task and any(s.strip().lower() == "done" for s in statuses):
            findings += check_done(task, ctx)
    return findings


def check_place(here: str, ctx: Context) -> list[ds.Finding]:
    project = os.path.realpath(ctx.project)
    real = os.path.realpath(here)
    if real == project:  # 多くの呼び出しはここで終わり、git を呼ばない
        return []
    look = ctx.lookup
    top_here, top_project = look.toplevel(real), look.toplevel(project)
    # linked worktree の作業ツリーのルートは、そのリポジトリの元の作業ツリーのルートと違う
    if top_project is None:
        outside = not (real + os.sep).startswith(project + os.sep)
    else:
        outside = top_here != top_project
    return [ds.Finding("backlog-place", "deny", BACKLOG_PLACE.format(project=ctx.project))] if outside else []


def check_done(task: str, ctx: Context) -> list[ds.Finding]:
    prs = ctx.lookup.pr_states(ctx.project or ctx.cwd, task)
    if prs is None:
        return [ds.Finding("task-done", "ask", TASK_DONE_UNKNOWN.format(task=task, why="gh pr list が失敗した"))]
    if not prs:
        return [ds.Finding("task-done", "ask", TASK_DONE_UNKNOWN.format(task=task, why="ブランチ名に id を持つ PR が無い"))]
    if any(state.upper() == "MERGED" for _, state in prs):
        return []
    shown = "・".join(f"#{n} {state}" for n, state in prs)
    return [ds.Finding("task-done", "deny", TASK_DONE_OPEN.format(task=task, prs=shown))]


def check_commit(here: str | None, rest: list[str], before: list[Step], ctx: Context) -> list[ds.Finding]:
    """rest は `commit` からの語。before は同じコマンドで前に走る単純コマンド。"""
    if here is None:
        return []
    look = ctx.lookup
    branch, default = look.branch(here), look.default_branch(here)
    if branch is None or default is None or branch == default:
        return []
    files = set(look.staged(here) or [])
    args = rest[1:]
    if any(a == "--all" or short_flag(a) == "a" for a in args):
        files |= set(look.changed(here, tracked_only=True) or [])
    paths = [a for i, a in enumerate(args)
             if not a.startswith("-") and (i == 0 or not takes_value(args[i - 1]))]
    files |= {p for p in paths if p.rstrip("/") == "backlog" or p.startswith("backlog/")}
    for step in before:
        if step.words[0] == "git":
            add_here, add_rest = git_args(step.words, step.cwd)
            if add_rest[:1] == ["add"]:
                add_args = add_rest[1:]
                if ADD_ALL & set(add_args):
                    tracked = bool({"-u", "--update"} & set(add_args)) and not ({"-A", "--all", ".", ":/", "*"} & set(add_args))
                    files |= set(look.changed(add_here or here, tracked_only=tracked) or [])
                files |= {p for p in add_args if p.rstrip("/") == "backlog" or p.startswith("backlog/")}
    inside = sorted(f for f in files if f == "backlog" or f.startswith("backlog/"))
    if not inside:
        return []
    shown = "・".join(inside[:3]) + (f" ほか {len(inside) - 3} 件" if len(inside) > 3 else "")
    return [ds.Finding("backlog-commit", "deny", BACKLOG_COMMIT.format(files=shown, branch=branch))]


def check_pr(step: Step, command: str, ctx: Context) -> list[ds.Finding]:
    words = step.words
    action = words[2]
    findings = []
    if action == "create":
        heads = flag_values(words[3:], "--head", "-H")
        branch = heads[-1].split(":")[-1] if heads else (ctx.lookup.branch(step.cwd) if step.cwd else None)
        if branch is not None:
            if not BRANCH_RE.fullmatch(branch):
                findings.append(ds.Finding("branch-name", "deny", BRANCH_NAME.format(branch=branch)))
            elif ctx.task and f"/{ctx.task.lower()}-" not in branch.lower():
                findings.append(ds.Finding("branch-name", "deny", BRANCH_TASK.format(task=ctx.task, branch=branch)))
    if ctx.task:
        findings += check_pr_body(words, action, command, step.cwd or ctx.cwd, ctx.task)
    return findings


def check_pr_body(words: list[str], action: str, command: str, cwd: str, task: str) -> list[ds.Finding]:
    from guard_session_url import body_files

    body_flags = flag_values(words[3:], "--body", "-b") + flag_values(words[3:], "--body-file", "-F")
    if not body_flags:
        return [ds.Finding("pr-task", "notice", PR_TASK_UNREAD.format(task=task))] if action == "create" else []
    line = re.compile(rf"タスク: ?`?{re.escape(task)}(?!\d)", re.I)
    texts = [command]
    for _, _, _, path in body_files(command, cwd):
        try:
            texts.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    if any(line.search(text) for text in texts):
        return []
    return [ds.Finding("pr-task", "deny", PR_TASK.format(task=task))]


def check_merge_route(step: Step, ctx: Context) -> list[ds.Finding]:
    words = step.words
    if words[0] == "gh" and words[1:2] == ["api"]:
        if any(re.search(r"(?:^|/)pulls/[0-9]+/merge$", w) for w in words[2:]):
            return [ds.Finding("merge-route", "notice", MERGE_API)]
        return []
    here, rest = git_args(words, step.cwd)
    if rest[:1] != ["push"] or here is None:
        return []
    default = ctx.lookup.default_branch(here)
    if default is None:
        return []
    args = [a for a in rest[1:] if not a.startswith("-")]
    refspecs = args[1:]
    if refspecs:
        hit = any(spec.lstrip("+").split(":")[-1].removeprefix("refs/heads/") == default for spec in refspecs)
    else:
        hit = ctx.lookup.branch(here) == default
    return [ds.Finding("merge-route", "notice", PUSH_BASE.format(branch=default))] if hit else []


def decide(command: str, ctx: Context) -> list[ds.Finding]:
    """コマンドの検査の結果を返す。ctx.gate も ctx.dive も無ければ何も見ない。"""
    findings: list[ds.Finding] = []
    if ctx.gate:
        findings += check_gate(command, ctx)
    if ctx.dive is None:
        return findings
    if not re.search(r"\b(?:backlog|git|gh)\b", command):
        return findings
    parsed = steps(command, ctx.cwd)
    if parsed is None:
        return findings
    for i, step in enumerate(parsed):
        name = os.path.basename(step.words[0])
        if name == "backlog":
            findings += check_backlog(step, ctx)
        elif name == "git":
            here, rest = git_args(step.words, step.cwd)
            if rest[:1] == ["commit"]:
                findings += check_commit(here, rest, parsed[:i], ctx)
            elif rest[:1] == ["push"]:
                findings += check_merge_route(step, ctx)
        elif name == "gh" and len(step.words) > 2:
            if step.words[1] == "pr" and step.words[2] in ("create", "edit"):
                findings += check_pr(step, command, ctx)
            elif step.words[1] == "api":
                findings += check_merge_route(step, ctx)
    return findings


def context_of(payload: dict) -> Context | None:
    """hook の入力から Context を作る。ゲートの外で dive の目印も無ければ None。"""
    gate = payload.get("agent_type") == ds.GATE_AGENT
    directory = ds.dive_dir(payload)
    if not gate and directory is None:
        return None
    tool_input = payload.get("tool_input") or {}
    timeout = tool_input.get("timeout")
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else os.getcwd()
    ctx = Context(
        cwd=cwd,
        project=os.environ.get("CLAUDE_PROJECT_DIR") or None,
        gate=gate,
        timeout=timeout if isinstance(timeout, int) and not isinstance(timeout, bool) else None,
        background=tool_input.get("run_in_background") is True,
    )
    if directory is not None:
        ctx.dive = (ds.read_state(directory, "backlog") or "").strip() or ds.UNKNOWN
        task = (ds.read_state(directory, "task") or "").strip()
        ctx.task = ds.normalize_task(task) if task else None
    return ctx


def main() -> None:
    payload = ds.read_payload(sys.stdin.buffer)
    if payload is None or payload.get("tool_name") != "Bash":
        return
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return
    ctx = context_of(payload)
    if ctx is None:
        return
    ds.emit_pre_tool_use(payload, HOOK, decide(command, ctx))


if __name__ == "__main__":
    ds.run(main, HOOK)
