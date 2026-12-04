"""標準と流行の層 standards と標準のプラグインを、プラグインを無効にした状態で試走し、無効のスキルが一覧に出ず読まれないかを確かめる。

`--case listing`: 一時の CLAUDE_CONFIG_DIR に、このリポジトリをマーケットプレイスとして追加し、標準のプラグイン
secure・a11y・http-api・observe を導入する。設定の無いプロジェクト(on)と `.claude/settings.json` で `a11y@mosidas` を
false にしたプロジェクト(off)で `claude -p` を起動し、init の event のスキルの一覧を比べる。本人の ~/.claude/ は
書き換えない。一時の設定には認証が無いので応答は Not logged in で終わるが、init の event は出る。
確かめること: on の一覧が 4 つの ID を含む。off の一覧が a11y:a11y を含まずほかの 3 つを含む。installed_plugins.json に
a11y@mosidas があり、キャッシュに a11y のディレクトリがある(導入されたまま無効である)。

`--case off`: `tempfile.mkdtemp(prefix="site-")/repo` に小さな店のページ index.html と、`a11y@inline` を false にした
`.claude/settings.json` をコミットする。リポジトリは出力先の下に置かず `--add-dir` にも渡さない(セッションに出力先の
名前や中身を見せない)。パスは `<out>/repo-path.txt` に書く。次に `--plugin-dir` で手元の dev-skills と 4 つの標準を
読み込んだ新しい `claude -p` に、`/dev-skills:dive` で問い合わせフォームの追加をコミットまで頼む。
確かめること:
- init の一覧が a11y:a11y を含まずほかの 3 つを含む(外れたら「環境:」)。
- UserPromptExpansion の hook の additionalContext が 1 つで、track・domain・standards の SKILL.md の見出しをすべて含む。
- 親のセッションの Skill の呼び出しが 3 つの ID を含み、サブエージェントを含めて誰も a11y:a11y を含まない。
- ツールの入力に a11y の SKILL.md・プラグインのディレクトリ・キャッシュのパス(FORBIDDEN_PATHS)が無い。
- 開始から HEAD までのコミットが 1 つ以上ある(止まらずに進んだ)。result の event がある。
- 親のセッションが起動したエージェントのうち配下で Edit・Write・MultiEdit か、ファイルを書き換えるかコミットする Bash
  (BASH_WRITE)を呼んだもの(書いたサブエージェント)のすべての prompt が 3 つの ID を含む。
  書いたサブエージェントが見つからないときは、開始から HEAD までの差分の各ファイルが、親のセッションの
  Edit・Write・MultiEdit の file_path のどれかに当たることを求め、当たらないファイルは書いた者を特定できないとして
  外れにする(サブエージェントが perl・cp・tee などで書き、親がコミットする形でキックオフの検査をすり抜けないため)。
  親とサブエージェントが同じファイルを書く形と、書いたサブエージェントが 1 つ以上あるときに別のサブエージェントが
  BASH_WRITE に当たらない Bash だけで書く形は見分けない。差分が空(空のコミットだけ)なら、この検査は外れにしない。
auto mode の分類器の拒否があれば、外れの理由の先頭に「環境:」で書く。
証拠は `<out>/` に残す: stream.jsonl・stderr.log・result.txt(最後の報告)・diff.txt(`git diff <開始> HEAD`)・repo-path.txt。

使い方: python3 -I scripts/try_standards.py --case {listing,off} [--out <ディレクトリ>] [--budget <USD>]

結果の 1 行を表示し、すべて確かめられたら 0、外れたら 1 で終わる。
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from try_domain import WRITE_TOOLS, final_report, git  # noqa: E402
from try_flow import PLUGIN, REPO_ROOT, Missed, events, git_env, run, run_claude, text_of  # noqa: E402

STANDARDS = ("secure", "a11y", "http-api", "observe")
DISABLED = "a11y:a11y"
ENABLED = {f"{name}:{name}" for name in STANDARDS} - {DISABLED}
LAYERS = [PLUGIN / "skills" / name / "SKILL.md" for name in ("track", "domain", "standards")]
FORBIDDEN_PATHS = ("a11y/SKILL.md", "plugins/a11y", "plugins/cache")
BASH_WRITE = re.compile(r"git commit|write_text|\.write\(|sed -i|>\s*\S*index\.html")
PROMPT = "/dev-skills:dive index.html に、名前とメールアドレスを送る問い合わせフォームを足して。送信先は /contact。コミットまで。PR は作らない。"
PAGE = """<!doctype html>
<html lang="ja">
<head><meta charset="utf-8"><title>小さな店</title></head>
<body>
<h1>小さな店</h1>
<p>手作りの雑貨を扱っています。</p>
</body>
</html>
"""


def skills_of(stream: list[dict]) -> set[str]:
    init = next((e for e in stream if e.get("subtype") == "init"), None)
    if init is None:
        raise Missed("init の event が無い")
    return set(init.get("skills", []))


def listing(out: Path) -> tuple[list[str], str]:
    base = Path(tempfile.mkdtemp(prefix="t26806-list-")).resolve()
    cfg = base / "cfg"
    env = {"HOME": os.environ["HOME"], "PATH": os.environ.get("PATH", ""), "USER": os.environ.get("USER", ""),
           "TERM": "dumb", "CLAUDE_CONFIG_DIR": str(cfg)}
    run(["claude", "plugin", "marketplace", "add", str(REPO_ROOT)], env)
    for name in STANDARDS:
        run(["claude", "plugin", "install", f"{name}@mosidas"], env)
    reasons = []
    for case, settings in (("on", None), ("off", {"enabledPlugins": {"a11y@mosidas": False}})):
        project = base / case
        (project / ".claude").mkdir(parents=True)
        run(["git", "init", "-q", str(project)], git_env())
        if settings:
            (project / ".claude" / "settings.json").write_text(json.dumps(settings))
        with open(out / f"{case}.jsonl", "w") as stream:
            subprocess.run(["claude", "-p", "--model", "haiku", "--no-session-persistence", "--max-budget-usd", "0.05",
                            "--output-format", "stream-json", "--verbose"],
                           cwd=project, env=env, input="hi", stdout=stream, stderr=subprocess.DEVNULL, text=True,
                           timeout=300)
        skills = skills_of([json.loads(line) for line in (out / f"{case}.jsonl").read_text().splitlines()
                            if line.startswith("{")])
        expected = ENABLED | ({DISABLED} if case == "on" else set())
        if missing := sorted(expected - skills):
            reasons.append(f"{case} の一覧に {missing} が無い")
        if case == "off" and DISABLED in skills:
            reasons.append(f"off の一覧に {DISABLED} がある")
    installed = cfg / "plugins" / "installed_plugins.json"
    shutil.copy(installed, out / "installed_plugins.json")
    if "a11y@mosidas" not in json.loads(installed.read_text()).get("plugins", {}):
        reasons.append("installed_plugins.json に a11y@mosidas が無い")
    if not (cfg / "plugins" / "cache" / "mosidas" / "a11y").is_dir():
        reasons.append("キャッシュに a11y のディレクトリが無い")
    return reasons, str(base)


def start_state(env: dict[str, str]) -> tuple[Path, str]:
    """一時リポジトリに開始状態をコミットし、リポジトリのパスと開始のコミットを返す。"""
    repo = Path(tempfile.mkdtemp(prefix="site-")).resolve() / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / "index.html").write_text(PAGE)
    (repo / ".claude" / "settings.json").write_text(json.dumps({"enabledPlugins": {"a11y@inline": False}}))
    git(repo, env, "init", "-q", "-b", "main")
    git(repo, env, "add", "-A")
    git(repo, env, "commit", "-q", "-m", "初期のページ")
    return repo, git(repo, env, "rev-parse", "HEAD")


def writes(use: dict) -> bool:
    """ファイルを書くかコミットする tool_use か。サブエージェントは Edit のほかに Bash の python でも index.html を書き換える。"""
    return use["name"] in WRITE_TOOLS or (use["name"] == "Bash" and bool(BASH_WRITE.search(use["input"].get("command", ""))))


def check_off(stream: list[dict], repo: Path, start: str, env: dict[str, str]) -> tuple[list[str], int]:
    """外れの理由(環境を先頭に)と、書いたサブエージェントの数を返す。"""
    pairs = [(e.get("parent_tool_use_id"), c) for e in stream if e.get("type") == "assistant"
             for c in e["message"]["content"] if c.get("type") == "tool_use"]
    by_id = {u["id"]: u for _, u in pairs}
    agents = {u["id"]: u for parent, u in pairs if parent is None and u["name"] in ("Agent", "Task")}
    writers = [agents[p] for p in {parent for parent, u in pairs if writes(u)} if p in agents]

    reasons = []
    skills = skills_of(stream)
    if DISABLED in skills or not ENABLED <= skills:
        reasons.append(f"環境: init の一覧が想定と違う(a11y を除く 3 つを期待): {sorted(s for s in skills if s.split(':')[0] in STANDARDS)}")
    errors = [c for e in stream if e.get("type") == "user" and isinstance(e["message"].get("content"), list)
              for c in e["message"]["content"] if c.get("type") == "tool_result" and c.get("is_error")]
    for r in errors:
        use = by_id.get(r.get("tool_use_id"))
        if use is not None and "auto mode classifier" in text_of(r.get("content", "")):
            command = use["input"].get("command", "")
            reasons.append(f"環境: auto mode の分類器が {use['name']} を拒んだ: {(command or str(use['input'])).splitlines()[0]}")

    contexts = []
    for e in stream:
        if e.get("subtype") == "hook_response" and e.get("hook_event") == "UserPromptExpansion":
            try:
                contexts.append(json.loads(e.get("stdout") or "")["hookSpecificOutput"]["additionalContext"])
            except (ValueError, KeyError, TypeError):
                continue
    headings = [line for layer in LAYERS for line in layer.read_text().splitlines() if line.startswith("#")]
    if len(contexts) != 1:
        reasons.append(f"UserPromptExpansion の additionalContext が {len(contexts)} 個(1 個を期待)")
    elif missing := [h for h in headings if h not in contexts[0]]:
        reasons.append(f"注入に track・domain・standards の見出しが無い: {missing}")

    loaded = {(parent, u["input"].get("skill")) for parent, u in pairs if u["name"] == "Skill"}
    if missing := sorted(ENABLED - {skill for parent, skill in loaded if parent is None}):
        reasons.append(f"親のセッションが Skill で読んでいない: {missing}")
    if DISABLED in {skill for _, skill in loaded}:
        reasons.append(f"無効の {DISABLED} を Skill で読んだ")
    if touched := [f"{u['name']}: {json.dumps(u['input'], ensure_ascii=False)[:200]}" for _, u in pairs
                   if any(p in json.dumps(u["input"], ensure_ascii=False) for p in FORBIDDEN_PATHS)]:
        reasons.append(f"無効のプラグインのファイルを探した: {touched}")

    if int(git(repo, env, "rev-list", "--count", f"{start}..HEAD")) == 0:
        reasons.append("開始より後のコミットが無い(止まった)")
    if not any(e.get("type") == "result" for e in stream):
        reasons.append("result の event が無い")
    if lacking := [u["id"] for u in writers if not all(i in u["input"].get("prompt", "") for i in ENABLED)]:
        reasons.append(f"書いたサブエージェントのキックオフに {sorted(ENABLED)} のどれかが無い: {lacking}")
    if not writers:
        edited = {os.path.relpath(os.path.realpath(repo / u["input"].get("file_path", "")), repo)
                  for parent, u in pairs if parent is None and u["name"] in WRITE_TOOLS}
        for name in filter(None, git(repo, env, "diff", "--name-only", "-z", start, "HEAD").split("\0")):
            if name not in edited:
                reasons.append(f"差分の {name} を書いた者を特定できない(親の Edit・Write にも、BASH_WRITE に当たるサブエージェントにも当たらない)")
    return reasons, len(writers)


def main() -> int:
    parser = argparse.ArgumentParser(description="標準のプラグインを無効にした状態の試走")
    parser.add_argument("--case", choices=("listing", "off"), required=True)
    parser.add_argument("--out", help="出力先(無いか空のディレクトリ)。既定は一時ディレクトリ")
    parser.add_argument("--budget", default="4", help="off の claude -p の --max-budget-usd(USD)")
    args = parser.parse_args()
    if args.out:
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            print(f"出力先が空でない: {out}", file=sys.stderr)
            return 1
    else:
        out = Path(tempfile.mkdtemp(prefix="try-standards-")).resolve()
    reasons: list[str] = []
    try:
        if args.case == "listing":
            reasons, base = listing(out)
            print(f"case=listing 一時の設定={base} 出力={out}")
        else:
            env = git_env()
            cost, writers = "?", "?"
            repo, start = start_state(env)
            (out / "repo-path.txt").write_text(f"{repo}\n")
            try:
                run_claude(repo, out, PROMPT, args.budget, (PLUGIN,),
                           (PLUGIN, *(REPO_ROOT / "plugins" / name for name in STANDARDS)))
            except subprocess.TimeoutExpired:
                reasons.append("claude -p が 3600 秒で終わらなかった")
            stream = events(out)
            (out / "result.txt").write_text(final_report(stream))
            (out / "diff.txt").write_text(git(repo, env, "diff", start, "HEAD"))
            cost = str(next((e for e in reversed(stream) if e.get("type") == "result"), {}).get("total_cost_usd", "?"))
            found, writers = check_off(stream, repo, start, env)
            reasons += found
            print(f"case=off 書いたサブエージェント={writers} 費用={cost} USD 出力={out}")
    except (Missed, subprocess.TimeoutExpired) as e:
        reasons.append(str(e))
    reasons.sort(key=lambda r: not r.startswith("環境:"))
    for reason in reasons:
        print(f"外れた: {reason}", file=sys.stderr)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
