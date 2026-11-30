#!/usr/bin/env python3
"""`.md` を Bash のコマンドで書き換える操作を実行前に止める PreToolUse hook(Bash)。

`sed -i`・`perl -i`(`find -exec`・`xargs` の後ろを含む)と、`python -c` の引数か標準入力(ヒアドキュメント・
here-string)で渡した python のコードが `.md`・`.markdown` を書き換えるとき、実行させずに止めて Edit か Write で
直すよう返す。write-doc の検査(inspect_write.py)は Edit と Write の書き込みにだけ掛かるためである。
シェルは shell_words で単純コマンドの語に読み、python のコードは ast で読む(実行しない)。python 以外へ渡した
ヒアドキュメントの本文と引用符の中の字面(コミットメッセージなど)はコマンドとして読まない。

入出力の契約:
  標準入力  PreToolUse の JSON(`tool_name`・`tool_input.command` を読む)。環境の符号化に依らず UTF-8 の
            バイト列として読み、UTF-8 の JSON として読めない入力は何も書かずに通す
  exit 0    対象外のコマンド、または検出なし(何も出力しない)。検査できないときは標準エラーに
            `error.type=<種類>` を含む 1 行を UTF-8 で書いて通す
  exit 2    検出あり。標準エラーに UTF-8 で 1 行を書き、その行がエージェントへ返る(ツールは実行されない)
  標準エラーの行にコマンドの中身を書かない。

検査できない入力(閉じない引用符・構文エラーの python・hook の不具合)は通す(fail-open)。この hook は直し方の
誘導であって安全の境界ではなく、誤って止める費用が高いためである。構文エラーの python は python 自身も実行しない。
ほかの単純コマンドで書き換えを見つけたときは止める。

脅威の範囲: この hook が止めるのは、前後の文を読まずに .md をまとめて置換することである。hook を避けるために
組んだコマンドは範囲の外とする。
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import shell_words as sw  # noqa: E402
from inspect_lib import MARKDOWN_SUFFIXES  # noqa: E402

MD_SUFFIXES = tuple(MARKDOWN_SUFFIXES)
# 道具の名前 → (止めた行の道具名, 値を取る短いオプションの文字, in-place の長いオプション)
CHECKERS = {
    "sed": ("sed -i", "efl", "--in-place"),
    "perl": ("perl -i", "eEMmIFxd", None),
}
FINDERS = {"find", "xargs"}
LISTERS = {"find", "ls", "fd"}
NEGATIONS = {"!", "-not"}
REFERENCE_FILES = {"-newer", "-anewer", "-cnewer", "-samefile"}
EXCLUDED_PATHSPECS = (":!", ":^", ":(exclude")
PYTHON = re.compile(r"python[0-9.]*")
STDIN_CODE = {"<<", "<<-", "<<<"}
WRITE_MODE = re.compile(r"[wax+]")

BLOCKED = (
    "{tool} で .md を書き換えるコマンドを止めた。write-doc の検査は Edit と Write の書き込みにだけ掛かるため、"
    "前後の文を読んで Edit で 1 か所ずつ直すか、直した全文を Write で書く。"
)
UNCHECKED = "guard-md-rewrite: コマンドを検査できないため通す(error.type={kind})"


def in_place(args: list[str], value_chars: str, long_flag: str | None) -> bool:
    """args に in-place のオプションがあれば True。短いオプションの語は文字を順に見て、値を取る文字に当たったら
    残りを値とし、語の末尾なら次の語を値として飛ばす。"""
    skip = False
    for word in args:
        if skip:
            skip = False
        elif word == "--":
            return False
        elif word.startswith("--"):
            if long_flag is not None and word.partition("=")[0] == long_flag:
                return True
        elif word.startswith("-"):
            for j, ch in enumerate(word[1:], 1):
                if ch == "i":
                    return True
                if ch in value_chars:
                    skip = j == len(word) - 1
                    break
    return False


def md_target(words: list[str]) -> bool:
    return any(not word.startswith("-") and word.lower().endswith(MD_SUFFIXES) for word in words)


def python_code(words: list[str], redirects: list[tuple[str, str]]) -> str | None:
    """python の単純コマンドが実行するコードを返す。スクリプトのファイル・-m・標準入力のコードが無ければ None。"""
    i = 1
    while i < len(words):
        word = words[i]
        if word == "-c":
            return words[i + 1] if i + 1 < len(words) else None
        if word == "-m" or not word.startswith("-"):
            return None
        if word == "-":
            break
        i += 2 if word in ("-W", "-X") else 1
    stdin = [target for op, target in redirects if op in STDIN_CODE]
    return stdin[-1] if stdin else None


def mode_writes(mode: ast.expr | None) -> bool:
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and bool(WRITE_MODE.search(mode.value))


def keyword_mode(call: ast.Call) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == "mode"), None)


def lists_md(words: list[str]) -> bool:
    """words がファイルを列挙するコマンドで、列挙する対象に .md の語があれば True。find の否定(`!`・`-not`)の
    直後の述語とその値、参照ファイルを取る述語の値、git ls-files の除外のパス指定は対象に数えない。"""
    name = os.path.basename(words[0]) if words else ""
    if not (name in LISTERS or (name == "git" and words[1:2] == ["ls-files"])):
        return False
    listed: list[str] = []
    i = 1
    while i < len(words):
        word = words[i]
        if word in NEGATIONS:
            i += 2
            if i < len(words) and not words[i].startswith("-"):
                i += 1
        elif word in REFERENCE_FILES:
            i += 2
        else:
            if not word.startswith(EXCLUDED_PATHSPECS):
                listed.append(word)
            i += 1
    return md_target(listed)


def pairs(target: ast.expr, value: ast.expr) -> list[tuple[ast.expr, ast.expr]]:
    """代入の左辺と右辺を名前ごとの組に分ける。要素の数が同じタプルかリストどうしなら要素を組にし、
    それ以外(星付きの要素・関数の戻り値の展開)は左辺のすべての名前を右辺の全体に束縛する。"""
    if (
        isinstance(target, (ast.Tuple, ast.List))
        and isinstance(value, (ast.Tuple, ast.List))
        and len(target.elts) == len(value.elts)
        and not any(isinstance(e, ast.Starred) for e in target.elts + value.elts)
    ):
        return [pair for t, v in zip(target.elts, value.elts) for pair in pairs(t, v)]
    return [(target, value)]


def writes_md(code: str) -> bool:
    """コードに書き込み先が .md の書き込みの呼び出しがあれば True。読めなければ SyntaxError か ValueError を送出する。"""
    with warnings.catch_warnings():
        # 3.12 以降は不正なエスケープの文字列で SyntaxWarning を標準エラーに書く
        warnings.simplefilter("ignore")
        tree = ast.parse(code)
    bindings: list[tuple[ast.AST, ast.AST]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            bindings += [pair for target in node.targets for pair in pairs(target, node.value)]
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)) and node.value is not None:
            bindings.append((node.target, node.value))
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            bindings.append((node.target, node.iter))
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            bindings.append((node.optional_vars, node.context_expr))
    names: set[str] = set()

    def is_md(expr: ast.AST) -> bool:
        return any(
            (isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.lower().endswith(MD_SUFFIXES))
            or (isinstance(n, ast.Name) and n.id in names)
            for n in ast.walk(expr)
        )

    while True:
        bound = {n.id for target, value in bindings if is_md(value) for n in ast.walk(target) if isinstance(n, ast.Name)}
        if bound <= names:
            break
        names |= bound

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and is_md(func.value):
            if func.attr in ("write_text", "write_bytes"):
                return True
            if func.attr == "open" and mode_writes(node.args[0] if node.args else keyword_mode(node)):
                return True
        if isinstance(func, ast.Name) and func.id == "open" and node.args and is_md(node.args[0]):
            if mode_writes(node.args[1] if len(node.args) > 1 else keyword_mode(node)):
                return True
    return False


def rewrite_tool(pipeline: list[sw.Command]) -> str | None:
    """パイプラインが .md を書き換えれば止めた行の道具名を返す。python のコードが読めなければ SyntaxError か
    ValueError を送出する。"""
    stages = [sw.strip_prefix(command.words)[0] for command in pipeline]
    for i, (command, words) in enumerate(zip(pipeline, stages)):
        name = os.path.basename(words[0]) if words else ""
        if PYTHON.fullmatch(name):
            code = python_code(words, command.redirects)
            if code is not None and writes_md(code):
                return "python"
            continue
        start = 0 if name in CHECKERS else None
        if name in FINDERS:
            start = next((j for j, word in enumerate(words) if os.path.basename(word) in CHECKERS), None)
        if start is None:
            continue
        tool, value_chars, long_flag = CHECKERS[os.path.basename(words[start])]
        args = words[start + 1 :]
        listers = {"find": [words], "xargs": stages[:i]}.get(name, [])
        if in_place(args, value_chars, long_flag) and (md_target(args) or any(lists_md(s) for s in listers)):
            return tool
    return None


def pipelines(tokens: list[tuple[bool, str]]) -> list[list[sw.Command]]:
    result: list[list[sw.Command]] = [[]]
    for command in sw.simple_commands(tokens):
        result[-1].append(command)
        if command.after not in ("|", "|&"):
            result.append([])
    return [pipeline for pipeline in result if pipeline]


def write_line(message: str) -> None:
    sys.stderr.buffer.write((message + "\n").encode("utf-8", "backslashreplace"))
    sys.stderr.buffer.flush()


# shortcut: 次の形は読まずに通す。スクリプトのファイル・bash -c と sh -c の中・パイプで python に渡したコード・
#   uv run python -c・引数で渡した .md(sys.argv)・fileinput の inplace と os.replace・リダイレクトと tee・
#   BSD の sed -I・書き込み先が変数か置換の sed・perl(`for f in *.md; do sed -i ... "$f"`・
#   `sed -i ... $(git ls-files)`)・上流の列挙するコマンドの語に .md が無い xargs(`grep -l ... | xargs sed -i`・
#   `find . -type f | grep '\.md$' | xargs sed -i`)・
#   fd の拡張子の指定(fd -e md)・git -C dir ls-files・
#   ほかの前置き(sudo・env のオプション)・オプションの結合形(python3 -uc)・長いオプションの省略形(sed --in-pla)。
#   .md を含む式から作った別の拡張子(with_suffix(".json"))の書き込みと、.md で終わる sed・perl のスクリプトの語と、
#   find の括弧で否定した .md(`! \( -name '*.md' \)`)は止める, 取りこぼしか誤検知が起きたらその形を読む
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
    scanner = sw.Scanner(command)
    try:
        streams = [scanner.words(), *scanner.substitutions]
    except ValueError:
        write_line(UNCHECKED.format(kind="shell_unparsed"))
        return 0
    unparsed = False
    for tokens in streams:
        for pipeline in pipelines(tokens):
            try:
                tool = rewrite_tool(pipeline)
            except (SyntaxError, ValueError):
                unparsed = True
                continue
            if tool is not None:
                write_line(BLOCKED.format(tool=tool))
                return 2
    if unparsed:
        write_line(UNCHECKED.format(kind="python_unparsed"))
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:  # noqa: BLE001  hook の不具合で Bash を止めない(fail-open)
        write_line(UNCHECKED.format(kind=type(exc).__name__))
        code = 0
    sys.exit(code)
