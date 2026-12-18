"""マーケットプレイスが登録する全プラグインの hooks・スキル・エージェントの特性テスト。

利用者が受け取る登録(hooks.jsonとスキルのfrontmatterのhooksの一覧・docとrespondとdevのスキルとエージェント・
標準と流行のプラグインの構成)を固定し、
README の「1. 提供するもの」の表を全プラグインのスキル・エージェント・hooks の実物と突き合わせる。
"""

from __future__ import annotations

import json
import re
import shlex
import tempfile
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


def skill_hook_commands(skill: Path) -> list[tuple[str, str, str, int]]:
    """スキルのfrontmatterの `hooks` の (event, matcher, command, timeout)。

    YAMLの読み手を使わず、`hooks:` の下の字下げした行からevent(2字下げの `<名前>:`)・`matcher:`・`command:`・
    `timeout:` を読む。timeoutの無いhookは0にする(登録の一覧の検査で落とす)。
    """
    text = skill.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return []
    front = text[4:].split("\n---\n", 1)[0].splitlines()
    if "hooks:" not in front:
        return []
    hooks: list[list] = []
    event = matcher = ""
    for line in front[front.index("hooks:") + 1:]:
        if line and not line.startswith(" "):
            break
        if m := re.fullmatch(r"  ([A-Za-z]+):", line):
            event, matcher = m.group(1), ""
        elif m := re.fullmatch(r"\s+(?:- )?matcher: (.+)", line):
            matcher = m.group(1).strip("'\"")
        elif m := re.fullmatch(r"\s+(?:- )?command: (.+)", line):
            hooks.append([event, matcher, m.group(1), 0])
        elif (m := re.fullmatch(r"\s+timeout: (\d+)", line)) and hooks:
            hooks[-1][3] = int(m.group(1))
    return [tuple(hook) for hook in hooks]


def hook_commands() -> list[tuple[Path, str, str, str, int]]:
    """(プラグインのroot, event, matcher, command, timeout) を全プラグインのhooks.jsonとスキルのfrontmatterから集める。"""
    commands = []
    for _, root in plugins():
        hooks_json = root / "hooks" / "hooks.json"
        if hooks_json.exists():
            for event, groups in json.loads(hooks_json.read_text(encoding="utf-8"))["hooks"].items():
                for group in groups:
                    for hook in group["hooks"]:
                        commands.append((root, event, group.get("matcher", ""), hook["command"], hook["timeout"]))
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        for skills_dir in manifest.get("skills", ["./skills"]):
            for skill in sorted((root / skills_dir).glob("*/SKILL.md")):
                commands += [(root, *hook) for hook in skill_hook_commands(skill)]
    return commands


def script_path(command: str) -> str:
    path = next((word for word in shlex.split(command) if PLUGIN_ROOT_VAR in word), None)
    assert path is not None, f"hook のコマンド {command!r} が {PLUGIN_ROOT_VAR} の下のスクリプトを指していない"
    return path


def plugin_components() -> tuple[set[tuple[str, str, str]], set[str]]:
    """(プラグイン, 種別, 名前) の集合と pstack のスキルの名前を、全プラグインのマニフェストと hooks.json から集める。"""
    components: set[tuple[str, str, str]] = set()
    pstack_skills: set[str] = set()
    for name, root in plugins():
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        for skills_dir in manifest.get("skills", ["./skills"]):
            for skill in (root / skills_dir).glob("*/SKILL.md"):
                components.add((name, "スキル", skill.parent.name))
                if "pstack" in Path(skills_dir).parts:
                    pstack_skills.add(skill.parent.name)
        for agent in manifest.get("agents", [path.relative_to(root).as_posix() for path in root.glob("agents/*.md")]):
            components.add((name, "サブエージェント", Path(agent).stem))
    names = {root: name for name, root in plugins()}
    for root, _, _, command, _ in hook_commands():
        components.add((names[root], "hook", Path(script_path(command)).name))
    return components, pstack_skills


def component_names(plugin: str, kind: str) -> list[str]:
    components, _ = plugin_components()
    return sorted(name for owner, k, name in components if owner == plugin and k == kind)


def readme_components() -> tuple[set[tuple[str, str, str]], int]:
    """README の「1. 提供するもの」の表から (プラグイン, 種別, 名前) の集合と、pstack の行のスキルの数を読む。"""
    readme = (helpers.REPO_ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("\n## 1. 提供するもの\n", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("|")][2:]
    components: set[tuple[str, str, str]] = set()
    pstack_count = 0
    for row in rows:
        component, plugin, kind, _ = (cell.strip() for cell in row.strip("|").split("|"))
        names = re.findall(r"`([^`]+)`", component)
        if kind.startswith("スキル・サブエージェント"):
            components |= {(plugin, "サブエージェント", name) for name in names}
            pstack_count = int(re.search(r"(\d+) ?スキル", component).group(1))
        elif kind.startswith("hook"):
            components |= {(plugin, "hook", Path(name).name) for name in names}
        elif kind.startswith("スキル"):
            components |= {(plugin, "スキル", name) for name in names}
        elif kind.startswith("サブエージェント"):
            components |= {(plugin, "サブエージェント", name) for name in names}
        else:
            raise AssertionError(f"README の表の種別 {kind!r} を読めない")
    return components, pstack_count


class MarketplaceTest(unittest.TestCase):
    def test_全プラグインのhooksの登録が決めた一覧と一致する(self) -> None:
        registered = sorted(
            (event, matcher, Path(script_path(command)).name, timeout)
            for _, event, matcher, command, timeout in hook_commands()
        )
        expected = sorted([
            ("SessionStart", "", "inject_respond.py", 10),
            ("SessionStart", "compact", "inject_reread_notes.py", 10),
            ("PreToolUse", "Bash", "guard_session_url.py", 10),
            ("PreToolUse", "Bash", "merge_gate.py", 40),
            ("PreToolUse", "Bash", "guard_bash.py", 30),
            ("PreToolUse", "Agent|SubagentHandback", "guard_gate.py", 40),
            ("PreToolUse", "*", "guard_dive_tools.py", 10),
            ("PostToolUse", "Bash|Skill|Read", "record_dive.py", 10),
            ("SubagentStart", "", "inject_kickoff.py", 10),
            ("SubagentStop", "^dev:gate$", "guard_gate.py", 40),
            ("Stop", "", "guard_dive_reply.py", 10),
            ("PostToolUse", "Write|Edit|MultiEdit", "inspect_write.py", 10),
            ("PostToolUse", "SubagentHandback", "merge_gate.py", 20),
            ("Stop", "", "guard_next_line.py", 10),
            ("Stop", "", "guard_reader_context.py", 10),
            ("Stop", "", "guard_response_form.py", 10),
            ("Stop", "", "check_adopted.py", 10),
            ("Stop", "", "check_adopted.py", 10),
            ("SubagentStop", "^dev:gate$", "merge_gate.py", 20),
            ("UserPromptExpansion", "^dev:dive$", "inject_dive_layers.py", 10),
        ])
        self.assertEqual(registered, expected)

    def test_devのagentsの列挙が手元とpstackのエージェントのファイルと一致する(self) -> None:
        (root,) = [root for name, root in plugins() if name == "dev"]
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        files = sorted(f"./{path.relative_to(root).as_posix()}" for path in [*root.glob("agents/*.md"), *root.glob("pstack/agents/*.md")])
        self.assertIn("./pstack/agents/poteto-agent.md", files)
        self.assertEqual(sorted(manifest.get("agents", [])), files)

    def test_devのskillsが手元とpstackのスキルのディレクトリを含む(self) -> None:
        (root,) = [root for name, root in plugins() if name == "dev"]
        manifest = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertIn("./skills", manifest.get("skills", []))
        self.assertIn("./pstack/skills", manifest.get("skills", []))

    def test_READMEの提供するものの表が全プラグインのスキルとエージェントとhooksと一致する(self) -> None:
        listed, pstack_count = readme_components()
        actual, pstack_skills = plugin_components()
        self.assertEqual(sorted(listed - actual), [], "README にあって実物に無い")
        unlisted = actual - listed
        self.assertEqual(sorted(c for c in unlisted if not (c[1] == "スキル" and c[2] in pstack_skills)), [], "実物にあって README に無い")
        self.assertEqual(len(unlisted), pstack_count, "README の pstack の行のスキルの数")

    def test_hookのコマンドが指すスクリプトがそのプラグインの中にある(self) -> None:
        commands = hook_commands()
        self.assertTrue(commands, "hooks の登録がある")
        for root, event, matcher, command, _ in commands:
            path = Path(script_path(command).replace(PLUGIN_ROOT_VAR, str(root))).resolve()
            with self.subTest(event=event, matcher=matcher, command=command):
                self.assertTrue(path.is_file(), f"{path} が無い")
                self.assertTrue(path.is_relative_to(root), f"{path} が {root} の外にある")

    def test_docのプラグインが文書の3スキルと1つのhookを持つ(self) -> None:
        self.assertEqual(component_names("doc", "スキル"), ["draw-diagram", "write", "write-page"])
        self.assertEqual(component_names("doc", "hook"), ["inspect_write.py"])

    def test_respondのプラグインがrespondのスキルと応答の4つのhookを持つ(self) -> None:
        self.assertEqual(component_names("respond", "スキル"), ["respond"])
        self.assertEqual(
            component_names("respond", "hook"),
            ["guard_next_line.py", "guard_reader_context.py", "guard_response_form.py", "inject_respond.py"],
        )

    def test_流行のプラグインは報告の検査のhookをスキルのfrontmatterにだけ自分の名前で登録する(self) -> None:
        roots = dict(plugins())
        for name in sorted(TRENDS):
            with self.subTest(plugin=name):
                self.assertFalse((roots[name] / "hooks" / "hooks.json").exists(), "全セッションで動く hooks.json を持たない")
                commands = [
                    (event, matcher, Path(script_path(command)).name, shlex.split(command)[-1])
                    for root, event, matcher, command, _ in hook_commands()
                    if root == roots[name]
                ]
                self.assertEqual(commands, [("Stop", "", "check_adopted.py", f"{name}:{name}")])

    def test_スキルのfrontmatterのhooksを読む(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "SKILL.md"
            skill.write_text(
                "---\nname: a\ndescription: b\nhooks:\n  PostToolUse:\n    - matcher: \"Write|Edit\"\n      hooks:\n"
                "        - type: command\n          command: python3 x.py\n          timeout: 5\n  Stop:\n    - hooks:\n"
                "        - type: command\n          command: python3 y.py\nother: c\n---\n# 本文\nhooks:\n",
                encoding="utf-8",
            )
            self.assertEqual(
                skill_hook_commands(skill), [("PostToolUse", "Write|Edit", "python3 x.py", 5), ("Stop", "", "python3 y.py", 0)]
            )
            skill.write_text("---\nname: a\n---\nhooks:\n  Stop:\n", encoding="utf-8")
            self.assertEqual(skill_hook_commands(skill), [])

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
                self.assertIn("## 3. 準拠と言うために確認すること", text.splitlines())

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
        layer = (roots["dev"] / "skills" / "standards" / "SKILL.md").read_text(encoding="utf-8")
        named = {match.group(1) for match in re.finditer(r"`(\w[\w-]*):\1`", layer)}
        self.assertEqual(named, set(STANDARDS) | TRENDS)

    def test_respondを注入するのはrespondのプラグインだけ(self) -> None:
        names = {root: name for name, root in plugins()}
        injecting = sorted(
            names[root]
            for root, event, _, command, _ in hook_commands()
            if event == "SessionStart" and Path(script_path(command)).name == "inject_respond.py"
        )
        self.assertEqual(injecting, ["respond"])


if __name__ == "__main__":
    unittest.main()
