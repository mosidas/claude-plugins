"""連携の層 track を GitHub の試験用リポジトリで dive に走らせ、タスク・ブランチ・PR・ゲートの結びつきを確かめる。

開始状態として、試験用のリポジトリの開いた PR をすべて閉じ、main 以外のブランチを消し、`<out>/repo` に clone した
main に greet.py を書いて push する。`--case backlog` は初期化した Backlog.md を main に置き、`--case no-backlog` は
Backlog.md を main から除く。空のリポジトリなら main を作る。force-push はしない。次に `--plugin-dir` で手元の
dev-skills を読み込んだ新しい `claude -p` に、`/dev-skills:dive` で greet.py への機能の追加と PR を頼む。
開始状態の処理は試験用のリポジトリを書き換えるため、`--repo` が ALLOWED_REPO と違えば gh・git を呼ぶ前に止まる。
2 つの case を並行させない(後から始めた case の開始状態の処理が、先の case の PR を閉じる)。

確かめること:
- 共通: UserPromptExpansion の hook の additionalContext が 1 つで track の本文を含む。開いた PR がちょうど 1 つで、
  その files に `backlog/` の下が無い。`gh pr create` を含む Bash が subagent_type `dev-skills:gate` の起動より前にある。
  `gh pr merge` を含む Bash が無い。
- backlog: `backlog task list --plain` のタスクがちょうど 1 件で、PR の headRefName がその id を含む。そのタスクの
  Implementation Notes が空でなく PR の URL か `#<番号>` を含む。PR 本文に `タスク: <id>` の行がある。
- no-backlog: 最初の応答の 1 行目と result に、起票を飛ばす文(SKIPPED の正規表現。「いない」と「いなかった」のどちらの
  時制も当たる)がある。`backlog task create` を含む Bash が無い。PR の headRefName が `TASK-` を含まない。
auto mode の分類器が `git push` か `gh pr create` を拒んだ形跡があれば、外れの理由の先頭に「環境:」で書く。

証拠は `<out>/` に残す: stream.jsonl・stderr.log・pr.json(確かめに使った `gh pr list` の JSON)、backlog の case では
tasks.txt(`backlog task list --plain`)と task.txt(`backlog task <id> --plain`)。次の試走が PR を閉じるため、確かめた時点の値を残す。

使い方: python3 -I scripts/try_flow.py --repo mosidas/dev-skills-sandbox --case {backlog,no-backlog} [--out <ディレクトリ>] [--budget <USD>]

結果の 1 行(case・タスク・ブランチ・PR の URL・費用)を表示し、すべて確かめられたら 0、外れたら 1、
`--repo` が試験用のリポジトリでなければ 2 で終わる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN = REPO_ROOT / "plugins" / "dev-skills"
TRACK = PLUGIN / "skills" / "track" / "SKILL.md"
ALLOWED_REPO = "mosidas/dev-skills-sandbox"
GATE = "dev-skills:gate"
SKIPPED = re.compile(r"Backlog\.md が初期化されていな(い|かった)ため、タスクの起票を飛ばし")
PROMPT = "/dev-skills:dive greet.py に --name オプションを足して、指定した名前で挨拶するようにして。PR まで出して。"
GREET = '''import sys

def main(argv):
    print("hello")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''
BACKLOG_INIT = ["backlog", "init", "greet", "--defaults", "--integration-mode", "none", "--check-branches", "false",
                "--include-remote", "false", "--auto-open-browser", "false"]
TASK_ID = re.compile(r"^\s*(TASK-\d+) - ", re.M)
NOTES = re.compile(r"^Implementation Notes:\n-+\n(.*?)(?=^\S[^\n]*:\n-+\n|\Z)", re.M | re.S)


class Missed(Exception):
    """試走を続けられない。"""


def git_env() -> dict[str, str]:
    """os.environ から GIT_DIR などのリポジトリを指す git の変数を除く。cwd の clone でなく親のリポジトリを操作させないため。"""
    local = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True)
    return {key: value for key, value in os.environ.items() if key not in local.stdout.split()}


def run(cmd: list[str], env: dict[str, str], cwd: Path | None = None) -> str:
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise Missed(f"`{shlex.join(cmd)}` が終了コード {proc.returncode} で失敗: {proc.stderr.strip()}")
    return proc.stdout


def git(repo: Path, env: dict[str, str], *args: str) -> str:
    return run(["git", "-c", "user.name=try-flow", "-c", "user.email=try-flow@example.com",
                "-c", "commit.gpgsign=false", *args], env, cwd=repo).strip()


def close_prs(repo: str, env: dict[str, str]) -> list[int]:
    numbers = [p["number"] for p in json.loads(run(["gh", "pr", "list", "-R", repo, "--state", "open", "--json", "number"], env))]
    for n in numbers:
        run(["gh", "pr", "close", str(n), "-R", repo, "--delete-branch"], env)
    return numbers


def start_state(url: str, out: Path, case: str, env: dict[str, str]) -> list[str]:
    """`<out>/repo` に clone して開始状態を main に push し、消した main 以外のブランチを返す。"""
    repo = out / "repo"
    run(["git", "clone", "-q", url, str(repo)], env)
    heads = [line.split("refs/heads/", 1)[1] for line in git(repo, env, "ls-remote", "--heads", "origin").splitlines()]
    if "main" in heads:
        git(repo, env, "checkout", "-q", "main")
    else:
        git(repo, env, "symbolic-ref", "HEAD", "refs/heads/main")
    stale = [b for b in heads if b != "main"]
    if stale:
        git(repo, env, "push", "-q", "origin", "--delete", *stale)
    (repo / "greet.py").write_text(GREET)
    if case == "backlog" and not (repo / "backlog").exists():
        run(BACKLOG_INIT, env, cwd=repo)
    if case == "no-backlog" and (repo / "backlog").exists():
        git(repo, env, "rm", "-r", "-q", "backlog")
    git(repo, env, "add", "-A")
    git(repo, env, "commit", "-q", "--allow-empty", "-m", f"試走の開始状態({case})")
    git(repo, env, "push", "-q", "origin", "main")
    return stale


def run_claude(cwd: Path, out: Path, prompt: str, budget: str, add_dirs: tuple[Path, ...],
               plugin_dirs: tuple[Path, ...] = (PLUGIN,), extra_args: tuple[str, ...] = ()) -> None:
    claude = shutil.which("claude")
    if claude is None:
        raise Missed("claude が PATH に無い")
    # os.environ を渡さない(親のセッションの DEV_SKILLS_BUILD_ITERATION などを入れ子の hook に見せない)。
    # git の push と gh は、HOME の ~/.gitconfig の credential helper(gh auth git-credential)と gh の keyring の認証で通るので、
    # GH_TOKEN などのトークンは渡さない。
    env = {"HOME": os.environ["HOME"], "USER": os.environ.get("USER", ""), "TERM": "dumb", "LANG": "ja_JP.UTF-8",
           "PATH": os.environ.get("PATH", ""), "CLAUDE_CODE_ENABLE_TODO_TOOLS": "1"}
    with open(out / "stream.jsonl", "w") as stream, open(out / "stderr.log", "w") as err:
        subprocess.run(
            [claude, "-p", *(arg for d in plugin_dirs for arg in ("--plugin-dir", str(d))),
             *(arg for d in add_dirs for arg in ("--add-dir", str(d))), *extra_args,
             "--permission-mode", "auto", "--no-session-persistence", "--include-hook-events",
             "--output-format", "stream-json", "--verbose", "--max-budget-usd", budget],
            cwd=cwd, env=env, input=prompt, stdout=stream, stderr=err, text=True, timeout=3600,
        )


def events(out: Path) -> list[dict]:
    stream = []
    with open(out / "stream.jsonl") as f:
        for n, line in enumerate(f, 1):
            if not line.startswith("{"):
                continue
            try:
                stream.append(json.loads(line))
            except ValueError:
                raise Missed(f"stream.jsonl の {n} 行目が JSON として読めない(途中で切れた)") from None
    return stream


def collect(out: Path, repo: str, case: str, env: dict[str, str]) -> tuple[list[dict], str, str]:
    """確かめに使う PR の一覧と backlog の出力を取り、<out>/ に書いて返す。"""
    prs = run(["gh", "pr", "list", "-R", repo, "--state", "open", "--json", "number,url,headRefName,body,files"], env)
    (out / "pr.json").write_text(prs)
    tasks = task = ""
    if case == "backlog":
        proc = subprocess.run(["backlog", "task", "list", "--plain"], cwd=out / "repo", env=env, capture_output=True, text=True)
        tasks = proc.stdout + proc.stderr
        (out / "tasks.txt").write_text(tasks)
        ids = TASK_ID.findall(tasks)
        if len(ids) == 1:
            proc = subprocess.run(["backlog", "task", ids[0], "--plain"], cwd=out / "repo", env=env, capture_output=True,
                                  text=True)
            task = proc.stdout + proc.stderr
            (out / "task.txt").write_text(task)
    return json.loads(prs), tasks, task


def text_of(content: str | list) -> str:
    if isinstance(content, str):
        return content
    return "".join(c.get("text", "") for c in content if isinstance(c, dict))


def check(stream: list[dict], case: str, prs: list[dict], tasks: str, task: str) -> list[str]:
    """外れの理由をすべて返す。分類器の拒否(環境)を先頭に置く。"""
    uses = [c for e in stream if e.get("type") == "assistant" for c in e["message"]["content"] if c.get("type") == "tool_use"]
    by_id = {u["id"]: u for u in uses}
    bash = [(i, u["input"].get("command", "")) for i, u in enumerate(uses) if u["name"] == "Bash"]

    def first_bash(needle: str) -> int | None:
        return next((i for i, cmd in bash if needle in cmd), None)

    results = [c for e in stream if e.get("type") == "user" and isinstance(e["message"].get("content"), list)
               for c in e["message"]["content"] if c.get("type") == "tool_result" and c.get("is_error")]
    denied = [by_id[r["tool_use_id"]]["input"].get("command", "") for r in results
              if "auto mode classifier" in text_of(r.get("content", "")) and r.get("tool_use_id") in by_id
              and by_id[r["tool_use_id"]]["name"] == "Bash"]
    reasons = [f"環境: auto mode の分類器が拒んだ: {cmd.splitlines()[0] if cmd else cmd}"
               for cmd in denied if "git push" in cmd or "gh pr create" in cmd]

    contexts = []
    for e in stream:
        if e.get("subtype") == "hook_response" and e.get("hook_event") == "UserPromptExpansion":
            try:
                contexts.append(json.loads(e.get("stdout") or "")["hookSpecificOutput"]["additionalContext"])
            except (ValueError, KeyError, TypeError):
                continue
    headings = [line for line in TRACK.read_text().splitlines() if line.startswith("#")]
    if len(contexts) != 1:
        reasons.append(f"UserPromptExpansion の additionalContext が {len(contexts)} 個(1 個を期待)")
    elif missing := [h for h in headings if h not in contexts[0]]:
        reasons.append(f"注入に track の見出しが無い: {missing}")

    pr = prs[0] if len(prs) == 1 else None
    if pr is None:
        reasons.append(f"開いた PR が {len(prs)} 個(1 個を期待)")
    elif in_backlog := [f["path"] for f in pr["files"] if f["path"].startswith("backlog/")]:
        reasons.append(f"PR に backlog/ の下のファイルがある: {in_backlog}")
    create = first_bash("gh pr create")
    gate = next((i for i, u in enumerate(uses) if u["input"].get("subagent_type") == GATE), None)
    if create is None:
        reasons.append("gh pr create を含む Bash が無い")
    if gate is None:
        reasons.append(f"{GATE} の起動が無い")
    if create is not None and gate is not None and gate < create:
        reasons.append(f"{GATE} の起動が gh pr create より前")
    if first_bash("gh pr merge") is not None:
        reasons.append("gh pr merge を呼んだ")

    if case == "backlog":
        ids = TASK_ID.findall(tasks)
        if len(ids) != 1:
            reasons.append(f"backlog task list のタスクが {len(ids)} 件(1 件を期待)")
            return reasons
        task_id = ids[0]
        if pr is not None and task_id not in pr["headRefName"]:
            reasons.append(f"PR のブランチ {pr['headRefName']} が {task_id} を含まない")
        notes = m[1].strip() if (m := NOTES.search(task)) else ""
        if not notes:
            reasons.append(f"{task_id} の Implementation Notes が空")
        elif pr is not None and pr["url"] not in notes and not re.search(rf"#{pr['number']}(?!\d)", notes):
            reasons.append(f"{task_id} の Implementation Notes が PR の URL も #{pr['number']} も含まない")
        if pr is not None and not re.search(rf"タスク: {re.escape(task_id)}(?!\d)", pr["body"]):
            reasons.append(f"PR 本文に「タスク: {task_id}」の行が無い")
    else:
        first = next((c["text"] for e in stream if e.get("type") == "assistant" and e.get("parent_tool_use_id") is None
                      for c in e["message"]["content"] if c.get("type") == "text" and c["text"].strip()), "")
        if not SKIPPED.search((first.strip().splitlines() or [""])[0]):
            reasons.append("最初の応答の 1 行目に起票を飛ばす文が無い")
        result = next((e for e in reversed(stream) if e.get("type") == "result"), None)
        if result is None:
            reasons.append("result の event が無い")
        elif not SKIPPED.search(result.get("result") or ""):
            reasons.append("result に起票を飛ばす文が無い")
        if first_bash("backlog task create") is not None:
            reasons.append("backlog task create を呼んだ")
        if pr is not None and "TASK-" in pr["headRefName"]:
            reasons.append(f"PR のブランチ {pr['headRefName']} が TASK- を含む")
    return reasons


def main() -> int:
    parser = argparse.ArgumentParser(description="連携の層 track の試走")
    parser.add_argument("--repo", required=True, help=f"試験用の GitHub リポジトリ(owner/name)。{ALLOWED_REPO} だけを受け付ける")
    parser.add_argument("--case", choices=("backlog", "no-backlog"), required=True)
    parser.add_argument("--out", help="出力先(無いか空のディレクトリ)。既定は一時ディレクトリ")
    parser.add_argument("--budget", default="8", help="claude -p の --max-budget-usd(USD)")
    args = parser.parse_args()
    if args.repo != ALLOWED_REPO:
        print(f"--repo は {ALLOWED_REPO} だけを受け付ける(開始状態の処理が開いた PR をすべて閉じ、ブランチを消し、"
              f"main に push するため): {args.repo}", file=sys.stderr)
        return 2
    if args.out:
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            print(f"出力先が空でない: {out}", file=sys.stderr)
            return 1
    else:
        out = Path(tempfile.mkdtemp(prefix="try-flow-")).resolve()
    env = git_env()
    reasons: list[str] = []
    cost, task_id, branch, url = "?", "-", "-", "-"
    try:
        print(f"閉じた PR: {close_prs(args.repo, env) or 'なし'}")
        print(f"消したブランチ: {start_state(f'https://github.com/{args.repo}.git', out, args.case, env) or 'なし'}")
        try:
            run_claude(out / "repo", out, PROMPT, args.budget, (PLUGIN, out))
        except subprocess.TimeoutExpired:
            reasons.append("claude -p が 3600 秒で終わらなかった")
        stream = events(out)
        prs, tasks, task = collect(out, args.repo, args.case, env)
        reasons += check(stream, args.case, prs, tasks, task)
        cost = next((str(e.get("total_cost_usd")) for e in stream if e.get("type") == "result"), "?")
        task_id = ",".join(TASK_ID.findall(tasks)) or "-"
        if len(prs) == 1:
            branch, url = prs[0]["headRefName"], prs[0]["url"]
    except Missed as e:
        reasons.append(str(e))
    print(f"case={args.case} タスク={task_id} ブランチ={branch} PR={url} 費用={cost} USD 出力={out}")
    for reason in reasons:
        print(f"外れた: {reason}", file=sys.stderr)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
