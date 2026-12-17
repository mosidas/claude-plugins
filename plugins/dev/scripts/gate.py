#!/usr/bin/env python3
"""ゲート(dev:gate)の手順のうち、決まった操作を段ごとに行うスクリプト。gate.md の「進め方」から呼ぶ。

使い方:
  python3 gate.py prepare <リポジトリの絶対パス> <base の ref>
      head(作業ツリーの HEAD)・基点(base と HEAD の merge-base)を 40 桁の SHA で求め、置き場所 W(/tmp/dev-gate.*)と
      C(/tmp/dev-gate-codex.*)を作り、Claude の席の写し `<W>/claude` と Codex の席の写し `<C>/repo` を
      `git clone --shared --no-checkout` と `checkout --detach <head>` で作る。結果を 1 行ずつ出力し、`<W>/gate.json` に残す。
  python3 gate.py codex <W>
      `<W>/claude-findings.md` と `<W>/intent.md` が無いか空なら Codex を起動せずに止まる。起動の直前に
      claude-findings.md の sha256 を `<W>/codex-start.json` に残す(guard_gate.py が報告の時点で照らす)。
      gate.md の「席の課題」の文に範囲と意図を埋めて `<C>/codex-task.md` に書き、引数を固定した `codex exec` を走らせる。
      結果に合わせた `- 点検:` の行を出力し、`<W>/codex-end.json` に残す。
  python3 gate.py cleanup <W>
      `<W>/claude` と `<C>/repo` の写しだけを削除する。指摘・意図・課題・結果のファイルは証拠として残す。

`codex exec` の `-c` の 2 つは、Codex の書き込みを `<C>/repo` の中に限る(既定では `/tmp` の全体に書ける)。`-m` は
渡さず、既定のモデルで走らせる。Codex の時間の上限は、ゲートの Bash の上限(600000 ミリ秒)より短い CODEX_TIMEOUT で持つ。
`codex exec` の標準出力と標準エラーは `<W>/codex-exec.log` に書き、失敗したときだけ末尾を表示する。

終了コード: 0 は段を終えたとき(Codex の席を省いたときを含む)。1 は入力が足りない・git が失敗したなど、段を
続けられないとき。理由を標準エラーに書く。2 は使い方の誤り。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

GATE_MD = Path(__file__).resolve().parent.parent / "agents" / "gate.md"
WORK_PREFIX = "/tmp/dev-gate."
CODEX_PREFIX = "/tmp/dev-gate-codex."
CODEX_TIMEOUT = 570
GIT_TIMEOUT = 120
TWO_SEATS = "Claude と Codex CLI"
ONE_SEAT = "Claude だけ(Codex CLI を使えなかった: {reason})"
RANGE_SLOT = "<基点>..<head>"
INTENT_SLOT = "「<意図>」"
TAIL_LINES = 20


class Stop(Exception):
    """段を続けられない。メッセージを標準エラーに書いて 1 で終わる。"""


def git(*args: str, cwd: str | None = None) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=GIT_TIMEOUT,
                              stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Stop(f"git {args[0]} を実行できなかった: {type(e).__name__}") from None
    if proc.returncode != 0:
        raise Stop(f"`git {' '.join(args)}` が終了コード {proc.returncode} で失敗した: {proc.stderr.strip()}")
    return proc.stdout.strip()


def task_template() -> str:
    """gate.md の「## 席の課題」の引用の文を返す。両席が同じ課題に従うため、文は gate.md の 1 か所に置く。"""
    lines = GATE_MD.read_text(encoding="utf-8").splitlines()
    start = lines.index("## 席の課題")
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        if line.startswith("> "):
            text = line[2:]
            if RANGE_SLOT not in text or INTENT_SLOT not in text:
                raise Stop(f"gate.md の席の課題に {RANGE_SLOT} と {INTENT_SLOT} が無い")
            return text
    raise Stop("gate.md に席の課題の引用が無い")


def clone(repo: str, dest: Path, head: str) -> None:
    git("clone", "-q", "--shared", "--no-checkout", repo, str(dest))
    git("-C", str(dest), "checkout", "-q", "--detach", head)


def prepare(repo: str, base: str) -> None:
    if not os.path.isabs(repo) or not os.path.isdir(repo):
        raise Stop(f"リポジトリは実在するディレクトリの絶対パスで渡す: {repo}")
    head = git("-C", repo, "rev-parse", "HEAD")
    git("-C", repo, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    fork = git("-C", repo, "merge-base", base, "HEAD")
    work = Path(tempfile.mkdtemp(prefix=Path(WORK_PREFIX).name, dir=str(Path(WORK_PREFIX).parent)))
    codex = Path(tempfile.mkdtemp(prefix=Path(CODEX_PREFIX).name, dir=str(Path(CODEX_PREFIX).parent)))
    try:
        clone(repo, work / "claude", head)
        clone(repo, codex / "repo", head)
    except Stop:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(codex, ignore_errors=True)
        raise
    span = f"{fork}..{head}"
    state = {"repo": repo, "base": base, "head": head, "fork": fork, "range": span, "codex_dir": str(codex)}
    (work / "gate.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"head: {head}")
    print(f"基点: {fork}")
    print(f"範囲: {span}")
    print(f"W: {work}")
    print(f"C: {codex}")
    print(f"Claude の席の写し: {work / 'claude'}")
    print(f"次: 意図を {work / 'intent.md'} に、Claude の席の指摘を {work / 'claude-findings.md'} に Bash で書く。")


def load_work(work_arg: str) -> tuple[Path, Path, dict]:
    """W を確かめ、(W, C, gate.json の中身) を返す。"""
    if not work_arg.startswith(WORK_PREFIX) or not os.path.isdir(work_arg) or os.path.islink(work_arg):
        raise Stop(f"W は prepare の段が出力した {WORK_PREFIX}* の絶対パスで渡す: {work_arg}")
    work = Path(work_arg)
    try:
        state = json.loads((work / "gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Stop(f"{work / 'gate.json'} を読めない。prepare の段からやり直す") from None
    codex = str(state.get("codex_dir", ""))
    if not codex.startswith(CODEX_PREFIX) or not os.path.isdir(codex) or os.path.islink(codex):
        raise Stop(f"gate.json の C が {CODEX_PREFIX}* でない。prepare の段からやり直す")
    return work, Path(codex), state


def nonempty(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return text if text.strip() else None


def finish(work: Path, reason: str | None, tail: str = "") -> None:
    line = TWO_SEATS if reason is None else ONE_SEAT.format(reason=reason)
    (work / "codex-end.json").write_text(json.dumps({"line": f"- 点検: {line}"}, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    if tail:
        print(f"codex exec の出力の末尾({work / 'codex-exec.log'}):\n{tail}")
    print(f"- 点検: {line}")


def run_codex(codex: str, task: Path, repo: Path, result: Path, log: Path) -> int | None:
    """codex exec を走らせ、終了コードを返す。時間切れなら None。"""
    args = [codex, "exec", "--skip-git-repo-check", "-C", str(repo), "-s", "workspace-write",
            "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "-o", str(result), "-"]
    with open(task, "rb") as stdin, open(log, "wb") as out:
        proc = subprocess.Popen(args, stdin=stdin, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return proc.wait(timeout=CODEX_TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()
            return None


def log_tail(log: Path) -> str:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-TAIL_LINES:])


def codex_stage(work_arg: str) -> None:
    work, codex_dir, state = load_work(work_arg)
    findings = work / "claude-findings.md"
    if nonempty(findings) is None:
        raise Stop(f"{findings} が無いか空である。Claude の席の指摘を Bash で書き終えてから実行する。"
                   "指摘が無ければ「指摘なし」と書く。")
    intent = nonempty(work / "intent.md")
    if intent is None:
        raise Stop(f"{work / 'intent.md'} が無いか空である。変更の意図を 1〜3 文で書いてから実行する。")
    template = task_template()
    digest = hashlib.sha256(findings.read_bytes()).hexdigest()
    (work / "codex-start.json").write_text(json.dumps({"sha256": digest, "time": time.time()}) + "\n", encoding="utf-8")
    codex = shutil.which("codex")
    if codex is None:
        finish(work, "PATH に無い")
        return
    task = codex_dir / "codex-task.md"
    text = template.replace(RANGE_SLOT, state["range"]).replace(INTENT_SLOT, f"「{' '.join(intent.split())}」")
    task.write_text(text + "\n", encoding="utf-8")
    result, log = work / "codex-result.md", work / "codex-exec.log"
    try:
        code = run_codex(codex, task, codex_dir / "repo", result, log)
    except OSError as e:
        finish(work, f"終了コード {type(e).__name__}")
        return
    if code is None:
        finish(work, "10 分で時間切れ", log_tail(log))
    elif code != 0:
        finish(work, f"終了コード {code}", log_tail(log))
    elif nonempty(result) is None:
        finish(work, "結果が空", log_tail(log))
    else:
        finish(work, None)


def cleanup(work_arg: str) -> None:
    work, codex_dir, _ = load_work(work_arg)
    removed = []
    for copy in (work / "claude", codex_dir / "repo"):
        if copy.is_dir() and not copy.is_symlink():
            shutil.rmtree(copy)
            removed.append(str(copy))
    print("削除した: " + ("・".join(removed) if removed else "なし(写しは既に無い)"))
    print(f"残したもの: {work}・{codex_dir}")


def main(argv: list[str]) -> int:
    stages = {"prepare": (prepare, 2), "codex": (codex_stage, 1), "cleanup": (cleanup, 1)}
    if not argv or argv[0] not in stages or len(argv) - 1 != stages[argv[0]][1]:
        print("使い方: gate.py prepare <リポジトリ> <base> | gate.py codex <W> | gate.py cleanup <W>", file=sys.stderr)
        return 2
    func, _ = stages[argv[0]]
    try:
        func(*argv[1:])
    except Stop as e:
        print(f"gate.py {argv[0]}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
