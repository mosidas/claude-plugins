"""入口のスキル(`skills/write/`)と原則の葉(`skills/principle-*/`)の整合テスト。

原則の葉は説明文で起動せず、入口の原則の索引からパスで読む。葉に `disable-model-invocation: true` が無いと
説明文の重なりで起動が割れ、索引から漏れた葉はどこからも読まれない。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import re
import unittest

import helpers

SKILLS = helpers.PLUGIN_ROOT / "skills"


def frontmatter(name: str) -> dict[str, str]:
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    block = text.split("---\n", 2)[1]
    return dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)


def leaves() -> list[str]:
    return sorted(p.parent.name for p in SKILLS.glob("principle-*/SKILL.md"))


def indexed() -> list[str]:
    entry = (SKILLS / "write" / "SKILL.md").read_text(encoding="utf-8")
    section = entry.split("\n## 3. 原則\n", 1)[1].split("\n## ", 1)[0]
    return sorted(re.findall(r"`(principle-[a-z-]+)`", section))


class 原則の葉(unittest.TestCase):
    def test_葉は説明文で起動せず名前がディレクトリと一致する(self) -> None:
        self.assertTrue(leaves(), "原則の葉がある")
        for name in leaves():
            with self.subTest(leaf=name):
                meta = frontmatter(name)
                self.assertEqual(meta.get("name"), name)
                self.assertEqual(meta.get("disable-model-invocation"), "true")
                self.assertTrue(meta.get("description"))

    def test_入口の原則の索引が葉と過不足なく対応する(self) -> None:
        self.assertEqual(indexed(), leaves())

    def test_入口は説明文で起動する(self) -> None:
        self.assertNotIn("disable-model-invocation", frontmatter("write"))


if __name__ == "__main__":
    unittest.main()
