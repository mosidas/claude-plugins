"""複数のプラグインが写しで持つ hook のモジュールの一致の検査。

プラグインは自分のディレクトリの外を読めないため、共通の処理を各プラグインに写して持つ。片方だけを直すと、
同じコマンドを hook ごとに違う語の列に読む。
"""

from __future__ import annotations

import unittest

import helpers

SHARED = {"shell_words.py": ("dev-skills", "doc")}


class SharedHookTest(unittest.TestCase):
    def test_写しのモジュールはプラグインの間でバイト列が一致する(self) -> None:
        for name, plugins in SHARED.items():
            first, *rest = (helpers.REPO_ROOT / "plugins" / plugin / "hooks" / name for plugin in plugins)
            for other in rest:
                with self.subTest(name=name, other=str(other.relative_to(helpers.REPO_ROOT))):
                    self.assertEqual(
                        first.read_bytes(), other.read_bytes(), f"{first.relative_to(helpers.REPO_ROOT)} を写して合わせる"
                    )


if __name__ == "__main__":
    unittest.main()
