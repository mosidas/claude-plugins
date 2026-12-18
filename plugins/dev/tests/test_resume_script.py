"""再開のスクリプト(`scripts/resume.py`)の単体テスト。

一時のリポジトリでサブプロセスとして走らせる。gh と backlog は PATH の先頭に置いた偽のコマンドで置き換える。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

import helpers
from helpers import git

SCRIPT = helpers.PLUGIN_ROOT / "scripts" / "resume.py"
FAKE = """#!{python}
import json, os, sys
name = os.path.basename(sys.argv[0])
table = json.load(open(os.environ["FAKE_TABLE"], encoding="utf-8"))
key = " ".join([name, *sys.argv[1:]])
for prefix, (code, out) in table.items():
    if key.startswith(prefix):
        sys.stdout.write(out)
        sys.exit(code)
sys.stderr.write("no fake for " + key)
sys.exit(1)
"""


class ResumeTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        for branch in ("feat/TASK-27-x", "feat/TASK-270-y"):
            git(self.repo, "checkout", "-q", "-b", branch, "main")
            (self.repo / "a.txt").write_text(branch + "\n", encoding="utf-8")
            git(self.repo, "commit", "-q", "-am", f"{branch} の変更")
            (self.repo / "a.txt").write_text(branch + " の作業中\n", encoding="utf-8")
            git(self.repo, "stash", "push", "-q", "-m", f"{branch} の退避")
        git(self.repo, "checkout", "-q", "feat/TASK-27-x")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in ("gh", "backlog"):
            path = self.bin / name
            path.write_text(FAKE.format(python=sys.executable), encoding="utf-8")
            path.chmod(0o755)
        self.table = self.tmp / "table.json"

    def run_script(self, target: str, table: dict) -> subprocess.CompletedProcess:
        self.table.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
        env = {**helpers.git_isolated_env(), "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
               "FAKE_TABLE": str(self.table)}
        return subprocess.run([sys.executable, str(SCRIPT), target], cwd=self.repo, capture_output=True, text=True,
                              env=env, timeout=60)

    def test_タスクのidからNotesとそのタスクのブランチとstashだけを出す(self) -> None:
        proc = self.run_script("TASK-27", {
            "backlog task TASK-27 --plain": [0, "Implementation Notes:\nブランチを切った\n"],
            "gh pr view feat/TASK-27-x": [0, json.dumps({"number": 5, "state": "OPEN", "url": "https://x/5"})],
        })
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("ブランチを切った", out)
        self.assertIn("feat/TASK-27-x", out)
        self.assertNotIn("feat/TASK-270-y", out, "TASK-27 で TASK-270 のブランチを拾わない")
        self.assertIn("feat/TASK-27-x の変更", out)
        self.assertIn("#5 OPEN", out)
        self.assertIn("feat/TASK-27-x の退避", out)
        self.assertIn("戻すコマンド: git stash apply stash@{1}", out)
        self.assertNotIn("feat/TASK-270-y の退避", out, "ほかのブランチの stash を出さない")
        self.assertEqual(git(self.repo, "stash", "list").count("\n"), 1, "stash を変えない")

    def test_PR番号からheadRefNameのブランチを出す(self) -> None:
        pr = {"number": 9, "state": "OPEN", "headRefName": "feat/TASK-270-y", "baseRefName": "main", "body": "本文の要約",
              "url": "https://x/9"}
        proc = self.run_script("#9", {"gh pr view 9": [0, json.dumps(pr, ensure_ascii=False)],
                                      "gh pr view feat/TASK-270-y": [0, json.dumps(pr)]})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("本文の要約", proc.stdout)
        self.assertIn("feat/TASK-270-y の変更", proc.stdout)
        self.assertIn("feat/TASK-270-y の退避", proc.stdout)

    def test_取れないものは理由を書いて続ける(self) -> None:
        proc = self.run_script("task-3", {})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("(取れなかった:", proc.stdout)
        self.assertIn("見つからなかった", proc.stdout)
        self.assertIn("## 作業ツリー", proc.stdout)

    def test_idでもPR番号でもない引数は2で終わる(self) -> None:
        self.assertEqual(self.run_script("feat/x", {}).returncode, 2)


if __name__ == "__main__":
    unittest.main()
