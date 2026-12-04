"""複数のプラグインが写しで持つ hook のモジュールの一致の検査。

プラグインは自分のディレクトリの外を読めないため、共通の処理を各プラグインに写して持つ。片方だけを直すと、
同じコマンドを hook ごとに違う語の列に読む。2 つ以上のプラグインの `hooks/` に同じ名前の `.py` があれば写しとみなす。
"""

from __future__ import annotations

import unittest
from collections import defaultdict
from pathlib import Path

import helpers


def copies() -> dict[str, list[Path]]:
    """名前ごとの、2 つ以上のプラグインにある hook のモジュールのパス。"""
    by_name: dict[str, list[Path]] = defaultdict(list)
    for path in sorted((helpers.REPO_ROOT / "plugins").glob("*/hooks/*.py")):
        by_name[path.name].append(path)
    return {name: paths for name, paths in by_name.items() if len(paths) > 1}


class SharedHookTest(unittest.TestCase):
    def test_写しのモジュールはプラグインの間でバイト列が一致する(self) -> None:
        self.assertIn("shell_words.py", copies(), "dev-skills と doc の写しを集める")
        for first, *rest in copies().values():
            for other in rest:
                with self.subTest(other=str(other.relative_to(helpers.REPO_ROOT))):
                    self.assertEqual(
                        first.read_bytes(), other.read_bytes(), f"{first.relative_to(helpers.REPO_ROOT)} を写して合わせる"
                    )


if __name__ == "__main__":
    unittest.main()
