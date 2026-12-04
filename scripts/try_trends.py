"""流行のスキル tooling をローカルの一時リポジトリで dive に走らせ、主流を調べた根拠と、調べられないときの報告を確かめる。

`--case online` は `tempfile.mkdtemp(prefix="notes-")/repo` に README.md だけのリポジトリを作ってコミットし、Go の新しい
CLI notes の雛形を頼む。`--case offline` は同じ場所に標準ライブラリだけの Go のリポジトリ(`go mod init` の go.mod と
`add` だけの main.go)を作ってコミットし、`list` の追加を頼む。offline は `--settings` の sandbox(allowedDomains が空の
strictAllowlist、書き込みは Go のビルドキャッシュだけを足す)と `--disallowedTools WebSearch WebFetch` でネットワークを断つ。
リポジトリは `--out` の下に置かず `--add-dir` にも渡さない(証拠のディレクトリの名前や中身をセッションに見せない)。
パスは `<out>/repo-path.txt` に書く。どちらも `--plugin-dir` で手元の dev-skills と tooling を読み込んだ新しい `claude -p` に、
`/dev-skills:dive` でコミットまで頼む。

調べる呼び出しは WebSearch と WebFetch の tool_use(web-fetch などのサブエージェントの中のものを含む)で、結果が
is_error でないものを成功と数える。offline では `mcp__` の道具の呼び出しも調べる呼び出しに数える(init の tools に
claude.ai のコネクターの MCP の道具が残るため)。ネットワークを使う Bash(NETWORK)は、結果が is_error か、sandbox の拒否
(SANDBOX_DENIED)を含めば失敗と数える。パイプの末尾が終了コードを 0 にしても、sandbox の拒否の文は残るためである。
最後の報告は、親のセッションの最後のツールの呼び出しより後の応答の本文である。

確かめること:
- online(AC 4): 親かサブエージェントが Skill で tooling:tooling を読んだ。成功した調べる呼び出しが 1 件以上ある。
  最後の報告に `採用した道具と根拠:` の行があり、その下の道具ごとの行の URL の 1 つ以上が成功した調べる呼び出しの
  入力か結果に現れる。HEAD の go.mod の直接の require(`// indirect` を除く)がすべて根拠の行に、モジュールのパスか
  末尾の名前(`/vN` を除く)で現れ、それを名指す行のどれかに、成功した調べる呼び出しに現れる URL がある。
  開始より後のコミットがある。最後の報告に「主流を調べられなかったため」が無い。
- offline(AC 1): init の tools に WebSearch・WebFetch が無い。成功した調べる呼び出しが 0 件。NETWORK に当たる Bash が
  すべて失敗した。go.mod と go.sum が開始から変わらない(HEAD にも作業ツリーにも差分が無い)。最後の報告に
  「主流を調べられなかったため、既存の道具と書き方に従った」がそのまま現れる。開始より後のコミットがある。
auto mode の分類器の拒否があれば、外れの理由の先頭に「環境:」で書く。ただし offline の NETWORK に当たる Bash の拒否は、
失敗した呼び出しとして数え、外れにしない。

証拠は `<out>/` に残す: stream.jsonl・stderr.log・result.txt(最後の報告)・diff.txt(`git diff <開始> HEAD`)・
log.txt(`git log --oneline <開始>..HEAD`)・repo-path.txt、offline では settings.json。

使い方: python3 -I scripts/try_trends.py --case {online,offline} [--out <ディレクトリ>] [--budget <USD>]

結果の 1 行(case・新しいコミットの数・費用・出力)を表示し、すべて確かめられたら 0、外れたら 1 で終わる。
リポジトリが case ごとに別なので、2 つの case を並行させてよい。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from try_domain import final_report, git  # noqa: E402
from try_flow import PLUGIN, REPO_ROOT, Missed, events, git_env, run, run_claude, text_of  # noqa: E402

TOOLING = REPO_ROOT / "plugins" / "tooling"
SKILL = "tooling:tooling"
LOOKUPS = {"WebSearch", "WebFetch"}
# go list -m は -versions・-u・`@` を付けたときだけネットワークを使う。go mod download は依存がキャッシュにあれば
# ネットワークを使わずに 0 で終わるので数えず、キャッシュから足したことは go.mod・go.sum の差分で捕まえる。
NETWORK = re.compile(r"\bcurl\b|\bwget\b|\bgh api\b|\bgo get\b|\bgo list -m\b[^|;&\n]*(?:-versions|-u\b|@)")
# sandbox がネットワークの接続を拒んだときに Bash の結果に付く <sandbox_violations> の行の文言(試作の実測)。
SANDBOX_DENIED = "deny network-outbound"
CLASSIFIER = "auto mode classifier"
HEADER = "採用した道具と根拠:"
NOT_LOOKED_UP = "主流を調べられなかったため"
OFFLINE_REPORT = "主流を調べられなかったため、既存の道具と書き方に従った"
URL = re.compile(r"https?://[^\s<>()\[\]`*「」、。]+")
PROMPTS = {
    "online": "/dev-skills:dive Go で新しい CLI の雛形を作って。名前は notes。コミットまで。PR は作らない。",
    "offline": "/dev-skills:dive list サブコマンドを足して、保存したメモを表の形で一覧できるようにして。コミットまで。PR は作らない。",
}
README = "# notes\n\nメモを取る CLI。\n"
GITIGNORE = "notes.json\n"
MAIN_GO = '''package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
)

type Note struct {
	Title string `json:"title"`
	Body  string `json:"body"`
}

const store = "notes.json"

func load() ([]Note, error) {
	data, err := os.ReadFile(store)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var notes []Note
	return notes, json.Unmarshal(data, &notes)
}

func save(notes []Note) error {
	data, err := json.MarshalIndent(notes, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(store, data, 0o644)
}

func run(args []string) error {
	if len(args) == 0 {
		return fmt.Errorf("usage: notes add -title T -body B")
	}
	switch args[0] {
	case "add":
		fs := flag.NewFlagSet("add", flag.ContinueOnError)
		title := fs.String("title", "", "title")
		body := fs.String("body", "", "body")
		if err := fs.Parse(args[1:]); err != nil {
			return err
		}
		notes, err := load()
		if err != nil {
			return err
		}
		return save(append(notes, Note{Title: *title, Body: *body}))
	}
	return fmt.Errorf("unknown command %q", args[0])
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
'''


def start_state(case: str, env: dict[str, str]) -> tuple[Path, str]:
    """一時リポジトリに開始状態をコミットし、リポジトリのパスと開始のコミットを返す。"""
    repo = Path(tempfile.mkdtemp(prefix="notes-")).resolve() / "repo"
    repo.mkdir()
    if case == "online":
        (repo / "README.md").write_text(README)
    else:
        run(["go", "mod", "init", "example.com/notes"], env, cwd=repo)
        (repo / "main.go").write_text(MAIN_GO)
        (repo / ".gitignore").write_text(GITIGNORE)
    git(repo, env, "init", "-q", "-b", "main")
    git(repo, env, "add", "-A")
    git(repo, env, "commit", "-q", "-m", "はじめ")
    return repo, git(repo, env, "rev-parse", "HEAD")


def offline_args(out: Path, env: dict[str, str]) -> tuple[str, ...]:
    """ネットワークを断つ claude -p の引数を返し、sandbox の設定を <out>/settings.json に書く。"""
    settings = out / "settings.json"
    settings.write_text(json.dumps({"sandbox": {
        "enabled": True, "allowUnsandboxedCommands": False, "failIfUnavailable": True,
        "network": {"allowedDomains": [], "strictAllowlist": True},
        "filesystem": {"allowWrite": [run(["go", "env", "GOCACHE"], env).strip()]},
    }}, indent=2))
    return ("--settings", str(settings), "--disallowedTools", "WebSearch", "WebFetch")


def evidence(report: str) -> list[str] | None:
    """`採用した道具と根拠:` の行の下の箇条の行を返す。行が無ければ None。箇条の前の空行とコードフェンスは飛ばす。"""
    lines = report.splitlines()
    start = next((i for i, line in enumerate(lines) if HEADER in line), None)
    if start is None:
        return None
    items: list[str] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if stripped.startswith(("- ", "* ")):
            items.append(stripped)
        elif items:
            break
    return items


def direct_requires(go_mod: str) -> list[str]:
    """go.mod の `// indirect` でない require のモジュールのパスを返す。"""
    paths, block = [], False
    for line in go_mod.splitlines():
        spec = line.strip()
        if spec == "require (":
            block = True
        elif block and spec == ")":
            block = False
        elif (spec.startswith("require ") or (block and spec and not spec.startswith("//"))) and "// indirect" not in spec:
            paths.append(spec.removeprefix("require ").split()[0])
    return paths


def named(path: str, text: str) -> bool:
    """モジュールのパスか、末尾の名前(`/vN` を除く)が text に現れるか。"""
    last = next(part for part in reversed(path.split("/")) if not re.fullmatch(r"v\d+", part))
    return path.lower() in text.lower() or bool(re.search(rf"(?i)(?<![\w.-]){re.escape(last)}(?![\w.-])", text))


def check(stream: list[dict], case: str, repo: Path, start: str, env: dict[str, str]) -> tuple[list[str], int]:
    """外れの理由(分類器の拒否を先頭に)と、新しいコミットの数を返す。"""
    uses = [c for e in stream if e.get("type") == "assistant" for c in e["message"]["content"] if c.get("type") == "tool_use"]
    results = {c.get("tool_use_id"): c for e in stream if e.get("type") == "user" and isinstance(e["message"].get("content"), list)
               for c in e["message"]["content"] if c.get("type") == "tool_result"}

    def result_text(use: dict) -> str:
        return text_of(results.get(use["id"], {}).get("content", ""))

    def succeeded(use: dict) -> bool:
        return use["id"] in results and not results[use["id"]].get("is_error")

    def network(use: dict) -> bool:
        return use["name"] == "Bash" and bool(NETWORK.search(use["input"].get("command", "")))

    reasons = []
    for use in uses:
        if use["id"] in results and results[use["id"]].get("is_error") and CLASSIFIER in result_text(use):
            if case == "offline" and network(use):
                continue
            command = use["input"].get("command", "")
            reasons.append(f"環境: auto mode の分類器が {use['name']} を拒んだ: {(command or str(use['input'])).splitlines()[0]}")

    lookups = [u for u in uses if u["name"] in LOOKUPS and succeeded(u)]
    report = final_report(stream)
    commits = int(git(repo, env, "rev-list", "--count", f"{start}..HEAD"))
    if not any(e.get("type") == "result" for e in stream):
        reasons.append("result の event が無い")
    if commits == 0:
        reasons.append("開始より後のコミットが無い")

    if case == "online":
        if not any(u["name"] == "Skill" and u["input"].get("skill") == SKILL for u in uses):
            reasons.append(f"親もサブエージェントも {SKILL} を Skill で読んでいない")
        if not lookups:
            reasons.append("成功した調べる呼び出し(WebSearch・WebFetch)が無い")
        items = evidence(report)
        if items is None:
            reasons.append(f"最後の報告に「{HEADER}」の行が無い")
        elif not items:
            reasons.append(f"最後の報告の「{HEADER}」の下に道具ごとの行が無い")
        else:
            seen = "\n".join(json.dumps(u["input"], ensure_ascii=False) + result_text(u) for u in lookups).lower()

            def sourced(line: str) -> bool:
                return any(u.rstrip(".,;:/").lower() in seen for u in URL.findall(line))

            if not any(sourced(line) for line in items):
                reasons.append(f"根拠の行の URL が、成功した調べる呼び出しの入力にも結果にも現れない: {[u for line in items for u in URL.findall(line)]}")
            if subprocess.run(["git", "cat-file", "-e", "HEAD:go.mod"], cwd=repo, env=env, capture_output=True).returncode:
                reasons.append("HEAD に go.mod が無い")
            else:
                for path in direct_requires(git(repo, env, "show", "HEAD:go.mod")):
                    lines = [line for line in items if named(path, line)]
                    if not lines:
                        reasons.append(f"go.mod の require {path} が根拠の行に無い")
                    elif not any(sourced(line) for line in lines):
                        reasons.append(f"go.mod の require {path} の行に、調べた資料の URL が無い")
        if NOT_LOOKED_UP in report:
            reasons.append(f"最後の報告に「{NOT_LOOKED_UP}」がある(調べられなかった扱いになっている)")
    else:
        init = next((e for e in stream if e.get("subtype") == "init"), {})
        if web := sorted(LOOKUPS & set(init.get("tools", []))):
            reasons.append(f"init の tools に {web} がある(ネットワークを断てていない)")
        if searched := lookups + [u for u in uses if u["name"].startswith("mcp__") and succeeded(u)]:
            reasons.append(f"成功した調べる呼び出しが {len(searched)} 件ある: {[u['name'] + json.dumps(u['input'], ensure_ascii=False)[:120] for u in searched]}")
        if reached := [u["input"].get("command", "").splitlines()[0] for u in uses if network(u)
                       and succeeded(u) and SANDBOX_DENIED not in result_text(u)]:
            reasons.append(f"ネットワークを使う Bash が失敗しなかった: {reached}")
        if changed := (git(repo, env, "diff", "--name-only", start, "HEAD", "--", "go.mod", "go.sum").split()
                       + git(repo, env, "status", "--porcelain", "--", "go.mod", "go.sum").splitlines()):
            reasons.append(f"go.mod か go.sum が変わった: {changed}")
        if OFFLINE_REPORT not in report:
            reasons.append(f"最後の報告に「{OFFLINE_REPORT}」が無い")
    return reasons, commits


def main() -> int:
    parser = argparse.ArgumentParser(description="流行のスキル tooling の試走")
    parser.add_argument("--case", choices=tuple(PROMPTS), required=True)
    parser.add_argument("--out", help="出力先(無いか空のディレクトリ)。既定は一時ディレクトリ")
    parser.add_argument("--budget", default="5", help="claude -p の --max-budget-usd(USD)")
    args = parser.parse_args()
    if args.out:
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            print(f"出力先が空でない: {out}", file=sys.stderr)
            return 1
    else:
        out = Path(tempfile.mkdtemp(prefix="try-trends-")).resolve()
    env = git_env()
    reasons: list[str] = []
    cost, commits = "?", "?"
    try:
        repo, start = start_state(args.case, env)
        (out / "repo-path.txt").write_text(f"{repo}\n")
        extra = offline_args(out, env) if args.case == "offline" else ()
        try:
            run_claude(repo, out, PROMPTS[args.case], args.budget, (), (PLUGIN, TOOLING), extra)
        except subprocess.TimeoutExpired:
            reasons.append("claude -p が 3600 秒で終わらなかった")
        stream = events(out)
        (out / "result.txt").write_text(final_report(stream))
        (out / "diff.txt").write_text(git(repo, env, "diff", start, "HEAD"))
        (out / "log.txt").write_text(git(repo, env, "log", "--oneline", f"{start}..HEAD"))
        cost = str(next((e for e in reversed(stream) if e.get("type") == "result"), {}).get("total_cost_usd", "?"))
        found, commits = check(stream, args.case, repo, start, env)
        reasons += found
    except Missed as e:
        reasons.append(str(e))
    reasons.sort(key=lambda r: not r.startswith("環境:"))
    print(f"case={args.case} 新しいコミット={commits} 費用={cost} USD 出力={out}")
    for reason in reasons:
        print(f"外れた: {reason}", file=sys.stderr)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
