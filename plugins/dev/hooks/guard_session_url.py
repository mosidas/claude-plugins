#!/usr/bin/env python3
"""コミットメッセージと PR 本文へのセッション URL の混入を実行前に止める PreToolUse hook(Bash)。

`git commit`・`gh pr create`・`gh pr edit` を含む Bash のコマンドについて、コマンド文字列
(heredoc・`-m`・`--body` を含む)と、`-F`・`--file`・`--body-file` で渡した本文ファイルに
`claude.ai/code/session_` の URL か `Claude-Session:` の行があれば、実行させずに止める。
`Co-Authored-By` と `Generated with` の行は止めない。

本文ファイルのパスの変数は、同じコマンドでオプションより前に直書きの値を代入したもの(`S=/tmp/x`)を
先に、環境変数を後に展開する。実行前に読めない本文ファイルは、同じコマンドでオプションより前に
`cat > パス <<'EOF'` か `cat <<'EOF' > パス` で書いたものに限り通す。その本文はコマンド文字列にあり、
コマンドの検査が読み終えているためである。

入出力の契約:
  標準入力  PreToolUse の JSON(`tool_name`・`tool_input.command`・`cwd` を読む)。環境の符号化
            (`PYTHONIOENCODING`・ロケール)に依らず UTF-8 のバイト列として読み、UTF-8 の JSON
            として読めない入力は通す
  exit 0    対象外のコマンド、または検出なし(何も出力しない)
  exit 2    検出あり、本文ファイルが読めない、または検査が失敗した。標準エラーに UTF-8 で 1 行を
            書き、その行がエージェントへ返る(ツールは実行されない)

対象のコマンドと判定したあとは、検査できないときも止める(fail-closed)。検査の失敗を素通しすると、
混入を防ぐ hook が黙って無効になるためである。
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

# shortcut: --amend --no-edit と -C <commit> で再利用するメッセージは検査しない, 再利用での混入が起きたら元のコミットのメッセージを読む
COMMIT_RE = re.compile(r"\bgit(?:\s+-[Cc]\s+(?:\"[^\"]*\"|'[^']*'|\S+)|\s+--[\w-]+(?:=\S+)?)*\s+commit\b")
PR_RE = re.compile(r"\bgh\s+pr\s+(?:create|edit)\b")
FORBIDDEN_RE = re.compile(r"claude\.ai/code/session_|claude-session\s*:", re.I)
# 引用符の区間を先に読み飛ばし、`-m '... -F ...'` のような文字列の中をオプションと見なさない。
# shortcut: 短いオプションの結合形(-aF・-Fpath)は読まない, 取りこぼしが起きたら引数を shlex で分解する
FILE_RE = re.compile(
    r"\"[^\"]*\"|'[^']*'|(?:^|\s)(?:-F|--file|--body-file)(?:=|\s+)(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|)]+)"
)
# 単純コマンドの先頭で、値を直書きで代入した変数(`S=/tmp/x`)。展開を含む値(`$(mktemp)`)は解決できないので読まない
ASSIGN_RE = re.compile(
    r"(?:^|[;&|(\n])[ \t]*(?:export[ \t]+)?([A-Za-z_]\w*)=('[^'\n]*'|\"[^\"$`\\\n]*\"|[^\s;&|()<>$`'\"\\]+)(?=[\s;&|)]|$)"
)
VAR_RE = re.compile(r"\$\{(\w+)\}|\$(\w+)")
# 作業の場所を変える語。相対パスの本文ファイルは、書いた場所と読む場所が違いうる
MOVE_RE = re.compile(r"\b(?:cd|pushd|popd)\b|\s-C\s")
# 本文ファイルを書くヒアドキュメント。`cat > パス <<区切り` と `cat <<区切り > パス` の 2 つの順を読む
TARGET = r"(?P<target>\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|()<>]+)"
DELIMITER = r"<<(?P<dash>-?)[ \t]*(?P<quote>['\"]?)(?P<delimiter>\w+)(?P=quote)"
HEREDOC_RES = (
    re.compile(rf"\bcat[ \t]+(?P<op>>>|>\|?)[ \t]*{TARGET}[ \t]+{DELIMITER}[^\n]*\n"),
    re.compile(rf"\bcat[ \t]+{DELIMITER}[ \t]*(?P<op>>>|>\|?)[ \t]*{TARGET}[^\n]*\n"),
)

DETECTED = (
    "コミットメッセージ・PR 本文から Claude-Session の行と claude.ai/code/session_ の URL を消して"
    "実行し直す(検出箇所: {where})。"
)
UNREADABLE = (
    "本文ファイル {path} を読めないため止めた。ファイルを先に作るか、同じコマンドで `cat > パス <<'EOF'` で書き、"
    "同じパスを渡して実行し直す。"
)
FAILED = "セッション URL の検査が失敗したため止めた({name})。"


def unquote(word: str) -> str:
    return word[1:-1] if word[:1] in "\"'" else word


def body_files(command: str, cwd: str) -> list[tuple[str, int, bool, Path]]:
    """`-F`・`--file`・`--body-file` で渡した本文ファイルの (書かれたままのパス, オプションの位置, 相対パスか, パス) を返す。

    `-` は標準入力なので除く。パスの変数は、オプションより前で直書きの値を代入したものを先に、環境変数を後に展開する。
    """
    # 対象のコマンドより前の `-F`(`grep -F 'git commit'` など)は別のコマンドのオプションなので読まない。
    start = min(m.start() for m in (COMMIT_RE.search(command), PR_RE.search(command)) if m)
    files = []
    for match in FILE_RE.finditer(command):
        raw = match.group(1)
        if not raw or match.start() < start:
            continue
        raw = unquote(raw)
        if raw == "-":
            continue
        values = {m.group(1): unquote(m.group(2)) for m in ASSIGN_RE.finditer(command, 0, match.start())}
        text = VAR_RE.sub(lambda m: values.get(m.group(1) or m.group(2), m.group(0)), raw)
        path = Path(os.path.expanduser(os.path.expandvars(text)))
        files.append((raw, match.start(), not path.is_absolute(), path if path.is_absolute() else Path(cwd) / path))
    return files


def written_by_heredoc(command: str, raw: str, before: int, relative: bool) -> bool:
    """位置 before より前で、ヒアドキュメントが本文ファイル raw の中身の全部を書いたかを返す。

    ヒアドキュメントの本文はコマンド文字列にあり、コマンドの検査が読み終えている。次のときは本文がファイルの
    中身の全部と言えないので False を返す: 追記(`>>`)、区切りの語を引用符で囲まず本文に展開(`$`・`` ` ``・`\\`)
    がある、書いた後から before までに同じパスがまた現れる(別の処理が書き換えうる)、相対パスで、書いてから
    before までに `cd`・`pushd`・`popd`・`-C` がある(書いた場所と読む場所が違いうる)。
    """
    for pattern in HEREDOC_RES:
        for match in pattern.finditer(command, 0, before):
            if match.group("op") == ">>" or unquote(match.group("target")) != raw:
                continue
            end = heredoc_end(command, match.end(), match.group("delimiter"), bool(match.group("dash")))
            if end is None or end > before or raw in command[end:before]:
                continue
            if relative and MOVE_RE.search(command, match.start(), before):
                continue
            if not match.group("quote") and re.search(r"[$`\\]", command[match.end() : end]):
                continue
            return True
    return False


def heredoc_end(command: str, start: int, delimiter: str, strip_tabs: bool) -> int | None:
    """位置 start から始まるヒアドキュメントの、区切りの行の次の位置を返す。区切りの行が無ければ None。"""
    pos = start
    while pos < len(command):
        end = command.find("\n", pos)
        end = len(command) if end < 0 else end
        line = command[pos:end]
        if (line.lstrip("\t") if strip_tabs else line) == delimiter:
            return end
        pos = end + 1
    return None


def find_violation(command: str, cwd: str) -> str | None:
    """止める理由を返す。混入が無ければ None。"""
    if FORBIDDEN_RE.search(command):
        return DETECTED.format(where="コマンド")
    for raw, at, relative, path in body_files(command, cwd):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            if written_by_heredoc(command, raw, at, relative):
                continue
            return UNREADABLE.format(path=path)
        if FORBIDDEN_RE.search(text):
            return DETECTED.format(where=path)
    return None


def main() -> int:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") != "Bash":
        return 0
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return 0
    if not (COMMIT_RE.search(command) or PR_RE.search(command)):
        return 0
    cwd = payload.get("cwd")
    try:
        reason = find_violation(command, cwd if isinstance(cwd, str) else os.getcwd())
    except Exception as exc:  # noqa: BLE001  対象のコマンドは検査できなければ止める(fail-closed)
        reason = FAILED.format(name=type(exc).__name__)
    if reason is None:
        return 0
    sys.stderr.buffer.write((reason + "\n").encode("utf-8", "backslashreplace"))
    sys.stderr.buffer.flush()
    return 2


if __name__ == "__main__":
    try:
        code = main()
    except Exception:  # noqa: BLE001  対象と判定する前の不具合で Bash を止めない
        code = 0
    sys.exit(code)
