"""UserPromptExpansion hook(`inject_dive_layers.py`)の単体テスト。

hook はサブプロセスで実行し、入力は UTF-8 のバイト列で渡す。backlog CLI は PATH の先頭に置いた偽の CLI で差し替え、
受けた argv と cwd を記録させる。実物の CLI との契約は、CLI があるときだけ一時ディレクトリのプロジェクトで確かめる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest

import helpers

HOOKS = helpers.PLUGIN_ROOT / "hooks"
HOOK = HOOKS / "inject_dive_layers.py"
INHERITED = ("CLAUDE_PROJECT_DIR", "BACKLOG_CWD")

FAKE_BACKLOG = """#!{python}
import json, os, sys, time
from pathlib import Path
here = Path({bin_dir!r})
with open(here / "calls.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\\n")
out = json.loads((here / "out.json").read_text(encoding="utf-8"))
time.sleep(out.get("sleep", 0))
sys.stdout.write(out["stdout"])
sys.exit(out.get("code", 0))
"""

PREFACE = "dev-skills: /dev-skills:dive の作業に、次の 3 つの層(連携の層 track・ドメインの層 domain・標準の層 standards)を併せて適用する。"
READY = "Backlog.md: 使える(`backlog task list` が通った)。1. から行う。"
MISSING = "Backlog.md: 初期化されていない(`backlog task list` が失敗した)。1. の 1 の「初期化されていない」に当たる。"
UNKNOWN = "Backlog.md: hook では確かめられなかった。1. の 1 を自分で行う。"
TRACK_HEADINGS = ("## 1. タスクを決める", "## 2. 経過を書く", "## 3. ブランチ・PR・ゲート・マージ", "## 4. 再開する")
DOMAIN_HEADINGS = (
    "## 1. 読む",
    "## 2. 従う",
    "## 3. 新しい用語・状態・規則は本人に聞く",
    "## 4. コードと文書が食い違ったら",
    "## 5. サブエージェントに渡す",
)
STANDARDS_HEADINGS = ("## 1. 有効なものだけを読む", "## 2. サブエージェントに渡す")
EMPTY_LIST = json.dumps({"schemaVersion": 1, "kind": "task-list", "tasks": []})


class DiveLayersCase(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        fake = self.bin / "backlog"
        fake.write_text(FAKE_BACKLOG.format(python=sys.executable, bin_dir=str(self.bin)), encoding="utf-8")
        fake.chmod(0o755)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.respond(EMPTY_LIST)

    def respond(self, stdout: str, code: int = 0, sleep: float = 0) -> None:
        (self.bin / "out.json").write_text(json.dumps({"stdout": stdout, "code": code, "sleep": sleep}), encoding="utf-8")

    def calls(self) -> list[dict]:
        path = self.bin / "calls.jsonl"
        calls = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return calls

    def run_hook(self, payload: object, path: str | None = None, hook: str | None = None) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k not in INHERITED}
        env["PATH"] = path if path is not None else f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        stdin = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        proc = subprocess.run(
            [sys.executable, hook or str(HOOK)], input=stdin, capture_output=True, env=env, timeout=60
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return proc

    def dive(self, cwd: str | None = None) -> dict:
        return {"hook_event_name": "UserPromptExpansion", "command_name": "dev-skills:dive", "cwd": cwd or str(self.work)}

    def context(self, proc: subprocess.CompletedProcess) -> str:
        output = json.loads(proc.stdout.decode("ascii"))["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "UserPromptExpansion")
        return output["additionalContext"]

    def assertLayerBodies(self, ctx: str) -> None:
        for heading in TRACK_HEADINGS + DOMAIN_HEADINGS + STANDARDS_HEADINGS:
            self.assertIn(heading, ctx.splitlines())
        self.assertLess(ctx.index("# backlog と GitHub flow との連携"), ctx.index("# ドメインの層"), "track を domain より前に置く")
        self.assertLess(ctx.index("# ドメインの層"), ctx.index("# 標準の層"), "domain を standards より前に置く")
        self.assertNotIn("disable-model-invocation", ctx, "frontmatter を除く")

    def assertLogged(self, proc: subprocess.CompletedProcess, error_type: str) -> None:
        stderr = proc.stderr.decode("utf-8")
        self.assertTrue(stderr.startswith("inject_dive_layers: "), stderr)
        self.assertIn(f"error.type={error_type}", stderr)


class InjectTest(DiveLayersCase):
    def test_CLIが通ればREADYの行とtrackとdomainの本文を注入する(self) -> None:
        proc = self.run_hook(self.dive())
        ctx = self.context(proc)
        lines = ctx.splitlines()
        self.assertEqual(lines[:2], [PREFACE, READY])
        self.assertLayerBodies(ctx)
        self.assertEqual(proc.stderr, b"", "正常時は標準エラーを書かない")
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["argv"][:2], ["task", "list"])
        self.assertEqual(os.path.realpath(calls[0]["cwd"]), os.path.realpath(self.work))

    def test_CLIが非0で終わればMISSINGの行を注入する(self) -> None:
        self.respond("No Backlog.md project found", code=1)
        proc = self.run_hook(self.dive())
        ctx = self.context(proc)
        self.assertEqual(ctx.splitlines()[:2], [PREFACE, MISSING])
        self.assertLayerBodies(ctx)
        self.assertLogged(proc, "backlog_exit")

    def test_backlogがPATHに無ければMISSINGの行を注入する(self) -> None:
        empty = self.tmp / "empty-bin"
        empty.mkdir()
        proc = self.run_hook(self.dive(), path=str(empty))
        ctx = self.context(proc)
        self.assertEqual(ctx.splitlines()[:2], [PREFACE, MISSING])
        self.assertLogged(proc, "backlog_not_found")

    def test_確かめられなければUNKNOWNの行を注入する(self) -> None:
        cases = {
            "3 秒を超える": (EMPTY_LIST, 30, None, "backlog_timeout"),
            "出力が想定の形でない": ("TASK-1 一覧", 0, None, "backlog_output_invalid"),
            "cwd が使えない": (EMPTY_LIST, 0, str(self.tmp / "missing"), "cwd_unavailable"),
        }
        for name, (stdout, sleep, cwd, error_type) in cases.items():
            with self.subTest(name):
                self.respond(stdout, sleep=sleep)
                proc = self.run_hook(self.dive(cwd))
                ctx = self.context(proc)
                self.assertEqual(ctx.splitlines()[:2], [PREFACE, UNKNOWN])
                self.assertLayerBodies(ctx)
                self.assertLogged(proc, error_type)

    def test_dive以外の起動では何も出さずCLIを呼ばない(self) -> None:
        payloads = {
            "track": {"hook_event_name": "UserPromptExpansion", "command_name": "dev-skills:track", "cwd": str(self.work)},
            "UserPromptSubmit": {"hook_event_name": "UserPromptSubmit", "command_name": "dev-skills:dive", "cwd": str(self.work)},
            "command_name が無い": {"hook_event_name": "UserPromptExpansion", "cwd": str(self.work)},
        }
        for name, payload in payloads.items():
            with self.subTest(name):
                proc = self.run_hook(payload)
                self.assertEqual(proc.stdout, b"", "何も注入しない")
                self.assertEqual(proc.stderr, b"")
                self.assertEqual(self.calls(), [], "CLI を呼ばない")

    def test_標準入力が読めなければ何も出さない(self) -> None:
        for name, stdin in (
            ("JSON でない", b"not json"),
            ("dict でない", json.dumps(["dev-skills:dive"]).encode("utf-8")),
            ("不正な UTF-8", b'{"command_name": "dev-skills:dive", "cwd": "\xff"}'),
        ):
            with self.subTest(name):
                proc = self.run_hook(stdin)
                self.assertEqual(proc.stdout, b"")
                self.assertEqual(self.calls(), [], "CLI を呼ばない")

    def test_層のスキルが読めなければ何も出さない(self) -> None:
        for name, copied in (
            ("3 つとも無い", ()),
            ("track が無い", ("domain", "standards")),
            ("domain が無い", ("track", "standards")),
            ("standards が無い", ("track", "domain")),
        ):
            with self.subTest(name):
                plugin = self.tmp / name
                hooks = plugin / "hooks"
                hooks.mkdir(parents=True)
                for script in ("inject_dive_layers.py", "inject_reread_notes.py"):
                    shutil.copy(HOOKS / script, hooks / script)
                for skill in copied:
                    shutil.copytree(helpers.PLUGIN_ROOT / "skills" / skill, plugin / "skills" / skill)
                proc = self.run_hook(self.dive(), hook=str(hooks / "inject_dive_layers.py"))
                self.assertEqual(proc.stdout, b"", "何も注入しない")
                self.assertIn("error.type=skill_unreadable", proc.stderr.decode("utf-8"))
                self.assertEqual(self.calls(), [], "CLI を呼ばない")


class RegistrationTest(unittest.TestCase):
    def test_UserPromptExpansionのdiveの要素にhookを登録する(self) -> None:
        hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        dive = [entry for entry in hooks.get("UserPromptExpansion", []) if entry.get("matcher") == "^dev-skills:dive$"]
        self.assertEqual(len(dive), 1)
        commands = [hook["command"] for hook in dive[0]["hooks"]]
        self.assertTrue(any("${CLAUDE_PLUGIN_ROOT}/hooks/inject_dive_layers.py" in c for c in commands), commands)


@unittest.skipUnless(shutil.which("backlog"), "backlog CLI が無い")
class RealCliTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.env = {k: v for k, v in helpers.git_isolated_env().items() if k not in INHERITED}

    def run_in(self, project) -> str:
        payload = {"hook_event_name": "UserPromptExpansion", "command_name": "dev-skills:dive", "cwd": str(project)}
        proc = subprocess.run(
            [sys.executable, str(HOOK)], input=json.dumps(payload).encode(), capture_output=True, env=self.env, timeout=60
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_初期化したプロジェクトではREADYで未初期化ではMISSING(self) -> None:
        ready = self.tmp / "ready"
        missing = self.tmp / "missing"
        for project in (ready, missing):
            project.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=project, env=self.env, check=True)
        subprocess.run(
            ["backlog", "init", "t", "--defaults", "--integration-mode", "none", "--check-branches", "false",
             "--include-remote", "false", "--auto-open-browser", "false"],
            cwd=ready, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=60,
        )
        self.assertIn(READY, self.run_in(ready).splitlines())
        self.assertIn(MISSING, self.run_in(missing).splitlines())


if __name__ == "__main__":
    unittest.main()
