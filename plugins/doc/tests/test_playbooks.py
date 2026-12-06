"""入口(`skills/write/`)の種類ごとの playbook と、入口へ送る薄いスキルと、HTML の資料のスキルの整合テスト。

playbook は持ち主の 1 行・番号付きの手順・返答の行を持ち、入口の「種類と playbook」の節から引かれる。
入口の表から漏れた playbook はどこからも読まれず、表にあって実在しない playbook は種類を決めた後に開けない。
薄いスキルは説明文で起動させるためだけにあり、中身を持つと入口の playbook と食い違う。
write-message は入口を読ませてから playbook へ送る。write-pr-body と draw-diagram は入口を読ませず playbook だけを指す。
write-page は playbook を持たず、HTML の資料の手順を本文に持つ。入口の節は write-page の SKILL.md を指す。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import itertools
import re
import sys
import unittest
from pathlib import Path

import helpers

sys.path.insert(0, str(helpers.PLUGIN_ROOT / "hooks"))

import inspect_lib as lib  # noqa: E402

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


def rules_by_number() -> dict[int, str]:
    parts = re.split(r"^(\d{3})\. ", (helpers.PLUGIN_ROOT / lib.RULES_REL).read_text(encoding="utf-8"), flags=re.M)
    return dict(zip(map(int, parts[1::2]), parts[2::2]))


def unreviewed() -> set[str]:
    """推敲と読み手の試しに渡さず、各 playbook の検査で代える playbook(規則 932 の本文が挙げるもの)。"""
    return set(re.findall(r"`\.\./playbooks/([a-z-]+)\.md`", rules_by_number()[932]))


def review_points(path: Path) -> list[str]:
    """推敲と読み手の試しの手順の行の直後に続く、手順の本文の位置まで字下げした箇条を、字下げを除いて返す。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if "読み手で試す(規則 932〜934)" in line)
    indent = " " * re.match(r" *\d+\. ", lines[start]).end()
    points = itertools.takewhile(lambda line: line.startswith(indent + "- "), lines[start + 1 :])
    return [line.removeprefix(indent) for line in points]


class 推敲と読み手の試しの要点(unittest.TestCase):
    """手順の番号の引用だけでは、試し役(規則 933)を起動しない回が多かった。要点を本文に持たせ、全箇所で揃え、原文から外れないようにする。"""

    def test_推敲に渡すplaybookとwrite_pageと入口が同じ文言の箇条を持つ(self) -> None:
        reference = review_points(PLAYBOOKS / "report.md")
        numbers = [int(n) for line in reference for n in re.findall(r"\(規則 (\d{3})\)。$", line)]
        self.assertEqual(numbers, [917, 932, 933])
        sources = {name: PLAYBOOKS / f"{name}.md" for name in sorted(set(playbooks()) - unreviewed())}
        sources["write-page"] = PAGE
        sources["write"] = WRITE / "SKILL.md"
        for name, path in sources.items():
            with self.subTest(source=name):
                self.assertEqual(review_points(path), reference)

    def test_要点の各文が引いた規則の原文にある(self) -> None:
        rules = rules_by_number()
        for line in review_points(PLAYBOOKS / "report.md"):
            match = re.fullmatch(r"- (.+)\(規則 (\d{3})\)。", line)
            self.assertIsNotNone(match, line)
            for sentence in re.findall(r"[^。]+。", match.group(1) + "。"):
                with self.subTest(rule=match.group(2), sentence=sentence):
                    self.assertIn(sentence, rules[int(match.group(2))])

    def test_推敲に渡さないplaybookは要点を持たない(self) -> None:
        for name in sorted(unreviewed()):
            with self.subTest(playbook=name):
                self.assertNotIn("(規則 933)。", (PLAYBOOKS / f"{name}.md").read_text(encoding="utf-8"))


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


class 中身と形態(unittest.TestCase):
    """中身の playbook と形態の工程(slide・write-page)のどこから入っても、入口の 4. の中身と形態の表へ送る。"""

    TABLE = "中身と形態の表"
    WHOLE = {"message", "pr-body", "diagram"}

    def test_入口の種類とplaybookの節が表を持つ(self) -> None:
        self.assertIn(f"次の{self.TABLE}", entry_section())

    def test_中身と形態のplaybookとwrite_pageが表を指す(self) -> None:
        sources = {name: PLAYBOOKS / f"{name}.md" for name in sorted(set(playbooks()) - self.WHOLE)}
        sources["write-page"] = PAGE
        for name, path in sources.items():
            with self.subTest(source=name):
                self.assertIn(f"4. の{self.TABLE}", path.read_text(encoding="utf-8"))

    def test_一体の種類は表を指さない(self) -> None:
        for name in sorted(self.WHOLE):
            with self.subTest(playbook=name):
                self.assertNotIn(self.TABLE, (PLAYBOOKS / f"{name}.md").read_text(encoding="utf-8"))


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
