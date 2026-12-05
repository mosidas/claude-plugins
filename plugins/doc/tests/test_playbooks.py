"""入口(`skills/write/`)の種類ごとの playbook と、入口へ送る薄いスキルの整合テスト。

playbook は持ち主の 1 行・番号付きの手順・返答の行を持ち、入口の「種類と playbook」の節から引かれる。
入口の表から漏れた playbook はどこからも読まれず、表にあって実在しない playbook は種類を決めた後に開けない。
薄いスキルは説明文で起動させるためだけにあり、中身を持つと入口の playbook と食い違う。
薄いスキルは入口を読ませてから playbook へ送る。ただし write-pr-body はコミットのたびに起動するため、入口を読ませず playbook だけを指す。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import re
import unittest

import helpers

WRITE = helpers.PLUGIN_ROOT / "skills" / "write"
PLAYBOOKS = WRITE / "playbooks"
# 薄いスキル → (送り先の playbook, 入口の SKILL.md を経由するか)
THIN = {
    "write-slide": ("slide", True),
    "write-message": ("message", True),
    "write-page": ("page", True),
    "draw-diagram": ("diagram", True),
    "write-pr-body": ("pr-body", False),
}


def playbooks() -> list[str]:
    return sorted(p.stem for p in PLAYBOOKS.glob("*.md"))


def entry_section() -> str:
    entry = (WRITE / "SKILL.md").read_text(encoding="utf-8")
    return entry.split("\n## 4. 種類と playbook\n", 1)[1].split("\n## ", 1)[0]


class 種類ごとのplaybook(unittest.TestCase):
    def test_14種類のplaybookがある(self) -> None:
        self.assertEqual(
            playbooks(),
            sorted(
                ["readme", "procedure", "spec", "minutes", "report", "article", "proposal", "adr", "design-doc", "slide", "page", "message", "pr-body", "diagram"]
            ),
        )

    def test_持ち主の1行と番号付きの手順と返答の行を持つ(self) -> None:
        for name in playbooks():
            with self.subTest(playbook=name):
                lines = (PLAYBOOKS / f"{name}.md").read_text(encoding="utf-8").splitlines()
                self.assertTrue(lines[0].startswith("# "), "1 行目は題の見出し")
                body = [line for line in lines[1:] if line.strip()]
                self.assertRegex(body[0], r"^\*\*.+\*\*$", "題の次は太字の持ち主の 1 行")
                steps = [int(m.group(1)) for line in lines if (m := re.match(r"^(\d+)\. ", line))]
                self.assertGreaterEqual(len(steps), 3, "番号付きの手順")
                self.assertEqual(steps, list(range(1, len(steps) + 1)), "手順の番号は 1 から連番")
                self.assertTrue(body[-1].startswith("**返答:**"), "末尾は返答の行")

    def test_入口の節がplaybookと過不足なく対応する(self) -> None:
        cited = sorted(set(re.findall(r"`playbooks/([a-z-]+)\.md`", entry_section())))
        self.assertEqual(cited, playbooks())


class 薄いスキル(unittest.TestCase):
    def test_説明文で起動し入口のplaybookへ送るだけ(self) -> None:
        for skill, (playbook, via_entry) in THIN.items():
            with self.subTest(skill=skill):
                directory = helpers.PLUGIN_ROOT / "skills" / skill
                self.assertEqual(sorted(p.name for p in directory.iterdir()), ["SKILL.md"], "中身は入口へ移す")
                text = (directory / "SKILL.md").read_text(encoding="utf-8")
                self.assertNotIn("disable-model-invocation", text)
                self.assertIn(f"`../write/playbooks/{playbook}.md`", text)
                if via_entry:
                    self.assertIn("`../write/SKILL.md`", text)
                else:
                    self.assertNotIn("`../write/SKILL.md`", text, "入口を読ませず playbook だけを指す")
                self.assertLessEqual(len(text.splitlines()), 12, "説明文と送り先だけを持つ")


if __name__ == "__main__":
    unittest.main()
