#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py==4.3.0"]
# ///
"""日本語の文書から slop の候補を検出する lint。検出は標準ライブラリだけで動く。

使い方:
    python3 lint.py [--json] FILE...
    uv run lint.py --fix FILE...

--fix は markdown-it-py(CommonMark のパーサー)で直す前と後を読み比べ、本文の空白より多く
(コード・HTML・リンクの宛先・強調の範囲・裸の URL)を変える行は直さずに残す。
検出は手書きの判定で照合しない範囲を決めるので、珍しい形のコードの中も警告することがある。

カテゴリ:
    phrase  語のカタログ(forbidden_phrases.json)の語
    space   英数字と日本語の間の半角スペース。--fix はこれだけを削除する

検出があっても終了コードは 0 で、読めないファイルがあれば 2 で終わる。
--json はファイルごとに 1 行の JSON を書く。カタログの語の出典は CREDITS.md にある。
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import json
import re
import sys
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent / "forbidden_phrases.json"

JAPANESE_CHARS = "ぁ-ゖァ-ヺー㐀-䶿一-鿿豈-﫿々〆ヵヶ"
JAPANESE = re.compile(f"[{JAPANESE_CHARS}]")

# 伏せる範囲。照合の前に同じ長さの文字で置き換え、行と列を保つ。
_FRONT_MATTER = re.compile(r"^---\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])(?:\s|$)")
_QUOTE_PREFIX = re.compile(r"^ {0,3}(?:> ?)+")
# CommonMark の HTML ブロック(種類 6)の開始。空行までの行はフェンスも箇条も解釈しない
_HTML_BLOCK = re.compile(
    r"^ {0,3}</?(?:address|article|aside|blockquote|body|details|dialog|div|dl|dt|dd|fieldset|figure|footer|form|h[1-6]"
    r"|header|hr|li|main|nav|ol|p|pre|section|summary|table|tbody|td|th|thead|tr|ul)(?:\s|/?>|$)",
    re.IGNORECASE,
)
# インラインコード。同じ長さの ` の列で閉じ、空行をまたがずに行をまたぐ
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)((?:(?!\n[ \t]*\n).)*?)(?<!`)\1(?!`)", re.DOTALL)
_INLINE = [
    re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)"),  # 画像
    re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>\n]*)?/?>"),  # HTML のタグ
    re.compile(r"(?<=\]\()[^)\n]*(?=\))"),  # リンクの宛先
    re.compile(r"(?i:https?://|www\.)[^\s<>]+"),  # URL。GFM の自動リンクと同じく http(s):// か www. から空白まで
]
_QUOTED = re.compile(r"「[^」\n]*」|『[^』\n]*』")

# カタログの照合。カタカナ・漢字で始まる語は、直前が同じ字種なら別の語の一部とみなす。
_KATAKANA = re.compile(r"[ァ-ヶー]")
_KANJI = re.compile(r"[一-龠々]")
_SENTENCE = re.compile(r"[^。．！？!?|｜]+[。．！？!?]*")

_SPACE = re.compile(f"(?<=[{JAPANESE_CHARS}]) +(?=[A-Za-z0-9])|(?<=[A-Za-z0-9]) +(?=[{JAPANESE_CHARS}])")

# space の照合で伏せた範囲に使う文字。日本語・英数字・空白のどれでもない。
_SPACE_VIEW_FILL = "\x00"


@dataclasses.dataclass(frozen=True)
class Finding:
    line: int  # 1 始まり
    column: int  # 1 始まり。文字で数える
    category: str  # phrase・space
    excerpt: str
    ng: str
    ok: str


@dataclasses.dataclass(frozen=True)
class Phrase:
    ng: str
    ok: str
    variants: tuple[str, ...] = ()  # 文字列で照合する形。pattern の語は空
    pattern: re.Pattern | None = None
    context: re.Pattern | None = None
    exclude: re.Pattern | None = None
    exclude_before: re.Pattern | None = None


def load_catalog(path: Path = CATALOG_PATH) -> list[Phrase]:
    """カタログを読む。配布物の一部なので、形の誤りは例外で落とす。"""
    catalog = json.loads(path.read_text(encoding="utf-8"))
    types = catalog["types"]
    phrases = []
    for entry in catalog["phrases"]:
        ng, kind, ok = entry["ng"], entry["type"], entry["ok"]
        if kind not in types or not isinstance(ok, str) or not ok:
            raise ValueError(f"{path} の「{ng}」の type か ok が不正")
        if "pattern" not in entry:
            variants = [ng, *entry.get("forms", [])]
            if ng.endswith("する"):
                variants += [ng[:-2] + suffix for suffix in ("し", "さ", "すれ", "せ")]
            phrases.append(Phrase(ng, ok, tuple(variants)))
            continue
        if "forms" in entry:
            raise ValueError(f"{path} の「{ng}」は pattern と forms を併記している")
        try:
            compiled = {
                key: re.compile(entry[key]) if key in entry else None
                for key in ("pattern", "context", "exclude", "exclude_before")
            }
        except (re.error, TypeError) as exc:
            raise ValueError(f"{path} の「{ng}」の正規表現が読めない: {exc}") from exc
        phrases.append(Phrase(ng, ok, **compiled))
    return phrases


CATALOG = load_catalog()


def _indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip(" "))


def _mask_comment(line: str, in_comment: bool, fill: str) -> tuple[str, bool]:
    """行の中の HTML コメントを伏せる。行をまたぐコメントの状態を受け取り、更新して返す。"""
    out, i = [], 0
    while i < len(line):
        if in_comment:
            close = line.find("-->", i)
            end = len(line) if close < 0 else close + 3
            out.append(fill * (end - i))
            i, in_comment = end, close < 0
        else:
            start = line.find("<!--", i)
            if start < 0:
                out.append(line[i:])
                break
            out.append(line[i:start])
            i, in_comment = start, True
    return "".join(out), in_comment


def mask(text: str, fill: str, quotes: bool) -> str:
    """照合しない範囲を fill で伏せた、同じ長さの文字列を返す。

    伏せるのは front matter・フェンスと字下げのコードブロック・HTML のコメントとタグ・インラインコード・
    画像・リンクの宛先・URL と、quotes なら「」『』の中。
    """
    out = []
    fence: str | None = None
    fence_indent = 0
    fence_in_quote = False
    fence_list_indent = 0  # 箇条の中で開いたフェンスなら、その箇条の本文の字下げ
    in_front = in_comment = in_list = in_html = False
    list_indent = 0  # 箇条の本文の字下げ
    for i, line in enumerate(text.split("\n")):
        quote = _QUOTE_PREFIX.match(line)
        body = line[quote.end():] if quote else line  # ブロックの判定は引用の記号を除いて行う
        indent = _indent(body)
        if quote and _indent(line) == 0:
            in_list = False  # 行頭の引用は箇条を終える
        if fence is not None and (
            (fence_in_quote and not quote) or (body.strip() and indent < fence_list_indent)
        ):
            fence = None  # 引用か箇条の中で開いたフェンスは、その引用か箇条が終わる行で終わる
        whole = True
        if i == 0 and _FRONT_MATTER.match(line):
            in_front = True
        elif in_front:
            in_front = not _FRONT_MATTER.match(line)
        elif fence is not None:
            m = _FENCE.match(body)
            if (
                m
                and bool(quote) == fence_in_quote
                and indent <= fence_indent + 3
                and m.group(1)[0] == fence[0]
                and len(m.group(1)) >= len(fence)
                and not body[m.end():].strip()
            ):
                fence = None
        elif in_html or ((not in_list or indent < list_indent) and _HTML_BLOCK.match(body)):
            whole = False
            in_html = bool(body.strip())
            in_list = in_list and indent >= list_indent
        elif body.strip() and indent >= (list_indent if in_list and not quote else 0) + 4:
            pass  # 字下げのコードかもしれない行は、段落の続きでも伏せる(コードの中を警告しないため)
        elif m := _FENCE.match(body):
            fence, fence_indent, fence_in_quote = m.group(1), indent, bool(quote)
            in_list = in_list and indent > 0
            fence_list_indent = list_indent if in_list else 0
        else:
            whole = False
            if body.strip():
                if m := _LIST_ITEM.match(body):
                    in_list, list_indent = True, len(m.group().expandtabs(4))
                elif indent == 0:
                    in_list = False
        if whole:
            out.append(fill * len(line))
        else:
            line, in_comment = _mask_comment(line, in_comment, fill)
            for rx in _INLINE + ([_QUOTED] if quotes else []):
                line = rx.sub(lambda m: fill * len(m.group()), line)
            out.append(line)
    # インラインコードは元の本文でも探し、伏せる範囲に足す(行の判定で伏せた ` から始まる範囲を落とさないため)
    masked = list("\n".join(out))
    for src in (text, "".join(masked)):
        for m in _CODE_SPAN.finditer(src):
            for k in range(*m.span()):
                if masked[k] != "\n":
                    masked[k] = fill
    return "".join(masked)


def _excerpt(line: str, start: int, end: int) -> str:
    return line[max(0, start - 10) : end + 10].strip()


def _positions(line: str, variant: str) -> list[int]:
    head = variant[0]
    out = []
    for m in re.finditer(re.escape(variant), line):
        prev = line[m.start() - 1] if m.start() > 0 else ""
        if prev and (
            (_KATAKANA.match(head) and _KATAKANA.match(prev)) or (_KANJI.match(head) and _KANJI.match(prev))
        ):
            continue
        out.append(m.start())
    return out


def _pattern_match(sentence: str, phrase: Phrase) -> re.Match | None:
    m = phrase.pattern.search(sentence)
    if m is None:
        return None
    if phrase.context is not None and not phrase.context.search(sentence):
        return None
    if phrase.exclude is not None and phrase.exclude.search(sentence):
        return None
    if phrase.exclude_before is not None and phrase.exclude_before.search(sentence[: m.start()]):
        return None
    return m


def find_phrases(text: str, catalog: list[Phrase] = CATALOG) -> list[Finding]:
    """カタログの語を探す。pattern の語は 1 文に 1 件まで出す。"""
    findings = []
    raw_lines = text.split("\n")
    for no, line in enumerate(mask(text, " ", quotes=True).split("\n"), start=1):
        if not line.strip():
            continue
        raw = raw_lines[no - 1]
        sentences = [
            (s.start() + len(s.group()) - len(s.group().lstrip()), s.group().strip()) for s in _SENTENCE.finditer(line)
        ]
        for phrase in catalog:
            if phrase.pattern is None:
                hits = [(idx, len(v)) for v in phrase.variants for idx in _positions(line, v)]
            else:
                hits = [
                    (offset + m.start(), len(m.group()))
                    for offset, sentence in sentences
                    if (m := _pattern_match(sentence, phrase)) is not None
                ]
            for idx, length in hits:
                findings.append(
                    Finding(no, idx + 1, "phrase", _excerpt(raw, idx, idx + length), phrase.ng, phrase.ok)
                )
    return findings


def space_spans(text: str) -> list[tuple[int, int]]:
    """英数字と日本語の間の半角スペースの範囲(text の中の位置)を返す。伏せた範囲に隣り合う空白は外れる。"""
    return [m.span() for m in _SPACE.finditer(mask(text, _SPACE_VIEW_FILL, quotes=False))]


def find_spaces(text: str) -> list[Finding]:
    findings = []
    raw_lines = text.split("\n")
    for no, line in enumerate(mask(text, _SPACE_VIEW_FILL, quotes=False).split("\n"), start=1):
        raw = raw_lines[no - 1]
        for m in _SPACE.finditer(line):
            start, end = m.span()
            left, right = raw[start - 1], raw[end]
            findings.append(Finding(no, start + 1, "space", _excerpt(raw, start, end), left + raw[start:end] + right, left + right))
    return findings


def lint_text(text: str) -> list[Finding]:
    """本文を検査し、位置の順に並べて返す。"""
    text = text.replace("\r\n", "\n")
    findings = find_phrases(text) + find_spaces(text)
    return sorted(findings, key=lambda f: (f.line, f.column, f.category, f.ng))


@functools.cache
def _parser():
    from markdown_it import MarkdownIt  # --fix だけが使う。検出は標準ライブラリだけで動かす

    return MarkdownIt("commonmark").enable(["table", "strikethrough"])  # GitHub と同じく表と取り消し線も読む


_BARE_URL = re.compile(r"(?i)(?:https?://|www\.)[^\s<>]+")


def structure(text: str) -> list[tuple]:
    """CommonMark のパーサー(GFM の表と取り消し線を足す)が読んだ構造を、本文の文字の空白を除いて返す。

    本文の文字(text のトークン)は空白を除き、その中の裸の URL(GFM では自動リンクになる)はそのまま残す。
    ほかのトークンは、種類・タグ・info・属性・中身をそのまま残す。参照リンクの定義(宛先と title)も残す。
    行の中に HTML のタグがある段落は、本文の文字も空白ごと残す(タグの間の文字がコードのことがあるため)。空白の削除がコード・HTML・リンク・強調の範囲を
    変えると、この値が変わる。
    """
    out: list[tuple] = []

    def walk(tokens, exact: bool = False) -> None:
        for t in tokens:
            if t.type == "text":
                content = t.content if exact else re.sub(r"\s", "", t.content)
                out.append(("text", content, *_BARE_URL.findall(t.content)))
            else:
                out.append((t.type, t.tag, t.info, sorted(t.attrs.items()), "" if t.type == "inline" else t.content))
            children = t.children or []
            walk(children, any(c.type == "html_inline" for c in children))  # <code> などの中の文字を守るため

    env: dict = {}
    walk(_parser().parse(text, env))
    out.append(("references", sorted((k, sorted(v.items())) for k, v in env.get("references", {}).items())))
    return out


def _delete(text: str, spans: list[tuple[int, int]]) -> str:
    out, prev = [], 0
    for start, end in spans:
        out.append(text[prev:start])
        prev = end
    out.append(text[prev:])
    return "".join(out)


def fix_spaces(text: str) -> tuple[str, int, list[int]]:
    """space の検出と同じ範囲を削除した本文・削除した箇所の数・直さずに残した行の番号を返す。

    削除で structure() が変わる行は直さない。行の集合を半分に分けて試し、変えない行を積んでいく。
    """
    spans = space_spans(text)
    if not spans:
        return text, 0, []
    groups: list[tuple[int, list[tuple[int, int]]]] = []  # (行番号, その行の範囲)。行の順に並ぶ
    line, prev = 1, 0
    for span in spans:
        line, prev = line + text.count("\n", prev, span[0]), span[0]
        if groups and groups[-1][0] == line:
            groups[-1][1].append(span)
        else:
            groups.append((line, [span]))
    before = structure(text)
    accepted: list[tuple[int, int]] = []
    kept: list[int] = []

    def visit(part: list[tuple[int, list[tuple[int, int]]]]) -> None:
        trial = accepted + [s for _, line_spans in part for s in line_spans]  # accepted は part より前の行だけを持つ
        if structure(_delete(text, trial)) == before:
            accepted[:] = trial
        elif len(part) == 1:
            kept.append(part[0][0])
        else:
            visit(part[: len(part) // 2])
            visit(part[len(part) // 2 :])

    visit(groups)
    return _delete(text, accepted), len(accepted), kept


def read(path: Path) -> tuple[bool, str]:
    """(BOM の有無, BOM を除いた本文) を返す。改行はそのまま残す。"""
    raw = path.read_bytes().decode("utf-8")
    return (True, raw[1:]) if raw.startswith("﻿") else (False, raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="日本語の文書から slop の候補を検出する(CI のゲートではない)")
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE")
    parser.add_argument("--json", action="store_true", help="ファイルごとに 1 行の JSON を書く")
    parser.add_argument("--fix", action="store_true", help="英数字と日本語の間の半角スペースを削除して書き戻す")
    args = parser.parse_args(argv)

    if args.fix:
        try:
            _parser()
        except ModuleNotFoundError:
            print("エラー: --fix には markdown-it-py が要る。`uv run lint.py --fix FILE` で実行する", file=sys.stderr)
            return 2

    failed = False
    for path in args.files:
        try:
            bom, body = read(path)
            if args.fix:
                body, count, kept = fix_spaces(body)
                if count:
                    path.write_bytes((("﻿" if bom else "") + body).encode("utf-8"))
                    print(f"{path}: 半角スペースを {count} か所削除した", file=sys.stderr)
                if kept:
                    lines = ", ".join(map(str, kept))
                    print(f"{path}: コードかリンクの宛先を変えるので直さなかった行: {lines}", file=sys.stderr)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"エラー: {path} を読み書きできない({type(exc).__name__}: {exc})", file=sys.stderr)
            failed = True
            continue
        findings = lint_text(body)
        if args.json:
            print(json.dumps({"file": str(path), "findings": [dataclasses.asdict(f) for f in findings]}, ensure_ascii=False))
        else:
            for f in findings:
                print(f"{path}:{f.line}:{f.column}: {f.category}: 「{f.ng}」→ {f.ok}")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
