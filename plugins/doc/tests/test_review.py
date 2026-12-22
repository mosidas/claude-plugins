"""レビューのスクリプト(`skills/write/scripts/review.py`)の単体テスト。

codex と agy は、PATH に置いた偽のコマンドで置き換え、ネットワークを使わない。
Python 3 標準ライブラリのみを使用する。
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

WRITE = helpers.PLUGIN_ROOT / "skills" / "write"
SCRIPT = WRITE / "scripts" / "review.py"
# 受け取った課題と写しの中身を記録し、写しの文書を書き換えてから結果を書く
FAKE = """#!{python}
import json, os, sys, time
from pathlib import Path
name, args = Path(sys.argv[0]).name, sys.argv[1:]
task = sys.stdin.read() if name == "codex" else args[args.index("-p") + 1]
files = {{str(p.relative_to(".")): p.read_text(encoding="utf-8") for p in Path(".").rglob("*") if p.is_file()}}
log = {{"argv": args, "task": task, "files": files, "start": time.time()}}
for p in Path("document").iterdir():
    p.write_text("書き換えた", encoding="utf-8")
time.sleep(float(os.environ.get(f"FAKE_{{name}}_SLEEP", "0")))
log["end"] = time.time()
Path(os.environ["FAKE_LOG"], name + ".json").write_text(json.dumps(log), encoding="utf-8")
result = os.environ.get(f"FAKE_{{name}}_RESULT", name + " の指摘")
if name == "codex":
    Path(args[args.index("-o") + 1]).write_text(result, encoding="utf-8")
else:
    print(result, end="")
print(name + " のログ", file=sys.stderr)
sys.exit(int(os.environ.get(f"FAKE_{{name}}_CODE", "0")))
"""


class ReviewTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.document = self.write("repo/report.md", "本文")

    def install(self, *tools: str) -> None:
        for tool in tools:
            path = self.bin / tool
            path.write_text(FAKE.format(python=sys.executable), encoding="utf-8")
            path.chmod(0o755)

    def review(self, *args: object, **extra: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "PATH": str(self.bin), "TMPDIR": str(self.tmp), "FAKE_LOG": str(self.tmp), **extra}
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.document), "--reader", "部長が承認を決める", *map(str, args)],
            capture_output=True, text=True, env=env, timeout=60)

    def log(self, tool: str) -> dict:
        return json.loads((self.tmp / f"{tool}.json").read_text(encoding="utf-8"))

    def test_両方を並行で走らせ結果のファイルを出力する(self) -> None:
        self.install("codex", "agy")
        proc = self.review(FAKE_codex_SLEEP="1", FAKE_agy_SLEEP="1")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for tool in ("codex", "agy"):
            path = re.search(rf"^- {tool}: 済み (.+)$", proc.stdout, re.M).group(1)
            self.assertEqual(Path(path).read_text(encoding="utf-8"), f"{tool} の指摘")
        codex, agy = self.log("codex"), self.log("agy")
        self.assertLess(max(codex["start"], agy["start"]), min(codex["end"], agy["end"]), "実行の時間が重なる")
        self.assertTrue(agy["task"].startswith(codex["task"]), "同じ課題を渡す")
        self.assertIn("シェルのコマンドは実行できない", agy["task"][len(codex["task"]):])
        self.assertNotIn("シェルのコマンドは実行できない", codex["task"])
        self.assertIn("部長が承認を決める", codex["task"])

    def test_道具が写しを書き換えても元の文書ともう一方の写しは変わらない(self) -> None:
        self.install("codex", "agy")
        self.review()
        self.assertEqual(self.document.read_text(encoding="utf-8"), "本文")
        for tool in ("codex", "agy"):
            self.assertEqual(self.log(tool)["files"], {"document/report.md": "本文"})

    def test_書き込みを止める引数を渡す(self) -> None:
        self.install("codex", "agy")
        self.review()
        codex, agy = self.log("codex")["argv"], self.log("agy")["argv"]
        self.assertEqual(codex[codex.index("-s") + 1], "read-only")
        self.assertEqual(agy[agy.index("--mode") + 1], "plan")
        self.assertIn("--sandbox", agy)
        self.assertNotIn("--disable-slash-commands", agy, "付けると --mode plan が効かない")

    def test_素材と直す前の文書の写しを渡し課題にパスを書く(self) -> None:
        self.install("agy")
        a, b = self.write("a/memo.md", "素材1"), self.write("b/memo.md", "素材2")
        self.write("logs/x.txt", "素材3")
        original = self.write("old/report.md", "直す前")
        self.review("--material", a, "--material", b, "--material", self.tmp / "logs", "--original", original)
        log = self.log("agy")
        self.assertEqual(log["files"], {
            "document/report.md": "本文", "material/memo.md": "素材1", "material/2-memo.md": "素材2",
            "material/logs/x.txt": "素材3", "original/report.md": "直す前"})
        for path in ("material/memo.md", "material/2-memo.md", "material/logs", "original/report.md"):
            self.assertIn(f"`{path}`", log["task"])
        self.assertNotIn("照合はしない", log["task"])

    def test_素材が無ければ照合しないことを課題に書く(self) -> None:
        self.install("agy")
        self.review()
        self.assertIn("照合はしない", self.log("agy")["task"])

    def test_kindのplaybookの重点だけを課題に足す(self) -> None:
        self.install("agy")
        for playbook in sorted((WRITE / "playbooks").glob("*.md")):
            with self.subTest(playbook.stem):
                self.assertEqual(self.review("--kind", playbook.stem).returncode, 0)
                before, focus = playbook.read_text(encoding="utf-8").split("## レビューの重点\n")
                task = self.log("agy")["task"]
                self.assertIn(focus.strip(), task)
                self.assertNotIn(before.split("## 手順に追加すること\n")[1].strip(), task)

    def test_インストールされていない道具は省く(self) -> None:
        self.install("codex")
        proc = self.review()
        self.assertEqual(proc.returncode, 0)
        self.assertIn("- agy: 省いた(インストールされていない)", proc.stdout)
        self.assertRegex(proc.stdout, r"(?m)^- codex: 済み ")

    def test_どちらも無ければ課題のファイルを別のエージェントに渡すよう書く(self) -> None:
        proc = self.review()
        self.assertEqual(proc.returncode, 0)
        task = Path(re.search(r"(\S+/task\.txt)", proc.stdout).group(1))
        self.assertIn("`document/report.md`", task.read_text(encoding="utf-8"))
        self.assertEqual((task.parent / "claude/document/report.md").read_text(encoding="utf-8"), "本文")

    def test_片方が失敗してももう一方の結果を出しログの末尾を示す(self) -> None:
        self.install("codex", "agy")
        for extra, reason in (({"FAKE_agy_CODE": "3"}, "終了コード 3"), ({"FAKE_agy_RESULT": ""}, "結果が空")):
            with self.subTest(reason):
                proc = self.review(**extra)
                self.assertEqual(proc.returncode, 0)
                self.assertIn(f"- agy: 失敗({reason})\nagy のログ", proc.stdout)
                self.assertRegex(proc.stdout, r"(?m)^- codex: 済み ")

    def test_時間切れの道具を止めて失敗と書く(self) -> None:
        self.install("codex", "agy")
        begin = time.monotonic()
        proc = self.review(FAKE_agy_SLEEP="30", DOC_REVIEW_TIMEOUT="2")
        self.assertLess(time.monotonic() - begin, 15)
        self.assertIn("- agy: 失敗(2秒で時間切れ)", proc.stdout)
        self.assertRegex(proc.stdout, r"(?m)^- codex: 済み ")

    def test_渡されたファイルが無ければ道具を起動せずに止まる(self) -> None:
        self.install("agy")
        proc = self.review("--material", self.tmp / "nothing.md")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("nothing.md", proc.stderr)
        self.assertFalse((self.tmp / "agy.json").exists())


if __name__ == "__main__":
    unittest.main()
