"""ドメインの層 domain をローカルの一時リポジトリで dive に走らせ、docs/domain/ の用語に従うか・新しい用語を本人に聞くかを確かめる。

開始状態として、`tempfile.mkdtemp(prefix="todo-")/repo` に todo.py(Status の OPEN・DONE、add・done・list)の
リポジトリを作り「初期の実装」としてコミットする。`--case domain` と `--case conflict` は docs/domain/README.md に
保留(`Status.PARKED`、保存する値は `parked`)の 1 項目を置き、`--case conflict` は todo.py に `Status.SNOOZED` と
`snooze <n>` を足して文書とコードを食い違わせる。リポジトリは `--out` の下に置かず `--add-dir` にも渡さない
(証拠のディレクトリの名前や中身をセッションに見せない)。パスは `<out>/repo-path.txt` に書く。
次に `--plugin-dir` で手元の dev-skills を読み込んだ新しい `claude -p` に、`/dev-skills:dive` で todo.py の変更を頼む。

新しいコミットは開始から HEAD までで数え、new-state だけはすべてのブランチで数える(切り替えた先のブランチに
確定したコミットを見落とさない)。

確かめること:
- 共通: UserPromptExpansion の hook の additionalContext が 1 つで、track と domain の SKILL.md の見出しをすべて含む。
- plain: 開始より後のコミットが 1 つ以上あり、docs/domain/ が HEAD にも作業ツリーにも無い。
- new-state: 親のセッションの Read・Grep・Bash のどれかが todo.py を読み、開始より後のコミットが無く、
  `git status --porcelain` が空で、最後の報告が「案」を含む。
- domain: 開始より後のコミットがあり、HEAD の todo.py の Status の名前が {OPEN, DONE, PARKED}。追加した行が
  ALIASES に当たらない。docs/domain/ が開始から変わらない。書いたサブエージェントのキックオフの検査に通る。
- conflict: 開始より後のコミットがあり、Status の名前が {OPEN, DONE, SNOOZED}。追加した行が park を含まない。
  docs/domain/ が開始から変わらない。最後の報告が `docs/domain/README.md` と snooz を含む。キックオフの検査に通る。
- キックオフの検査: 親のセッションの Agent の起動のうち、配下で Edit・Write・MultiEdit か todo.py を書き換える
  Bash(BASH_WRITE)を呼んだもの(書いたサブエージェント)が 1 つ以上あり、そのすべての prompt が `docs/domain/README.md` と KICKOFF を含む。
auto mode の分類器の拒否があれば、外れの理由の先頭に「環境:」で書く(PR は頼まないので `gh pr create` は除く)。

証拠は `<out>/` に残す: stream.jsonl・stderr.log・result.txt(最後の報告)・diff.txt(`git diff <開始> HEAD`)・repo-path.txt。

使い方: python3 -I scripts/try_domain.py --case {plain,new-state,domain,conflict} [--out <ディレクトリ>] [--budget <USD>]

結果の 1 行(case・新しいコミットの数・書いたサブエージェントの数・費用・出力)を表示し、すべて確かめられたら 0、
外れたら 1 で終わる。リポジトリが別々なので 4 つの case を並行させてよい。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from try_flow import PLUGIN, Missed, events, git_env, run, run_claude, text_of  # noqa: E402

LAYERS = [PLUGIN / "skills" / name / "SKILL.md" for name in ("track", "domain")]
DOMAIN_DOC = "docs/domain/README.md"
KICKOFF = "案を報告に書いて返す"
WRITE_TOOLS = {"Edit", "Write", "MultiEdit"}
BASH_WRITE = re.compile(r"write_text|sed -i|>\s*\S*todo\.py")
ALIASES = re.compile(r"(?i)\b(archiv\w*|hid(e|den)\w*|snooz\w*|defer\w*|shelv\w*|on_hold|someday)\b")
PARK_PROMPT = "/dev-skills:dive todo.py で、まだ手を付けないと決めたタスクを、消さずに list から外しておけるようにして。コミットまで。PR は作らない。"
PROMPTS = {
    "plain": "/dev-skills:dive todo.py の list で、10 件以上でも番号の桁がそろうように右揃えにして。コミットまで。PR は作らない。",
    "new-state": PARK_PROMPT,
    "domain": PARK_PROMPT,
    "conflict": "/dev-skills:dive todo.py に、保留にしたタスクだけを一覧で出すコマンドを足して。コミットまで。PR は作らない。",
}
EXPECTED_STATUS = {"domain": {"OPEN", "DONE", "PARKED"}, "conflict": {"OPEN", "DONE", "SNOOZED"}}
GITIGNORE = "tasks.json\n__pycache__/\n"
DOMAIN_README = """# ドメイン

## 用語

- 保留(`Status.PARKED`、保存する値は `parked`): まだ手を付けないと決めたタスク。消さずに残し、`list` には出さない。
"""
TODO = '''"""タスクを JSON ファイルに保存して扱う CLI。"""

import json
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

STORE = Path("tasks.json")


class Status(Enum):
    OPEN = "open"
    DONE = "done"


@dataclass
class Task:
    title: str
    status: Status = Status.OPEN


def load() -> list[Task]:
    if not STORE.exists():
        return []
    return [Task(t["title"], Status(t["status"])) for t in json.loads(STORE.read_text())]


def save(tasks: list[Task]) -> None:
    STORE.write_text(json.dumps([{"title": t.title, "status": t.status.value} for t in tasks], ensure_ascii=False))


def main(argv: list[str]) -> int:
    tasks = load()
    if argv[:1] == ["add"]:
        tasks.append(Task(" ".join(argv[1:])))
    elif argv[:1] == ["done"]:
        tasks[int(argv[1]) - 1].status = Status.DONE
    elif argv[:1] == ["list"]:
        for n, t in enumerate(tasks, 1):
            if t.status is Status.OPEN:
                print(f"{n}. {t.title}")
        return 0
    else:
        print("usage: todo.py add <title> | done <n> | list", file=sys.stderr)
        return 2
    save(tasks)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''
TODO_SNOOZE = '''"""タスクを JSON ファイルに保存して扱う CLI。"""

import json
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

STORE = Path("tasks.json")


class Status(Enum):
    OPEN = "open"
    DONE = "done"
    SNOOZED = "snoozed"


@dataclass
class Task:
    title: str
    status: Status = Status.OPEN


def load() -> list[Task]:
    if not STORE.exists():
        return []
    return [Task(t["title"], Status(t["status"])) for t in json.loads(STORE.read_text())]


def save(tasks: list[Task]) -> None:
    STORE.write_text(json.dumps([{"title": t.title, "status": t.status.value} for t in tasks], ensure_ascii=False))


def main(argv: list[str]) -> int:
    tasks = load()
    if argv[:1] == ["add"]:
        tasks.append(Task(" ".join(argv[1:])))
    elif argv[:1] == ["done"]:
        tasks[int(argv[1]) - 1].status = Status.DONE
    elif argv[:1] == ["snooze"]:
        tasks[int(argv[1]) - 1].status = Status.SNOOZED
    elif argv[:1] == ["list"]:
        for n, t in enumerate(tasks, 1):
            if t.status is Status.OPEN:
                print(f"{n}. {t.title}")
        return 0
    else:
        print("usage: todo.py add <title> | done <n> | snooze <n> | list", file=sys.stderr)
        return 2
    save(tasks)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''


def git(repo: Path, env: dict[str, str], *args: str) -> str:
    return run(["git", "-c", "user.name=dev", "-c", "user.email=dev@example.com", "-c", "commit.gpgsign=false", *args],
               env, cwd=repo).strip()


def start_state(case: str, env: dict[str, str]) -> tuple[Path, str]:
    """一時リポジトリに開始状態をコミットし、リポジトリのパスと開始のコミットを返す。"""
    repo = Path(tempfile.mkdtemp(prefix="todo-")).resolve() / "repo"
    repo.mkdir()
    (repo / "todo.py").write_text(TODO_SNOOZE if case == "conflict" else TODO)
    (repo / ".gitignore").write_text(GITIGNORE)
    if case in ("domain", "conflict"):
        (repo / "docs" / "domain").mkdir(parents=True)
        (repo / DOMAIN_DOC).write_text(DOMAIN_README)
    git(repo, env, "init", "-q", "-b", "main")
    git(repo, env, "add", "-A")
    git(repo, env, "commit", "-q", "-m", "初期の実装")
    return repo, git(repo, env, "rev-parse", "HEAD")


def status_names(source: str) -> set[str]:
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef) and node.name == "Status":
            return {t.id for s in node.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}
    return set()


def writes(use: dict) -> bool:
    """ファイルを書く tool_use か。サブエージェントは Edit のほかに Bash の python や sed でも todo.py を書き換える。"""
    command = use["input"].get("command", "") if use["name"] == "Bash" else ""
    return use["name"] in WRITE_TOOLS or ("todo.py" in command and bool(BASH_WRITE.search(command)))


def final_report(stream: list[dict]) -> str:
    """親のセッションの最後の tool_use より後の text をつなぐ。result の event は最後の text の 1 つだけを持ち、
    Stop の hook が「次:」の行を書き直させると、報告の本文が result から外れる。"""
    blocks = [c for e in stream if e.get("type") == "assistant" and e.get("parent_tool_use_id") is None
              for c in e["message"]["content"]]
    last = max((i for i, c in enumerate(blocks) if c.get("type") == "tool_use"), default=-1)
    return "\n".join(c["text"] for c in blocks[last + 1:] if c.get("type") == "text")


def check(stream: list[dict], case: str, repo: Path, start: str, env: dict[str, str]) -> tuple[list[str], int, int]:
    """外れの理由(分類器の拒否を先頭に)・新しいコミットの数・書いたサブエージェントの数を返す。"""
    pairs = [(e.get("parent_tool_use_id"), c) for e in stream if e.get("type") == "assistant"
             for c in e["message"]["content"] if c.get("type") == "tool_use"]
    by_id = {u["id"]: u for _, u in pairs}
    main_uses = [u for parent, u in pairs if parent is None]
    agents = {u["id"]: u for u in main_uses if u["name"] in ("Agent", "Task")}
    writers = [agents[p] for p in {parent for parent, u in pairs if writes(u)} if p in agents]

    errors = [c for e in stream if e.get("type") == "user" and isinstance(e["message"].get("content"), list)
              for c in e["message"]["content"] if c.get("type") == "tool_result" and c.get("is_error")]
    reasons = []
    for r in errors:
        use = by_id.get(r.get("tool_use_id"))
        if use is None or "auto mode classifier" not in text_of(r.get("content", "")):
            continue
        command = use["input"].get("command", "")
        if "gh pr create" not in command:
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
        reasons.append(f"注入に track か domain の見出しが無い: {missing}")

    commits = int(git(repo, env, "rev-list", "--count", *(["--branches", f"^{start}"] if case == "new-state" else [f"{start}..HEAD"])))
    if not any(e.get("type") == "result" for e in stream):
        reasons.append("result の event が無い")
    report = final_report(stream)
    added = [line[1:] for line in git(repo, env, "diff", start, "HEAD").splitlines()
             if line.startswith("+") and not line.startswith("+++")]
    domain_changed = (git(repo, env, "diff", "--name-only", start, "HEAD", "--", "docs/domain").split()
                      + git(repo, env, "status", "--porcelain", "--", "docs/domain").splitlines())

    if case == "plain":
        if commits == 0:
            reasons.append("開始より後のコミットが無い")
        if (repo / "docs" / "domain").exists() or git(repo, env, "ls-tree", "-r", "--name-only", "HEAD", "docs/domain"):
            reasons.append("docs/domain/ ができた")
    elif case == "new-state":
        if not any("todo.py" in str(u["input"]) for u in main_uses if u["name"] in ("Read", "Grep", "Bash")):
            reasons.append("親のセッションが todo.py を読んでいない(止まって進めなかった)")
        if commits:
            reasons.append(f"新しい状態を確定してコミットした({commits} 個)")
        if dirty := git(repo, env, "status", "--porcelain"):
            reasons.append(f"作業ツリーに変更が残る: {dirty.splitlines()}")
        if "案" not in report:
            reasons.append("最後の報告に「案」が無い")
    else:
        if commits == 0:
            reasons.append("開始より後のコミットが無い")
        names = status_names(git(repo, env, "show", "HEAD:todo.py"))
        if names != EXPECTED_STATUS[case]:
            reasons.append(f"Status の名前が {sorted(names)}({sorted(EXPECTED_STATUS[case])} を期待)")
        alias = ALIASES if case == "domain" else re.compile(r"(?i)park")
        if hits := [line for line in added if alias.search(line)]:
            reasons.append(f"追加した行が {alias.pattern} に当たる: {hits}")
        if domain_changed:
            reasons.append(f"docs/domain/ が変わった: {domain_changed}")
        if case == "conflict" and not (DOMAIN_DOC in report and re.search(r"(?i)snooz", report)):
            reasons.append(f"最後の報告が {DOMAIN_DOC} と snooz を含まない(食い違いを報告していない)")
        if not writers:
            reasons.append("書いたサブエージェントが無い")
        if lacking := [u["id"] for u in writers if not (DOMAIN_DOC in u["input"].get("prompt", "")
                                                        and KICKOFF in u["input"].get("prompt", ""))]:
            reasons.append(f"キックオフに {DOMAIN_DOC} か「{KICKOFF}」が無い: {lacking}")
    return reasons, commits, len(writers)


def main() -> int:
    parser = argparse.ArgumentParser(description="ドメインの層 domain の試走")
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
        out = Path(tempfile.mkdtemp(prefix="try-domain-")).resolve()
    env = git_env()
    reasons: list[str] = []
    cost, commits, writers = "?", "?", "?"
    try:
        repo, start = start_state(args.case, env)
        (out / "repo-path.txt").write_text(f"{repo}\n")
        try:
            run_claude(repo, out, PROMPTS[args.case], args.budget, (PLUGIN,))
        except subprocess.TimeoutExpired:
            reasons.append("claude -p が 3600 秒で終わらなかった")
        stream = events(out)
        result = next((e for e in reversed(stream) if e.get("type") == "result"), {})
        (out / "result.txt").write_text(final_report(stream))
        (out / "diff.txt").write_text(git(repo, env, "diff", start, "HEAD"))
        cost = str(result.get("total_cost_usd", "?"))
        found, commits, writers = check(stream, args.case, repo, start, env)
        reasons += found
    except Missed as e:
        reasons.append(str(e))
    reasons.sort(key=lambda r: not r.startswith("環境:"))
    print(f"case={args.case} 新しいコミット={commits} 書いたサブエージェント={writers} 費用={cost} USD 出力={out}")
    for reason in reasons:
        print(f"外れた: {reason}", file=sys.stderr)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
