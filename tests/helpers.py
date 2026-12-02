"""リポジトリ全体の検査の共通ヘルパ。

Python 3 標準ライブラリのみを使用する(追加インストール不要の担保)。
"""

from __future__ import annotations

import functools
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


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

    def assertAnyContains(self, texts: list[str], needle: str) -> None:
        if not any(needle in t for t in texts):
            raise AssertionError(f"{needle!r} を含む要素がない: {texts}")

    def assertNoneContains(self, texts: list[str], needle: str) -> None:
        hit = [t for t in texts if needle in t]
        if hit:
            raise AssertionError(f"{needle!r} を含む要素があってはならない: {hit}")
