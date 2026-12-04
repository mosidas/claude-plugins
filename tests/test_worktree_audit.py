"""dive の `scripts/worktree-audit.sh` が、使用中の worktree を消してよいと分類しないことの検査。

一時の bare リポジトリを origin にし、main に取り込み済みで変更の無い worktree を 1 つ作る。HOME を一時ディレクトリに
向け、その worktree のパスを書いた Claude Code の会話の記録を置く。PATH には、スクリプトが使う道具だけを置いた
ディレクトリを渡す。rg の実行ファイルが無い環境(Claude Code が rg をシェル関数だけで提供する環境)を再現するため、
既定では rg を置かない。rg の枝のテストだけが実行ファイルの rg を置き、無ければ飛ばす。gh も置かず、PR の一覧はネットワークを使わずに空になる。jq は無くても PR の列が空になるだけなので、
あれば置く。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

import helpers

SCRIPT = helpers.REPO_ROOT / "plugins" / "dev-skills" / "pstack" / "skills" / "dive" / "scripts" / "worktree-audit.sh"
TOOLS = ("git", "du", "awk", "sed", "stat", "date", "sort", "xargs", "grep", "mktemp", "rm", "head")
OPTIONAL_TOOLS = ("jq",)
GIT_ENV = {
    "GIT_AUTHOR_NAME": "dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
    "GIT_COMMITTER_NAME": "dev", "GIT_COMMITTER_EMAIL": "dev@example.com",
    "GIT_CONFIG_NOSYSTEM": "1",
}


class WorktreeAuditTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = self.tmp.resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for tool in TOOLS + OPTIONAL_TOOLS:
            found = shutil.which(tool)
            if found is None and tool in TOOLS:
                self.fail(f"{tool} が PATH に無い")
            if found:
                (self.bin / tool).symlink_to(found)
        self.env = {**helpers.git_isolated_env(), **GIT_ENV, "HOME": str(self.home), "PATH": str(self.bin)}
        self.env.pop("GIT_CONFIG_GLOBAL", None)
        origin = self.root / "origin.git"
        self.main = self.root / "main"
        self.wt = self.root / "wt"
        self.git(self.root, "init", "-q", "--bare", "-b", "main", str(origin))
        self.git(self.root, "clone", "-q", str(origin), str(self.main))
        self.git(self.main, "commit", "-q", "--allow-empty", "-m", "init")
        self.git(self.main, "push", "-q", "origin", "main")
        self.git(self.main, "worktree", "add", "-q", "-b", "feat/x", str(self.wt))

    def git(self, cwd: Path, *args: str) -> None:
        subprocess.run([shutil.which("git"), *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def transcript(self, text: str | None = None) -> Path:
        """main の worktree で始めた会話の記録を置く。既定は wt を操作した記録。"""
        slug = "".join(c if c.isalnum() else "-" for c in str(self.main))
        project = self.home / ".claude" / "projects" / slug
        project.mkdir(parents=True, exist_ok=True)
        path = project / "session.jsonl"
        path.write_text(f'{{"cwd":"{self.wt}"}}\n' if text is None else text, encoding="utf-8")
        return path

    def bucket(self) -> str:
        proc = subprocess.run(
            [shutil.which("bash"), str(SCRIPT), "-b", "origin/main", str(self.main)],
            env=self.env, capture_output=True, text=True, check=True,
        )
        rows = [line.split("\t") for line in proc.stdout.splitlines() if line.endswith("\t" + str(self.wt))]
        self.assertEqual(len(rows), 1, proc.stdout + proc.stderr)
        return rows[0][7]

    def test_rg_が無くても直近の会話が操作した_worktree_は確かめる組に入れる(self) -> None:
        self.assertIsNone(shutil.which("rg", path=self.env["PATH"]), "PATH に rg が無い")
        self.transcript()
        self.assertEqual(self.bucket(), "verify-recent-chat")

    def test_rg_があれば_rg_で探して直近の会話が操作した_worktree_を確かめる組に入れる(self) -> None:
        rg = shutil.which("rg")
        if rg is None:
            self.skipTest("rg の実行ファイルが無い")
        (self.bin / "rg").symlink_to(rg)
        self.transcript()
        self.assertEqual(self.bucket(), "verify-recent-chat")

    def test_会話の記録を読めなければ確かめる組に入れる(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root は読み取りの権限に依らず読める")
        unreadable = self.transcript('{"cwd":"/elsewhere"}\n')
        unreadable.chmod(0)
        self.addCleanup(unreadable.chmod, 0o600)
        self.assertEqual(self.bucket(), "verify-recent-chat")

    def test_会話の記録が無い取り込み済みの_worktree_は消してよい組に入れる(self) -> None:
        self.assertEqual(self.bucket(), "safe")

    def test_ほかの_worktree_だけを操作した記録なら消してよい組に入れる(self) -> None:
        self.transcript(f'{{"cwd":"{self.wt}-r37"}}\n')
        self.assertEqual(self.bucket(), "safe")


if __name__ == "__main__":
    unittest.main()
