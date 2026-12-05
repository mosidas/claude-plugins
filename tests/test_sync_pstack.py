"""`scripts/sync_pstack.py` の検査。

架空の上流の git リポジトリとリポジトリの形の写しを一時ディレクトリに作り、同期のスクリプトをサブプロセスで走らせる。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import helpers

POTETO_MODE_SKILL = """---
name: poteto-mode
description: fixture
---

Run `/poteto-mode` to start.
Agents read `skills/poteto-mode/SKILL.md` first.
The **poteto-mode** skill installs `poteto-mode-tools`.
"""

DIVE_SKILL = """---
name: dive
description: fixture
---

Run `/dev-skills:dive` to start.
Agents read `skills/dive/SKILL.md` first.
The **dive** skill installs `poteto-mode-tools`.
"""

PACKAGE_JSON = '{"name": "@cursor-skill/poteto-mode-tools"}\n'

UPSTREAM_FILES = {
    "pstack/skills/poteto-mode/SKILL.md": POTETO_MODE_SKILL,
    "pstack/skills/poteto-mode/scripts/package.json": PACKAGE_JSON,
    "pstack/skills/poteto-mode/scripts/run.sh": "#!/bin/sh\necho run\n",
    "pstack/agents/a.md": "# a\n\nbody\n",
    "pstack/LICENSE": "MIT License\n",
    "pstack/plugin.json": '{"name": "pstack"}\n',
    "pstack/.cursor-plugin/plugin.json": '{"name": "pstack"}\n',
    "pstack/.gitignore": "node_modules/\n",
}

NOT_WRITTEN = (".cursor-plugin", ".gitignore", "plugin.json", "assets", "automations", "docs", "README.md", "NEW.md")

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

GOOD_PATCH = """--- a/skills/poteto-mode/SKILL.md
+++ b/skills/poteto-mode/SKILL.md
@@ -6,3 +6,4 @@ description: fixture
 Run `/poteto-mode` to start.
 Agents read `skills/poteto-mode/SKILL.md` first.
 The **poteto-mode** skill installs `poteto-mode-tools`.
+Patched line.
"""

STALE_PATCH_A = """--- a/agents/a.md
+++ b/agents/a.md
@@ -1,3 +1,3 @@
 # a

-not in upstream
+changed
"""

STALE_PATCH_SKILL = """--- a/skills/poteto-mode/SKILL.md
+++ b/skills/poteto-mode/SKILL.md
@@ -1,2 +1,2 @@
 ---
-name: not-in-upstream
+name: changed
"""


class SyncPstackTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.script = self.repo / "scripts" / "sync_pstack.py"
        self.patches = self.repo / "scripts" / "pstack-patches"
        self.target = self.repo / "plugins" / "dev-skills" / "pstack"
        self.script.parent.mkdir(parents=True)
        shutil.copy(helpers.REPO_ROOT / "scripts" / "sync_pstack.py", self.script)
        self.patches.mkdir()
        self.write("repo/plugins/dev-skills/pstack/skills/old/SKILL.md", "old\n")
        self.write("repo/plugins/dev-skills/pstack/UPSTREAM", "0" * 40 + "\n")

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=cwd, env=helpers.git_isolated_env(), capture_output=True, text=True, check=True
        ).stdout.strip()

    def make_upstream(self, extra: dict[str, str] | None = None) -> str:
        """架空の上流にファイルを書いてコミットし、その SHA を返す。"""
        up = self.tmp / "upstream"
        for rel, text in {**UPSTREAM_FILES, **(extra or {})}.items():
            self.write(f"upstream/{rel}", text)
        (up / "pstack/skills/poteto-mode/scripts/run.sh").chmod(0o755)
        self.git(up, "init", "-q")
        self.git(up, "add", "-A")
        self.git(
            up,
            "-c", "user.name=t",
            "-c", "user.email=t@example.invalid",
            "-c", "commit.gpgsign=false",
            "commit", "-qm", "upstream",
        )
        return self.git(up, "rev-parse", "HEAD")

    def sync(self, commit: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.script), commit, "--upstream", str(self.tmp / "upstream")],
            capture_output=True,
            text=True,
        )

    def snapshot(self) -> dict[str, tuple[bytes, bool]]:
        """書き出し先を含む `plugins/` の全ファイルの相対パス・バイト列・実行ビット。"""
        root = self.repo / "plugins"
        return {
            str(path.relative_to(root)): (path.read_bytes(), os.access(path, os.X_OK))
            for path in root.rglob("*")
            if path.is_file()
        }

    def assertSucceeded(self, proc: subprocess.CompletedProcess) -> None:
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_second_sync_of_same_commit_changes_nothing(self) -> None:
        sha = self.make_upstream()
        self.assertSucceeded(self.sync(sha))
        first = self.snapshot()
        self.assertEqual(first["dev-skills/pstack/UPSTREAM"][0], f"{sha}\n".encode(), "1 回目の同期が書き出した")
        self.assertSucceeded(self.sync(sha))
        self.assertEqual(self.snapshot(), first)

    def test_stale_patches_are_all_reported_and_target_is_kept(self) -> None:
        sha = self.make_upstream()
        (self.patches / "agents").mkdir()
        (self.patches / "agents" / "a.md.patch").write_text(STALE_PATCH_A, encoding="utf-8")
        (self.patches / "skills" / "poteto-mode").mkdir(parents=True)
        (self.patches / "skills" / "poteto-mode" / "SKILL.md.patch").write_text(STALE_PATCH_SKILL, encoding="utf-8")
        before = self.snapshot()

        proc = self.sync(sha)

        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("scripts/pstack-patches/agents/a.md.patch", proc.stderr)
        self.assertIn("scripts/pstack-patches/skills/poteto-mode/SKILL.md.patch", proc.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_applied_patch_lines_are_written(self) -> None:
        sha = self.make_upstream()
        (self.patches / "skills" / "poteto-mode").mkdir(parents=True)
        (self.patches / "skills" / "poteto-mode" / "SKILL.md.patch").write_text(GOOD_PATCH, encoding="utf-8")

        self.assertSucceeded(self.sync(sha))

        self.assertIn("Patched line.\n", (self.target / "skills" / "dive" / "SKILL.md").read_text(encoding="utf-8"))

    def test_cursor_terms_left_in_skills_or_agents_stop_the_sync(self) -> None:
        for i, term in enumerate(CURSOR_TERMS):
            with self.subTest(term=term):
                shutil.rmtree(self.tmp / "upstream", ignore_errors=True)
                rel = "skills/x/SKILL.md" if i % 2 == 0 else "agents/x.md"
                sha = self.make_upstream({f"pstack/{rel}": f"line 1\nline 2\nuse {term} here\n"})
                before = self.snapshot()

                proc = self.sync(sha)

                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(f"{rel}:3", proc.stderr)
                self.assertIn(term, proc.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_poteto_mode_is_renamed_to_dive(self) -> None:
        sha = self.make_upstream()

        self.assertSucceeded(self.sync(sha))

        self.assertFalse((self.target / "skills" / "poteto-mode").exists())
        self.assertEqual((self.target / "skills" / "dive" / "SKILL.md").read_text(encoding="utf-8"), DIVE_SKILL)
        self.assertEqual(
            (self.target / "skills" / "dive" / "scripts" / "package.json").read_text(encoding="utf-8"), PACKAGE_JSON
        )

    def test_stale_and_excluded_files_are_not_written(self) -> None:
        sha = self.make_upstream(
            {
                "pstack/assets/logo.svg": "<svg/>\n",
                "pstack/automations/benny/x.md": "x\n",
                "pstack/docs/guide.md": "Install into ~/.cursor/plugins.\n",
                "pstack/README.md": "Uses cursor-team-kit.\n",
                "pstack/NEW.md": "A top-level file added upstream later.\n",
            }
        )

        self.assertSucceeded(self.sync(sha))

        self.assertFalse((self.target / "skills" / "old").exists())
        for name in NOT_WRITTEN:
            self.assertFalse((self.target / name).exists(), name)
        self.assertEqual(sorted(p.name for p in self.target.iterdir()), ["LICENSE", "UPSTREAM", "agents", "skills"])
        self.assertEqual((self.target / "UPSTREAM").read_text(encoding="utf-8").strip(), sha)

    def test_model_slug_left_in_skills_stops_the_sync(self) -> None:
        sha = self.make_upstream({"pstack/skills/x/SKILL.md": "Use model claude-haiku-9-1-low.\n"})
        before = self.snapshot()

        proc = self.sync(sha)

        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("skills/x/SKILL.md:1", proc.stderr)
        self.assertIn("claude-haiku-9-1-low", proc.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_cursor_model_slugs_become_claude_code_model_and_effort(self) -> None:
        sha = self.make_upstream(
            {
                "pstack/skills/x/SKILL.md": (
                    "a `claude-opus-5-5-xhigh-fast`\n"
                    "b `claude-opus-5-5-high-fast`\n"
                    "c `claude-fable-5-2-high`\n"
                    "d `claude-opus-5-5-medium-fast`\n"
                ),
            }
        )

        self.assertSucceeded(self.sync(sha))

        self.assertEqual(
            (self.target / "skills" / "x" / "SKILL.md").read_text(encoding="utf-8"),
            "a `opus xhigh`\nb `sonnet high`\nc `opus high`\nd `sonnet medium`\n",
        )

    def test_files_naming_unslop_open_with_the_english_only_paragraph_outside_dive_and_unslop(self) -> None:
        note = (
            "Every **unslop** step in this file covers English prose only. A Japanese reply follows the `respond:respond` skill, "
            "and Japanese docs, PR descriptions, and commit messages follow the `doc` plugin's skills."
        )
        dive_playbook = "1. Apply `unslop` to the reply.\n"
        unslop = "---\nname: unslop\n---\n\nThe unslop rules.\n"
        unslopped = "Unslopped prose stays.\n"
        sha = self.make_upstream(
            {
                "pstack/skills/teach/SKILL.md": "---\nname: teach\n---\n\n# Teach\n\nWrite through the **unslop** skill.\n",
                "pstack/skills/blast/SKILL.md": "Write it through `unslop`.\n",
                "pstack/skills/poteto-mode/playbooks/x.md": dive_playbook,
                "pstack/skills/unslop/SKILL.md": unslop,
                "pstack/skills/other/SKILL.md": unslopped,
            }
        )

        self.assertSucceeded(self.sync(sha))

        def read(*parts: str) -> str:
            return self.target.joinpath("skills", *parts).read_text(encoding="utf-8")

        self.assertEqual(
            read("teach", "SKILL.md"), f"---\nname: teach\n---\n\n# Teach\n\n{note}\n\nWrite through the **unslop** skill.\n"
        )
        self.assertEqual(read("blast", "SKILL.md"), f"{note}\n\nWrite it through `unslop`.\n")
        self.assertEqual(read("dive", "playbooks", "x.md"), dive_playbook)
        self.assertEqual(read("dive", "SKILL.md"), DIVE_SKILL)
        self.assertEqual(read("unslop", "SKILL.md"), unslop)
        self.assertEqual(read("other", "SKILL.md"), unslopped)

    def test_skipped_skills_are_not_written(self) -> None:
        sha = self.make_upstream(
            {
                "pstack/skills/setup-pstack/SKILL.md": "# setup\n",
                "pstack/skills/poteto-help/SKILL.md": "# help\n",
                "pstack/skills/kept/SKILL.md": "# kept\n",
            }
        )

        self.assertSucceeded(self.sync(sha))

        self.assertFalse((self.target / "skills" / "setup-pstack").exists())
        self.assertFalse((self.target / "skills" / "poteto-help").exists())
        self.assertTrue((self.target / "skills" / "kept" / "SKILL.md").is_file())

    def test_commit_that_is_not_a_40_digit_sha_is_rejected(self) -> None:
        self.make_upstream()
        before = self.snapshot()

        proc = self.sync("HEAD")

        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(self.snapshot(), before)
