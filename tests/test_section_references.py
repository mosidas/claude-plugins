"""スキルの間で節を番号で指す参照が、実在する節を指し、並記した見出しと一致することの単体テスト。

節を足したり消したりして番号がずれたときに、古い番号を指す参照を見つける。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import re
import shutil
import unittest
from pathlib import Path

from helpers import REPO_ROOT, TempDirTestCase


# 過去のバージョンの節番号を記録として引く事例。今の節を指さないので検査しない。
EXCLUDED = {"plugins/dev-skills/skills/retro/references/example.md"}

FENCE = re.compile(r"^[ \t]*```.*?^[ \t]*```[^\n]*$", re.M | re.S)
HEADING = re.compile(r"^#{2,6}\s+(\d+(?:\.\d+)*)\.?\s+(.+?)\s*$", re.M)
SECTION = r"\d+\.(?:\d+\.?)*"
ITEM = re.compile(rf"({SECTION})(?:\(((?:[^()]|\([^()]*\))*)\))?")
FILE_REF = re.compile(rf"`((?:[\w.-]+/)*[\w.-]+\.md)` (?:の )?(?={SECTION})")


def _text(path: Path) -> str:
    """コードフェンスを空行に置き換えた本文(行番号は保つ)。"""
    text = path.read_text(encoding="utf-8")
    return FENCE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def _items(line: str, pos: int) -> list[tuple[str, str | None]]:
    """`8.・9.(見出し)` の `・` と `1.〜7.` の `〜` で続く (書いた節番号, 並記した見出し) の並び。範囲は両端だけを数える。"""
    items = []
    while m := ITEM.match(line, pos):
        items.append((m.group(1), m.group(2)))
        pos = m.end()
        if not (line.startswith(("・", "〜"), pos) and ITEM.match(line, pos + 1)):
            break
        pos += 1
    return items


def section_reference_problems(root: Path) -> list[str]:
    """`<スキル名> <節>`・`<スキル名> の <節>`・`` `<ファイル>.md` <節> ``・`` `<ファイル>.md` の <節> `` の参照のうち、
    節が無いもの・並記した見出しが違うもの・ほかのスキルの SKILL.md か README.md の節をファイルの中で最初に指すのに
    見出しを並記していないものを挙げる。節は `・` と `〜` で続く番号も数える。"""
    root = root.resolve()
    plugin_roots = sorted(root.glob("plugins/*"))
    skills_dirs = sorted(root.glob("plugins/*/skills"))
    skill_dirs = sorted(p for p in root.glob("plugins/*/skills/*") if p.is_dir())
    targets = {skill.name: skill / "SKILL.md" for skill in skill_dirs}
    targets["README"] = root / "README.md"
    annotated = set(targets.values())
    name_ref = re.compile(
        rf"(?<![A-Za-z0-9_/`.-])({'|'.join(map(re.escape, targets))})"
        rf"(?: (?:の )?|\(`([^`]+)`\)(?:の )?)(?={SECTION})"
    )
    skill_bases = [base for skill in skill_dirs for base in (skill, skill / "references")]
    headings: dict[Path, dict[str, str]] = {}

    def heading_of(path: Path, section: str) -> str | None:
        if path not in headings:
            headings[path] = dict(HEADING.findall(_text(path)))
        return headings[path].get(section.rstrip("."))

    files = sorted({*root.glob("plugins/*/skills/**/*.md"), *root.glob("plugins/*/agents/*.md")})
    files += [p for p in (root / "README.md", root / "AGENTS.md") if p.is_file()]
    problems = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        if rel in EXCLUDED:
            continue
        parts = path.relative_to(root).parts
        owner = root.joinpath(*parts[:4]) if parts[0] == "plugins" and parts[2] == "skills" else path
        bases = [
            path.parent,
            *([owner, owner / "references"] if owner != path else []),
            *skill_bases,
            *skills_dirs,
            *plugin_roots,
            root,
        ]

        def same_owner(target: Path) -> bool:
            return target == owner or owner in target.parents

        def resolve(ref: str) -> Path | None:
            return next(((b / ref).resolve() for b in bases if (b / ref).is_file()), None)

        seen: set[tuple[Path, str]] = set()
        for number, line in enumerate(_text(path).splitlines(), 1):
            found = []
            for m in name_ref.finditer(line):
                name, inner = m.groups()
                if inner is None or not inner.endswith(".md"):
                    found.append((m, targets[name], name))
                elif (target := resolve(inner)) is not None:
                    found.append((m, target, name if target == targets[name] else f"`{inner}`"))
            for m in FILE_REF.finditer(line):
                if (target := resolve(m.group(1))) is not None:
                    found.append((m, target, f"`{m.group(1)}`"))
            for m, target, label in sorted(found, key=lambda f: f[0].start()):
                if same_owner(target):
                    continue
                for section, given in _items(line, m.end()):
                    ref = f"{label} {section}"
                    actual = heading_of(target, section)
                    if actual is None:
                        problems.append(f"{rel}:{number}: {ref} の節が無い")
                    elif given is not None and given != actual:
                        problems.append(f"{rel}:{number}: {ref}({given}) が見出し「{actual}」と違う")
                    elif given is None and target in annotated and (target, section.rstrip(".")) not in seen:
                        problems.append(f"{rel}:{number}: {ref} → {ref}({actual})")
                    seen.add((target, section.rstrip(".")))
    return problems


class 実リポジトリ(TempDirTestCase):
    def test_スキルの間の節番号の参照が実在し見出しが一致する(self) -> None:
        problems = section_reference_problems(REPO_ROOT)
        if problems:
            self.fail("節番号の参照の問題:\n" + "\n".join(problems))

    def test_見出しを消した写しでは各所の参照が節の無い参照として挙がる(self) -> None:
        shutil.copytree(REPO_ROOT / "plugins", self.tmp / "plugins")
        for name in ("README.md", "AGENTS.md"):
            shutil.copy(REPO_ROOT / name, self.tmp / name)
        for path in self.tmp.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            path.write_text(re.sub(r"^#+ .*$", "", text, flags=re.M), encoding="utf-8")
        missing = [p for p in section_reference_problems(self.tmp) if "の節が無い" in p]
        for prefix in ("plugins/dev-skills/agents/", "README.md:", "plugins/dev-skills/skills/"):
            self.assertTrue(
                any(p.startswith(prefix) for p in missing),
                f"{prefix} の参照を拾えていない(拾えないと上の実リポジトリのテストが素通りする)",
            )
        self.assertTrue(
            any("`" in p for p in missing),
            "ファイルの形の参照を拾えていない(拾えないと上の実リポジトリのテストが素通りする)",
        )
        skills = {plugin: {p.name for p in (self.tmp / "plugins" / plugin / "skills").iterdir()} for plugin in ("dev-skills", "doc")}
        for source, target in (("dev-skills", "doc"), ("doc", "dev-skills")):
            self.assertTrue(
                any(p.startswith(f"plugins/{source}/") and p.split(": ", 1)[1].split(" ")[0] in skills[target] for p in missing),
                f"{source} のファイルから {target} のスキルの節を指す参照を拾えていない",
            )
        self.assertTrue(
            any(re.search(r": `skills/[^`]+` [\d.]+ の節が無い$", p) for p in missing),
            "プラグインのルートからのパスで節を指す参照を拾えていない",
        )


class 検査関数(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("README.md", "## 6. 規範\n### 6.2. スキルを書くときの規則\n")
        self.write("plugins/dev-skills/skills/develop/SKILL.md", "## 6. 実装と点検のループ\n## 8. 押す\n## 9. 閉じる\n")
        self.write("plugins/dev-skills/skills/develop/references/parallel.md", "## 2. 並行の型\n")
        self.write("plugins/dev-skills/skills/build/SKILL.md", "## 4. 反復する\n")
        self.write("plugins/dev-skills/skills/verify/SKILL.md", "## 3. 保守する\n")
        self.write("plugins/dev-skills/skills/secure/SKILL.md", "## 2. 規範\n### 2.1 信頼境界と入力検証\n")

    def problems(self, text: str, rel: str = "plugins/dev-skills/skills/build/SKILL.md") -> list[str]:
        self.write(rel, text)
        return section_reference_problems(self.tmp)

    def test_並記した見出しが一致すれば問題が無い(self) -> None:
        self.assertEqual(self.problems("develop 6.(実装と点検のループ)に従う。\n"), [])

    def test_節番号が1つずれると見出しの不一致で落ちる(self) -> None:
        self.write("plugins/dev-skills/skills/develop/SKILL.md", "## 6. 新しい節\n## 7. 実装と点検のループ\n")
        problems = self.problems("前置き\ndevelop 6.(実装と点検のループ)に従う。\n")
        self.assertAnyContains(problems, "plugins/dev-skills/skills/build/SKILL.md:2:")
        self.assertAnyContains(problems, "見出し「新しい節」と違う")

    def test_無い節を指すと節が無いで落ちる(self) -> None:
        problems = self.problems("develop 7. に従う。\n")
        self.assertAnyContains(problems, "plugins/dev-skills/skills/build/SKILL.md:1: develop 7. の節が無い")

    def test_並記が無くても節があれば節が無いとは挙がらない(self) -> None:
        self.assertNoneContains(self.problems("develop 6. に従う。\n"), "の節が無い")
        self.assertAnyContains(self.problems("develop 7. に従う。\n"), "develop 7. の節が無い")

    def test_ほかのスキルのSKILLmdを最初に指すときに並記が無いと直し方を添えて落ちる(self) -> None:
        self.assertEqual(self.problems("develop 6.(実装と点検のループ)に従う。\n"), [])
        self.assertEqual(
            self.problems("前置き\ndevelop 6. に従う。\n"),
            ["plugins/dev-skills/skills/build/SKILL.md:2: develop 6. → develop 6.(実装と点検のループ)"],
        )

    def test_同じファイルの2回目は並記が無くても落ちない(self) -> None:
        first = "develop 6.(実装と点検のループ)に従う。\n"
        again = "develop 6. を再び読む。\n"
        self.assertEqual(self.problems(first + again), [], "最初の出現に並記があれば 2 回目は要らない")
        self.assertAnyContains(self.problems(again + first), "plugins/dev-skills/skills/build/SKILL.md:1: develop 6. →")

    def test_別のファイルではまた最初の出現として数える(self) -> None:
        self.write("plugins/dev-skills/skills/build/SKILL.md", "develop 6.(実装と点検のループ)に従う。\n")
        self.assertAnyContains(
            self.problems("develop 6. に従う。\n", rel="plugins/dev-skills/skills/build/references/loop.md"),
            "plugins/dev-skills/skills/build/references/loop.md:1: develop 6. → develop 6.(実装と点検のループ)",
        )

    def test_READMEを最初に指すときも並記を求める(self) -> None:
        self.assertAnyContains(self.problems("README 6.2 に従う。\n"), "README 6.2 → README 6.2(スキルを書くときの規則)")

    def test_referencesのファイルを指す参照には並記を求めない(self) -> None:
        self.write("plugins/dev-skills/skills/design-ui/SKILL.md", "## 4. スケール\n")
        self.write("plugins/dev-skills/skills/design-ui/references/session.md", "### 3.1. 1 往復で出すもの\n")
        self.assertEqual(
            self.problems(
                "develop の `references/parallel.md` 2. と design-ui(`../design-ui/references/session.md`)3.1 に従う。\n",
                rel="plugins/dev-skills/skills/specify/SKILL.md",
            ),
            [],
        )

    def test_ファイルやパスの形でもほかのスキルのSKILLmdを指せば並記を求める(self) -> None:
        self.write("plugins/dev-skills/skills/design-ui/SKILL.md", "## 4. スケール\n")
        self.write("plugins/dev-skills/skills/interview/SKILL.md", "## 2. 聞き方\n")
        rel = "plugins/dev-skills/skills/specify/SKILL.md"
        self.assertEqual(
            self.problems("`../design-ui/SKILL.md` 4.(スケール)と interview(`../interview/SKILL.md`)2.(聞き方)\n", rel=rel), []
        )
        problems = self.problems("`../design-ui/SKILL.md` 4. と interview(`../interview/SKILL.md`)2. を読む。\n", rel=rel)
        self.assertAnyContains(problems, "`../design-ui/SKILL.md` 4. → `../design-ui/SKILL.md` 4.(スケール)")
        self.assertAnyContains(problems, "interview 2. → interview 2.(聞き方)")

    def test_括弧を含む見出しの並記を読む(self) -> None:
        self.write("plugins/dev-skills/skills/develop/SKILL.md", "## 1. アクセシビリティ(共通)\n")
        self.assertEqual(self.problems("develop 1.(アクセシビリティ(共通))に従う。\n"), [])
        self.assertEqual(
            self.problems("develop 1.(アクセシビリティ(個別))に従う。\n"),
            ["plugins/dev-skills/skills/build/SKILL.md:1: develop 1.(アクセシビリティ(個別)) が見出し「アクセシビリティ(共通)」と違う"],
        )

    def test_中黒で続く番号もそれぞれ検査する(self) -> None:
        self.assertEqual(self.problems("develop 8.(押す)・9.(閉じる)に従う。\n"), [])
        self.assertAnyContains(self.problems("develop 8.(押す)・9. に従う。\n"), "develop 9. → develop 9.(閉じる)")
        self.write("plugins/dev-skills/skills/develop/SKILL.md", "## 8. 押す\n")
        self.assertAnyContains(section_reference_problems(self.tmp), "develop 9. の節が無い")

    def test_dev_skillsの名前を添えた形も検査する(self) -> None:
        self.assertEqual(self.problems("verify(`dev-skills:verify`)3.(保守する)を読む。\n"), [])
        problems = self.problems("verify(`dev-skills:verify`)4. を読む。\n")
        self.assertAnyContains(problems, "の節が無い")

    def test_パスを添えた形も検査する(self) -> None:
        self.write("plugins/dev-skills/skills/interview/SKILL.md", "## 2. 聞き方\n")
        self.assertEqual(self.problems("interview(`../../interview/SKILL.md`)2.(聞き方)に従う。\n"), [])
        problems = self.problems("interview(`../../interview/SKILL.md`)3. に従う。\n")
        self.assertAnyContains(problems, "plugins/dev-skills/skills/build/SKILL.md:1: interview 3. の節が無い")

    def test_括弧に別のファイルのパスを書いた参照はそのファイルの節で照らす(self) -> None:
        self.write("plugins/dev-skills/skills/design-ui/SKILL.md", "## 4. スケール\n## 5. 仕上げ\n")
        self.write("plugins/dev-skills/skills/design-ui/references/session.md", "### 3.1. 1 往復で出すもの\n## 4. 確かめて終える\n")
        rel = "plugins/dev-skills/skills/specify/SKILL.md"
        path = "design-ui(`../design-ui/references/session.md`)"
        self.assertEqual(
            self.problems(f"{path}3.1(1 往復で出すもの)と {path}4.(確かめて終える)に従う。\n", rel=rel),
            [],
            "SKILL.md に無い節・別の見出しの節でも、参照先のファイルにあれば挙がらない",
        )
        self.assertAnyContains(
            self.problems(f"{path}5. を見る。\n", rel=rel),
            "plugins/dev-skills/skills/specify/SKILL.md:1: `../design-ui/references/session.md` 5. の節が無い",
        )

    def test_括弧に書いたパスのファイルの見出しと並記が違えば落ちる(self) -> None:
        self.write("plugins/dev-skills/skills/design-ui/SKILL.md", "## 4. スケール\n")
        self.write("plugins/dev-skills/skills/design-ui/references/session.md", "## 4. 確かめて終える\n")
        rel = "plugins/dev-skills/skills/specify/SKILL.md"
        path = "design-ui(`../design-ui/references/session.md`)"
        self.assertEqual(self.problems(f"{path}4.(確かめて終える)に従う。\n", rel=rel), [])
        problems = self.problems(f"{path}4.(スケール)に従う。\n", rel=rel)
        self.assertAnyContains(problems, "`../design-ui/references/session.md` 4.(スケール) が見出し「確かめて終える」と違う")

    def test_名前と節番号を助詞のでつなぐ形も検査する(self) -> None:
        self.assertEqual(self.problems("secure の 2.1(信頼境界と入力検証)に従う。\n"), [])
        self.assertAnyContains(self.problems("secure の 2.1(入力検証)に従う。\n"), "見出し「信頼境界と入力検証」と違う")
        self.assertAnyContains(self.problems("secure の 3. に従う。\n"), "plugins/dev-skills/skills/build/SKILL.md:1: secure 3. の節が無い")
        self.assertAnyContains(self.problems("secure の 2.1 に従う。\n"), "secure 2.1 → secure 2.1(信頼境界と入力検証)")

    def test_括弧の直後に助詞のが続く形も検査する(self) -> None:
        self.assertEqual(self.problems("verify(`dev-skills:verify`)の 3.(保守する)を読む。\n"), [])
        self.assertAnyContains(self.problems("verify(`dev-skills:verify`)の 4. を読む。\n"), "verify 4. の節が無い")

    def test_助詞のでつなぐ形でも同じスキルの中の参照と回数は拾わない(self) -> None:
        self.assertEqual(self.problems("build の 3. を 1 回だけ行う。\n"), [], "同じスキルの中の参照")
        self.assertEqual(self.problems("build の 3 回で止める。\n", rel="plugins/dev-skills/skills/specify/SKILL.md"), [], "回数")
        self.assertAnyContains(self.problems("build の 3. を行う。\n", rel="plugins/dev-skills/skills/specify/SKILL.md"), "build 3. の節が無い")

    def test_1行の中の参照は出現順に最初の出現を数える(self) -> None:
        both = ("`../develop/SKILL.md` 6.", "develop 6.(実装と点検のループ)")
        self.assertEqual(
            self.problems(f"{both[0]} と {both[1]} に従う。\n"),
            ["plugins/dev-skills/skills/build/SKILL.md:1: `../develop/SKILL.md` 6. → `../develop/SKILL.md` 6.(実装と点検のループ)"],
            "先に出る参照に並記が無ければ挙がる",
        )
        self.assertEqual(self.problems(f"{both[1]} と {both[0]} に従う。\n"), [], "先に出る参照に並記があれば後ろは挙がらない")

    def test_スキル名の前に英数字やスラッシュが付く語は参照として拾わない(self) -> None:
        rel = "plugins/dev-skills/skills/specify/SKILL.md"
        self.assertEqual(self.problems("rebuild 3. と skills/build 3. を見る。\n", rel=rel), [])
        self.assertAnyContains(self.problems("build 3. を見る。\n", rel=rel), "build 3. の節が無い")

    def test_READMEの節も検査する(self) -> None:
        self.assertEqual(self.problems("README 6.2(スキルを書くときの規則)に従う。\n"), [])
        self.assertAnyContains(self.problems("README 6.3 に従う。\n"), "README 6.3 の節が無い")

    def test_ほかのスキルのreferencesの節の実在を検査する(self) -> None:
        self.assertEqual(self.problems("develop の `references/parallel.md` 2. に従う。\n"), [])
        problems = self.problems("develop の `references/parallel.md` 3. に従う。\n")
        self.assertAnyContains(problems, "plugins/dev-skills/skills/build/SKILL.md:1: `references/parallel.md` 3. の節が無い")

    def test_ファイルの形で助詞のを挟む参照も検査する(self) -> None:
        self.assertEqual(self.problems("`references/parallel.md` の 2. に従う。\n"), [])
        problems = self.problems("`references/parallel.md` の 9. に従う。\n")
        self.assertAnyContains(problems, "plugins/dev-skills/skills/build/SKILL.md:1: `references/parallel.md` 9. の節が無い")

    def test_範囲の形は末尾の節も検査する(self) -> None:
        self.write("plugins/dev-skills/skills/write-doc/references/sentence.md", "## 1. 語\n## 2. 文\n## 3. 動詞\n")
        ref = "`../write-doc/references/sentence.md`"
        self.assertEqual(self.problems(f"{ref} 1.〜3. に従う。\n"), [])
        problems = self.problems(f"{ref} 1.〜4. に従う。\n")
        self.assertAnyContains(problems, "plugins/dev-skills/skills/build/SKILL.md:1: `../write-doc/references/sentence.md` 4. の節が無い")

    def test_同じスキルの中の参照は無い節でも落ちない(self) -> None:
        text = "develop 5. と `references/parallel.md` 9. に従う。\n"
        self.assertEqual(self.problems(text, rel="plugins/dev-skills/skills/develop/references/kinds.md"), [])
        self.assertEqual(len(self.problems(text)), 2)

    def test_コードフェンスの中の参照と見出しは数えない(self) -> None:
        fence = "```markdown\n## 9. 偽\ndevelop 7. に従う。\n```\n"
        self.assertEqual(self.problems(fence), [])
        self.write("plugins/dev-skills/skills/develop/SKILL.md", "## 6. 実装と点検のループ\n" + fence)
        problems = self.problems("develop 9. に従う。\n")
        self.assertAnyContains(problems, "develop 9. の節が無い")

    def test_インデントしたコードフェンスの中の参照と見出しは数えない(self) -> None:
        listed = "- 例:\n\n  ```markdown\n  develop 7. に従う。\n  ```\n"
        self.assertEqual(self.problems(listed + "develop 9.(閉じる)に従う。\n"), [])
        self.assertAnyContains(self.problems(listed + "develop 7. に従う。\n"), "plugins/dev-skills/skills/build/SKILL.md:6: develop 7. の節が無い")
        self.write("plugins/dev-skills/skills/develop/SKILL.md", "## 6. 実装と点検のループ\n   ```markdown\n## 9. 偽\n   ```\n")
        self.assertAnyContains(self.problems("develop 9. に従う。\n"), "develop 9. の節が無い")

    def test_回数の数字は参照として拾わない(self) -> None:
        self.assertEqual(self.problems("build 3 回で止める。\n", rel="plugins/dev-skills/skills/specify/SKILL.md"), [])
        problems = self.problems("build 3. に従う。\n", rel="plugins/dev-skills/skills/specify/SKILL.md")
        self.assertAnyContains(problems, "build 3. の節が無い")

    def test_過去のバージョンを引く事例のファイルは検査しない(self) -> None:
        text = "develop 7. を直した。\n"
        self.assertEqual(self.problems(text, rel="plugins/dev-skills/skills/retro/references/example.md"), [])
        self.assertAnyContains(self.problems(text, rel="plugins/dev-skills/skills/retro/references/other.md"), "の節が無い")

    def test_後ろのドットの無い見出しと参照が一致する(self) -> None:
        self.assertEqual(self.problems("secure 2.1(信頼境界と入力検証)に従う。\n"), [])
        problems = self.problems("secure 2.1(入力検証)に従う。\n")
        self.assertAnyContains(problems, "見出し「信頼境界と入力検証」と違う")

    def test_UTF_8でないファイルは例外のまま止まる(self) -> None:
        (self.tmp / "plugins/dev-skills/skills/build/SKILL.md").parent.mkdir(parents=True, exist_ok=True)
        (self.tmp / "plugins/dev-skills/skills/build/SKILL.md").write_bytes("develop 6. に従う。\n".encode("cp932"))
        with self.assertRaises(UnicodeDecodeError):
            section_reference_problems(self.tmp)


if __name__ == "__main__":
    unittest.main()
