"""書き込み直後の検査 hook(hooks/inspect_write.py)のテスト。hook はサブプロセスで実行する。

Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import helpers

HOOKS = helpers.PLUGIN_ROOT / "hooks"
INSPECT_WRITE = HOOKS / "inspect_write.py"
LINT = helpers.PLUGIN_ROOT / "skills" / "write" / "scripts" / "lint.py"

# 語のカタログの 7 語と、半角スペースの 3 か所を持つ本文
SEVEN_WORDS = "原因を深掘りします。\n項目を足す。\n値を消す。\nログを吐く。\n説明に腹落ちした。\n事業の屋台骨である。\n原因を掘り下げる。\n"
SPACES = "Claude Code の hook を使う。\n"


class HookConfigTest(unittest.TestCase):
    def test_書き込み直後のhookだけを登録する(self) -> None:
        hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual(list(hooks), ["PostToolUse"])
        (group,) = hooks["PostToolUse"]
        self.assertEqual(group["matcher"], "Write|Edit|MultiEdit")
        self.assertEqual([h["command"] for h in group["hooks"]], ['python3 "${CLAUDE_PLUGIN_ROOT}/hooks/inspect_write.py"'])
        self.assertEqual(sorted(p.name for p in HOOKS.glob("*.py")), ["inspect_write.py"])


class InspectWriteTest(helpers.TempDirTestCase):
    def run_hook(self, payload: object, hook: Path = INSPECT_WRITE, env: dict | None = None) -> subprocess.CompletedProcess:
        proc = subprocess.run(
            [sys.executable, str(hook)],
            input=json.dumps(payload, ensure_ascii=False) if isinstance(payload, dict) else str(payload),
            capture_output=True,
            encoding="utf-8",
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc

    def payload(self, path: Path | str, tool: str = "Write") -> dict:
        return {
            "session_id": "s",
            "cwd": str(self.tmp),
            "hook_event_name": "PostToolUse",
            "tool_name": tool,
            "tool_input": {"file_path": str(path)},
        }

    def context(self, proc: subprocess.CompletedProcess) -> str:
        output = json.loads(proc.stdout)
        self.assertEqual(set(output), {"hookSpecificOutput"}, "decision: block を使わない")
        self.assertEqual(output["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        return output["hookSpecificOutput"]["additionalContext"]

    def test_検出をadditionalContextで返し終了コードは0(self) -> None:
        path = self.write("doc.md", "原因を深掘りします。\n")
        message = self.context(self.run_hook(self.payload(path)))
        lines = message.splitlines()
        self.assertEqual(lines[0], "doc.md: slop の候補の語が 1 件")
        self.assertRegex(lines[1], r"^L1: 「深掘りする」→ .+")
        self.assertEqual(len(lines), 2)

    def test_EditとMultiEditでも検査する(self) -> None:
        path = self.write("doc.md", "原因を深掘りします。\n")
        for tool in ("Edit", "MultiEdit"):
            with self.subTest(tool=tool):
                self.assertIn("深掘りする", self.context(self.run_hook(self.payload(path, tool))))

    def test_語の検出は5件で打ち切り残りの件数を書く(self) -> None:
        path = self.write("doc.md", SEVEN_WORDS)
        lines = self.context(self.run_hook(self.payload(path))).splitlines()
        self.assertEqual(lines[0], "doc.md: slop の候補の語が 7 件")
        self.assertEqual([line.split(":")[0] for line in lines[1:6]], ["L1", "L2", "L3", "L4", "L5"])
        self.assertTrue(lines[6].startswith("ほか 2 件"), lines[6])
        self.assertEqual(len(lines), 7)

    def test_スペースは1行にまとめて直すコマンドを添える(self) -> None:
        path = self.write("my doc.md", SPACES + "原因を深掘りします。\n")
        lines = self.context(self.run_hook(self.payload(path))).splitlines()
        self.assertEqual(lines[0], "my doc.md: slop の候補の語が 1 件")
        self.assertEqual(len(lines), 3)
        self.assertEqual(
            lines[2],
            f"英数字と日本語の間の半角スペース: 3 か所(`python3 {LINT} --fix '{path}'` で削除できる)",
        )

    def test_警告に規則の番号と台帳と直すか残すかの指示を書かない(self) -> None:
        path = self.write("doc.md", SEVEN_WORDS + SPACES)
        message = self.context(self.run_hook(self.payload(path)))
        self.assertNotRegex(message, r"規則 ?\d|台帳|残す")
        self.assertLess(len(message), 1000)

    def test_相対パスは入力のcwdから解決する(self) -> None:
        self.write("sub/doc.md", "原因を深掘りします。\n")
        self.assertIn("深掘りする", self.context(self.run_hook(self.payload("sub/doc.md"))))

    def test_検出が無ければ何も出さない(self) -> None:
        path = self.write("doc.md", "検出の無い本文。\n")
        self.assertEqual(self.run_hook(self.payload(path)).stdout, "")

    def test_対象外のファイルとツールと日本語の無い文書では何も出さない(self) -> None:
        md = self.write("doc.md", "原因を深掘りします。\n")
        cases = [
            self.payload(self.write("doc.txt", "原因を深掘りします。\n")),
            self.payload(md, tool="Bash"),
            self.payload(md, tool="NotebookEdit"),
            self.payload(self.write("en.md", "Claude Code the hook\n")),
            self.payload(self.tmp / "none.md"),
            "not json",
            {"tool_name": "Write"},
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                self.assertEqual(self.run_hook(payload).stdout, "")

    def test_標準出力の符号化が日本語を表せなくてもASCIIのJSONで返す(self) -> None:
        path = self.write("文書/doc.md", "原因を深掘りします。\n")
        proc = self.run_hook(self.payload(path), env={**os.environ, "PYTHONIOENCODING": "ascii"})
        proc.stdout.encode("ascii")
        self.assertIn("深掘りする", self.context(proc))

    def test_カタログが読めなくても書き込みを止めない(self) -> None:
        plugin = self.tmp / "plugin"
        shutil.copytree(helpers.PLUGIN_ROOT / "hooks", plugin / "hooks")
        scripts = plugin / "skills" / "write" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy(LINT, scripts / "lint.py")
        (scripts / "forbidden_phrases.json").write_text("{", encoding="utf-8")
        path = self.write("doc.md", "原因を深掘りします。\n")
        proc = self.run_hook(self.payload(path), hook=plugin / "hooks" / "inspect_write.py")
        self.assertEqual((proc.stdout, proc.stderr), ("", ""))

    def test_書き込んだファイルを変えない(self) -> None:
        path = self.write("doc.md", SPACES)
        self.run_hook(self.payload(path))
        self.assertEqual(path.read_text(encoding="utf-8"), SPACES)


class MessageShapeTest(unittest.TestCase):
    def test_行の形(self) -> None:
        sys.path.insert(0, str(HOOKS))
        import inspect_write

        sys.path.insert(0, str(LINT.parent))
        import lint

        message = inspect_write.warning(Path("/x/a.md"), lint.lint_text("原因を深掘りします。API の設計。"))
        self.assertTrue(re.fullmatch(r"a\.md: slop の候補の語が 1 件\nL1: 「深掘りする」→ .+\n英数字と日本語の間の半角スペース: 1 か所\(.+\)", message), message)
        self.assertIsNone(inspect_write.warning(Path("/x/a.md"), []))


if __name__ == "__main__":
    unittest.main()
