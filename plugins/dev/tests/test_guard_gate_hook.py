"""ゲート(dev:gate)の起動の入力と報告の形を検査する hook(`guard_gate.py`)の単体テスト。

hook はサブプロセスで走らせ、git は一時のリポジトリ、gh は PATH の先頭に置いた偽の gh で確かめる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

import helpers
from helpers import git

SCRIPT = "guard_gate.py"
GATE = "dev:gate"
BODY = "## 概要\nclamp を足す。\n"


def report(verdict: str, sha: str, repo: Path, body: Path, inspect: str, places: list[Path],
           findings: dict[str, list[str]] | None = None) -> str:
    sections = {"### 両方が挙げた指摘": ["なし"], "### Claude だけが挙げた指摘": ["なし"], "### Codex CLI だけが挙げた指摘": ["なし"]}
    sections.update(findings or {})
    lines = ["## 判定", f"{verdict} {sha}", f"- リポジトリ: {repo}", f"- PR 本文案: {body}", f"- 点検: {inspect}", "",
             "## 意図", "clamp を足す。", "", "## 指摘"]
    for heading, items in sections.items():
        lines += [heading, *items, ""]
    lines += ["## 落とした指摘", "- Claude: 0 件", "- Codex CLI: 0 件", "", "## 作業の置き場所", *[f"- {p}" for p in places]]
    return "\n".join(lines) + "\n"


class GuardGateCase(helpers.HookTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "feature")
        (self.repo / "calc.py").write_text("x = 1\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.body = self.write("pr-body.md", BODY)
        self.work = self.tmp / "dev-gate.w"
        self.codex = self.tmp / "dev-gate-codex.c"
        self.work.mkdir()
        self.codex.mkdir()
        (self.work / "claude-findings.md").write_text("指摘なし\n", encoding="utf-8")

    def launch(self, prompt: str, subagent_type: str = GATE, **tool_input) -> dict | None:
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": self.session, "cwd": str(self.repo),
                   "tool_input": {"description": "gate", "prompt": prompt, "subagent_type": subagent_type, **tool_input}}
        return self.output(self.run_hook(SCRIPT, payload))

    def prompt(self) -> str:
        return f"リポジトリ {self.repo}、base main、PR 本文 {self.body} を渡す。"

    def github(self, head: str | None = None, body: str = BODY, code: int = 0) -> None:
        git(self.repo, "remote", "add", "origin", "git@github.com:example/demo.git")
        self.gh_out.write_text(json.dumps({"headRefOid": head or self.head, "body": body}), encoding="utf-8")
        self.gh_code = code

    def handback(self, text: str, agent_id: str = "g1") -> dict | None:
        payload = {"hook_event_name": "PreToolUse", "tool_name": "SubagentHandback", "session_id": self.session,
                   "agent_type": GATE, "agent_id": agent_id, "tool_input": {"message": text}}
        return self.output(self.run_hook(SCRIPT, payload))

    def report(self, verdict: str = "マージ可", inspect: str = "Claude だけ(Codex CLI を使えなかった: PATH に無い)",
               **kwargs) -> str:
        places = kwargs.pop("places", [self.work, self.codex])
        return report(verdict, self.head, self.repo, self.body, inspect, places, **kwargs)

    def codex_end(self, line: str) -> None:
        (self.work / "codex-end.json").write_text(json.dumps({"line": line}, ensure_ascii=False), encoding="utf-8")

    def codex_start(self) -> None:
        digest = hashlib.sha256((self.work / "claude-findings.md").read_bytes()).hexdigest()
        (self.work / "codex-start.json").write_text(json.dumps({"sha256": digest}), encoding="utf-8")

    def decision(self, output: dict | None) -> str | None:
        if output is None:
            return None
        hso = output["hookSpecificOutput"]
        return hso.get("permissionDecision") or ("notice" if "additionalContext" in hso else None)

    def reason(self, output: dict) -> str:
        hso = output["hookSpecificOutput"]
        return hso.get("permissionDecisionReason") or hso.get("additionalContext")


class LaunchTest(GuardGateCase):
    def test_背景で起動するゲートを止める(self) -> None:
        output = self.launch(self.prompt(), run_in_background=True)
        self.assertEqual(self.decision(output), "deny")
        self.assertIn("run_in_background を false", self.reason(output))

    def test_作業ツリーと本文のファイルの絶対パスが無いゲートの起動を止める(self) -> None:
        plain = self.write("not-repo/x.txt", "x")
        for name, prompt, missing in (
            ("パスが無い", "PR をゲートで点検して。", "作業ツリーの絶対パス・PR 本文のファイル"),
            ("本文のファイルが無い", f"リポジトリ {self.repo}、base main。", "PR 本文のファイルの絶対パス"),
            ("作業ツリーでない", f"リポジトリ {plain.parent}、PR 本文 {self.body}。", "作業ツリーの絶対パス"),
        ):
            with self.subTest(name):
                output = self.launch(prompt)
                self.assertEqual(self.decision(output), "deny")
                self.assertIn(missing, self.reason(output))

    def test_入力がそろったゲートの起動は止めずに作業ツリーを控える(self) -> None:
        self.assertIsNone(self.launch(self.prompt(), run_in_background=False))
        snapshots = list((self.data / "gate" / self.session).glob("snapshot-*.json"))
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(json.loads(snapshots[0].read_text())["head"].strip(), self.head)
        self.assertEqual(self.gh_calls(), [], "origin が github.com でなければ gh を呼ばない")

    def test_originがgithub_comでなければghを呼ばずに通す(self) -> None:
        git(self.repo, "remote", "add", "origin", "git@gitlab.com:example/demo.git")
        self.gh_out.write_text(json.dumps({"headRefOid": "0" * 40, "body": "違う"}), encoding="utf-8")
        self.assertIsNone(self.launch(self.prompt()))
        self.assertEqual(self.gh_calls(), [])

    def test_PRのheadと作業ツリーのHEADが違えば止める(self) -> None:
        self.github(head="0" * 40)
        output = self.launch(self.prompt())
        self.assertEqual(self.decision(output), "deny")
        self.assertIn("PR の head", self.reason(output))

    def test_PRの本文と違う本文のファイルを止める(self) -> None:
        self.github(body="## 概要\n別の本文\n")
        output = self.launch(self.prompt())
        self.assertEqual(self.decision(output), "deny")
        self.assertIn("gh pr view <番号> --json body -q .body", self.reason(output))

    def test_PRと一致するかPRを引けなければ通す(self) -> None:
        self.github(body=BODY + "\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n")
        self.assertIsNone(self.launch(self.prompt()))
        self.assertEqual(self.gh_calls()[0]["argv"][:2], ["pr", "view"])
        self.gh_code = 1
        self.assertIsNone(self.launch(self.prompt()))

    def test_ゲートでないサブエージェントの起動は見ない(self) -> None:
        self.assertIsNone(self.launch("何かして", subagent_type="general-purpose", run_in_background=True))

    def test_diveのセッションではゲートを起動したことを残す(self) -> None:
        directory = self.dive()
        (directory / "pr-created").write_text("pending")
        self.launch(self.prompt())
        self.assertEqual((directory / "pr-created").read_text(), "gated")


class ReportTest(GuardGateCase):
    def test_判定形式どおりの報告は止めずにdiveでは点検の行を残す(self) -> None:
        directory = self.dive()
        self.codex_start()
        self.codex_end("- 点検: Claude だけ(Codex CLI を使えなかった: PATH に無い)")
        self.assertIsNone(self.handback(self.report()))
        saved = json.loads((directory / "gate-report").read_text())
        self.assertEqual(saved, {"merge": True, "line": "- 点検: Claude だけ(Codex CLI を使えなかった: PATH に無い)"})

    def test_英字と日本語の間に空白の無い点検の行も通す(self) -> None:
        self.codex_start()
        self.codex_end("- 点検: Claude と Codex CLI")
        report = self.report().replace("- 点検: Claude だけ(Codex CLI を使えなかった: PATH に無い)", "- 点検: ClaudeとCodex CLI")
        self.assertIn("- 点検: ClaudeとCodex CLI", report)
        self.assertIsNone(self.handback(report))

    def test_止めた報告の点検の行は残さない(self) -> None:
        directory = self.dive()
        self.assertEqual(self.decision(self.handback(self.report().replace("## 意図\n", ""))), "deny")
        self.assertFalse((directory / "gate-report").exists())

    def test_指摘のある差し戻しの報告は止めない(self) -> None:
        findings = {"### Claude だけが挙げた指摘": ["1. `calc.py:3`: 上限で 1 小さい", "   - コマンド: `python3 -m unittest`"]}
        self.assertIsNone(self.handback(self.report("差し戻し", findings=findings)))

    def test_判定形式と違う報告を止める(self) -> None:
        cases = (
            ("判定の行が崩れた", self.report().replace(f"マージ可 {self.head}", "マージ可"), "40 桁"),
            ("見出しが無い", self.report().replace("## 意図\n", ""), "見出しを判定形式の順"),
            ("指摘に行が無い", self.report("差し戻し", findings={"### 両方が挙げた指摘": ["1. 上限で 1 小さい"]}),
             "<ファイル>:<行>"),
            ("空の節", self.report(findings={"### 両方が挙げた指摘": []}), "「なし」と書く"),
            ("判定と件数が合わない", self.report(findings={"### 両方が挙げた指摘": ["1. `calc.py:3`: 題"]}), "差し戻し"),
            ("置き場所に注釈", self.report(places=[f"{self.work}(指摘と結果)"]), "注釈を付けない"),
            ("置き場所に W が無い", self.report(places=[self.codex]), "claude-findings.md を持つ"),
            ("点検の行の形", self.report(inspect="Claude のみ"), "`Claude と Codex CLI` か"),
        )
        for index, (name, text, expected) in enumerate(cases):
            with self.subTest(name):
                output = self.handback(text, agent_id=f"g{index}")
                self.assertEqual(self.decision(output), "deny")
                self.assertIn(expected, self.reason(output))

    def test_点検の行がCodexの段の出力と違えば止める(self) -> None:
        self.codex_end("- 点検: Claude と Codex CLI")
        output = self.handback(self.report(inspect="Claude だけ(Codex CLI を使えなかった: 結果が空)"))
        self.assertEqual(self.decision(output), "deny")
        self.assertIn("`- 点検: Claude と Codex CLI` のとおりに", self.reason(output))
        self.assertIsNone(self.handback(self.report(inspect="Claude と Codex CLI"), agent_id="g2"))

    def test_Codexの段の結果が無いのに2席と書けば止める(self) -> None:
        output = self.handback(self.report(inspect="Claude と Codex CLI"))
        self.assertEqual(self.decision(output), "deny")
        self.assertIn("Codex の段の結果が無い", self.reason(output))

    def test_Codexの段の起動の後に指摘のファイルを変えたら止める(self) -> None:
        self.codex_start()
        (self.work / "claude-findings.md").write_text("書き足した\n", encoding="utf-8")
        output = self.handback(self.report())
        self.assertEqual(self.decision(output), "deny")
        self.assertIn("Codex の段を起動した後に変わった", self.reason(output))

    def test_同じゲートを2回止めた後は通す(self) -> None:
        broken = self.report().replace("## 意図\n", "")
        self.assertEqual(self.decision(self.handback(broken)), "deny")
        self.assertEqual(self.decision(self.handback(broken)), "deny")
        self.assertIsNone(self.handback(broken))
        self.assertEqual(self.events()[-1]["decision"], "pass-after-limit")

    def test_作業ツリーが起動の時点と違えば知らせる(self) -> None:
        self.launch(self.prompt())
        (self.repo / "calc.py").write_text("x = 2\n", encoding="utf-8")
        output = self.handback(self.report())
        self.assertEqual(self.decision(output), "notice")
        self.assertIn("変更", self.reason(output))

    def test_ゲートでないエージェントの報告は見ない(self) -> None:
        payload = {"hook_event_name": "PreToolUse", "tool_name": "SubagentHandback", "session_id": self.session,
                   "agent_type": "general-purpose", "agent_id": "x", "tool_input": {"message": "## 判定\n壊れた"}}
        self.assertEqual(self.run_hook(SCRIPT, payload).stdout, b"")

    def test_SubagentStopの報告は1回だけ止める(self) -> None:
        payload = {"hook_event_name": "SubagentStop", "session_id": self.session, "agent_type": GATE, "agent_id": "s1",
                   "last_assistant_message": self.report().replace("## 意図\n", ""), "stop_hook_active": False}
        output = self.output(self.run_hook(SCRIPT, payload))
        self.assertEqual(output["decision"], "block")
        self.assertIn("報告を書き直す", output["reason"])
        payload["stop_hook_active"] = True
        self.assertEqual(self.run_hook(SCRIPT, payload).stdout, b"")
        del payload["last_assistant_message"]
        self.assertEqual(self.run_hook(SCRIPT, {**payload, "stop_hook_active": False}).stdout, b"")


class RegistrationTest(unittest.TestCase):
    def test_hooks_jsonのPreToolUseとSubagentStopに登録する(self) -> None:
        hooks = json.loads((helpers.HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        pre = [e for e in hooks["PreToolUse"] if any(h["command"].endswith(f'/hooks/{SCRIPT}"') for h in e["hooks"])]
        self.assertEqual([e["matcher"] for e in pre], ["Agent|SubagentHandback"])
        stop = [e for e in hooks["SubagentStop"] if any(h["command"].endswith(f'/hooks/{SCRIPT}"') for h in e["hooks"])]
        self.assertEqual([e["matcher"] for e in stop], ["^dev:gate$"])


if __name__ == "__main__":
    unittest.main()
