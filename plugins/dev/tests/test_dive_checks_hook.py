"""dive のセッションの事実を残す・知らせる・止める hook の単体テスト。

対象は `record_dive.py`(PostToolUse)・`inject_kickoff.py`(SubagentStart)・`guard_dive_tools.py`(PreToolUse の全ツール)・
`guard_dive_reply.py`(Stop)と、`inject_dive_layers.py` が書く dive の目印である。hook はサブプロセスで走らせる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import helpers
from helpers import git

SKIPPED = "Backlog.mdが初期化されていないため、タスクの起票を飛ばし、PRだけで進めます。"
DOMAIN_TAIL = "コードにもdocs/domain/ にも無い用語・状態・規則が要るときは確定せず、案を報告に書いて返す。"


def assistant(text: str) -> dict:
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


class DiveCase(helpers.HookTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.transcript_path = self.tmp / "transcript.jsonl"

    def transcript(self, *entries: dict) -> None:
        self.transcript_path.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")

    def base(self, event: str, **extra) -> dict:
        return {"hook_event_name": event, "session_id": self.session, "cwd": str(self.repo),
                "transcript_path": str(self.transcript_path), **extra}

    def context(self, proc) -> str | None:
        output = self.output(proc)
        return output["hookSpecificOutput"].get("additionalContext") if output else None


class RecordTest(DiveCase):
    def post_bash(self, command: str, stdout: str = "") -> str | None:
        payload = self.base("PostToolUse", tool_name="Bash", tool_input={"command": command},
                            tool_response={"stdout": stdout, "stderr": ""})
        return self.context(self.run_hook("record_dive.py", payload))

    def test_In_Progressで起票か編集したタスクを結びつける(self) -> None:
        directory = self.dive()
        self.post_bash('backlog task create "題" -d "d" -s "In Progress" --plain', "File: x\n\nTask TASK-7 - 題\n====\n")
        self.assertEqual((directory / "task").read_text(), "TASK-7")
        self.post_bash('backlog task edit task-9 -s "In Progress"')
        self.assertEqual((directory / "task").read_text(), "TASK-9")

    def test_In_Progressにしない起票と編集では結びつけない(self) -> None:
        directory = self.dive()
        self.post_bash('backlog task create "題" --plain', "Task TASK-7 - 題\n")
        self.post_bash("backlog task edit 9 -s Done")
        self.assertFalse((directory / "task").exists())

    def test_節目のコマンドの後にNotesへの追記を促す(self) -> None:
        self.dive(task="TASK-7")
        for command, what in (("git checkout -b feat/TASK-7-x", "ブランチを切った"), ("gh pr create --fill", "PR を作った"),
                              ("gh pr merge 5 --squash", "マージした")):
            with self.subTest(command):
                context = self.post_bash(command)
                self.assertIn(what, context)
                self.assertIn("backlog task edit TASK-7 --append-notes", context)

    def test_タスクが無いか同じコマンドで追記したか節目でなければ促さない(self) -> None:
        self.dive()
        self.assertIsNone(self.post_bash("git checkout -b feat/x"))
        self.dive(task="TASK-7")
        self.assertIsNone(self.post_bash('git switch -c feat/TASK-7-x && backlog task edit 7 --append-notes "x"'))
        self.assertIsNone(self.post_bash("git status"))

    def test_PRを作ったことと読んだスキルとドメインの文書を残す(self) -> None:
        directory = self.dive()
        self.post_bash("gh pr create --fill")
        self.assertEqual((directory / "pr-created").read_text(), "pending")
        skill = self.base("PostToolUse", tool_name="Skill", tool_input={"skill": "secure:secure"}, tool_response={})
        other = self.base("PostToolUse", tool_name="Skill", tool_input={"skill": "dev:dive"}, tool_response={})
        read = self.base("PostToolUse", tool_name="Read", tool_input={"file_path": "/r/docs/domain/README.md"},
                         tool_response={})
        for payload in (skill, other, read):
            self.run_hook("record_dive.py", payload)
        self.assertEqual((directory / "skills").read_text().split(), ["secure:secure"])
        self.assertEqual((directory / "domain-read").read_text().split(), ["/r/docs/domain/README.md"])

    def test_diveの目印が無ければ何も残さない(self) -> None:
        self.assertIsNone(self.post_bash("gh pr create --fill"))
        self.assertFalse((self.data / "dive").exists())


class KickoffTest(DiveCase):
    def start(self, agent_type: str = "general-purpose") -> str | None:
        return self.context(self.run_hook("inject_kickoff.py", self.base("SubagentStart", agent_type=agent_type,
                                                                          agent_id="a1")))

    def test_書きうるサブエージェントにドメインの文と読んだスキルを渡す(self) -> None:
        directory = self.dive()
        (directory / "skills").write_text("secure:secure\ntooling:tooling\n")
        readme = self.write("repo/docs/domain/README.md", "# 用語\n").resolve()
        context = self.start()
        self.assertIn(f"`{readme}` を読む。このファイルの用語と規則に従う。", context)
        self.assertIn("secure:secure・tooling:tooling", context)

    def test_ドメインの文書が無ければ後半の2文だけを渡す(self) -> None:
        self.dive()
        context = self.start()
        self.assertTrue(context.split("\n", 1)[1].startswith(DOMAIN_TAIL), context)
        self.assertNotIn("このファイルの用語", context)
        self.assertNotIn("Skill ツール", context, "読んだスキルが無ければ書かない")

    def test_読むだけのサブエージェントとdiveの外では渡さない(self) -> None:
        self.assertIsNone(self.start())
        self.dive()
        for agent_type in ("Explore", "Plan", "dev:gate"):
            with self.subTest(agent_type):
                self.assertIsNone(self.start(agent_type))


class ToolsTest(DiveCase):
    def pre(self, tool: str, tool_input: dict, agent_id: str | None = None) -> dict | None:
        payload = self.base("PreToolUse", tool_name=tool, tool_input=tool_input)
        if agent_id:
            payload.update(agent_id=agent_id, agent_type="general-purpose")
        return self.output(self.run_hook("guard_dive_tools.py", payload))

    def test_未初期化を本人に書く前のツールで1回だけ知らせる(self) -> None:
        self.dive("missing")
        self.transcript(assistant("作業を始めます。"))
        output = self.pre("Bash", {"command": "ls"})
        self.assertNotIn("permissionDecision", output["hookSpecificOutput"])
        self.assertIn(SKIPPED, output["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.pre("Bash", {"command": "ls"}), "2 回目は知らせない")

    def test_未初期化を書いた後とサブエージェントと記録が無いときは止めない(self) -> None:
        directory = self.dive("missing")
        self.assertIsNone(self.pre("Bash", {"command": "ls"}), "記録が無い")
        self.transcript(assistant("作業を始めます。"))
        self.assertIsNone(self.pre("Bash", {"command": "ls"}, agent_id="a1"))
        self.transcript(assistant(SKIPPED + "\nまず読みます。"))
        self.assertIsNone(self.pre("Bash", {"command": "ls"}))
        self.assertTrue((directory / "skip-announced").exists())

    def test_docs_domainへの書き込みは確認を求める(self) -> None:
        self.dive()
        (self.dive() / "first-write").write_text("1")
        path = self.repo / "docs" / "domain" / "terms.md"
        for agent_id in (None, "a1"):
            with self.subTest(agent_id=agent_id):
                output = self.pre("Write", {"file_path": str(path), "content": "x"}, agent_id=agent_id)
                self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_ほかの場所のdocs_domainへの書き込みは確認しない(self) -> None:
        directory = self.dive()
        (directory / "first-write").write_text("1")
        self.assertIsNone(self.pre("Write", {"file_path": str(self.repo / "src" / "docs" / "domain" / "x.md")}))
        self.assertIsNone(self.pre("Write", {"file_path": str(self.repo / "docs" / "domains.md")}))

    def test_最初の書き込みで読んでいない文書とスキルと結びつけていないタスクを1回だけ知らせる(self) -> None:
        directory = self.dive("ready")
        (directory / "skills").write_text("secure:secure\n")
        readme = self.write("repo/docs/domain/README.md", "# 用語\n").resolve()
        self.transcript({"type": "attachment", "attachment": {"type": "skill_listing",
                                                               "names": ["secure:secure", "a11y:a11y", "dev:dive"]}})
        output = self.pre("Edit", {"file_path": str(self.repo / "app.py")})
        context = output["hookSpecificOutput"]["additionalContext"]
        self.assertIn(f"`{readme}` を読み", context)
        self.assertIn("a11y:a11y", context)
        self.assertNotIn("secure:secure", context)
        self.assertNotIn("http-api", context, "一覧に無いスキルは挙げない")
        self.assertIn('-s "In Progress"', context)
        self.assertIsNone(self.pre("Edit", {"file_path": str(self.repo / "app.py")}), "2 回目は知らせない")

    def test_読んで結びつけた後の最初の書き込みとサブエージェントの書き込みは知らせない(self) -> None:
        directory = self.dive("ready", task="TASK-1")
        self.write("repo/docs/domain/README.md", "# 用語\n")
        (directory / "domain-read").write_text("docs/domain/README.md\n")
        self.assertIsNone(self.pre("Write", {"file_path": str(self.repo / "app.py")}, agent_id="a1"))
        self.assertIsNone(self.pre("Write", {"file_path": str(self.repo / "app.py")}))

    def test_diveの目印が無ければ何もしない(self) -> None:
        self.transcript(assistant("x"))
        self.assertIsNone(self.pre("Write", {"file_path": str(self.repo / "docs" / "domain" / "x.md")}))


class ReplyTest(DiveCase):
    def stop(self, message: str, active: bool = False) -> dict | None:
        payload = self.base("Stop", last_assistant_message=message, stop_hook_active=active)
        return self.output(self.run_hook("guard_dive_reply.py", payload))

    def test_マージ可の後の応答に点検の行が無ければ1回だけ止める(self) -> None:
        directory = self.dive()
        line = "- 点検: Claude と Codex CLI"
        (directory / "gate-report").write_text(json.dumps({"merge": True, "line": line}, ensure_ascii=False))
        output = self.stop("ゲートはマージ可でした。マージしてよいですか。")
        self.assertEqual(output["decision"], "block")
        self.assertIn(line, output["reason"])
        self.assertIsNone(self.stop("マージしてよいですか。", active=True))
        self.assertIsNone(self.stop("マージしてよいですか。"), "続きの応答で受け取り済みにする")

    def test_点検の行を写した応答と差し戻しは止めない(self) -> None:
        directory = self.dive()
        (directory / "gate-report").write_text(json.dumps({"merge": True, "line": "- 点検: Claude と Codex CLI"}))
        self.assertIsNone(self.stop("ゲートはマージ可。\n- 点検:Claude と Codex CLI\n承認してください。"))
        (directory / "gate-report").write_text(json.dumps({"merge": False, "line": "- 点検: Claude と Codex CLI"}))
        self.assertIsNone(self.stop("差し戻しでした。"))

    def test_結びつけたタスクのidが最初の応答に無ければ1回だけ知らせる(self) -> None:
        self.dive(task="TASK-7")
        context = self.stop("始めます。")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("TASK-7", context)
        self.assertIsNone(self.stop("続けます。"))

    def test_結びつけたタスクのidを書いた応答は知らせない(self) -> None:
        self.dive(task="TASK-7")
        self.assertIsNone(self.stop("TASK-7(CSV の出力)で進めます。"))
        self.assertIsNone(self.stop("TASK-70 の話"), "書いた後は見ない")

    def test_未初期化のセッションで起票を飛ばす文の無い応答を知らせる(self) -> None:
        self.dive("missing")
        context = self.stop("PR を作りました。")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("PRだけで進めました", context)
        self.assertIsNone(self.stop("PR を作りました。", active=True))
        self.assertIsNone(self.stop("Backlog.md が初期化されていなかったため、タスクの起票を飛ばし、PR だけで進めました。"))

    def test_PRを作った後にゲートを起動しなければ1回だけ知らせる(self) -> None:
        directory = self.dive()
        (directory / "pr-created").write_text("pending")
        self.assertIn("dev:gate", self.stop("PR を作りました。")["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(self.stop("PR を作りました。"))
        (directory / "pr-created").write_text("gated")
        self.assertIsNone(self.stop("ゲートを走らせました。"))

    def test_diveの目印が無ければ何もしない(self) -> None:
        self.assertIsNone(self.stop("x"))


class MarkerTest(DiveCase):
    def test_diveの起動で目印と状態を書き注入の本文のプラグインのパスを置き換える(self) -> None:
        payload = {"hook_event_name": "UserPromptExpansion", "command_name": "dev:dive", "session_id": self.session,
                   "cwd": str(self.repo)}
        proc = self.run_hook("inject_dive_layers.py", payload, stderr_ok=True, PATH=str(self.bin))
        context = self.context(proc)
        self.assertEqual((self.data / "dive" / self.session / "backlog").read_text(), "missing")
        self.assertNotIn("${CLAUDE_PLUGIN_ROOT}", context)
        self.assertIn(f'python3 "{helpers.PLUGIN_ROOT}/scripts/resume.py"', context)

    def test_diveでない起動とセッションの無い入力では目印を書かない(self) -> None:
        self.run_hook("inject_dive_layers.py", {"hook_event_name": "UserPromptExpansion", "command_name": "dev:track",
                                                 "session_id": self.session, "cwd": str(self.repo)})
        self.run_hook("inject_dive_layers.py", {"hook_event_name": "UserPromptExpansion", "command_name": "dev:dive",
                                                 "session_id": "../x", "cwd": str(self.repo)}, stderr_ok=True, PATH=str(self.bin))
        self.assertEqual(list(self.data.rglob("backlog")) if self.data.exists() else [], [])


class RegistrationTest(unittest.TestCase):
    def test_hooks_jsonに登録する(self) -> None:
        hooks = json.loads((helpers.HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]

        def matchers(event: str, script: str) -> list:
            return [e.get("matcher") for e in hooks.get(event, [])
                    if any(h["command"].endswith(f'/hooks/{script}"') for h in e["hooks"])]

        self.assertEqual(matchers("PostToolUse", "record_dive.py"), ["Bash|Skill|Read"])
        self.assertEqual(matchers("SubagentStart", "inject_kickoff.py"), [None])
        self.assertEqual(matchers("PreToolUse", "guard_dive_tools.py"), ["*"])
        self.assertEqual(matchers("Stop", "guard_dive_reply.py"), [None])


if __name__ == "__main__":
    unittest.main()
