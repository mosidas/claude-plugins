"""入口(`skills/write/`)の種類ごとの playbook と、入口へ送る薄いスキルと、HTML の資料のスキルの整合テスト。

playbook は持ち主の 1 行・番号付きの手順・返答の行を持ち、入口の「種類と playbook」の節から引かれる。
入口の表から漏れた playbook はどこからも読まれず、表にあって実在しない playbook は種類を決めた後に開けない。
薄いスキルは説明文で起動させるためだけにあり、中身を持つと入口の playbook と食い違う。
write-message は入口を読ませてから playbook へ送る。write-pr-body と draw-diagram は入口を読ませず playbook だけを指す。
write-page は playbook を持たず、HTML の資料の手順を本文に持つ。入口の節は write-page の SKILL.md を指す。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import re
import unittest

import helpers

SKILLS = helpers.PLUGIN_ROOT / "skills"
WRITE = SKILLS / "write"
PLAYBOOKS = WRITE / "playbooks"
PAGE = SKILLS / "write-page" / "SKILL.md"
# 薄いスキル → (送り先の playbook, 入口の SKILL.md を経由するか)
THIN = {
    "write-message": ("message", True),
    "draw-diagram": ("diagram", False),
    "write-pr-body": ("pr-body", False),
}


def playbooks() -> list[str]:
    return sorted(p.stem for p in PLAYBOOKS.glob("*.md"))


def entry_section() -> str:
    entry = (WRITE / "SKILL.md").read_text(encoding="utf-8")
    return entry.split("\n## 4. 種類と playbook\n", 1)[1].split("\n## ", 1)[0]


def assert_procedure(case: unittest.TestCase, lines: list[str]) -> None:
    case.assertTrue(lines[0].startswith("# "), "1 行目は題の見出し")
    body = [line for line in lines[1:] if line.strip()]
    case.assertRegex(body[0], r"^\*\*.+\*\*$", "題の次は太字の持ち主の 1 行")
    steps = [int(m.group(1)) for line in lines if (m := re.match(r"^(\d+)\. ", line))]
    case.assertGreaterEqual(len(steps), 3, "番号付きの手順")
    case.assertEqual(steps, list(range(1, len(steps) + 1)), "手順の番号は 1 から連番")
    case.assertTrue(body[-1].startswith("**返答:**"), "末尾は返答の行")


class 種類ごとのplaybook(unittest.TestCase):
    def test_13種類のplaybookがある(self) -> None:
        self.assertEqual(
            playbooks(),
            sorted(
                ["readme", "procedure", "spec", "minutes", "report", "article", "proposal", "adr", "design-doc", "slide", "message", "pr-body", "diagram"]
            ),
        )

    def test_持ち主の1行と番号付きの手順と返答の行を持つ(self) -> None:
        for name in playbooks():
            with self.subTest(playbook=name):
                assert_procedure(self, (PLAYBOOKS / f"{name}.md").read_text(encoding="utf-8").splitlines())

    def test_入口の節がplaybookと過不足なく対応する(self) -> None:
        cited = sorted(set(re.findall(r"`playbooks/([a-z-]+)\.md`", entry_section())))
        self.assertEqual(cited, playbooks())


class 薄いスキル(unittest.TestCase):
    def test_説明文で起動し入口のplaybookへ送るだけ(self) -> None:
        for skill, (playbook, via_entry) in THIN.items():
            with self.subTest(skill=skill):
                directory = SKILLS / skill
                self.assertEqual(sorted(p.name for p in directory.iterdir()), ["SKILL.md"], "中身は入口へ移す")
                text = (directory / "SKILL.md").read_text(encoding="utf-8")
                self.assertNotIn("disable-model-invocation", text)
                self.assertIn(f"`../write/playbooks/{playbook}.md`", text)
                if via_entry:
                    self.assertIn("`../write/SKILL.md`", text)
                else:
                    self.assertNotIn("`../write/SKILL.md`", text, "入口を読ませず playbook だけを指す")
                self.assertLessEqual(len(text.splitlines()), 12, "説明文と送り先だけを持つ")


class HTMLの資料(unittest.TestCase):
    def test_write_pageが説明文で起動し本文に手順を持つ(self) -> None:
        self.assertEqual(sorted(p.name for p in PAGE.parent.iterdir()), ["SKILL.md"])
        text = PAGE.read_text(encoding="utf-8")
        self.assertNotIn("disable-model-invocation", text)
        assert_procedure(self, text.split("---\n", 2)[2].lstrip("\n").splitlines())

    def test_入口の節がwrite_pageを指す(self) -> None:
        self.assertIn("`../write-page/SKILL.md`", entry_section())


if __name__ == "__main__":
    unittest.main()
