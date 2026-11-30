"""標準ライブラリだけで動く、シェルのコマンドを語に読む処理。

merge_gate.py と guard_md_rewrite.py が Bash のコマンドを単純コマンドの語の列に読む共通の処理である。
"""

from __future__ import annotations

import os
import re
from typing import Iterator, NamedTuple

ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.S)
OPERATOR_CHARS = ";&|()<>\n"
SEPARATORS = " \t\r" + OPERATOR_CHARS
OPERATORS = ("<<<", "<<-", "&&", "||", "|&", "&>", ">>", ">&", "<&", ">|", "<>", "<<")
HEREDOCS = ("<<", "<<-")
# 単純コマンドの先頭で剥がす語。OPENERS は複合コマンドを始め、RUNNERS は後ろのコマンドを起動する
OPENERS = {"{", "if", "while", "until", "for", "case", "select"}
KEYWORDS = {"!", "then", "do", "else", "elif"}
# builtin は bash と zsh の、noglob は zsh の前置き
RUNNERS = {"time", "command", "nohup", "exec", "env", "timeout", "noglob", "builtin"}
DURATION = re.compile(r"[0-9]+(?:\.[0-9]+)?[smhd]?")
FD = re.compile(r"[0-9]+")


class Scanner:
    """コマンドを (演算子か, 文字列) の列に読む。引用符と `\\` を外し、`<`・`>` に接した数字(fd)を落とす。

    引用符の中の区切り文字と空の引用符は語になる。`$(...)` と `` `...` `` は中身を `substitutions` に読み分け、
    語には `$`・`` ` `` を含む元の字面を残す。ヒアドキュメントの本文はコマンドとして読まず、区切りの語の位置の語に
    置く。区切りの語を引用符で囲んでいなければ本文の `$(...)` と `` `...` `` だけを読む。引用符・置換・ヒアドキュメントが
    閉じていなければ ValueError を送出する。
    """

    def __init__(self, text: str) -> None:
        self.text, self.i = text, 0
        self.substitutions: list[list[tuple[bool, str]]] = []

    def words(self, nested: bool = False) -> list[tuple[bool, str]]:
        """位置 i から読む。nested なら `$(` の中として、対になる `)` の次で止まる。"""
        text = self.text
        tokens: list[tuple[bool, str]] = []
        word: str | None = None
        start = depth = 0
        quoted = False
        pending: str | None = None  # 区切りの語を待つ `<<`・`<<-`
        # 次の改行の後に本文を読む (区切りの語, タブを外すか, 展開するか, 区切りの語の tokens の添字)
        heredocs: list[tuple[str, bool, bool, int | None]] = []
        while True:
            ch = text[self.i : self.i + 1]
            if word is None:
                start, quoted = self.i, False
            if ch == "\\":
                if text[self.i + 1 : self.i + 2] != "\n":
                    word, quoted = (word or "") + text[self.i + 1 : self.i + 2], True
                self.i += 2
            elif ch == "'":
                end = text.index("'", self.i + 1)
                word, quoted = (word or "") + text[self.i + 1 : end], True
                self.i = end + 1
            elif ch == '"':
                self.i += 1
                word, quoted = (word or "") + self.double_quoted(), True
            elif ch == "`":
                word = (word or "") + self.backquoted()
            elif text.startswith("$(", self.i):
                word = (word or "") + self.substitution()
            elif text.startswith("$'", self.i):
                # $'...' の中の `\'` は引用符を閉じない。語には `$` を含む元の字面を残す
                end = self.i + 2
                while text[end : end + 1] != "'":
                    if not text[end : end + 1]:
                        raise ValueError("引用符が閉じていない")
                    end += 2 if text[end] == "\\" else 1
                word, quoted = (word or "") + text[self.i : end + 1], True
                self.i = end + 1
            elif ch == "#" and word is None:
                end = text.find("\n", self.i)
                self.i = len(text) if end < 0 else end
            elif ch and ch not in SEPARATORS:
                word = (word or "") + ch
                self.i += 1
            else:
                op = next((o for o in OPERATORS if text.startswith(o, self.i)), ch)
                if word is not None:
                    kept = not (op[:1] in ("<", ">") and FD.fullmatch(text[start : self.i]))
                    if pending is not None:
                        heredocs.append((word, pending == "<<-", not quoted, len(tokens) if kept else None))
                        pending = None
                    if kept:
                        tokens.append((False, word))
                    word = None
                if not ch:
                    if nested or pending is not None or heredocs:
                        raise ValueError("置換かヒアドキュメントが閉じていない")
                    return tokens
                self.i += len(op)
                if op in " \t\r":
                    continue
                if pending is not None:
                    raise ValueError("ヒアドキュメントの区切りの語が無い")
                if nested and op == ")" and depth == 0:
                    if heredocs:
                        raise ValueError("ヒアドキュメントが閉じていない")
                    return tokens
                depth += {"(": 1, ")": -1}.get(op, 0)
                tokens.append((True, op))
                if op in HEREDOCS:
                    pending = op
                elif op == "\n":
                    for delimiter, strip_tabs, expands, index in heredocs:
                        body = self.heredoc(delimiter, strip_tabs, expands)
                        if index is not None:
                            tokens[index] = (False, body)
                    heredocs = []

    def double_quoted(self) -> str:
        """`"` の次から閉じる `"` の次まで読み、中身を返す。"""
        text, chars = self.text, []
        while True:
            ch = text[self.i : self.i + 1]
            if not ch:
                raise ValueError("引用符が閉じていない")
            if ch == '"':
                self.i += 1
                return "".join(chars)
            if ch == "`":
                chars.append(self.backquoted())
            elif text.startswith("$(", self.i):
                chars.append(self.substitution())
            elif ch == "\\" and text[self.i + 1 : self.i + 2] in ("\\", '"', "$", "`", "\n"):
                chars.append(text[self.i + 1].replace("\n", ""))
                self.i += 2
            else:
                chars.append(ch)
                self.i += 1

    def substitution(self) -> str:
        """`$(` から対になる `)` の次まで読み、中身を substitutions に足して元の字面を返す。"""
        start = self.i
        self.i += 2
        self.substitutions.append(self.words(nested=True))
        return self.text[start : self.i]

    def backquoted(self) -> str:
        """`` ` `` から閉じる `` ` `` の次まで読み、中身を substitutions に足して元の字面を返す。"""
        text, start, chars = self.text, self.i, []
        self.i += 1
        while text[self.i : self.i + 1] != "`":
            if not text[self.i : self.i + 1]:
                raise ValueError("バッククォートが閉じていない")
            # バッククォートの中の `\\` は `$`・`` ` ``・`\\` の前でだけ外れる
            if text[self.i] == "\\" and text[self.i + 1 : self.i + 2] in ("$", "`", "\\"):
                self.i += 1
            chars.append(text[self.i])
            self.i += 1
        self.i += 1
        inner = Scanner("".join(chars))
        tokens = inner.words()
        self.substitutions += [tokens, *inner.substitutions]
        return text[start : self.i]

    def heredoc(self, delimiter: str, strip_tabs: bool, expands: bool) -> str:
        """改行の次から区切りの語だけの行の次まで読み、本文を返す。strip_tabs なら本文の各行の先頭のタブを外す。"""
        text, start = self.text, self.i
        while self.i < len(text):
            end = text.find("\n", self.i)
            end = len(text) if end < 0 else end
            line = text[self.i : end]
            if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                body = text[start : self.i]
                self.i = min(end + 1, len(text))
                return re.sub(r"(?m)^\t+", "", body) if strip_tabs else body
            if not expands:
                self.i = end + 1
                continue
            while self.i < len(text) and text[self.i] != "\n":
                if text[self.i] == "`":
                    self.backquoted()
                elif text.startswith("$(", self.i):
                    self.substitution()
                else:
                    self.i += 2 if text[self.i] == "\\" else 1
            self.i += 1
        raise ValueError("ヒアドキュメントの区切りの行が無い")


class Command(NamedTuple):
    """単純コマンド。`words` はリダイレクトを除いた語、`redirects` は (演算子, 対象の語) の列で、ヒアドキュメントの
    対象の語は本文である。`before`・`after` は前と後の区切り(リストの先頭の `before` は None)。"""

    words: list[str]
    redirects: list[tuple[str, str]]
    before: str | None
    after: str


def simple_commands(tokens: list[tuple[bool, str]]) -> Iterator[Command]:
    """単純コマンドを前から順に返す。"""
    words: list[str] = []
    redirects: list[tuple[str, str]] = []
    before: str | None = None
    redirect: str | None = None
    for is_op, text in [*tokens, (True, "\n")]:
        if not is_op:
            if redirect is not None:
                redirects.append((redirect, text))
                redirect = None
            else:
                words.append(text)
        elif text[0] in "<>" or text == "&>":
            redirect = text
        else:
            yield Command(words, redirects, before, text)
            words, redirects, before, redirect = [], [], text, None


def strip_prefix(words: list[str]) -> tuple[list[str], dict[str, str], bool, bool]:
    """単純コマンドの前置き(代入・OPENERS・KEYWORDS・RUNNERS)を剥がし、(残りの語, 代入, OPENERS があったか,
    RUNNERS があったか) を返す。"""
    env: dict[str, str] = {}
    opened = runner = False
    while words:
        head = words[0]
        if m := ASSIGNMENT.fullmatch(head):
            env[m.group(1)] = m.group(2)
        elif head in OPENERS:
            opened = True
        elif (name := os.path.basename(head)) in RUNNERS:
            runner = True
            if name == "timeout" and len(words) > 1 and DURATION.fullmatch(words[1]):
                words = words[1:]
        elif head not in KEYWORDS:
            break
        words = words[1:]
    return words, env, opened, runner
