"""スキルの規範ファイルへの参照が実在することの単体テスト。

write-doc の references を移動・分割したときに、他のスキル・hooks・README に古いパスや
存在しないファイル名が残らないことを確かめる。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import re
import shutil
import unittest
from pathlib import Path

from helpers import REPO_ROOT, TempDirTestCase

(WRITE_DOC,) = REPO_ROOT.glob("plugins/*/skills/write-doc")
WRITE_DOC_REFERENCES = WRITE_DOC / "references"

REFERENCE_PATH = re.compile(r"write-doc/references/([\w/.-]+?\.md)")
# スキル名もディレクトリも付かない SKILL.md・README.md は、どのスキルのものか決まらない。
UNQUALIFIED_NAMES = {"SKILL.md", "README.md"}
IGNORED_NAMES = {
    "file.md",
    # lint.py・forbidden_phrases.json が出典として挙げる上流のコーパスの報告。本リポジトリには無い。
    "deep-analysis.md",
    "antithesis-recalibration.md",
    "sweep_nested_attributive.md",
    # retro の事例が挙げる利用側の memory のファイル名。本リポジトリには無い。
    "site-user-facing-text-polite.md",
    "no-session-url-in-pr.md",
}
# パスを付けずに書く UI モックの brief のファイル名。対象リポジトリの `docs/ui-mock/<slug>/` に置く。本リポジトリには無い。
BARE_IGNORED = {"brief.md"}
# 過去のバージョンのファイルを記録として引く事例。今のファイルを指さないので検査しない。
EXCLUDED = {"plugins/dev-skills/skills/retro/references/example.md"}
IGNORED_PREFIXES = ("slop", "phrases")


def _repo_files() -> list[Path]:
    patterns = [
        "plugins/*/skills/**/*.md",
        "plugins/*/agents/*.md",
        "plugins/*/hooks/*.json",
        "plugins/*/hooks/*.py",
        "plugins/*/skills/*/scripts/*.py",
        "plugins/*/skills/*/scripts/*.json",
        "README.md",
        "tests/README.md",
        "plugins/*/tests/README.md",
    ]
    files = {p for pattern in patterns for p in REPO_ROOT.glob(pattern)}
    files |= {
        p
        for evals in REPO_ROOT.glob("plugins/*/evals")
        for p in evals.rglob("*")
        if p.is_file() and evals / "results" not in p.parents
    }
    return sorted(files)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def relative_reference_problems(root: Path) -> list[str]:
    """write-doc の全ファイルと、ほかのスキルの SKILL.md・references/ にある相対参照のうち、実在しないものを挙げる。

    `../` で始まる参照は、参照元と同じプラグインの基準でだけ解決する。プラグインは別々に有効・無効にできるため、
    ほかのプラグインのスキルへのパスは利用者の環境で解決できない。
    """
    root = root.resolve()
    (write_doc,) = root.glob("plugins/*/skills/write-doc")
    write_doc_references = write_doc / "references"
    skills_dirs = sorted(root.glob("plugins/*/skills"))
    skill_dirs = sorted(p for p in root.glob("plugins/*/skills/*") if p.is_dir())
    skill_bases = tuple(base for skill in skill_dirs for base in (skill, skill / "references"))
    # 自スキル内の参照(`sentence.md`・`../readers.md`)と、他スキルの SKILL.md・references への参照
    # (`../draw-diagram/references/svg.md`・`../../../draw-diagram/references/svg.md`)を拾う。
    relative_reference = re.compile(
        r"(?<![A-Za-z0-9_./-])(?:\.\./)*"
        rf"(?:(?:{'|'.join(map(re.escape, sorted({p.name for p in skill_dirs})))})/)?"
        r"(?:references/)?(?:format/|types/)?(?:[a-z][\w-]*|SKILL|README)\.md"
    )
    targets = sorted(write_doc.rglob("*"))
    for skill in skill_dirs:
        if skill != write_doc:
            targets += [skill / "SKILL.md", *sorted((skill / "references").rglob("*.md"))]
    missing = []
    for path in targets:
        if path.suffix not in {".md", ".py", ".json"} or "__pycache__" in path.parts:
            continue
        if path.relative_to(root).as_posix() in EXCLUDED:
            continue
        # write-doc の scripts/ は references/ をスキルの直下から引く。他スキルは write-doc や
        # 別のスキルの references/ を表の見出しで前置きして引くため、全スキルを基準にする。
        if write_doc in path.parents:
            bases = (path.parent, write_doc_references, write_doc, *skills_dirs)
        else:
            bases = (path.parent, write_doc_references, *skill_bases, *skills_dirs)
        plugin = root.joinpath(*path.relative_to(root).parts[:2])
        for ref in relative_reference.findall(_read(path)):
            name = ref.rsplit("/", 1)[-1]
            if ref in UNQUALIFIED_NAMES or ref in BARE_IGNORED or name in IGNORED_NAMES or name.startswith(IGNORED_PREFIXES):
                continue
            if any(
                (base / ref).is_file() and (not ref.startswith("../") or (base / ref).resolve().is_relative_to(plugin))
                for base in bases
            ):
                continue
            missing.append(f"{path.relative_to(root).as_posix()}: {ref}")
    return missing


class SkillReferencesTest(unittest.TestCase):
    def test_write_docのreferencesへのパスが実在する(self) -> None:
        missing = [
            f"{_rel(path)}: {ref}"
            for path in _repo_files()
            for ref in REFERENCE_PATH.findall(_read(path))
            if not (WRITE_DOC_REFERENCES / ref).is_file()
        ]
        if missing:
            self.fail("存在しない write-doc の references への参照:\n" + "\n".join(missing))

    def test_相対参照が実在する(self) -> None:
        problems = relative_reference_problems(REPO_ROOT)
        if problems:
            self.fail("存在しない相対参照:\n" + "\n".join(problems))

    def test_write_slideのSKILL_mdが60行以下(self) -> None:
        # 規則の正本は write-doc に置き、write-slide は読む表と形式固有の工程だけを持つ。
        (path,) = REPO_ROOT.glob("plugins/*/skills/write-slide/SKILL.md")
        lines = len(_read(path).splitlines())
        self.assertLessEqual(lines, 60, f"{_rel(path)} が {lines} 行ある")

    def test_write_pageのSKILL_mdが60行以下(self) -> None:
        # 規則の正本は write-doc に置き、write-page は読む表と HTML 固有の工程だけを持つ。
        (path,) = REPO_ROOT.glob("plugins/*/skills/write-page/SKILL.md")
        lines = len(_read(path).splitlines())
        self.assertLessEqual(lines, 60, f"{_rel(path)} が {lines} 行ある")


class 写し(TempDirTestCase):
    def test_ほかのプラグインのスキルを指す相対参照を挙げる(self) -> None:
        shutil.copytree(REPO_ROOT / "plugins", self.tmp / "plugins", ignore=shutil.ignore_patterns("__pycache__"))
        self.assertEqual(relative_reference_problems(self.tmp), [], "書き足す前の写しには問題が無い")
        page = self.tmp / "plugins/doc/skills/write-page/SKILL.md"
        page.write_text(
            page.read_text(encoding="utf-8")
            + "`../develop/references/kinds.md` を読む。\n`../develop/references/brief.md` を読む。\n",
            encoding="utf-8",
        )
        problems = relative_reference_problems(self.tmp)
        self.assertIn(
            "plugins/doc/skills/write-page/SKILL.md: ../develop/references/kinds.md",
            problems,
            "dev-skills の develop は doc のプラグインの中に無い",
        )
        self.assertIn(
            "plugins/doc/skills/write-page/SKILL.md: ../develop/references/brief.md",
            problems,
            "パスを付けた brief.md は検査する",
        )


if __name__ == "__main__":
    unittest.main()
