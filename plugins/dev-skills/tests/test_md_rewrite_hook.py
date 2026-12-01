"""PreToolUse hook(`guard_md_rewrite.py`)の単体テスト。

hook は `sys.exit` を呼ぶため、すべてサブプロセスで確かめる。止める入力と通す入力を対で書く。
Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

import helpers

GUARD = helpers.PLUGIN_ROOT / "hooks" / "guard_md_rewrite.py"

REPLACE_README = 'from pathlib import Path; p = Path("README.md"); p.write_text(p.read_text().replace("a", "b"))'
REPLACE_README_LINES = 'from pathlib import Path\np = Path("README.md")\np.write_text(p.read_text().replace("a", "b"))\n'
# hook が読み込む shell_words.Scanner を、コマンドをメッセージに持つ例外を投げる関数に差し替えてから、
# hook を __main__ として実行する(hook の main と例外処理をそのまま通す)
RAISE_IN_SCANNER = """
import runpy, sys
from pathlib import Path
guard = Path(sys.argv[1])
sys.path.insert(0, str(guard.parent))
import shell_words
class HookFault(Exception):
    pass
def scanner(command):
    raise HookFault(command)
shell_words.Scanner = scanner
runpy.run_path(str(guard), run_name="__main__")
"""
# 止めた行・error.type の行に出てはならないコマンドの中身
COMMAND_FRAGMENTS = ("s/a/b", "write_text", "README", "replace(", "guide.md", "日本語.md")


class GuardMdRewriteTest(helpers.TempDirTestCase):
    def run_hook(self, command: object, tool_name: str = "Bash") -> subprocess.CompletedProcess:
        payload = {"tool_name": tool_name, "tool_input": {"command": command}, "cwd": str(self.tmp)}
        return self.run_raw(json.dumps(payload))

    def run_raw(self, stdin: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(GUARD)],
            input=stdin,
            capture_output=True,
            encoding="utf-8",
            env={**os.environ, **(env or {})},
        )

    def run_ascii(self, command: str) -> subprocess.CompletedProcess:
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.tmp)}
        return self.run_raw(json.dumps(payload, ensure_ascii=False), env={"PYTHONIOENCODING": "ascii"})

    def assertOneLineWithoutCommand(self, stderr: str) -> None:
        self.assertEqual(stderr.rstrip("\n").count("\n"), 0, stderr)
        for fragment in COMMAND_FRAGMENTS:
            self.assertNotIn(fragment, stderr)

    def assertBlocked(self, proc: subprocess.CompletedProcess, tool: str) -> None:
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertTrue(proc.stderr.startswith(f"{tool} で .md を書き換えるコマンドを止めた。"), proc.stderr)
        self.assertIn("Edit", proc.stderr)
        self.assertIn("Write", proc.stderr)
        self.assertTrue(proc.stderr.rstrip("\n").endswith("。"), proc.stderr)
        self.assertOneLineWithoutCommand(proc.stderr)

    def assertPassed(self, proc: subprocess.CompletedProcess) -> None:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(proc.stderr, "")

    def assertUnchecked(self, proc: subprocess.CompletedProcess, kind: str) -> None:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn(f"error.type={kind}", proc.stderr)
        self.assertOneLineWithoutCommand(proc.stderr)

    # 止める(python)

    def test_python3_cでREADMEをread_text_replace_write_textすれば止める(self) -> None:
        self.assertBlocked(self.run_hook(f"python3 -c '{REPLACE_README}'"), "python")

    def test_python3_ハイフンのheredocで同じコードを流せば止める(self) -> None:
        self.assertBlocked(self.run_hook(f"python3 - <<'EOF'\n{REPLACE_README_LINES}EOF"), "python")

    def test_ハイフンの無いpython3のheredocでも止める(self) -> None:
        self.assertBlocked(self.run_hook(f"python3 <<'EOF'\n{REPLACE_README_LINES}EOF"), "python")

    def test_タブを外すheredocの字下げしたコードでも止める(self) -> None:
        body = "".join("\t" + line + "\n" for line in REPLACE_README_LINES.splitlines())
        self.assertBlocked(self.run_hook(f"python3 - <<-'EOF'\n{body}\tEOF"), "python")

    def test_here_stringで渡したコードでも止める(self) -> None:
        self.assertBlocked(self.run_hook(f"python3 <<< '{REPLACE_README}'"), "python")

    def test_with_openで書き込みモードで開けば止める(self) -> None:
        code = 'with open("docs/a.md", "w") as f:\n    f.write("x")\n'
        self.assertBlocked(self.run_hook(f"python3 - <<'EOF'\n{code}EOF"), "python")

    def test_globで集めたmdにwrite_textすれば止める(self) -> None:
        code = 'from pathlib import Path\nfor f in Path(".").glob("**/*.md"):\n    f.write_text(f.read_text().replace("a", "b"))\n'
        self.assertBlocked(self.run_hook(f"python3 <<'EOF'\n{code}EOF"), "python")

    def test_Pathの式に直接write_textすれば止める(self) -> None:
        code = 'from pathlib import Path; Path("README.md").write_text(Path("README.md").read_text().replace("a", "b"))'
        self.assertBlocked(self.run_hook(f"python3 -c '{code}'"), "python")

    def test_Pathのopenを追記のモードで開けば止める(self) -> None:
        code = 'from pathlib import Path; Path("NOTES.markdown").open("a").write("x")'
        self.assertBlocked(self.run_hook(f"python3 -c '{code}'"), "python")

    def test_前置きの後ろのpythonも止める(self) -> None:
        self.assertBlocked(self.run_hook(f"PYTHONUTF8=1 time python3.12 -c '{REPLACE_README}'"), "python")

    def test_タプルへの代入でmdを束縛した名前を書き込みで開けば止める(self) -> None:
        code = 'src, dst = "out.txt", "README.md"; open(dst, "w")'
        self.assertBlocked(self.run_hook(f"python3 -c '{code}'"), "python")

    # 止める(sed・perl)

    def test_GNUのsed_iでmdを書き換えれば止める(self) -> None:
        self.assertBlocked(self.run_hook("sed -i 's/a/b/' README.md"), "sed -i")

    def test_BSDのsed_i空文字でmdを書き換えれば止める(self) -> None:
        self.assertBlocked(self.run_hook("sed -i '' 's/a/b/' README.md"), "sed -i")

    def test_sed_iの接尾辞付きと結合形とin_placeを止める(self) -> None:
        for command in (
            "sed -i.bak 's/a/b/' README.md",
            "sed -Ei 's/a+/b/' README.md",
            "sed -ni 's/a/b/p' README.md",
            "sed --in-place 's/a/b/' README.md",
            "sed --in-place=.bak 's/a/b/' README.md",
            "sed -e 's/a/b/' -i README.md",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_cdの後のsed_iも止める(self) -> None:
        self.assertBlocked(self.run_hook("cd docs && sed -i 's/a/b/' guide.md"), "sed -i")

    def test_perl_iでmdを書き換えれば止める(self) -> None:
        for command in (
            "perl -pi -e 's/a/b/' README.md",
            "perl -i -pe 's/a/b/' README.md",
            "perl -0pi -e 's/a/b/' README.md",
            "perl -i.bak -pe 's/a/b/' README.md",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "perl -i")

    def test_置換の中のsed_iも止める(self) -> None:
        for command in (
            "echo \"$(sed -i 's/a/b/' README.md)\"",
            "echo `sed -i 's/a/b/' README.md`",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_gsed_iでmdを書き換えれば止める(self) -> None:
        for command in (
            "gsed -i 's/a/b/' README.md",
            "find . -name '*.md' | xargs gsed -i 's/a/b/'",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_find_execのsed_iを止める(self) -> None:
        for command in (
            "find . -name '*.md' -exec sed -i 's/a/b/' {} +",
            "find . -name '*.md' -exec sed -i 's/a/b/' {} \\;",
            "find . -name '*.md' -exec head -1 {} \\; -exec sed -i 's/a/b/' {} \\;",
            "find . -name '*.md' -exec echo {} + -exec sed -i 's/a/b/' {} +",
            "find . -name '*.md' -execdir sed -i 's/a/b/' {} +",
            "find . -name '*.md' -ok sed -i 's/a/b/' {} \\;",
            "find . -name '*.md' -okdir sed -i 's/a/b/' {} \\;",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_xargsのsed_iは上流の列挙するコマンドのmdで止める(self) -> None:
        for command in (
            "git ls-files '*.md' | xargs sed -i 's/a/b/'",
            "git ls-files ':/*.md' | xargs sed -i 's/a/b/'",
            "find . -name '*.md' | xargs -n 1 -P 4 sed -i 's/a/b/'",
            "find . -name '*.md' | xargs sed -i 's/a/b/'",
            "find . -name '*.md' | sort | xargs sed -i 's/a/b/'",
            "find . -name '*.md' | grep -v node_modules | xargs sed -i 's/a/b/'",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")
        self.assertBlocked(self.run_hook("ls docs/*.md | xargs perl -pi -e 's/a/b/'"), "perl -i")

    def test_xargsのsed_i自身の引数のmdで止める(self) -> None:
        self.assertBlocked(self.run_hook("echo foo | xargs -I{} sed -i 's/{}/bar/' README.md"), "sed -i")

    def test_除外と並べて列挙したmdは止める(self) -> None:
        for command in (
            "find . -not -name 'CHANGELOG.md' -name '*.md' -exec sed -i 's/a/b/' {} +",
            "git ls-files ':!docs/*.md' '*.md' | xargs sed -i 's/a/b/'",
            "find . -newer a.md -name '*.md' -exec sed -i 's/a/b/' {} +",
            "find . -path ./node_modules -prune -o -name '*.md' -print | xargs sed -i 's/a/b/'",
            "find . -type f ! -empty -name '*.md' | xargs sed -i 's/a/b/'",
            "git ls-files -o -x '*.pyc' '*.md' | xargs sed -i 's/a/b/'",
            "git ls-files ':(glob)**/*.md' | xargs sed -i 's/a/b/'",
            "ls -I '*.txt' docs/*.md | xargs sed -i 's/a/b/'",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_findの包含の述語の値のmdは止める(self) -> None:
        for command in (
            "find . -iname '*.MD' -print0 | xargs -0 sed -i 's/a/b/'",
            "find . -path './docs/*.md' -exec sed -i 's/a/b/' {} +",
            "find . -ipath './docs/*.md' | xargs sed -i 's/a/b/'",
            "find . -wholename './docs/*.md' | xargs sed -i 's/a/b/'",
            "find . -iwholename './docs/*.md' | xargs sed -i 's/a/b/'",
            "find . -regex '.*\\.md' | xargs sed -i 's/a/b/'",
            "find . -iregex '.*\\.md' -exec sed -i 's/a/b/' {} +",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_findの始点のmdは止める(self) -> None:
        for command in (
            "find README.md docs -type f | xargs sed -i 's/a/b/'",
            "find docs/guide.md -exec sed -i 's/a/b/' {} +",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_markdownの拡張子とglobと大文字の拡張子も止める(self) -> None:
        for command in (
            "sed -i 's/a/b/' NOTES.markdown",
            "sed -i 's/a/b/' docs/*.md",
            "sed -i 's/a/b/' CHANGELOG.MD",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.run_hook(command), "sed -i")

    def test_標準入出力の符号化が日本語を表せなくても日本語のパスのsed_iを止める(self) -> None:
        self.assertBlocked(self.run_ascii("sed -i 's/a/b/' docs/日本語.md"), "sed -i")

    def test_検査できないコマンドがあっても書き換えを見つければ止める(self) -> None:
        self.assertBlocked(self.run_hook("python3 -c 'p.write_text(' ; sed -i 's/a/b/' README.md"), "sed -i")

    # 通す

    def test_mdを読むだけのコマンドと別のファイルの書き換えは通す(self) -> None:
        for command in (
            "python3 skills/write-doc/scripts/lint.py README.md --json",
            "uv run skills/write-doc/scripts/lint.py README.md",
            "python3 fix.py README.md",
            "python3 -m json.tool README.md",
            "sed -n '1,20p' README.md",
            "sed 's/a/b/' README.md",
            "sed --quiet 's/a/b/p' README.md",
            "sed -e 's/i/j/' README.md",
            "grep 'sed -i' README.md",
            "perl -ne 'print' README.md",
            "sed -i 's/a/b/' hooks/x.py",
            "sed -i 's/x/README.md/' a.py",
            "find . -name '*.md' -exec grep -l x {} +",
            "git ls-files '*.md' | xargs wc -l",
        ):
            with self.subTest(command=command):
                self.assertPassed(self.run_hook(command))

    def test_find_execとxargsで読むだけのsed_perlとほかのコマンドの引数のsed_perlは通す(self) -> None:
        for command in (
            "find . -name '*.md' -exec sed -n '1p' {} \\; -print",
            "find . -name '*.md' -exec perl -ne 'print' {} \\; -print",
            "find . -name '*.md' -exec sed -n '1p' {} \\; -mtime -1",
            "find . -name '*.md' -exec sed -n 1p {} + -print",
            "find . -name '*.md' -exec grep -l sed -i {} +",
            "git ls-files '*.md' | xargs grep -n perl -i",
        ):
            with self.subTest(command=command):
                self.assertPassed(self.run_hook(command))

    def test_コミットメッセージのheredocの中のsed_iは通す(self) -> None:
        command = "git commit -m \"$(cat <<'EOF'\nfix: x\n\nsed -i README.md で直していた箇所を直す\nEOF\n)\""
        self.assertPassed(self.run_hook(command))

    def test_append_notesの文中のsed_iは通す(self) -> None:
        self.assertPassed(self.run_hook('backlog task edit 263 --append-notes "sed -i README.md で直した"'))

    def test_python以外へ渡したheredocの本文は通す(self) -> None:
        self.assertPassed(self.run_hook("cat <<'EOF' > notes.txt\nsed -i 's/a/b/' README.md\nEOF"))

    def test_スクリプトのファイルへ渡したheredocは通す(self) -> None:
        command = 'python3 hooks/x.py <<\'EOF\'\n{"command": "p.write_text(x) README.md"}\nEOF'
        self.assertPassed(self.run_hook(command))

    def test_mdを読んでjsonに書くpythonは通す(self) -> None:
        code = 'import json; d = open("README.md").read(); json.dump(d, open("out.json", "w"))'
        self.assertPassed(self.run_hook(f"python3 -c '{code}'"))
        lines = 'import json\nfrom pathlib import Path\nd = Path("README.md").read_text()\njson.dump(d, open("out.json", "w"))\nPath("out.txt").write_text(d)\n'
        self.assertPassed(self.run_hook(f"python3 - <<'EOF'\n{lines}EOF"))

    def test_タプルへの代入でmdを読んで別のファイルに書くpythonは通す(self) -> None:
        code = 'src, dst = "README.md", "out.txt"; open(dst, "w").write(open(src).read())'
        self.assertPassed(self.run_hook(f"python3 -c '{code}'"))

    def test_grepで選んだファイルへのxargsのsed_iはgrepのパターンのmdで止めない(self) -> None:
        for command in (
            "grep -rl 'README.md' src | xargs sed -i 's/x/y/'",
            "grep -rl \"docs/guide.md\" --include='*.py' . | xargs sed -i 's#docs/guide\\.md#docs/handbook.md#g'",
        ):
            with self.subTest(command=command):
                self.assertPassed(self.run_hook(command))

    def test_列挙から除いたmdと比較の基準のmdでは止めない(self) -> None:
        for command in (
            "find . -type f ! -name '*.md' -exec sed -i 's/a/b/' {} +",
            "find . -type f -not -name '*.md' | xargs sed -i 's/a/b/'",
            "find . -name '*.py' -not -path './docs/*.md' -exec perl -pi -e 's/a/b/' {} +",
            "find . -name '*.py' -newer README.md | xargs sed -i 's/a/b/'",
            "find . -name '*.py' -anewer README.md | xargs sed -i 's/a/b/'",
            "find . -name '*.py' -cnewer README.md | xargs sed -i 's/a/b/'",
            "find . -name '*.py' -samefile README.md | xargs sed -i 's/a/b/'",
            "git ls-files ':!*.md' | xargs sed -i 's/a/b/'",
            "git ls-files ':^*.md' | xargs sed -i 's/a/b/'",
            "git ls-files ':(exclude)*.md' | xargs sed -i 's/a/b/'",
            "find . -type f ! -empty ! -name '*.md' -exec sed -i 's/a/b/' {} +",
            "find . -type f ! -empty -not -name '*.md' | xargs sed -i 's/a/b/'",
            "find docs -name '*.md' -prune -o -type f -print | xargs sed -i 's/a/b/'",
            "find . -type f -newermm README.md -name '*.py' | xargs sed -i 's/a/b/'",
            "git ls-files ':(glob,exclude)**/*.md' | xargs sed -i 's/a/b/'",
            "git ls-files ':/!*.md' | xargs sed -i 's/a/b/'",
            "git ls-files -o -x '*.md' | xargs sed -i 's/a/b/'",
            "git ls-files -o --exclude '*.md' | xargs sed -i 's/a/b/'",
            "git ls-files -o -X ignore.md | xargs sed -i 's/a/b/'",
            "git ls-files -o --exclude-from ignore.md | xargs sed -i 's/a/b/'",
            "ls -I '*.md' | xargs sed -i 's/a/b/'",
            "ls --ignore '*.md' | xargs sed -i 's/a/b/'",
            "ls --hide '*.md' | xargs sed -i 's/a/b/'",
        ):
            with self.subTest(command=command):
                self.assertPassed(self.run_hook(command))

    def test_mdを読み取りのモードで開くpythonは通す(self) -> None:
        self.assertPassed(self.run_hook("python3 -c 'print(open(\"README.md\").read())'"))
        self.assertPassed(self.run_hook("python3 -c 'print(open(\"README.md\", \"r\").read())'"))

    def test_Bash以外のツールは通す(self) -> None:
        self.assertPassed(self.run_hook("sed -i 's/a/b/' README.md", tool_name="Write"))

    def test_構文が不正なJSONは通す(self) -> None:
        self.assertPassed(self.run_raw("{not json"))

    def test_commandが文字列でない入力は通す(self) -> None:
        self.assertPassed(self.run_hook(["sed", "-i", "s/a/b/", "README.md"]))

    # 検査できない入力を通す

    def test_引用符が閉じないコマンドは通してshell_unparsedを書く(self) -> None:
        self.assertUnchecked(self.run_hook("sed -i 's/a/b README.md"), "shell_unparsed")

    def test_構文が不正なpythonは通してpython_unparsedを書く(self) -> None:
        self.assertUnchecked(self.run_hook("python3 -c 'p.write_text('"), "python_unparsed")

    def test_hookの内部の例外は通して型名を書きメッセージを書かない(self) -> None:
        payload = {"tool_name": "Bash", "tool_input": {"command": "sed -i 's/a/b/' README.md"}, "cwd": str(self.tmp)}
        proc = subprocess.run(
            [sys.executable, "-c", RAISE_IN_SCANNER, str(GUARD)],
            input=json.dumps(payload),
            capture_output=True,
            encoding="utf-8",
        )
        self.assertUnchecked(proc, "HookFault")


class RegistrationTest(unittest.TestCase):
    def test_PreToolUseのBashにほかのhookと並べて登録する(self) -> None:
        hooks = json.loads((helpers.PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        entries = [entry for entry in hooks["PreToolUse"] if entry.get("matcher") == "Bash"]
        self.assertEqual(len(entries), 1, entries)
        commands = [hook["command"] for hook in entries[0]["hooks"]]
        self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard_md_rewrite.py"', commands)
        self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard_session_url.py"', commands)
        self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/merge_gate.py"', commands)


if __name__ == "__main__":
    unittest.main()
