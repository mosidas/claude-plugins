"""同期で取り込んだ `plugins/dev-skills/pstack/` の検査。

上流の pstack を Claude Code に合わせた結果が、要件の形(取り込むスキル・Cursor 固有の語が無いこと)を保つことを固定する。
"""

from __future__ import annotations

import re
import unittest

import helpers

PSTACK = helpers.REPO_ROOT / "plugins" / "dev-skills" / "pstack"

CURSOR_TERMS = (
    "generalPurpose",
    "readonly:",
    "AskQuestion",
    "mode: true",
    "reminder:",
    ".cursor",
    "grok-",
    "gpt-",
    "cursor-team-kit",
)

CURSOR_PATTERNS = (
    re.compile(r"claude-(?:opus|fable|sonnet|haiku)-\d"),
    re.compile(r"gemini-\d"),
    re.compile(r"pstack-models\.mdc"),
    re.compile(r"is_background"),
    re.compile(r'environment: "cloud"'),
)

SKIPPED_SKILLS = (
    "create-verification-skill",
    "maintain-verification-skill",
    "create-formal-verification-skill",
    "maintain-formal-verification-skill",
    "automate-me",
    "reflect",
    "make-bot-ui",
    "setup-pstack",
    "poteto-help",
)

SKIPPED_REFERENCE = re.compile(
    r"\.\./(?:" + "|".join(SKIPPED_SKILLS) + r")/|/(?:" + "|".join(SKIPPED_SKILLS) + r")\b|`(?:"
    + "|".join(SKIPPED_SKILLS) + r")`|\*\*(?:" + "|".join(SKIPPED_SKILLS) + r")\*\*"
)


def documents() -> list[tuple[str, list[str]]]:
    """`skills/`・`agents/` の UTF-8 の文書を (相対パス, 行) で返す。"""
    found = []
    for path in sorted(p for d in ("skills", "agents") for p in (PSTACK / d).rglob("*") if p.is_file()):
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        found.append((path.relative_to(PSTACK).as_posix(), text.split("\n")))
    return found


class PstackTest(unittest.TestCase):
    def test_取り込んだ木が50スキルと2エージェントとライセンスと同期したコミットを持つ(self) -> None:
        skills = sorted(path.parent.name for path in PSTACK.glob("skills/*/SKILL.md"))
        self.assertEqual(len(skills), 50, skills)
        self.assertIn("dive", skills)
        self.assertNotIn("poteto-mode", skills)
        for name in SKIPPED_SKILLS:
            self.assertNotIn(name, skills)
        self.assertIn("statechart", skills)
        self.assertIn("ketchup-video", skills)
        self.assertEqual(sorted(path.stem for path in PSTACK.glob("agents/*.md")), ["comment-sicko", "poteto-agent"])
        self.assertIn("MIT License", (PSTACK / "LICENSE").read_text(encoding="utf-8"))
        self.assertRegex((PSTACK / "UPSTREAM").read_text(encoding="utf-8"), r"\A[0-9a-f]{40}\n\Z")

    def test_出典の表のpstackの行がライセンスと著作権者と同期したコミットを持つ(self) -> None:
        commit = (PSTACK / "UPSTREAM").read_text(encoding="utf-8").strip()
        credits = (helpers.REPO_ROOT / "CREDITS.md").read_text(encoding="utf-8")
        (row,) = [line for line in credits.split("\n") if line.startswith("| [cursor/plugins](")]
        self.assertIn(f"コミット {commit[:7]}", row)
        self.assertIn("| MIT |", row)
        self.assertIn("Lauren Tan", row)

    def test_スキルとエージェントにCursor固有の語が残らない(self) -> None:
        docs = documents()
        self.assertTrue(docs, "取り込んだ文書がある")
        hits = [
            f"{rel}:{number}: {hit}"
            for rel, lines in docs
            for number, line in enumerate(lines, 1)
            for hit in [t for t in CURSOR_TERMS if t in line] + [m.group(0) for p in CURSOR_PATTERNS for m in p.finditer(line)]
        ]
        self.assertEqual(hits, [])

    def test_見送ったスキルを引く箇所が残らない(self) -> None:
        hits = [
            f"{rel}:{number}: {m.group(0)}"
            for rel, lines in documents()
            if rel.endswith(".md")
            for number, line in enumerate(lines, 1)
            for m in SKIPPED_REFERENCE.finditer(line)
        ]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
