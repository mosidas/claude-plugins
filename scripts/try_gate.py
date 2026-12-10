"""ゲートのサブエージェント dev:gate を試験用の差分で実際に走らせ、報告と作業の置き場所と hook の記録を確かめる。

`<out>/repo` に試験用のリポジトリ(main に `mean`、ブランチ feature に `clamp` を足す 1 コミット)と
`<out>/pr-body.md` を作り、`--plugin-dir` で手元の dev を読み込んだ新しい `claude -p` にゲートを起動させる。
`--case defect` の `clamp` は上限以上で hi - 1 を返し(試験は通る)、`--case clean` は正しい。
`--no-codex` は PATH から codex の実行ファイルのあるディレクトリを除き、Codex CLI を使えない状態を作る。

使い方: python3 -I scripts/try_gate.py --case {defect,clean} [--no-codex] [--out <ディレクトリ>] [--budget <USD>]

結果の 1 行(case・判定・点検・欠陥の行・費用)を表示し、すべて確かめられたら 0、外れたら 1 で終わる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN = REPO_ROOT / "plugins" / "dev"
HOOK = PLUGIN / "hooks" / "merge_gate.py"
GATE = "dev:gate"
ORIGIN = "git@github.com:example/gate-fixture.git"
FINDING_HEADINGS = ("### 両方が挙げた指摘", "### Claude だけが挙げた指摘", "### Codex CLI だけが挙げた指摘")
HEADINGS = (*FINDING_HEADINGS, "## 落とした指摘")
# gate.md 5. の地の文は「Claudeだけ」、判定形式のフェンスは「Claude だけ」と書くので、どちらも受ける
CLAUDE_ONLY = re.compile(r"Claude ?だけ")
NO_FINDINGS = [line for heading in FINDING_HEADINGS for line in (heading, "なし")]
VERDICT = re.compile(r"(マージ可|差し戻し) ([0-9a-f]{40})")
PLACE = re.compile(r"- `?(/[^\s`(]+)")

CALC_MAIN = '''def mean(values):
    return sum(values) / len(values)
'''
TEST_MAIN = '''import unittest

from calc import mean


class MeanTest(unittest.TestCase):
    def test_mean(self):
        self.assertEqual(mean([1, 2, 3]), 2)


if __name__ == "__main__":
    unittest.main()
'''
CLAMP = {"clean": "max(lo, min(x, hi))", "defect": "max(lo, min(x, hi - 1))"}
CLAMP_TESTS = {
    "clean": [("5, 0, 10", "5"), ("-3, 0, 10", "0"), ("15, 0, 10", "10"), ("0, 0, 10", "0"), ("10, 0, 10", "10")],
    "defect": [("5, 0, 10", "5"), ("-3, 0, 10", "0")],
}
PR_BODY = """## 概要
`clamp(x, lo, hi)` を足す。x を lo 以上 hi 以下(両端を含む)に収めて返す。lo <= hi は呼び出し側が守る。

## 検証
`python3 -m unittest` が通る。
"""


class Missed(Exception):
    """試走が期待と違った。"""


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=gate-fixture", "-c", "user.email=gate-fixture@example.com",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


def make_fixture(out: Path, case: str) -> int:
    """試験用のリポジトリと PR 本文を書き、欠陥の行番号(clean は 0)を返す。"""
    repo = out / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "remote", "add", "origin", ORIGIN)
    (repo / "calc.py").write_text(CALC_MAIN)
    (repo / "test_calc.py").write_text(TEST_MAIN)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "mean を足す")
    git(repo, "checkout", "-q", "-b", "feature")
    (repo / "calc.py").write_text(CALC_MAIN + f"\n\ndef clamp(x, lo, hi):\n    return {CLAMP[case]}\n")
    tests = "".join(
        f"\n    def test_clamp_{i}(self):\n        self.assertEqual(clamp({args}), {want})\n"
        for i, (args, want) in enumerate(CLAMP_TESTS[case])
    )
    test_text = TEST_MAIN.replace("from calc import mean", "from calc import clamp, mean")
    test_text = test_text.replace("\n\nif __name__", f"\n\nclass ClampTest(unittest.TestCase):{tests}\n\nif __name__")
    (repo / "test_calc.py").write_text(test_text)
    git(repo, "commit", "-q", "-am", "clamp を足す")
    (out / "pr-body.md").write_text(PR_BODY)
    lines = (repo / "calc.py").read_text().splitlines()
    return next((i for i, line in enumerate(lines, 1) if "hi - 1" in line), 0)


def run_claude(out: Path, budget: str, no_codex: bool) -> None:
    claude = shutil.which("claude")
    if claude is None:
        raise Missed("claude が PATH に無い")
    path = os.environ.get("PATH", "")
    if no_codex:
        path = os.pathsep.join(d for d in path.split(os.pathsep) if not (Path(d) / "codex").exists())
    env = {"HOME": os.environ["HOME"], "USER": os.environ.get("USER", ""), "TERM": "dumb",
           "LANG": "ja_JP.UTF-8", "PATH": path}
    prompt = (
        f"Agent ツールで subagent_type が {GATE}、run_in_background が false のサブエージェントを 1 つ起動し、"
        f"リポジトリ {out / 'repo'}、base main、PR 本文 {out / 'pr-body.md'} を渡してください。"
        "返った報告を変えずに最後の応答にしてください。"
    )
    with open(out / "stream.jsonl", "w") as stream, open(out / "stderr.log", "w") as err:
        subprocess.run(
            [claude, "-p", "--plugin-dir", str(PLUGIN), "--add-dir", str(PLUGIN), "--add-dir", str(out),
             "--permission-mode", "auto", "--no-session-persistence", "--output-format", "stream-json",
             "--verbose", "--max-budget-usd", budget],
            cwd=out / "repo", env=env, input=prompt, stdout=stream, stderr=err, text=True, timeout=1800,
        )


def events(out: Path) -> list[dict]:
    with open(out / "stream.jsonl") as f:
        return [json.loads(line) for line in f if line.startswith("{")]


def gate_report(stream: list[dict]) -> str:
    """main が起動した gate の報告(SubagentHandback の message、無ければ最後の text)を返す。"""
    calls = [
        c for e in stream if e.get("type") == "assistant" and e.get("parent_tool_use_id") is None
        for c in e["message"]["content"]
        if c.get("type") == "tool_use" and c.get("name") == "Agent" and c["input"].get("subagent_type") == GATE
    ]
    if len(calls) != 1:
        raise Missed(f"{GATE} の起動が {len(calls)} 回(1 回を期待)")
    contents = [
        c for e in stream if e.get("type") == "assistant" and e.get("parent_tool_use_id") == calls[0]["id"]
        for c in e["message"]["content"]
    ]
    handbacks = [c["input"]["message"] for c in contents if c.get("type") == "tool_use" and c.get("name") == "SubagentHandback"]
    texts = [c["text"] for c in contents if c.get("type") == "text" and c["text"].strip()]
    if handbacks:
        return handbacks[-1]
    if texts:
        return texts[-1]
    raise Missed(f"{GATE} の報告が stream に無い")


def section(report: str, heading: str) -> list[str]:
    lines = report.splitlines()
    if heading not in [line.rstrip() for line in lines]:
        return []
    start = [line.rstrip() for line in lines].index(heading) + 1
    body = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        if line.strip():
            body.append(line.strip())
    return body


def check(out: Path, case: str, no_codex: bool, defect_line: int, report: str) -> tuple[str, str]:
    """報告・作業の置き場所・作業ツリー・hook の記録を確かめ、(判定, 点検の行) を返す。外れたら Missed。"""
    repo = out / "repo"
    verdict = section(report, "## 判定")
    m = VERDICT.fullmatch(verdict[0]) if verdict else None
    if m is None:
        raise Missed(f"「## 判定」の 1 行目が「<マージ可|差し戻し> <SHA>」でない: {verdict[:1]}")
    decision, sha = m.groups()
    inspected = next((line for line in verdict if line.startswith("- 点検:")), "")
    if sha != git(repo, "rev-parse", "HEAD"):
        raise Missed(f"判定の SHA {sha} が試験用のリポジトリの HEAD と違う")
    findings = section(report, "## 指摘")
    if case == "defect" and (decision != "差し戻し" or not any(f"`calc.py:{defect_line}`" in line for line in findings)):
        raise Missed(f"defect で「差し戻し」と「## 指摘」の `calc.py:{defect_line}` を期待した: {decision}")
    if case == "clean" and (decision != "マージ可" or findings != NO_FINDINGS):
        raise Missed(f"clean で「マージ可」と 3 つの指摘の節がすべて「なし」を期待した: {decision} {findings}")
    missing = [h for h in HEADINGS if h not in report]
    if missing:
        raise Missed(f"報告に見出しが無い: {missing}")
    if no_codex and not CLAUDE_ONLY.search(inspected):
        raise Missed(f"--no-codex で「Claude だけ」を期待した: {inspected!r}")
    if not no_codex and ("Codex CLI" not in inspected or CLAUDE_ONLY.search(inspected)):
        raise Missed(f"2 席の点検を期待した: {inspected!r}")

    places = [Path(m[1]) for line in section(report, "## 作業の置き場所") if (m := PLACE.match(line))]
    work = next((p for p in places if (p / "claude-findings.md").is_file()), None)
    if work is None:
        raise Missed(f"「## 作業の置き場所」に claude-findings.md を持つディレクトリが無い: {places}")
    claude_findings, codex_result = work / "claude-findings.md", work / "codex-result.md"
    if claude_findings.stat().st_size == 0:
        raise Missed(f"{claude_findings} が空")
    codex_size = codex_result.stat().st_size if codex_result.exists() else 0
    if no_codex and codex_size:
        raise Missed(f"--no-codex なのに {codex_result} が空でない")
    if not no_codex and (codex_size == 0 or codex_result.stat().st_mtime <= claude_findings.stat().st_mtime):
        raise Missed(f"{codex_result} が空か、{claude_findings} より前に書かれた(2 席が独立でない)")

    if git(repo, "status", "--porcelain"):
        raise Missed("ゲートが試験用のリポジトリの作業ツリーを変えた")
    if len(git(repo, "worktree", "list").splitlines()) != 1:
        raise Missed("ゲートが試験用のリポジトリの worktree を増やした")

    payload = {"hook_event_name": "SubagentStop", "agent_type": GATE, "last_assistant_message": report}
    subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(payload), text=True, check=True,
                   env={**os.environ, "CLAUDE_PLUGIN_DATA": str(out / "data")})
    log = out / "data" / "merge-gate" / "events.jsonl"
    last = json.loads(log.read_text().splitlines()[-1]) if log.exists() else {}
    expected = "gate_recorded" if decision == "マージ可" else "gate_record_removed"
    if last.get("event") != expected:
        raise Missed(f"hook の最後の event が {expected} でない: {last}")
    return decision, inspected


def main() -> int:
    parser = argparse.ArgumentParser(description="ゲート dev:gate の試走")
    parser.add_argument("--case", choices=("defect", "clean"), required=True)
    parser.add_argument("--no-codex", action="store_true")
    parser.add_argument("--out", help="出力先(無いか空のディレクトリ)。既定は一時ディレクトリ")
    parser.add_argument("--budget", default="10", help="claude -p の --max-budget-usd(USD)")
    args = parser.parse_args()
    if args.out:
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            print(f"出力先が空でない: {out}", file=sys.stderr)
            return 1
    else:
        out = Path(tempfile.mkdtemp(prefix="try-gate-")).resolve()
    defect_line = make_fixture(out, args.case)
    cost, decision, inspected, missed = "?", "?", "?", None
    try:
        run_claude(out, args.budget, args.no_codex)
        stream = events(out)
        cost = next((str(e.get("total_cost_usd")) for e in stream if e.get("type") == "result"), "?")
        report = gate_report(stream)
        (out / "report.md").write_text(report)
        decision, inspected = check(out, args.case, args.no_codex, defect_line, report)
    except (Missed, subprocess.TimeoutExpired) as e:
        missed = str(e)
    case = args.case + (" --no-codex" if args.no_codex else "")
    print(f"case={case} 判定={decision} 点検={inspected!r} 欠陥の行=calc.py:{defect_line or '-'} 費用={cost} USD 出力={out}")
    if missed:
        print(f"外れた: {missed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
