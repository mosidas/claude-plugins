"""マーケットプレイスが登録する全プラグインの hooks・スキル・エージェントの特性テスト。

プラグインの分け方を変えても、利用者が受け取る登録の総和が変わらないことを固定する。
"""

from __future__ import annotations

import json
import re
import shlex
import unittest
from pathlib import Path

import helpers

PLUGIN_ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}"

STANDARDS = {
    "secure": ("OWASP ASVS 5.0",),
    "a11y": ("WCAG 2.2 AA",),
    "http-api": ("RFC 9110", "RFC 9457", "OpenAPI 3.1"),
    "observe": ("OpenTelemetry semantic conventions 1.45.0",),
}

TRENDS = {"design-ui", "tooling"}
TREND_HEADINGS = ["1. 主流を調べる手順", "2. 主流から外れるときの決まり"]


def plugins() -> list[tuple[str, Path]]:
    """(プラグインの name, root) をマーケットプレイスの登録から集める。"""
    marketplace = json.loads((helpers.REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    return [(plugin["name"], (helpers.REPO_ROOT / plugin["source"]).resolve()) for plugin in marketplace["plugins"]]


def hook_commands() -> list[tuple[Path, str, str, str, int]]:
    """(プラグインの root, event, matcher, command, timeout) を全プラグインから集める。"""
    commands = []
    for _, root in plugins():
        hooks_json = root / "hooks" / "hooks.json"
        if not hooks_json.exists():
            continue
        for event, groups in json.loads(hooks_json.read_text(encoding="utf-8"))["hooks"].items():
            for group in groups:
                for hook in group["hooks"]:
                    commands.append((root, event, group.get("matcher", ""), hook["command"], hook["timeout"]))
    return commands


def script_path(command: str) -> str:
    path = next((word for word in shlex.split(command) if PLUGIN_ROOT_VAR in word), None)
    assert path is not None, f"hook のコマンド {command!r} が {PLUGIN_ROOT_VAR} の下のスクリプトを指していない"
    return path


class MarketplaceTest(unittest.TestCase):
    def test_全プラグインのhooksの登録が分割の前と同じ(self) -> None:
        registered = sorted(
            (event, matcher, Path(script_path(command)).name, timeout)
            for _, event, matcher, command, timeout in hook_commands()
        )
        expected = sorted([
            ("SessionStart", "", "inject_respond.py", 10),
            ("SessionStart", "compact", "inject_reread_notes.py", 10),
            ("PreToolUse", "Bash", "guard_session_url.py", 10),
            ("PreToolUse", "Bash", "guard_md_rewrite.py", 10),
            ("PreToolUse", "Bash", "merge_gate.py", 40),
            ("PreToolUse", "Agent", "planner_gate.py", 10),
            ("PreToolUse", "AskUserQuestion", "guard_ask_one_question.py", 10),
            ("PostToolUse", "Write|Edit|MultiEdit|NotebookEdit", "inspect_write.py", 150),
            ("PostToolUse", "SubagentHandback", "merge_gate.py", 20),
            ("Stop", "", "inspect_stop.py", 150),
            ("Stop", "", "guard_next_line.py", 10),
            ("Stop", "", "guard_reader_context.py", 10),
            ("SubagentStart", "^dev-skills:planner$", "planner_gate.py", 10),
            ("SubagentStop", "^dev-skills:gate$", "merge_gate.py", 20),
            ("SubagentStop", "^dev-skills:gate-reviewer$", "merge_gate.py", 20),
            ("UserPromptExpansion", "^dev-skills:dive$", "inject_dive_layers.py", 10),
        ])
        self.assertEqual(registered, expected)

    def test_全プラグインのスキルとエージェントが分割の前と同じ(self) -> None:
        skills = sorted(path.parent.name for _, root in plugins() for path in root.glob("skills/*/SKILL.md"))
        agents = sorted(f"{name}:{path.stem}" for name, root in plugins() for path in root.glob("agents/*.md"))
        self.assertEqual(skills, [
            "a11y", "build", "design-ui", "develop", "domain", "draw-diagram", "explain", "http-api", "interview",
            "observe", "ponytail", "recover", "respond", "retro", "secure",
            "specify", "standards", "tooling", "track", "verify", "write-doc", "write-message", "write-page", "write-slide",
        ])
        self.assertEqual(agents, [
            "dev-skills:gate", "dev-skills:gate-reviewer", "dev-skills:implementer", "dev-skills:planner",
            "dev-skills:reviewer",
        ])

    def test_dev_skillsのagentsの列挙が手元とpstackのエージェントのファイルと一致する(self) -> None:
        (root,) = [root for name, root in plugins() if name == "dev-skills"]
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        files = sorted(f"./{path.relative_to(root).as_posix()}" for path in [*root.glob("agents/*.md"), *root.glob("pstack/agents/*.md")])
        self.assertIn("./pstack/agents/poteto-agent.md", files)
        self.assertEqual(sorted(manifest.get("agents", [])), files)

    def test_dev_skillsのskillsが手元とpstackのスキルのディレクトリを含む(self) -> None:
        (root,) = [root for name, root in plugins() if name == "dev-skills"]
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertIn("./skills", manifest.get("skills", []))
        self.assertIn("./pstack/skills", manifest.get("skills", []))

    def test_hookのコマンドが指すスクリプトがそのプラグインの中にある(self) -> None:
        commands = hook_commands()
        self.assertTrue(commands, "hooks の登録がある")
        for root, event, matcher, command, _ in commands:
            path = Path(script_path(command).replace(PLUGIN_ROOT_VAR, str(root))).resolve()
            with self.subTest(event=event, matcher=matcher, command=command):
                self.assertTrue(path.is_file(), f"{path} が無い")
                self.assertTrue(path.is_relative_to(root), f"{path} が {root} の外にある")

    def test_docのプラグインが文書の6スキルと7つのhookを持つ(self) -> None:
        (root,) = [root for name, root in plugins() if name == "doc"]
        skills = sorted(path.parent.name for path in root.glob("skills/*/SKILL.md"))
        scripts = sorted(Path(script_path(command)).name for hook_root, _, _, command, _ in hook_commands() if hook_root == root)
        self.assertEqual(skills, ["draw-diagram", "respond", "write-doc", "write-message", "write-page", "write-slide"])
        self.assertEqual(scripts, [
            "guard_ask_one_question.py", "guard_md_rewrite.py", "guard_next_line.py", "guard_reader_context.py",
            "inject_respond.py", "inspect_stop.py", "inspect_write.py",
        ])

    def test_標準のプラグインが同名のスキルを1つだけ持ち準拠する標準の名前と版数を名指す(self) -> None:
        roots = dict(plugins())
        for name, standards in STANDARDS.items():
            with self.subTest(plugin=name):
                self.assertIn(name, roots, "マーケットプレイスに登録されている")
                skills = sorted(path.parent.name for path in roots[name].glob("skills/*/SKILL.md"))
                self.assertEqual(skills, [name])
                text = (roots[name] / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
                for standard in standards:
                    self.assertIn(standard, text)
                self.assertIn("## 3. 準拠と言うために確かめること", text.splitlines())

    def test_流行のプラグインが同名のスキルを1つだけ持ちSKILL_mdの2節だけで構成される(self) -> None:
        roots = dict(plugins())
        for name in sorted(TRENDS):
            with self.subTest(plugin=name):
                self.assertIn(name, roots, "マーケットプレイスに登録されている")
                skills = sorted(path.parent.name for path in roots[name].glob("skills/*/SKILL.md"))
                self.assertEqual(skills, [name])
                skill_dir = roots[name] / "skills" / name
                self.assertEqual(sorted(path.name for path in skill_dir.iterdir()), ["SKILL.md"])
                lines = (skill_dir / "SKILL.md").read_text(encoding="utf-8").splitlines()
                headings = [line.removeprefix("## ") for line in lines if line.startswith("## ")]
                self.assertEqual(headings, TREND_HEADINGS)

    def test_標準と流行の層が名指すスキルが標準と流行のプラグインと一致する(self) -> None:
        roots = dict(plugins())
        layer = (roots["dev-skills"] / "skills" / "standards" / "SKILL.md").read_text(encoding="utf-8")
        named = {match.group(1) for match in re.finditer(r"`(\w[\w-]*):\1`", layer)}
        self.assertEqual(named, set(STANDARDS) | TRENDS)

    def test_respondを注入するのはdocのプラグインだけ(self) -> None:
        names = {root: name for name, root in plugins()}
        injecting = sorted(
            names[root]
            for root, event, _, command, _ in hook_commands()
            if event == "SessionStart" and Path(script_path(command)).name == "inject_respond.py"
        )
        self.assertEqual(injecting, ["doc"])


if __name__ == "__main__":
    unittest.main()
