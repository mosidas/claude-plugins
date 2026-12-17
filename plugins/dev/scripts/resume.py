#!/usr/bin/env python3
"""会話の要約・中断・引き継ぎの後に、track 4.(再開する)の再開点を決めるための実物をまとめて出力するスクリプト。

使い方: python3 resume.py <TASK-id か PR 番号>(対象リポジトリのディレクトリで実行する)

出力するもの:
- タスクの id を受けたとき: `backlog task <id> --plain` の出力(Notes を含む)と、`git branch --list '*/<id>-*'` で
  見つけたブランチ。`*<id>*` で探さないのは、TASK-27 が TASK-270 のブランチにも当たるためである。
- PR 番号を受けたとき: `gh pr view <番号>` の本文・状態と、headRefName のブランチ。
- ブランチごとに、`git log --oneline <base>..<ブランチ>`(base は origin の既定のブランチ)、`gh pr view <ブランチ>` の
  番号と状態、そのブランチで作った stash(`git stash list` の `: On <ブランチ>:`・`: WIP on <ブランチ>:` の行)と、
  戻すコマンド `git stash apply stash@{n}`。ほかのブランチの stash は出力しない。
- `git status --short`。

取れなかったものは「取れなかった」と理由を書いて続ける。作業ツリー・ブランチ・stash は変えない。
終了コード: 0 は出力を終えたとき、2 は使い方の誤り。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

TIMEOUT = 20
TASK = re.compile(r"(?i)task-([0-9]+)")


def run(*args: str) -> tuple[bool, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GH_PROMPT_DISABLED"] = "1"
    try:
        proc = subprocess.run(list(args), capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, type(e).__name__
    if proc.returncode != 0:
        return False, (proc.stderr.strip().splitlines() or [f"終了コード {proc.returncode}"])[-1]
    return True, proc.stdout.rstrip("\n")


def section(title: str, ok: bool, text: str) -> None:
    print(f"## {title}")
    print((text or "(なし)") if ok else f"(取れなかった: {text})")
    print()


def default_base() -> str:
    ok, ref = run("git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    return ref if ok and ref else "main"


def task_branches(task: str) -> list[str]:
    found: list[str] = []
    for pattern in {f"*/{task}-*", f"*/{task.lower()}-*"}:
        ok, out = run("git", "branch", "--list", "--format=%(refname:short)", pattern)
        if ok:
            found += [line.strip() for line in out.splitlines() if line.strip() and line.strip() not in found]
    return found


def branch_stashes(branch: str) -> list[str]:
    ok, out = run("git", "stash", "list")
    if not ok:
        return [f"(取れなかった: {out})"]
    lines = [line for line in out.splitlines() if f": On {branch}:" in line or f": WIP on {branch}:" in line]
    return [f"{line}\n  戻すコマンド: git stash apply {line.split(':', 1)[0]}" for line in lines]


def show_branch(branch: str, base: str) -> None:
    section(f"コミット({base}..{branch})", *run("git", "log", "--oneline", f"{base}..{branch}"))
    ok, out = run("gh", "pr", "view", branch, "--json", "number,state,url")
    if ok:
        try:
            data = json.loads(out)
            out = f"#{data.get('number')} {data.get('state')} {data.get('url')}"
        except ValueError:
            pass
    section(f"PR({branch})", ok, out)
    section(f"stash({branch} で作ったものだけ)", True, "\n".join(branch_stashes(branch)))


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("使い方: resume.py <TASK-id か PR 番号>", file=sys.stderr)
        return 2
    target = argv[0].strip().lstrip("#")
    base = default_base()
    if m := TASK.fullmatch(target):
        task = f"TASK-{int(m.group(1))}"
        section(f"タスク {task}(Notes を含む)", *run("backlog", "task", task, "--plain"))
        branches = task_branches(task)
    elif target.isdigit():
        ok, out = run("gh", "pr", "view", target, "--json", "number,state,headRefName,baseRefName,body,url")
        data = {}
        if ok:
            try:
                data = json.loads(out)
            except ValueError:
                ok, out = False, "gh pr view の出力が JSON でない"
        if ok:
            out = f"#{data.get('number')} {data.get('state')} {data.get('url')}\n\n{data.get('body', '')}"
            base = data.get("baseRefName") or base
            if not base.startswith("origin/") and run("git", "rev-parse", "--verify", "--quiet", f"origin/{base}")[0]:
                base = f"origin/{base}"
        section(f"PR #{target}(本文と状態)", ok, out)
        branches = [data["headRefName"]] if isinstance(data.get("headRefName"), str) else []
    else:
        print(f"TASK-id か PR 番号を渡す: {argv[0]}", file=sys.stderr)
        return 2
    section("ブランチ", True, "\n".join(branches) or "見つからなかった。ブランチ名が規則に合わない古いタスクなら、自分で探す。")
    for branch in branches:
        show_branch(branch, base)
    section("作業ツリー(git status --short)", *run("git", "status", "--short"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
