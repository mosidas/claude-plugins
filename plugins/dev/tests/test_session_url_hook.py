"""PreToolUse hook(`guard_session_url.py`)の単体テスト。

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

GUARD = helpers.PLUGIN_ROOT / "hooks" / "guard_session_url.py"

SESSION_ID = "session_01TESTabcdef"
URL = f"https://claude.ai/code/{SESSION_ID}"
COAUTHOR = "Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>"


class HookTestCase(helpers.TempDirTestCase):
    """hook をサブプロセスで走らせ、止めたか通したかを確かめる基底。"""

    def run_hook(self, command: str, tool_name: str = "Bash") -> subprocess.CompletedProcess:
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

    def assertBlocked(self, proc: subprocess.CompletedProcess, needle: str = "消して") -> None:
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn(needle, proc.stderr)
        self.assertEqual(proc.stderr.rstrip("\n").count("\n"), 0, proc.stderr)
        self.assertTrue(proc.stderr.rstrip("\n").endswith("。"), proc.stderr)
        self.assertNotIn(SESSION_ID, proc.stderr)

    def assertPassed(self, proc: subprocess.CompletedProcess) -> None:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(proc.stderr, "")


class GuardSessionUrlTest(HookTestCase):
    # 止める

    def test_heredocのコミットメッセージにClaude_Sessionの行とURLがあれば止める(self) -> None:
        command = (
            "git commit -m \"$(cat <<'EOF'\nfeat: x\n\n本文\n\n"
            f"{COAUTHOR}\nClaude-Session: {URL}\nEOF\n)\""
        )
        self.assertBlocked(self.run_hook(command))

    def test_git_Cのコミットメッセージにあれば止める(self) -> None:
        self.assertBlocked(self.run_hook(f'git -C /x commit -m "feat: x {URL}"'))

    def test_URLが無くてもClaude_Sessionの行を大文字小文字を問わず止める(self) -> None:
        self.assertBlocked(self.run_hook('git commit -m "feat: x" -m "claude-session: x"'))

    def test_Fで渡した本文ファイルにあれば止める(self) -> None:
        self.write("msg.txt", f"feat: x\n\nClaude-Session: {URL}\n")
        proc = self.run_hook("git commit -F msg.txt")
        self.assertBlocked(proc)
        self.assertIn("msg.txt", proc.stderr)

    def test_file等号で渡した本文ファイルにあれば止める(self) -> None:
        path = self.write("msg.txt", f"feat: x\n\n{URL}\n")
        self.assertBlocked(self.run_hook(f"git commit --file={path}"))

    def test_空白を含むパスのbody_fileにあれば止める(self) -> None:
        self.write("dir with space/b.md", f"本文\n\n{URL}\n")
        self.assertBlocked(self.run_hook('gh pr create --title t --body-file "dir with space/b.md"'))

    def test_gh_pr_createの本文にあれば止める(self) -> None:
        self.assertBlocked(self.run_hook(f'gh pr create --title t --body "本文\n\n{URL}"'))

    def test_gh_pr_editの本文ファイルにあれば止める(self) -> None:
        path = self.write("body.md", f"本文\n\n{URL}\n")
        self.assertBlocked(self.run_hook(f"gh pr edit 28 --body-file {path}"))

    def test_本文ファイルが読めなければ止める(self) -> None:
        self.assertBlocked(self.run_hook("git commit -F missing.txt"), needle="読めない")

    def test_標準入力の符号化が日本語を表せなくてもUTF8の日本語のコミットメッセージにあるURLを止める(self) -> None:
        self.assertBlocked(self.run_ascii(f'git commit -m "修正: 日本語の本文 {URL}"'))

    def test_標準エラーの符号化が日本語を表せなくても理由をUTF8で書く(self) -> None:
        self.assertBlocked(self.run_ascii(f'git commit -m "fix: x {URL}"'))

    # 通す

    def test_Co_Authored_Byだけのコミットは通す(self) -> None:
        self.assertPassed(self.run_hook(f'git commit -m "feat: x" -m "{COAUTHOR}"'))

    def test_heredocでCo_Authored_Byだけを付けたコミットは通す(self) -> None:
        command = f"git commit -q -m \"$(cat <<'EOF'\nfeat: x\n\n{COAUTHOR}\nEOF\n)\""
        self.assertPassed(self.run_hook(command))

    def test_メッセージ中のオプション名は本文ファイルと見なさず通す(self) -> None:
        self.assertPassed(self.run_hook("git commit -m 'docs: --body-file の説明'"))

    def test_grep_Fによる検索は通す(self) -> None:
        self.assertPassed(self.run_hook("grep -F 'git commit' README.md"))

    def test_Generated_withを付けたgh_pr_createは通す(self) -> None:
        body = "本文\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"
        self.assertPassed(self.run_hook(f'gh pr create --title t --body "{body}"'))

    def test_git_logのgrepは通す(self) -> None:
        self.assertPassed(self.run_hook("git log --grep 'claude.ai/code/session_'"))

    def test_grepによる検索は通す(self) -> None:
        self.assertPassed(self.run_hook('grep -rn "claude.ai/code/session_" .'))

    def test_対象外のコマンドは通す(self) -> None:
        self.assertPassed(self.run_hook("python3 -m unittest discover -s tests -t tests"))

    def test_amend_no_editは通す(self) -> None:
        self.assertPassed(self.run_hook("git commit --amend --no-edit"))

    def test_メッセージ無しのgit_commitは通す(self) -> None:
        self.assertPassed(self.run_hook("git commit"))

    def test_標準入力から読むFは通す(self) -> None:
        self.assertPassed(self.run_hook("git commit -F -"))

    def test_標準入力の符号化が日本語を表せなくてもURLの無い日本語のコミットは通す(self) -> None:
        self.assertPassed(self.run_ascii('git commit -m "修正: 日本語の本文"'))

    def test_Bash以外のツールは通す(self) -> None:
        self.assertPassed(self.run_hook(f'git commit -m "{URL}"', tool_name="Write"))

    def test_構文が不正なJSONは通す(self) -> None:
        self.assertPassed(self.run_raw("{not json"))


class BodyFileWrittenInCommandTest(HookTestCase):
    """本文ファイルを同じコマンドで作るか、同じコマンドで代入した変数で指す場合。

    ヒアドキュメントの本文はコマンド文字列にあるので、コマンドの検査が中身を検査済みである。
    実行前に読めないファイルは、ヒアドキュメントの本文がファイルの中身の全部だと言えるときだけ通す。
    """

    MSG = f"feat: x\n\n{COAUTHOR}\n"

    # 通す

    def test_mktempの変数の下にヒアドキュメントで作った本文をFで渡すコミットは通す(self) -> None:
        command = f"S=$(mktemp -d /tmp/msg.XXXX) && cat > $S/m1 <<'EOF'\n{self.MSG}EOF\ngit commit -q -F $S/m1"
        self.assertPassed(self.run_hook(command))

    def test_コマンド置換の中のcommit_treeに渡す本文も通す(self) -> None:
        command = (
            f"S=$(mktemp -d /tmp/msg.XXXX) && cat > $S/m1 <<'EOF'\n{self.MSG}EOF\n"
            'C1=$(git commit-tree "HEAD~1^{tree}" -p 41260af0 -F $S/m1) && echo $C1'
        )
        self.assertPassed(self.run_hook(command))

    def test_リダイレクトを後に書き引用符で囲んだパスも通す(self) -> None:
        command = f"cat <<'EOF' > \"$S/m 1\"\n{self.MSG}EOF\ngit commit -F \"$S/m 1\""
        self.assertPassed(self.run_hook(command))

    def test_タブを外すヒアドキュメントも通す(self) -> None:
        body = "".join(f"\t{line}\n" for line in self.MSG.splitlines())
        self.assertPassed(self.run_hook(f"cat > $S/m <<-'EOF'\n{body}\tEOF\ngit commit -F $S/m"))

    def test_gh_pr_createのbody_fileも通す(self) -> None:
        command = f"cat > $S/b.md <<'EOF'\n本文\nEOF\ngh pr create --title t --body-file $S/b.md"
        self.assertPassed(self.run_hook(command))

    def test_展開する区切りでも本文に展開が無ければ通す(self) -> None:
        self.assertPassed(self.run_hook(f"cat > $S/m <<EOF\n{self.MSG}EOF\ngit commit -F $S/m"))

    def test_まだ無い絶対パスへヒアドキュメントで書いた本文も通す(self) -> None:
        path = self.tmp / "new.txt"
        self.assertPassed(self.run_hook(f"cat > {path} <<'EOF'\n{self.MSG}EOF\ngit commit -F {path}"))

    def test_同じコマンドで直書きの値を代入した変数で指す既存の本文ファイルは通す(self) -> None:
        self.write("ll.msg", self.MSG)
        command = f"S={self.tmp}; export GIT_TERMINAL_PROMPT=0\ncd $S && git commit -q -F $S/ll.msg"
        self.assertPassed(self.run_hook(command))

    # 止める

    def test_ヒアドキュメントの本文にURLがあれば止める(self) -> None:
        command = f"cat > $S/m <<'EOF'\nfeat: x\n\nClaude-Session: {URL}\nEOF\ngit commit -F $S/m"
        self.assertBlocked(self.run_hook(command))

    def test_同じコマンドで代入した変数で指す本文ファイルにURLがあれば止める(self) -> None:
        self.write("ll.msg", f"feat: x\n\n{URL}\n")
        self.assertBlocked(self.run_hook(f"S={self.tmp}; git commit -F $S/ll.msg"))

    def test_別のパスへ書いたヒアドキュメントでは止める(self) -> None:
        command = f"cat > $S/m1 <<'EOF'\n{self.MSG}EOF\ngit commit -F $S/m2"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_コミットの後に書くヒアドキュメントでは止める(self) -> None:
        command = f"git commit -F $S/m && cat > $S/m <<'EOF'\n{self.MSG}EOF\n"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_展開する区切りで本文にコマンド置換があれば止める(self) -> None:
        command = f"cat > $S/m <<EOF\nfeat: x\n\n$(cat note.txt)\nEOF\ngit commit -F $S/m"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_展開する区切りで本文に変数があれば止める(self) -> None:
        command = f"cat > $S/m <<EOF\nfeat: x\n\n$TRAILER\nEOF\ngit commit -F $S/m"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_ヒアドキュメント以外で作った本文ファイルは止める(self) -> None:
        command = 'printf "%s" "$MSG" > $S/m\ngit commit -F $S/m'
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_書いた後に別の処理が足す本文ファイルは止める(self) -> None:
        command = f"cat > $S/m <<'EOF'\n{self.MSG}EOF\necho \"$X\" >> $S/m\ngit commit -F $S/m"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_ヒアドキュメントの本文の中のFは書いた本文と見なさず止める(self) -> None:
        command = "cat > $S/m <<'EOF'\n手順: git commit -F $S/m\nEOF\n"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_書いた後にcdしてから相対パスで渡す本文ファイルは止める(self) -> None:
        self.write("sub/msg.txt", f"feat: x\n\n{URL}\n")
        command = f"cat > msg.txt <<'EOF'\n{self.MSG}EOF\ncd sub && git commit -F msg.txt"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_書いた後にgit_Cで別の場所から相対パスで渡す本文ファイルは止める(self) -> None:
        self.write("sub/msg.txt", f"feat: x\n\n{URL}\n")
        command = f"cat > msg.txt <<'EOF'\n{self.MSG}EOF\ngit -C sub commit -F msg.txt"
        self.assertBlocked(self.run_hook(command), needle="読めない")

    def test_相対パスでも場所を変えずに渡すヒアドキュメントの本文は通す(self) -> None:
        self.assertPassed(self.run_hook(f"cat > msg.txt <<'EOF'\n{self.MSG}EOF\ngit commit -F msg.txt"))

    def test_追記のヒアドキュメントは止める(self) -> None:
        command = f"cat >> $S/m <<'EOF'\n{self.MSG}EOF\ngit commit -F $S/m"
        self.assertBlocked(self.run_hook(command), needle="読めない")


if __name__ == "__main__":
    unittest.main()
