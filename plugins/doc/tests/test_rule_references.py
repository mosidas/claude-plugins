"""規則の一覧(`skills/write/references/rules.md`)と、それを番号で引く箇所の整合テスト。

規則の番号は固定の ID で、スキル・scripts・evals が「規則 <番号>」の形で引く。
規則を消すか番号を書き違えたときに、指す先の無い参照を見つける。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import helpers

RULES_REL = "skills/write/references/rules.md"
RULE = re.compile(r"^(\d{3})\. ", re.M)
CITATION = re.compile(r"規則 ?(\d{3}(?:[・〜]\d{3})*)")


def rule_numbers(rules: Path) -> list[int]:
    return [int(n) for n in RULE.findall(rules.read_text(encoding="utf-8"))]


def cited_files(root: Path) -> list[Path]:
    patterns = ["skills/**/*.md", "skills/*/scripts/*.py", "skills/*/scripts/*.json", "hooks/*.py", "hooks/*.json", "evals/*/**/*.md"]
    return sorted({p for pattern in patterns for p in root.glob(pattern) if "results" not in p.parts})


def citation_problems(root: Path) -> list[str]:
    """`root`(プラグインのルート)の中で、規則の一覧に無い番号を引く箇所を挙げる。範囲(〜)は両端を照らす。"""
    known = set(rule_numbers(root / RULES_REL))
    problems = []
    for path in cited_files(root):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in CITATION.finditer(line):
                for cited in re.split(r"[・〜]", m.group(1)):
                    if int(cited) not in known:
                        problems.append(f"{path.relative_to(root).as_posix()}:{number}: 規則 {cited} が無い")
    return problems


class 規則の一覧(unittest.TestCase):
    def test_番号が重複せず百の位の群の中で昇順に並ぶ(self) -> None:
        numbers = rule_numbers(helpers.PLUGIN_ROOT / RULES_REL)
        self.assertGreater(len(numbers), 100, "規則の一覧を読めている")
        self.assertEqual(len(numbers), len(set(numbers)), "番号の重複")
        self.assertEqual(numbers, sorted(numbers))
        self.assertTrue(all(n % 100 != 0 for n in numbers), "x00 は群の見出しの番号で、規則には振らない")

    def test_引いた番号がすべて一覧にある(self) -> None:
        problems = citation_problems(helpers.PLUGIN_ROOT)
        if problems:
            self.fail("規則の一覧に無い番号の参照:\n" + "\n".join(problems))


class 検査関数(helpers.TempDirTestCase):
    def test_一覧に無い番号と範囲の端を挙げる(self) -> None:
        self.write(RULES_REL, "# 文書の規則\n\n## 語\n\n101. 一つ目。\n102. 二つ目。\n")
        self.write("skills/write/SKILL.md", "規則 101 と規則 101〜103 と規則 102・104 に従う。\n")
        self.assertEqual(
            citation_problems(self.tmp),
            ["skills/write/SKILL.md:1: 規則 103 が無い", "skills/write/SKILL.md:1: 規則 104 が無い"],
        )


if __name__ == "__main__":
    unittest.main()
