"""テストの共通ヘルパ。

Python 3 標準ライブラリのみを使用する(追加インストール不要の担保)。
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


@functools.lru_cache(maxsize=None)
def _git_local_env() -> frozenset[str]:
    return frozenset(
        subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True).stdout.split()
    )


def git_isolated_env() -> dict[str, str]:
    """テストを走らせる環境から `git rev-parse --local-env-vars` の変数を外した環境。

    git は hook(pre-push など)に GIT_DIR などを渡す。受け継いだ git は `-C` の先でなくその値のリポジトリを操作する。
    """
    local = _git_local_env()
    return {key: value for key, value in os.environ.items() if key not in local}


class TempDirTestCase(unittest.TestCase):
    """一時ディレクトリを持つテストの基底。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write(self, rel: str, text: str) -> Path:
        """一時ディレクトリ配下へファイルを書く(親ディレクトリも作る)。"""
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


HOOKS = PLUGIN_ROOT / "hooks"

FAKE_GH = """#!{python}
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\\n")
sys.stdout.write(open(os.environ["FAKE_GH_OUT"], encoding="utf-8").read() if os.path.exists(os.environ["FAKE_GH_OUT"]) else "")
sys.exit(int(os.environ.get("FAKE_GH_CODE", "0")))
"""


def git(repo: Path, *args: str) -> str:
    """テストのリポジトリで git を走らせ、標準出力を返す。"""
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        capture_output=True, text=True, check=True, env=git_isolated_env(),
    ).stdout.strip()


class HookTestCase(TempDirTestCase):
    """dev の検査の hook をサブプロセスで走らせるテストの基底。状態の置き場と偽の gh を一時ディレクトリに置く。"""

    session = "sess-1"

    def setUp(self) -> None:
        super().setUp()
        self.data = self.tmp / "data"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
        gh.chmod(0o755)
        self.gh_out = self.tmp / "gh-out.json"
        self.gh_log = self.tmp / "gh-log.jsonl"
        self.gh_code = 0

    def dive(self, state: str = "ready", task: str | None = None) -> Path:
        """dive の目印を置き、状態のディレクトリを返す。"""
        directory = self.data / "dive" / self.session
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "backlog").write_text(state, encoding="utf-8")
        if task is not None:
            (directory / "task").write_text(task, encoding="utf-8")
        return directory

    def env(self, **extra: str) -> dict[str, str]:
        env = git_isolated_env()
        for key in ("CLAUDE_PLUGIN_DATA", "CLAUDE_PROJECT_DIR", "GH_REPO", "GH_HOST"):
            env.pop(key, None)
        env.update(
            CLAUDE_PLUGIN_DATA=str(self.data), PATH=f"{self.bin}{os.pathsep}{env.get('PATH', '')}",
            FAKE_GH_OUT=str(self.gh_out), FAKE_GH_LOG=str(self.gh_log), FAKE_GH_CODE=str(self.gh_code),
        )
        env.update(extra)
        return env

    def run_hook(self, script: str, payload: object, stderr_ok: bool = False, **extra: str) -> subprocess.CompletedProcess:
        """hook を走らせ、終了コード 0 を確かめる。stderr_ok でなければ標準エラーが空であることも確かめる。"""
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        proc = subprocess.run([sys.executable, str(HOOKS / script)], input=data, capture_output=True,
                              env=self.env(**extra), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        if not stderr_ok:
            self.assertEqual(proc.stderr, b"", proc.stderr.decode("utf-8", "replace"))
        return proc

    def output(self, proc: subprocess.CompletedProcess) -> dict | None:
        return json.loads(proc.stdout.decode("ascii")) if proc.stdout else None

    def gh_calls(self) -> list[dict]:
        if not self.gh_log.exists():
            return []
        return [json.loads(line) for line in self.gh_log.read_text(encoding="utf-8").splitlines()]

    def events(self) -> list[dict]:
        log = self.data / "checks" / "events.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
