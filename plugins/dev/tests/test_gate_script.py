"""ゲートのスクリプト(`scripts/gate.py`)の単体テスト。

prepare・codex・cleanup の段をサブプロセスで走らせる。Codex CLI は PATH の先頭に置いた偽の codex で置き換え、
ネットワークを使わない。prepare が作る /tmp/dev-gate.* と /tmp/dev-gate-codex.* はテストの後に削除する。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import helpers
from helpers import git

SCRIPT = helpers.PLUGIN_ROOT / "scripts" / "gate.py"
GATE_MD = helpers.PLUGIN_ROOT / "agents" / "gate.md"
FAKE_CODEX = """#!{python}
import json, os, sys, time
args = sys.argv[1:]
task = sys.stdin.read()
with open(os.environ["FAKE_CODEX_LOG"], "w", encoding="utf-8") as f:
    json.dump({{"argv": args, "task": task}}, f, ensure_ascii=False)
time.sleep(float(os.environ.get("FAKE_CODEX_SLEEP", "0")))
result = os.environ.get("FAKE_CODEX_RESULT", "指摘なし")
if result:
    open(args[args.index("-o") + 1], "w", encoding="utf-8").write(result)
print("codex のログ")
sys.exit(int(os.environ.get("FAKE_CODEX_CODE", "0")))
"""


class GateScriptCase(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "calc.py").write_text("x = 1\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "-b", "feature")
        (self.repo / "calc.py").write_text("x = 2\n", encoding="utf-8")
        git(self.repo, "commit", "-q", "-am", "change")
        self.head = git(self.repo, "rev-parse", "HEAD")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.codex_log = self.tmp / "codex-log.json"

    def fake_codex(self) -> None:
        codex = self.bin / "codex"
        codex.write_text(FAKE_CODEX.format(python=sys.executable), encoding="utf-8")
        codex.chmod(0o755)

    def env(self, **extra: str) -> dict[str, str]:
        env = helpers.git_isolated_env()
        git_dir = os.path.dirname(shutil.which("git"))
        path = [str(self.bin), git_dir, "/usr/bin", "/bin"]
        env["PATH"] = os.pathsep.join(d for d in path if not (Path(d) / "codex").exists() or d == str(self.bin))
        env["FAKE_CODEX_LOG"] = str(self.codex_log)
        env.update(extra)
        return env

    def run_script(self, *args: str, **extra: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=self.env(**extra),
                              timeout=60)

    def prepare(self) -> tuple[Path, Path, dict[str, str]]:
        proc = self.run_script("prepare", str(self.repo), "main")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = dict(line.split(": ", 1) for line in proc.stdout.splitlines() if ": " in line and not line.startswith("次"))
        work, codex = Path(out["W"]), Path(out["C"])
        self.addCleanup(shutil.rmtree, work, True)
        self.addCleanup(shutil.rmtree, codex, True)
        return work, codex, out

    def ready(self, work: Path) -> None:
        (work / "intent.md").write_text("x を 2 にする。\n上限は変えない。\n", encoding="utf-8")
        (work / "claude-findings.md").write_text("指摘なし\n", encoding="utf-8")


class PrepareTest(GateScriptCase):
    def test_headと基点と範囲と2つの写しを作って出力する(self) -> None:
        work, codex, out = self.prepare()
        self.assertEqual(out["head"], self.head)
        self.assertEqual(out["基点"], self.base)
        self.assertEqual(out["範囲"], f"{self.base}..{self.head}")
        self.assertTrue(str(work).startswith("/tmp/dev-gate.") and str(codex).startswith("/tmp/dev-gate-codex."))
        for copy in (work / "claude", codex / "repo"):
            self.assertEqual(git(copy, "rev-parse", "HEAD"), self.head)
            self.assertEqual((copy / "calc.py").read_text(), "x = 2\n")
        self.assertEqual(json.loads((work / "gate.json").read_text())["codex_dir"], str(codex))
        self.assertEqual(git(self.repo, "status", "--porcelain"), "", "対象の作業ツリーを変えない")
        self.assertEqual(len(git(self.repo, "worktree", "list").splitlines()), 1, "worktree を増やさない")

    def test_baseが無いか相対パスのリポジトリなら置き場所を作らずに止まる(self) -> None:
        before = set(Path("/tmp").glob("dev-gate*"))
        for args, expected in ((("prepare", str(self.repo), "origin/nothing"), "rev-parse"),
                               (("prepare", "repo", "main"), "絶対パス")):
            with self.subTest(args):
                proc = self.run_script(*args)
                self.assertEqual(proc.returncode, 1)
                self.assertIn(expected, proc.stderr)
        self.assertEqual(set(Path("/tmp").glob("dev-gate*")), before)

    def test_写しを作れなければ置き場所を消して止まる(self) -> None:
        before = set(Path("/tmp").glob("dev-gate*"))
        code = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); import gate\n"
                "def broken(repo, dest, head):\n    raise gate.Stop('clone に失敗した')\n"
                f"gate.clone = broken; sys.exit(gate.main(['prepare', {str(self.repo)!r}, 'main']))")
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env(), timeout=60)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("clone に失敗した", proc.stderr)
        self.assertEqual(set(Path("/tmp").glob("dev-gate*")), before)

    def test_使い方の誤りは2で終わる(self) -> None:
        self.assertEqual(self.run_script("prepare", str(self.repo)).returncode, 2)
        self.assertEqual(self.run_script("merge").returncode, 2)


class CodexStageTest(GateScriptCase):
    def test_指摘のファイルが無いか空ならCodexを起動せずに止まる(self) -> None:
        self.fake_codex()
        work, _, _ = self.prepare()
        (work / "intent.md").write_text("意図\n", encoding="utf-8")
        for content in (None, "  \n"):
            with self.subTest(content=content):
                if content is not None:
                    (work / "claude-findings.md").write_text(content, encoding="utf-8")
                proc = self.run_script("codex", str(work))
                self.assertEqual(proc.returncode, 1)
                self.assertIn("「指摘なし」と書く", proc.stderr)
        self.assertFalse(self.codex_log.exists())
        self.assertFalse((work / "codex-start.json").exists())

    def test_意図のファイルが無ければ止まる(self) -> None:
        work, _, _ = self.prepare()
        (work / "claude-findings.md").write_text("指摘なし\n", encoding="utf-8")
        proc = self.run_script("codex", str(work))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("intent.md", proc.stderr)

    def test_codexがPATHに無ければ席を省く点検の行を出力して記録する(self) -> None:
        work, _, _ = self.prepare()
        self.ready(work)
        proc = self.run_script("codex", str(work))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        line = "- 点検: Claude だけ(Codex CLI を使えなかった: PATH に無い)"
        self.assertEqual(proc.stdout.splitlines()[-1], line)
        self.assertEqual(json.loads((work / "codex-end.json").read_text())["line"], line)
        self.assertIn("sha256", json.loads((work / "codex-start.json").read_text()))

    def test_固定した引数と範囲と意図を埋めた課題でcodexを走らせる(self) -> None:
        self.fake_codex()
        work, codex, out = self.prepare()
        self.ready(work)
        (work / "claude-findings.md").write_text("1. `calc.py:1`: Claude の秘密の指摘\n", encoding="utf-8")
        proc = self.run_script("codex", str(work))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[-1], "- 点検: Claude と Codex CLI")
        log = json.loads(self.codex_log.read_text())
        self.assertEqual(log["argv"], [
            "exec", "--skip-git-repo-check", "-C", str(codex / "repo"), "-s", "workspace-write",
            "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "-o", str(work / "codex-result.md"), "-",
        ])
        self.assertIn(f"`git diff {out['範囲']}`", log["task"])
        self.assertIn("「x を 2 にする。 上限は変えない。」", log["task"])
        self.assertNotIn("秘密の指摘", log["task"], "Claude の席の指摘を課題に入れない")
        self.assertEqual((codex / "codex-task.md").read_text().strip(), log["task"].strip())
        self.assertEqual((work / "codex-result.md").read_text(), "指摘なし")

    def test_codexの失敗と空の結果を理由に写す(self) -> None:
        self.fake_codex()
        work, _, _ = self.prepare()
        self.ready(work)
        for extra, reason in (({"FAKE_CODEX_CODE": "3"}, "終了コード 3"), ({"FAKE_CODEX_RESULT": ""}, "結果が空")):
            with self.subTest(reason):
                (work / "codex-result.md").unlink(missing_ok=True)
                proc = self.run_script("codex", str(work), **extra)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout.splitlines()[-1], f"- 点検: Claude だけ(Codex CLI を使えなかった: {reason})")
                self.assertIn("codex のログ", proc.stdout, "失敗したときは codex exec の出力の末尾を見せる")

    def test_時間切れのcodexを打ち切って理由に写す(self) -> None:
        self.fake_codex()
        work, _, _ = self.prepare()
        self.ready(work)
        code = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); import gate; gate.CODEX_TIMEOUT = 1; "
                f"sys.exit(gate.main(['codex', {str(work)!r}]))")
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env=self.env(FAKE_CODEX_SLEEP="30"), timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[-1], "- 点検: Claude だけ(Codex CLI を使えなかった: 10 分で時間切れ)")

    def test_prepareの段の出力でないWを受け付けない(self) -> None:
        other = self.tmp / "dev-gate.x"
        other.mkdir()
        proc = self.run_script("codex", str(other))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("/tmp/dev-gate.", proc.stderr)


class CleanupTest(GateScriptCase):
    def test_写しだけを削除して証拠のファイルを残す(self) -> None:
        work, codex, _ = self.prepare()
        self.ready(work)
        (codex / "codex-task.md").write_text("課題", encoding="utf-8")
        proc = self.run_script("cleanup", str(work))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse((work / "claude").exists())
        self.assertFalse((codex / "repo").exists())
        for kept in (work / "claude-findings.md", work / "intent.md", work / "gate.json", codex / "codex-task.md"):
            self.assertTrue(kept.exists(), kept)
        self.assertEqual(self.run_script("cleanup", str(work)).returncode, 0, "2 回目も失敗しない")

    def test_prepareの段の出力でないWの中を削除しない(self) -> None:
        victim = self.tmp / "claude"
        victim.mkdir()
        proc = self.run_script("cleanup", str(self.tmp))
        self.assertEqual(proc.returncode, 1)
        self.assertTrue(victim.exists())


class TemplateTest(unittest.TestCase):
    def test_Codexの課題文はgate_mdの席の課題の文である(self) -> None:
        sys.path.insert(0, str(SCRIPT.parent))
        import gate

        quoted = [line[2:] for line in GATE_MD.read_text(encoding="utf-8").splitlines() if line.startswith("> ")]
        self.assertEqual(quoted, [gate.task_template()])
        self.assertIn(gate.RANGE_SLOT, quoted[0])
        self.assertIn(gate.INTENT_SLOT, quoted[0])

    def test_gate_mdは段ごとにスクリプトを指す(self) -> None:
        text = GATE_MD.read_text(encoding="utf-8")
        for stage in ("prepare", "codex", "cleanup"):
            self.assertIn(f'python3 "${{CLAUDE_PLUGIN_ROOT}}/scripts/gate.py" {stage} ', text)


if __name__ == "__main__":
    unittest.main()
