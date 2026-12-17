#!/usr/bin/env python3
"""dive のセッションで、コードか文書を書きうるサブエージェントの開始時に、ドメインの層(domain 5.)と標準と流行の層
(standards 2.)がキックオフに求める文を注入する SubagentStart hook。

注入する文:
- kickoff-domain: 起動したディレクトリの git のルートに `docs/domain/README.md` があれば、その絶対パスと
  domain/SKILL.md 5. の「」の文を、無ければその文の後半の 2 文を書く。文は domain/SKILL.md から読む。
- kickoff-standards: このセッションで Skill ツールで読んだ標準と流行のスキル(record_dive.py が残す)の名前をすべて書き、
  Skill ツールで読んで従うよう書く。読んだスキルが無ければ書かない。

読むだけのサブエージェント(READ_ONLY)と、dive の目印の無いセッションでは何もしない。書くエージェントかは開始の時点で
分からないので、止めずに文を足す。統括がキックオフに同じ文を書いていても足す(重なっても害は無い)。

入出力の契約:
  標準入力  UTF-8 の SubagentStart の JSON(`agent_type`・`cwd`・`session_id` を読む)
  exit 0    常に
  標準出力  注入するときだけ `{"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": …}}` を書く
  標準エラー hook 自身の想定外の例外のときだけ、例外の型名を 1 行書く
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dive_state as ds  # noqa: E402

HOOK = "inject_kickoff"
READ_ONLY = {"Explore", "Plan", "claude-code-guide", "statusline-setup", ds.GATE_AGENT}
DOMAIN = Path(__file__).resolve().parent.parent / "skills" / "domain" / "SKILL.md"
HEADING = "dev プラグイン(dive のキックオフ): 統括に代わって、次の指示を渡す。"
README_LINE = "`{path}` を読む。"
STANDARDS_LINE = "次のスキルを Skill ツールで読んで従う。当てはまるかは読んでから決める: {names}"


def domain_sentence() -> str | None:
    """domain/SKILL.md 5. の「」の文を返す。読めなければ None。"""
    try:
        text = DOMAIN.read_text(encoding="utf-8")
    except OSError:
        return None
    section = text.split("## 5.", 1)[-1] if "## 5." in text else ""
    m = re.search(r"^「(.+)」$", section, re.M)
    return m.group(1) if m else None


def toplevel(cwd: str) -> str | None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        proc = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                              timeout=5, stdin=subprocess.DEVNULL, env=env)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def kickoff(payload: dict, directory: Path) -> list[ds.Finding]:
    findings = []
    sentence = domain_sentence()
    if sentence is not None:
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else os.getcwd()
        top = toplevel(cwd)
        readme = Path(top) / "docs" / "domain" / "README.md" if top else None
        if readme is not None and readme.is_file():
            findings.append(ds.Finding("kickoff-domain", "notice", README_LINE.format(path=readme) + sentence))
        else:
            findings.append(ds.Finding("kickoff-domain", "notice", sentence.split("。", 1)[1]))
    names = [line for line in (ds.read_state(directory, "skills") or "").splitlines() if line]
    if names:
        findings.append(ds.Finding("kickoff-standards", "notice", STANDARDS_LINE.format(names="・".join(names))))
    return findings


def main() -> None:
    payload = ds.read_payload(sys.stdin.buffer)
    if payload is None or payload.get("hook_event_name") != "SubagentStart":
        return
    if payload.get("agent_type") in READ_ONLY:
        return
    directory = ds.dive_dir(payload)
    if directory is None:
        return
    findings = kickoff(payload, directory)
    if findings:
        findings[0].message = HEADING + "\n" + findings[0].message
    ds.emit_context(payload, HOOK, "SubagentStart", findings)


if __name__ == "__main__":
    ds.run(main, HOOK)
