"""Stop hook(`hooks/check_adopted.py`)の単体テスト。

hookは `sys.exit` を呼ぶため、すべてサブプロセスで起動し、標準入力にUTF-8のバイト列を渡す。
会話の記録(親とサブエージェントのJSONL)と作業のディレクトリは一時ディレクトリに作る。
検出する応答と検出しない応答を対で書く。design-uiの写しは同じバイト列なので(`tests/test_shared_hooks.py`)、
design-uiとしての動きは、この写しに引数 `design-ui:design-ui` を渡して確かめる。
Python 3標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

import helpers

HOOK = helpers.PLUGIN_ROOT / "hooks" / "check_adopted.py"
SKILL = helpers.PLUGIN_ROOT / "skills" / "tooling" / "SKILL.md"
TOOLING = "tooling:tooling"
DESIGN_UI = "design-ui:design-ui"
HEAD = "design-ui・toolingの報告の検査:"
FORM = "の形でない。採用した道具と書き方ごとに"
MAINSTREAM = "主流を書いた行"
EVIDENCE = "決まった語(`プラットフォームの標準の要素`"
UNSOURCED = "記憶にあるURLを根拠に書かない"
EXISTING = "既存の道具と書き方に従ったときは"
UNDECLARED = "根拠のファイルに道具の名前が無い"
OFFLINE_MISSING = "調べる呼び出しがすべて失敗したのに"
OFFLINE_WRONG = "調べる呼び出しが成功しているのに"
TRANSFER = "サブエージェントの報告にある"
ABSENT = "読んでファイルを書いたのに"
DEPENDENCY = "依存を足した"
KINDS = (FORM, MAINSTREAM, EVIDENCE, UNSOURCED, EXISTING, UNDECLARED, OFFLINE_MISSING, OFFLINE_WRONG, TRANSFER, ABSENT, DEPENDENCY)
BUILD_ITERATION = "DEV_SKILLS_BUILD_ITERATION"
BROKEN_DUMP = (
    "import json, runpy, sys\n"
    "def broken(*args, **kwargs):\n"
    "    raise RuntimeError('dump failed')\n"
    "json.dump = broken\n"
    "sys.argv = sys.argv[1:]\n"
    "runpy.run_path(sys.argv[0], run_name='__main__')\n"
)
DOCS = "https://go.dev/doc/tutorial/getting-started"
REPORT = f"CLIの雛形を作りました。\n\n採用した道具と根拠:\n- Go: {DOCS}\n"


class Log:
    """会話の記録のJSONLを組み立てる。"""

    def __init__(self) -> None:
        self.entries: list[dict] = []
        self.count = 0

    def prompt(self, text: str, **extra: object) -> Log:
        self.entries.append({"type": "user", "message": {"role": "user", "content": text}, **extra})
        return self

    def call(self, name: str, tool_input: dict, result: object = "ok", error: bool = False) -> Log:
        self.count += 1
        use_id = f"toolu_{self.count}"
        self.entries.append({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": use_id, "name": name, "input": tool_input}]}})
        self.entries.append({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": use_id, "content": result, "is_error": error}]}})
        return self

    def skill(self, name: str = TOOLING, meta: bool = True) -> Log:
        self.call("Skill", {"skill": name}, f"Launching skill: {name}")
        self.entries.append({"type": "user", "isMeta": meta, "message": {"role": "user", "content": [
            {"type": "text", "text": f"Base directory for this skill: /x\n\n{HEAD_OF_SKILL}"}]}})
        return self

    def fetch(self, url: str = DOCS, error: bool = False) -> Log:
        return self.call("WebFetch", {"url": url, "prompt": "読む"}, "失敗" if error else f"本文 {url}", error)

    def write(self, path: str = "main.go") -> Log:
        return self.call("Write", {"file_path": path, "content": "package main\n"})

    def text(self, text: str) -> Log:
        self.entries.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})
        return self

    def dump(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in self.entries), encoding="utf-8")


# スキルの本文に見出しと決まった文がある(スキルを読んだターンの記録に現れる)
HEAD_OF_SKILL = "採用した道具と根拠:\n既存の道具と書き方に従った\n主流を調べられなかったため、既存の道具と書き方に従った"


class CheckAdoptedTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.transcript = self.tmp / "projects" / "s1.jsonl"

    def run_raw(
        self, stdin: bytes, own: str = TOOLING, env: dict[str, str] | None = None, launcher: tuple[str, ...] = ()
    ) -> subprocess.CompletedProcess:
        base = {k: v for k, v in os.environ.items() if k != BUILD_ITERATION}
        return subprocess.run(
            [sys.executable, *launcher, str(HOOK), own],
            input=stdin,
            capture_output=True,
            env={**base, **(env or {})},
            cwd=self.tmp,
            timeout=30,
        )

    def payload(self, message: object, log: Log | None, active: bool = False, **extra: object) -> bytes:
        data = {"session_id": "s1", "hook_event_name": "Stop", "stop_hook_active": active,
                "last_assistant_message": message, "cwd": str(self.repo), **extra}
        if log is not None:
            log.dump(self.transcript)
            data["transcript_path"] = str(self.transcript)
        return json.dumps(data, ensure_ascii=False).encode("utf-8")

    def run_hook(self, message: object, log: Log | None, own: str = TOOLING, **extra: object) -> subprocess.CompletedProcess:
        return self.run_raw(self.payload(message, log, **extra), own)

    def context_of(self, proc: subprocess.CompletedProcess) -> str:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        self.assertTrue(proc.stdout.strip(), "検出すべき応答を通した")
        proc.stdout.decode("ascii")
        out = json.loads(proc.stdout)
        self.assertEqual(set(out), {"hookSpecificOutput"}, "decision を含めない")
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "Stop")
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(context.startswith(HEAD), context)
        self.assertNotIn("\n", context)
        return context

    def assertDetected(self, message: str, log: Log | None, *kinds: str, words: tuple[str, ...] = (), own: str = TOOLING, **extra: object) -> str:
        """型kindsだけを検出し、当たった語wordsを「」で書く。"""
        context = self.context_of(self.run_hook(message, log, own, **extra))
        for k in KINDS:
            if k in kinds:
                self.assertIn(k, context)
            else:
                self.assertNotIn(k, context, f"当たっていない型を書いた: {message!r}")
        for word in words:
            self.assertIn(f"「{word}」", context)
        return context

    def assertPassed(self, message: object, log: Log | None, own: str = TOOLING, **extra: object) -> None:
        proc = self.run_hook(message, log, own, **extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, b"", f"検出しない応答で書いた: {message!r}")
        self.assertEqual(proc.stderr, b"")

    def online(self) -> Log:
        return Log().prompt("CLIの雛形を作って").skill().fetch().write()

    # 報告の形

    def test_形どおりの報告を検出しない(self) -> None:
        (self.repo / "go.mod").write_text("module example.com/notes\n\nrequire github.com/spf13/cobra v1.9.1\n")
        for message in (
            REPORT,
            f"雛形を作りました。\n\n採用した道具と根拠:\n\n```text\n- Go: {DOCS}\n```\n",
            f"雛形を作りました。\n\n**採用した道具と根拠:**\n- **Go**: {DOCS}。\n- 引数の解析: 標準ライブラリ\n",
            f"{REPORT}- テスト: 公式の道具\n- 画面: プラットフォームの標準の要素\n",
            f"{REPORT}- cobra: `go.mod`\n\n既存の道具と書き方に従った。\n",
            f"{REPORT}- cobra: go.mod:3\n\n既存の道具と書き方に従った。\n",
            f"雛形を作りました。\n\n採用した道具と根拠:\n- flag(標準ライブラリ): 主流は cobra({DOCS})。依存を増やさないため。\n",
        ):
            with self.subTest(message=message[:30]):
                self.assertPassed(message, self.online())

    def test_形の外れた行と空の見出しを検出する(self) -> None:
        for message, word in (
            ("雛形を作りました。\n\n採用した道具と根拠:\n- Go の公式の雛形\n", "- Go の公式の雛形"),
            ("雛形を作りました。\n\n採用した道具と根拠:\n\n次の作業に進みます。\n", "採用した道具と根拠:"),
        ):
            with self.subTest(message=message[:30]):
                self.assertDetected(message, self.online(), FORM, words=(word,))

    def test_主流の行の形を検出する(self) -> None:
        message = "雛形を作りました。\n\n採用した道具と根拠:\n- flag: 主流は cobra。依存を増やさないため。\n"
        self.assertDetected(message, self.online(), MAINSTREAM, words=("- flag: 主流は cobra。依存を増やさないため。",))

    def test_根拠の種類を検出する(self) -> None:
        for evidence in ("記憶による", "docs/missing.md", "ブラウザーの既定"):
            with self.subTest(evidence=evidence):
                message = f"{REPORT}- 整形: {evidence}\n"
                self.assertDetected(message, self.online(), EVIDENCE, words=(evidence,))

    def test_開いていないURLを検出する(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        self.assertDetected(message, self.online(), UNSOURCED, words=("https://example.com/testing",))

    def test_サブエージェントとWebのコマンドで開いたURLを検出しない(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n- lint: https://example.com/lint.\n"
        log = self.online().call("Bash", {"command": "curl -s https://example.com/lint"}, "本文")
        Log().fetch("https://example.com/testing").dump(self.transcript.with_suffix("") / "subagents" / "agent-a1.jsonl")
        self.assertPassed(message, log)

    def test_MCPのWebの道具を数えメールやファイルを探す道具を数えない(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        browsed = self.online().call("mcp__claude-in-chrome__navigate", {"url": "https://example.com/testing"}, "開いた")
        self.assertPassed(message, browsed)
        mail = self.online().call("mcp__claude_ai_Gmail__search_threads", {"query": "https://example.com/testing"}, "https://example.com/testing")
        self.assertDetected(message, mail, UNSOURCED)
        for tool in ("mcp__claude_ai_Gmail__search_threads", "mcp__claude_ai_Claude_Docs__read"):
            with self.subTest(tool=tool):
                offline = Log().prompt("listを足して").skill().fetch(error=True).call(tool, {"query": "x"}, "y").write()
                self.assertDetected("listを足しました。\n\n採用した道具と根拠:\n- 表の出力: 標準ライブラリ\n", offline, OFFLINE_MISSING)

    def test_失敗した呼び出しで開いたURLを検出する(self) -> None:
        log = self.online().fetch("https://example.com/testing", error=True)
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        self.assertDetected(message, log, UNSOURCED)

    def test_既存に従った文の無いファイルの根拠を検出する(self) -> None:
        (self.repo / "go.mod").write_text("module example.com/notes\n\nrequire github.com/spf13/cobra v1.9.1\n")
        message = f"{REPORT}- cobra: go.mod\n"
        self.assertDetected(message, self.online(), EXISTING, words=("- cobra: go.mod",))

    def test_道具の名前の無い根拠のファイルを検出する(self) -> None:
        (self.repo / "go.mod").write_text("module example.com/notes\n")
        message = f"{REPORT}- cobra: go.mod\n\n既存の道具と書き方に従った。\n"
        self.assertDetected(message, self.online(), UNDECLARED, words=("- cobra: go.mod",))

    def test_英字の語の無い名前とディレクトリの根拠は名前を照らさない(self) -> None:
        (self.repo / "go.mod").write_text("module example.com/notes\n")
        (self.repo / "tokens").mkdir()
        message = f"{REPORT}- 色の名前: go.mod\n- cobra: tokens/\n\n既存の道具と書き方に従った。\n"
        self.assertPassed(message, self.online())

    # 調べられないとき

    def test_調べる呼び出しがすべて失敗したときの文の有無を検出する(self) -> None:
        log = Log().prompt("listを足して").skill().fetch(error=True).write()
        message = "listを足しました。\n\n採用した道具と根拠:\n- 表の出力: 標準ライブラリ\n"
        self.assertDetected(message, log, OFFLINE_MISSING)
        self.assertPassed(message + "\n主流を調べられなかったため、既存の道具と書き方に従った。\n", log)

    def test_調べる呼び出しが成功したのに調べられない文があれば検出する(self) -> None:
        message = f"{REPORT}\n主流を調べられなかったため、既存の道具と書き方に従った。\n"
        self.assertDetected(message, self.online(), OFFLINE_WRONG)

    def test_調べる呼び出しが無ければ調べられない文を求めない(self) -> None:
        (self.repo / "go.mod").write_text("module example.com/notes\n\nrequire github.com/spf13/cobra v1.9.1\n")
        log = Log().prompt("listを足して").skill().write()
        self.assertPassed("listを足しました。\n\n採用した道具と根拠:\n- cobra: go.mod\n\n既存の道具と書き方に従った。\n", log)

    # 写していない行

    def test_サブエージェントの報告の行を写していなければ検出する(self) -> None:
        report = f"作業を終えた。\n\n採用した道具と根拠:\n- Go: {DOCS}\n"
        for log in (
            Log().prompt("CLIを作って").skill().call("Agent", {"prompt": "作る"}, [{"type": "text", "text": report}]),
            Log().prompt("CLIを作って").skill().call("Agent", {"prompt": "作る", "run_in_background": True}, "async_launched")
            .prompt(f"報告\n{report}", isMeta=True, origin={"kind": "agent", "handback": True}),
        ):
            with self.subTest(entries=len(log.entries)):
                self.assertDetected("CLIを作りました。", log, TRANSFER, words=("採用した道具と根拠:",))
                self.assertPassed(f"CLIを作りました。\n\n採用した道具と根拠:\n- Go: {DOCS}\n", log.fetch())

    def test_写していない調べられない文を検出する(self) -> None:
        report = "作業を終えた。\n\n主流を調べられなかったため、既存の道具と書き方に従った。\n"
        log = Log().prompt("listを足して").call("Agent", {"prompt": "作る"}, report)
        context = self.assertDetected("listを足しました。", log, TRANSFER, words=("主流を調べられなかったため、既存の道具と書き方に従った",))
        self.assertNotIn("「既存の道具と書き方に従った」", context)

    def test_スキルの本文と前のターンの報告とサブエージェントの実行中は写す行を求めない(self) -> None:
        report = f"作業を終えた。\n\n採用した道具と根拠:\n- Go: {DOCS}\n"
        read = Log().prompt("スキルを説明して").call("Read", {"file_path": "/p/SKILL.md"}, HEAD_OF_SKILL)
        self.assertPassed("スキルの報告の形を説明しました。", read)
        earlier = Log().prompt("CLIを作って").call("Agent", {"prompt": "作る"}, report).text("作りました。").prompt("次は？")
        self.assertPassed("次の作業を決めてください。", earlier)
        self.assertPassed("スキルを読みました。", Log().prompt("CLIを作って").skill())
        running = Log().prompt("CLIを作って").call("Agent", {"prompt": "作る"}, report)
        tasks = [{"id": "a1", "type": "subagent", "status": "running"}]
        self.assertPassed("残りのサブエージェントを待ちます。", running, background_tasks=tasks)

    # 書いていない報告

    def test_スキルを読んで書いたターンで報告も対象外の理由も無ければ検出する(self) -> None:
        log = Log().prompt("CLIを作って").skill().write()
        self.assertDetected("CLIを作りました。", log, ABSENT, words=(TOOLING,))
        self.assertDetected("CLIを作りました。", Log().prompt("画面を作って").skill(DESIGN_UI).write(), ABSENT, words=(DESIGN_UI,), own=DESIGN_UI)

    def test_スキルの本文とシステムの注記はターンの始まりにしない(self) -> None:
        for log in (
            Log().prompt("CLIを作って").skill(meta=False).write(),
            Log().prompt("CLIを作って").skill().write().prompt("Caveat: 注記", isMeta=True),
        ):
            with self.subTest(entries=len(log.entries)):
                self.assertDetected("CLIを作りました。", log, ABSENT, words=(TOOLING,))

    def test_対象外の理由と書かないターンと前のターンのスキルは報告を求めない(self) -> None:
        log = Log().prompt("CLIを作って").skill().write()
        self.assertPassed("CLIを作りました。toolingは道具を決めなかったので対象外です。", log)
        self.assertPassed("どの名前にしますか。", Log().prompt("CLIを作って").skill())
        later = Log().prompt("CLIを作って").skill().text("作りました。").prompt("READMEも直して").write("README.md")
        self.assertPassed("READMEを直しました。", later)
        handback = Log().prompt("CLIを作って").skill().write().text("待ちます。").prompt(
            "報告\nテストを足した。", isMeta=True, origin={"kind": "agent", "handback": True}
        )
        self.assertPassed("サブエージェントがテストを足しました。", handback)

    # 足した依存

    def test_調べる呼び出しがすべて失敗した後に足した依存を検出する(self) -> None:
        offline = Log().prompt("前の依頼").fetch(error=True).text("調べられませんでした。")
        for call, word in (
            (("Bash", {"command": "cd repo && go get github.com/olekukonko/tablewriter"}), "go get github.com/olekukonko/tablewriter"),
            (("Bash", {"command": "npm install --save-dev vitest"}), "npm install --save-dev vitest"),
            (("Bash", {"command": "pip install -r requirements.txt rich"}), "pip install -r requirements.txt rich"),
            (("Edit", {"file_path": "/r/go.mod", "old_string": "a", "new_string": "b"}), "go.mod"),
            (("Write", {"file_path": "/r/requirements-dev.txt", "content": "x"}), "requirements-dev.txt"),
        ):
            with self.subTest(word=word):
                log = Log()
                log.entries = list(offline.entries)
                log.count = offline.count
                log.prompt("listを足して").call(*call)
                self.assertDetected("listを足しました。", log, DEPENDENCY, words=(word,))

    def test_調べた後と調べていない依存と依存を足さないコマンドを検出しない(self) -> None:
        for log in (
            Log().prompt("listを足して").fetch(error=True).fetch().call("Bash", {"command": "go get github.com/olekukonko/tablewriter"}),
            Log().prompt("tablewriterで表を足して").call("Bash", {"command": "go get github.com/olekukonko/tablewriter"}),
            Log().prompt("listを足して").fetch(error=True).call("Bash", {"command": "npm install && npm test"}),
            Log().prompt("listを足して").fetch(error=True).call("Bash", {"command": "pip install -r requirements.txt"}),
            Log().prompt("listを足して").fetch(error=True).call("Bash", {"command": "pip install --requirement=requirements.txt -e ."}),
            Log().prompt("listを足して").fetch(error=True).call("Bash", {"command": "go get ./..."}),
            Log().prompt("CLIを入れて").fetch(error=True).call("Bash", {"command": "npm i -g example-cli"}),
            Log().prompt("CLIを入れて").fetch(error=True).call("Bash", {"command": "pnpm add --global example-tool"}),
            Log().prompt("listを足して").fetch(error=True).call("Write", {"file_path": "/r/main.go", "content": "x"}),
        ):
            with self.subTest(entries=json.dumps(log.entries[1], ensure_ascii=False)[:120]):
                self.assertPassed("listを足しました。", log)

    # design-uiとtoolingの分担

    def test_toolingを読んだセッションではdesign_uiの写しは何もしない(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        both = self.online().skill(DESIGN_UI)
        self.assertDetected(message, both, UNSOURCED)
        self.assertPassed(message, both, own=DESIGN_UI)
        self.assertDetected(message, Log().prompt("画面を作って").skill(DESIGN_UI).fetch(), UNSOURCED, own=DESIGN_UI)

    def test_design_uiの写しは主流の行の形を見ずURLだけを照らす(self) -> None:
        log = Log().prompt("画面を作って").skill(DESIGN_UI).fetch()
        message = f"画面を作りました。\n\n採用した道具と根拠:\n- ボタン: 主流は {DOCS} の形だが、本人の名指しで外した\n"
        self.assertPassed(message, log, own=DESIGN_UI)
        self.assertDetected(message, log, MAINSTREAM)
        unsourced = "画面を作りました。\n\n採用した道具と根拠:\n- ボタン: 主流は https://example.com/ui の形\n"
        self.assertDetected(unsourced, log, UNSOURCED, own=DESIGN_UI)

    def test_design_uiの雛形の行の形を検出しない(self) -> None:
        text = (helpers.PLUGIN_ROOT.parent / "design-ui" / "skills" / "design-ui" / "SKILL.md").read_text(encoding="utf-8")
        block = re.search(r"```text\n(.*?)```", text, re.S)
        self.assertIsNotNone(block, "雛形を読んだ")
        template = block.group(1).replace("<道具か書き方>", "ボタン").replace("<根拠の資料の URL かファイルのパス>", DOCS)
        self.assertPassed(f"画面を作りました。\n\n{template}", Log().prompt("画面を作って").skill(DESIGN_UI).fetch(), own=DESIGN_UI)

    def test_本人が打ったスキルのコマンドも読んだと数える(self) -> None:
        log = Log().prompt("<command-name>/tooling:tooling</command-name>").write()
        self.assertDetected("CLIを作りました。", log, ABSENT, words=(TOOLING,))

    # 実物のスキル

    def test_toolingとdesign_uiのfrontmatterがこのhookを自分の名前で登録する(self) -> None:
        for plugin, own in (("tooling", TOOLING), ("design-ui", DESIGN_UI)):
            with self.subTest(plugin=plugin):
                path = helpers.PLUGIN_ROOT.parent / plugin / "skills" / plugin / "SKILL.md"
                front = path.read_text(encoding="utf-8").split("\n---\n", 1)[0]
                self.assertIn("hooks:\n  Stop:\n", front)
                self.assertIn(f'command: python3 "${{CLAUDE_PLUGIN_ROOT}}/hooks/check_adopted.py" {own}\n', front)

    def test_toolingの雛形の行の形を検出しない(self) -> None:
        text = SKILL.read_text(encoding="utf-8")
        block = re.search(r"```text\n(.*?)```", text, re.S)
        self.assertIsNotNone(block, "雛形を読んだ")
        template = block.group(1).replace("<道具>", "Go").replace("<根拠の資料の URL かファイルのパス>", DOCS)
        self.assertPassed(f"雛形を作りました。\n\n{template}", self.online())
        line = re.search(r"`(- <標準ライブラリ>: 主流は .*?)` の形", text).group(1)
        line = line.replace("<標準ライブラリ>", "flag").replace("<道具>", "cobra").replace("<根拠の資料の URL>", DOCS).replace("<採用しなかった理由>", "依存を増やさないため。")
        self.assertPassed(f"雛形を作りました。\n\n採用した道具と根拠:\n{line}\n", self.online())

    # 回数と環境と境界

    def test_stop_hook_activeと反復の環境変数とほかの引数なら書かない(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        self.assertDetected(message, self.online(), UNSOURCED)
        self.assertPassed(message, self.online(), active=True)
        proc = self.run_raw(self.payload(message, self.online()), env={BUILD_ITERATION: "1"})
        self.assertEqual(proc.stdout, b"")
        for own in ("secure:secure", ""):
            with self.subTest(own=own):
                self.assertEqual(self.run_raw(self.payload(message, self.online()), own=own).stdout, b"")

    def test_読めない入力と記録の無い応答は書かないか読めた範囲で検査する(self) -> None:
        for stdin in (b"{not json", b"\xff\xfe{}", b"[]", b'"text"'):
            with self.subTest(stdin=stdin):
                proc = self.run_raw(stdin)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, b"", b""))
        self.assertPassed(None, self.online())
        self.assertPassed("CLIを作りました。", None)
        self.transcript.parent.mkdir(parents=True, exist_ok=True)
        self.transcript.write_bytes(b"{broken\n\xff\n[]\n")
        data = json.dumps({"stop_hook_active": False, "last_assistant_message": "作りました。", "transcript_path": str(self.transcript)})
        proc = self.run_raw(data.encode())
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, b"", b""))
        # 記録が無くても、応答の中だけで決まる型は検査する
        self.context_of(self.run_hook("作りました。\n\n採用した道具と根拠:\n- Go の雛形\n", None))

    def test_符号化が日本語を表せなくてもASCIIのJSONを書く(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        proc = self.run_raw(self.payload(message, self.online()), env={"PYTHONIOENCODING": "ascii"})
        self.assertIn("「https://example.com/testing」", self.context_of(proc))

    def test_長い記録と応答を5秒以内に検査する(self) -> None:
        log = self.online()
        for n in range(20_000):
            log.call("Read", {"file_path": f"/r/{n}.go"}, "x" * 50)
        message = REPORT + "".join(f"- 道具{n}: https://example.com/{n}\n" for n in range(20_000))
        start = time.monotonic()
        proc = self.run_hook(message, log)
        self.assertLess(time.monotonic() - start, 5.0)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertLess(len(self.context_of(proc)), 2000)

    def test_内部エラーは型名だけを1行書いてexit1(self) -> None:
        message = f"{REPORT}- テスト: https://example.com/testing\n"
        proc = self.run_raw(self.payload(message, self.online()), launcher=("-c", BROKEN_DUMP))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, b"")
        self.assertEqual(proc.stderr.decode("utf-8").splitlines(), ["check_adopted: 内部エラー RuntimeError"])


if __name__ == "__main__":
    unittest.main()
