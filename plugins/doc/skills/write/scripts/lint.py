#!/usr/bin/env python3
"""日本語の文書から slop の候補を検出する lint。標準ライブラリだけで動く。

使い方:
    python3 lint.py [--json] [--style plain|polite] [--page] FILE...

照合しない範囲(コード・URL など)は手書きの判定で決めるので、珍しい形のコードの中も警告することがある。

カテゴリ:
    phrase  語のカタログ(forbidden_phrases.json)の語
    space   英数字と日本語の間の半角スペース
    style   --style で指定した文体と違う文末(plain は「です。」「ます。」など、polite は「である。」「だ。」)
    table   --page のときの HTML の表(<table>)。write-page の節の Markdown は表を Markdown の表で書く

検出があっても終了コードは 0 で、--page で table を検出すれば 1、読めないファイルがあれば 2 で終わる。
--json はファイルごとに 1 行の JSON を書く。カタログの語の出典は CREDITS.md にある。
"""

from __future__ import annotations

import argparse
import dataclasses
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
_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>\n]*)?/?>")
_INLINE = [
    re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)"),  # 画像
    _HTML_TAG,  # HTML のタグ
    re.compile(r"(?<=\]\()[^)\n]*(?=\))"),  # リンクの宛先
    re.compile(r"(?i:https?://|www\.)[^\x00-\x20<>]+"),  # URL。GFM の自動リンクと同じく http(s):// か www. から ASCII の空白まで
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


def mask(text: str, fill: str, quotes: bool, tags: bool = True) -> str:
    """照合しない範囲を fill で伏せた、同じ長さの文字列を返す。

    伏せるのは front matter・フェンスと字下げのコードブロック・HTML のコメントとタグ・インラインコード・
    画像・リンクの宛先・URL と、quotes なら「」『』の中。tags が偽なら HTML のタグを伏せない。
    """
    out = []
    fence: str | None = None
    fence_indent = 0
    fence_in_quote = False
    fence_list_indent = 0  # 箇条の中で開いたフェンスなら、その箇条の本文の字下げ
    in_front = in_comment = in_html = False
    lists: list[int] = []  # 開いている箇条の本文の字下げ。外の箇条から順に並ぶ

    def item_indent(indent: int) -> int:
        """その字下げの行が属する箇条の本文の字下げ。箇条の外なら 0。"""
        return max((c for c in lists if c <= indent), default=0)

    new_block = False  # 前の行が空行か、フェンスを閉じた行なら真
    for i, line in enumerate(text.split("\n")):
        # ブロックの判定は引用の記号を除いて行う。引用の外で開いたフェンスの中の > は、コードの文字である
        quote = None if fence is not None and not fence_in_quote else _QUOTE_PREFIX.match(line)
        body = line[quote.end():] if quote else line
        indent = _indent(body)
        if quote and _indent(line) == 0:
            lists.clear()  # 行頭の引用は箇条を終える
        if fence is not None and (
            (fence_in_quote and not quote) or (body.strip() and indent < fence_list_indent)
        ):
            fence = None  # 引用か箇条の中で開いたフェンスは、その引用か箇条が終わる行で終わる
        whole = True
        closed = False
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
                fence, closed = None, True
        elif in_html or ((not lists or indent < lists[-1]) and _HTML_BLOCK.match(body)):
            whole = False
            in_html = bool(body.strip())
            lists = [c for c in lists if c <= indent]
        elif body.strip() and indent >= (0 if quote else item_indent(indent)) + 4:
            pass  # 字下げのコードかもしれない行は、段落の続きでも伏せる
        elif m := _FENCE.match(body):
            fence, fence_indent, fence_in_quote = m.group(1), indent, bool(quote)
            lists = [c for c in lists if c <= indent]  # フェンスは段落の続きにならないので、浅ければ外の箇条に戻る
            fence_list_indent = item_indent(indent)
        else:
            whole = False
            if body.strip():
                if m := _LIST_ITEM.match(body):
                    lists = [c for c in lists if c <= indent] + [len(m.group().expandtabs(4))]
                    if f := _FENCE.match(body[m.end():]):  # 箇条の記号と同じ行で開くフェンス
                        fence, fence_indent, fence_in_quote = f.group(1), lists[-1], bool(quote)
                        fence_list_indent = lists[-1]
                elif indent == 0:
                    lists = []
                elif new_block:
                    lists = [c for c in lists if c <= indent]  # 空行かフェンスの後の浅い段落は、外の箇条に戻る
        new_block = not line.strip() or closed
        if whole:
            out.append(fill * len(line))
        else:
            line, in_comment = _mask_comment(line, in_comment, fill)
            for rx in [r for r in _INLINE if tags or r is not _HTML_TAG] + ([_QUOTED] if quotes else []):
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


# 文末。「」の中とコードは伏せてから見る
STYLES = {
    "plain": (re.compile(r"(?:です|ます|でした|ました|ません|でしょう|ましょう|ください)[。．]"), "常体の文末(である・する)にする"),
    "polite": (re.compile(rf"(?<=[{JAPANESE_CHARS}])(?:である|だ)[。．]"), "敬体の文末(です・ます)にする"),
}
_TABLE_TAG = re.compile(r"<table\b", re.IGNORECASE)


def find_style(text: str, style: str) -> list[Finding]:
    """指定の文体と違う文末を探す。"""
    rx, ok = STYLES[style]
    findings = []
    raw_lines = text.split("\n")
    for no, line in enumerate(mask(text, " ", quotes=True).split("\n"), start=1):
        for m in rx.finditer(line):
            findings.append(Finding(no, m.start() + 1, "style", _excerpt(raw_lines[no - 1], m.start(), m.end()), m.group(), ok))
    return findings


def find_tables(text: str) -> list[Finding]:
    """コードの外の HTML の表を探す。"""
    findings = []
    raw_lines = text.split("\n")
    for no, line in enumerate(mask(text, "\x00", quotes=False, tags=False).split("\n"), start=1):
        for m in _TABLE_TAG.finditer(line):
            findings.append(
                Finding(no, m.start() + 1, "table", _excerpt(raw_lines[no - 1], m.start(), m.end()), "<table>", "表はMarkdownの表(| の行)で書く")
            )
    return findings


def lint_text(text: str, style: str | None = None, page: bool = False) -> list[Finding]:
    """本文を検査し、位置の順に並べて返す。style と page を渡したときだけ、文体と HTML の表も見る。"""
    text = text.replace("\r\n", "\n")
    findings = find_phrases(text) + find_spaces(text)
    if style:
        findings += find_style(text, style)
    if page:
        findings += find_tables(text)
    return sorted(findings, key=lambda f: (f.line, f.column, f.category, f.ng))


def read(path: Path) -> str:
    """BOM を除いた本文を返す。"""
    return path.read_bytes().decode("utf-8").removeprefix("﻿")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="日本語の文書から slop の候補を検出する(CI のゲートではない)")
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE")
    parser.add_argument("--json", action="store_true", help="ファイルごとに 1 行の JSON を書く")
    parser.add_argument("--style", choices=sorted(STYLES), help="文体。plain(常体)か polite(敬体)と違う文末を検出する")
    parser.add_argument("--page", action="store_true", help="write-page の節の Markdown として、HTML の表を検出し終了コード 1 で終わる")
    args = parser.parse_args(argv)

    failed = False
    tables = False
    for path in args.files:
        try:
            body = read(path)
        except (OSError, UnicodeDecodeError) as exc:
            print(f"エラー: {path} を読めない({type(exc).__name__}: {exc})", file=sys.stderr)
            failed = True
            continue
        findings = lint_text(body, args.style, args.page)
        tables = tables or any(f.category == "table" for f in findings)
        if args.json:
            print(json.dumps({"file": str(path), "findings": [dataclasses.asdict(f) for f in findings]}, ensure_ascii=False))
        else:
            for f in findings:
                print(f"{path}:{f.line}:{f.column}: {f.category}: 「{f.ng}」→ {f.ok}")
    return 2 if failed else 1 if tables else 0


if __name__ == "__main__":
    sys.exit(main())
