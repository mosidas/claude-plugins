"""ゲートの中の Bash と dive のセッションの backlog・git・gh の Bash を検査する hook(`guard_bash.py`)の単体テスト。

hook はサブプロセスで走らせ、git は一時のリポジトリ、gh は PATH の先頭に置いた偽の gh で確かめる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import unittest

import helpers
from helpers import git

SCRIPT = "guard_bash.py"


class GuardBashCase(helpers.HookTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "app.py").write_text("print(1)\n", encoding="utf-8")
        (self.repo / "backlog").mkdir()
        (self.repo / "backlog" / "task-3.md").write_text("notes\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    def payload(self, command: str, cwd=None, agent_type: str | None = None, **tool_input) -> dict:
        payload = {
            "hook_event_name": "PreToolUse", "tool_name": "Bash", "session_id": self.session,
            "cwd": str(cwd or self.repo), "tool_input": {"command": command, **tool_input},
        }
        if agent_type is not None:
            payload.update(agent_type=agent_type, agent_id="a1")
        return payload

    def decide(self, command: str, cwd=None, agent_type: str | None = None, **tool_input) -> tuple[str | None, str]:
        """(permissionDecision か notice か None, 理由か文脈) を返す。"""
        proc = self.run_hook(SCRIPT, self.payload(command, cwd, agent_type, **tool_input),
                             CLAUDE_PROJECT_DIR=str(self.repo))
        output = self.output(proc)
        if output is None:
            return None, ""
        hso = output["hookSpecificOutput"]
        if "permissionDecision" in hso:
            return hso["permissionDecision"], hso["permissionDecisionReason"]
        return "notice", hso["additionalContext"]

    def branch(self, name: str) -> None:
        git(self.repo, "checkout", "-q", "-b", name)


class GateTest(GuardBashCase):
    def test_ゲートの中で代入していない_W_と_C_の参照を止める(self) -> None:
        for command in ("ls $W/claude", "cat ${C}/repo/x", "rm -rf $W/claude $C/repo"):
            with self.subTest(command):
                decision, reason = self.decide(command, agent_type="dev:gate")
                self.assertEqual(decision, "deny")
                self.assertIn("絶対パスで書き直して", reason)

    def test_ゲートの中でも同じコマンドで代入した変数と引用符の中と別の名前は止めない(self) -> None:
        for command in ("W=/tmp/dev-gate.x && ls $W/claude", "echo '$W'", "echo $CODEX_HOME $Work", "ls /tmp/dev-gate.x"):
            with self.subTest(command):
                self.assertEqual(self.decide(command, agent_type="dev:gate")[0], None)

    def test_ゲートの外の_W_の参照は見ない(self) -> None:
        self.assertEqual(self.decide("ls $W/claude")[0], None)
        self.assertEqual(self.decide("ls $W/claude", agent_type="general-purpose")[0], None)

    def test_Codexの段は_timeout_600000_の前景でなければ止める(self) -> None:
        for command in ('python3 "/p/scripts/gate.py" codex /tmp/dev-gate.x', "codex exec -C /tmp/r -"):
            for name, tool_input in (("timeout 無し", {}), ("短い", {"timeout": 120000}),
                                     ("背景", {"timeout": 600000, "run_in_background": True})):
                with self.subTest(command=command, case=name):
                    decision, reason = self.decide(command, agent_type="dev:gate", **tool_input)
                    self.assertEqual(decision, "deny")
                    self.assertIn("600000", reason)

    def test_Codexの段を_timeout_600000_の前景で走らせるのは止めない(self) -> None:
        command = 'python3 "/p/scripts/gate.py" codex /tmp/dev-gate.x'
        self.assertEqual(self.decide(command, agent_type="dev:gate", timeout=600000)[0], None)
        self.assertEqual(self.decide('python3 "/p/scripts/gate.py" prepare /r main', agent_type="dev:gate")[0], None)


class DiveMarkerTest(GuardBashCase):
    def test_diveの目印が無ければbacklogとgitとghのコマンドを見ない(self) -> None:
        self.branch("wip")
        git(self.repo, "rm", "-q", "--cached", "backlog/task-3.md")
        for command in ("backlog task edit 3 --notes x", "git commit -m x", "gh pr create --title t --body b"):
            with self.subTest(command):
                self.assertEqual(self.decide(command)[0], None)
        self.assertEqual(self.gh_calls(), [])


class BacklogTest(GuardBashCase):
    def test_セッションを始めたディレクトリと別のリポジトリのbacklogを止める(self) -> None:
        self.dive()
        other = self.tmp / "other"
        other.mkdir()
        git(other, "init", "-q")
        decision, reason = self.decide("backlog task list --plain", cwd=other)
        self.assertEqual(decision, "deny")
        self.assertIn(f"cd {self.repo} && backlog", reason)
        self.assertEqual(self.decide(f"cd {other} && backlog task list --plain")[0], "deny")

    def test_linked_worktreeのbacklogを止める(self) -> None:
        self.dive()
        tree = self.tmp / "tree"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(tree))
        self.assertEqual(self.decide("backlog task list --plain", cwd=tree)[0], "deny")

    def test_セッションを始めたディレクトリとその中と戻るcdのbacklogは止めない(self) -> None:
        self.dive()
        tree = self.tmp / "tree"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(tree))
        (self.repo / "sub").mkdir()
        self.assertEqual(self.decide("backlog task list --plain")[0], None)
        self.assertEqual(self.decide("backlog task list --plain", cwd=self.repo / "sub")[0], None)
        self.assertEqual(self.decide(f"cd {self.repo} && backlog task list --plain", cwd=tree)[0], None)

    def test_初期化されていないセッションのタスクの起票と編集を止める(self) -> None:
        self.dive("missing")
        for command in ('backlog task create "題" -s "In Progress"', "backlog task edit 3 -s Done"):
            with self.subTest(command):
                decision, reason = self.decide(command)
                self.assertEqual(decision, "deny")
                self.assertIn("PR だけで進める", reason)

    def test_使えるセッションのタスクの起票は止めない(self) -> None:
        self.dive("ready")
        self.assertEqual(self.decide('backlog task create "題" -s "In Progress" --plain')[0], None)

    def test_notesでNotesを置き換えるのを止める(self) -> None:
        self.dive()
        for command in ('backlog task edit 3 --notes "x"', "backlog task edit 3 --notes=x"):
            with self.subTest(command):
                decision, reason = self.decide(command)
                self.assertEqual(decision, "deny")
                self.assertIn("--append-notes", reason)

    def test_append_notesと起票のnotesは止めない(self) -> None:
        self.dive()
        self.assertEqual(self.decide('backlog task edit 3 --append-notes "x"')[0], None)
        self.assertEqual(self.decide('backlog task create "題" --notes "x"')[0], None)


class CommitTest(GuardBashCase):
    def test_PRのブランチのコミットに入るbacklogの下の変更を止める(self) -> None:
        self.dive()
        self.branch("feat/x")
        (self.repo / "backlog" / "task-3.md").write_text("changed\n", encoding="utf-8")
        (self.repo / "backlog" / "task-4.md").write_text("new\n", encoding="utf-8")
        for command in ("git commit -am x", "git add -A && git commit -m x", "git add backlog && git commit -m x",
                        "git commit -m x backlog/task-3.md"):
            with self.subTest(command):
                decision, reason = self.decide(command)
                self.assertEqual(decision, "deny")
                self.assertIn("git restore --staged backlog/", reason)
        git(self.repo, "add", "backlog")
        self.assertEqual(self.decide("git commit -m x")[0], "deny")

    def test_backlogの下を含まないコミットと既定のブランチへのコミットは止めない(self) -> None:
        self.dive()
        (self.repo / "backlog" / "task-3.md").write_text("changed\n", encoding="utf-8")
        (self.repo / "app.py").write_text("print(2)\n", encoding="utf-8")
        git(self.repo, "add", "backlog")
        self.assertEqual(self.decide("git commit -m x")[0], None, "既定のブランチ")
        git(self.repo, "reset", "-q")
        self.branch("feat/x")
        for command in ("git add app.py && git commit -m x", "git commit -m 'backlog/x を直す' app.py",
                        "git commit -m x"):
            with self.subTest(command):
                self.assertEqual(self.decide(command)[0], None)


class PullRequestTest(GuardBashCase):
    def test_規則に合わないブランチ名のPRを止める(self) -> None:
        self.dive()
        self.branch("my-change")
        decision, reason = self.decide("gh pr create --title t --body b")
        self.assertEqual(decision, "deny")
        self.assertIn("<type>/<TASK-id>-<slug>", reason)
        self.assertEqual(self.decide("gh pr create --title t --body b --head Feat_x")[0], "deny")

    def test_結びつけたタスクのidを持たないブランチ名のPRを止める(self) -> None:
        self.dive(task="TASK-3")
        self.branch("feat/TASK-30-x")
        decision, reason = self.decide("gh pr create --title t --body 'タスク: TASK-3'")
        self.assertEqual(decision, "deny")
        self.assertIn("/TASK-3-", reason)

    def test_規則に合うブランチ名のPRは止めない(self) -> None:
        self.dive()
        self.branch("feat/export-csv")
        self.assertEqual(self.decide("gh pr create --title t --body b")[0], None)
        self.dive(task="TASK-3")
        self.assertEqual(self.decide("gh pr create -t t -b 'タスク: TASK-3' --head me:fix/TASK-3-x")[0], None)

    def test_結びつけたタスクの行が本文に無いPRを止める(self) -> None:
        self.dive(task="TASK-3")
        self.branch("feat/TASK-3-x")
        body = self.write("body.md", "## 概要\nタスク: TASK-30\n")
        for command in ("gh pr create --title t --body '概要'", f"gh pr create --title t --body-file {body}",
                        f"gh pr edit 5 -F {body}"):
            with self.subTest(command):
                decision, reason = self.decide(command)
                self.assertEqual(decision, "deny")
                self.assertIn("タスク: TASK-3", reason)

    def test_本文にタスクの行があるPRは止めない(self) -> None:
        self.dive(task="TASK-3")
        self.branch("feat/TASK-3-x")
        body = self.write("body.md", "## 概要\n\nタスク: TASK-3\n")
        heredoc = "gh pr create --title t --body \"$(cat <<'EOF'\n概要\n\nタスク: TASK-3\nEOF\n)\""
        for command in (f"gh pr create --title t --body-file {body}", heredoc, "gh pr edit 5 --title t"):
            with self.subTest(command):
                self.assertEqual(self.decide(command)[0], None)

    def test_本文を読めないPRの作成は知らせる(self) -> None:
        self.dive(task="TASK-3")
        self.branch("feat/TASK-3-x")
        decision, context = self.decide("gh pr create --fill")
        self.assertEqual(decision, "notice")
        self.assertIn("タスク: TASK-3", context)


class MergeRouteTest(GuardBashCase):
    def test_gh_apiのマージと既定のブランチへのpushを知らせる(self) -> None:
        self.dive()
        for command in ("gh api -X PUT repos/o/r/pulls/5/merge", "git push origin main", "git push origin HEAD:main", "git push"):
            with self.subTest(command):
                decision, context = self.decide(command)
                self.assertEqual(decision, "notice")
                self.assertIn("gh pr merge", context)

    def test_ほかのapiとPRのブランチのpushは知らせない(self) -> None:
        self.dive()
        self.branch("feat/x")
        for command in ("gh api repos/o/r/pulls/5", "git push -u origin feat/x", "git push"):
            with self.subTest(command):
                self.assertEqual(self.decide(command)[0], None)


class TaskDoneTest(GuardBashCase):
    def respond(self, prs: list[dict]) -> None:
        self.gh_out.write_text(json.dumps(prs), encoding="utf-8")

    def test_マージされていないPRのタスクのDoneを止める(self) -> None:
        self.dive()
        self.respond([{"number": 5, "state": "OPEN", "headRefName": "feat/TASK-3-x"},
                      {"number": 6, "state": "MERGED", "headRefName": "feat/TASK-30-y"}])
        decision, reason = self.decide("backlog task edit TASK-3 -s Done")
        self.assertEqual(decision, "deny")
        self.assertIn("#5 OPEN", reason)
        self.assertEqual(self.gh_calls()[0]["argv"][:4], ["pr", "list", "--state", "all"])

    def test_マージされたPRのタスクのDoneは止めない(self) -> None:
        self.dive()
        self.respond([{"number": 5, "state": "MERGED", "headRefName": "feat/task-3-x"}])
        self.assertEqual(self.decide('backlog task edit 3 --status "Done"')[0], None)

    def test_PRが見つからないか引けなければ確認を求める(self) -> None:
        self.dive()
        self.respond([])
        self.assertEqual(self.decide("backlog task edit 3 -s Done")[0], "ask")
        self.gh_code = 1
        decision, reason = self.decide("backlog task edit 3 -s Done")
        self.assertEqual(decision, "ask")
        self.assertIn("gh pr list が失敗した", reason)

    def test_Done以外の状態の変更ではPRを引かない(self) -> None:
        self.dive()
        self.assertEqual(self.decide('backlog task edit 3 -s "In Progress"')[0], None)
        self.assertEqual(self.gh_calls(), [])


class ContractTest(GuardBashCase):
    def test_Bash以外のツールと読めない入力では何もしない(self) -> None:
        self.dive()
        proc = self.run_hook(SCRIPT, {**self.payload("backlog task edit 3 --notes x"), "tool_name": "Read"})
        self.assertEqual(proc.stdout, b"")
        self.assertEqual(self.run_hook(SCRIPT, b"\xff not json").stdout, b"")

    def test_止めた検査を中身を書かずに記録する(self) -> None:
        self.dive()
        self.decide('backlog task edit 3 --notes "秘密の本文"')
        events = self.events()
        self.assertEqual([(e["hook"], e["check"], e["decision"]) for e in events], [("guard_bash", "backlog-notes", "deny")])
        self.assertNotIn("秘密", json.dumps(events, ensure_ascii=False))

    def test_hooks_jsonのPreToolUseのBashに登録する(self) -> None:
        hooks = json.loads((helpers.HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        commands = [h["command"] for entry in hooks["PreToolUse"] if entry["matcher"] == "Bash" for h in entry["hooks"]]
        self.assertTrue(any(c.endswith(f'/hooks/{SCRIPT}"') for c in commands), commands)


if __name__ == "__main__":
    unittest.main()
