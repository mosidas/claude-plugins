#!/usr/bin/env python3
"""応答の書き出し・末尾・文体・見立て・URLの形がrespond 3.1・3.2・3.5・3.6・3.8・3.9から外れていれば知らせるStop hook。

検出するのは、形だけで決まる次の型である。どれも引用・他者へ送る文の下書き・ほかのスキルが定めた文言に規則どおりの
形で出うるため、止めずに知らせる(additionalContext)。

続きの応答で直せる型(直した文だけを書かせる):
  締めの申し出      フェンスの外の最後の行の「お気軽に」「ご不明な点」「何かあれば〜ください」「他に〜あれば」(3.2)
  根拠の無い推定    「推定します」の同じ文にも直後の文にも「根拠」が無いもの(3.5)
  URLの区切り      URLの直前か続きに、日本語の文字か全角の記号が付くもの(3.6)

表示した本文は続きで消せないため、次の応答から従わせる型(この応答は書き直させない):
  前置き            最初の行の頭の「了解」「承知」「わかりました」「かしこまりました」「まず考え」(3.1)
  挨拶と感情の語    最初の行の頭の挨拶と、地の文の「おっと」(3.8)
  常体の文末        箇条・表・引用の外の地の文で、句点の前が常体で終わる文(3.9)
  二重敬語          地の文の「させていただ」「おっしゃられ」(3.9)

前処理: コードフェンスの中・`>` の引用の行・インラインのコード・「」『』の中は検査しない。常体の文末は、箇条の項目
(体言止めや手順の文を書く場所)・表の行・括弧の中を数えず、応答詞の文(「はい。」「推奨: はい。」)も数えない。

入出力の契約:
  標準入力  UTF-8のStopのJSON(`stop_hook_active`・`last_assistant_message` を読む)。
            環境の符号化(PYTHONIOENCODING・ロケール)に依らずUTF-8のバイト列として読む
  exit 0    検査を終えたとき(検出したときもしないときも)
  exit 1    hook自身の想定外の例外。標準エラーに例外の型名だけを1行書く(応答の本文は書かない)
  標準出力  検出したときだけ `{"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": <指示>}}` の
            JSONをASCIIで1つ書く。検出しないときは何も書かない
  標準エラー exit 1のときだけ書く

`stop_hook_active` がtrueなら検査しない(guard_reader_context.pyと同じく、続きの応答を再び続けさせない)。
環境変数 `DEV_SKILLS_BUILD_ITERATION` が `1` のときも検査しない(反復の最後の応答は本人が読まないため)。

UTF-8のJSONのdictとして読めない入力と、`last_assistant_message` が文字列でない入力は何も書かずに通す
(fail-open)。想定外の例外もexit 1(Claude Codeは続けさせない)で通す。
"""

from __future__ import annotations

import enum
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import response_text as rt  # noqa: E402

BUILD_ITERATION = "DEV_SKILLS_BUILD_ITERATION"


class Kind(enum.Enum):
    CLOSING = "closing"
    ESTIMATE = "estimate"
    URL_SPACING = "url_spacing"
    PREAMBLE = "preamble"
    GREETING = "greeting"
    PLAIN = "plain"
    HONORIFIC = "honorific"


# 続きの応答で直せる型。ほかの型は表示した本文を続きで消せないため、次の応答から従わせる
FIXABLE = (Kind.CLOSING, Kind.ESTIMATE, Kind.URL_SPACING)


@dataclass(frozen=True)
class Finding:
    kind: Kind
    text: str


HEAD = "respond 3.1・3.2・3.5・3.6・3.8・3.9の検査: 応答の形が規則から外れている。"
# {words} に当たった語を「」で囲んで差し込む
GUIDE: dict[Kind, str] = {
    Kind.CLOSING: "末尾に追加の申し出({words})がある。結果の文か行動の段落を末尾として1つだけ書く。",
    Kind.ESTIMATE: "根拠の無い推定({words})がある。同じ文か直後の文に「(根拠: …)」を書く。根拠が無ければ「〜と推測します」に直す。",
    Kind.URL_SPACING: "URL({words})の前後が空白か改行で区切られていない。URLの前後に空白を置いた行を書く。",
    Kind.PREAMBLE: "最初の行が前置き({words})で始まる。最初の行に答えか結果を書く。",
    Kind.GREETING: "挨拶か感情の語({words})がある。挨拶・余談・感情の語は書かない。",
    Kind.PLAIN: "常体の文末({words})がある。応答の文は敬体(です・ます)で書く。",
    Kind.HONORIFIC: "尊敬語と謙譲語を重ねた語({words})がある。丁寧語(「します」「言う」)で書く。",
}
FIX_TAIL = (
    "直せる型は、前の応答の本文を繰り返さず、直した文だけを返す。"
    "前の応答の末尾が「次:」の1行か問いの一覧なら、直した文の後にその行を末尾として書くか、答えを待っていると1文で書く。"
)
NEXT_TAIL = "前置き・挨拶・文体の型は、この応答を書き直さず、次の応答から従う。"
TAIL = (
    "ほかのhookも直しを求めていれば、それにも従う。"
    "当たった語が引用・他者へ送る文の下書き・成果物の本文であるなど直す点が無ければ、何も書かずに終える。"
)
WORDS_MAX = 3
WORD_MAX = 40

QUOTED = re.compile(r"「[^「」\n]{0,200}」|『[^『』\n]{0,200}』")
QUOTE_LINE = re.compile(r"[ \t]*>")
LIST_ITEM = re.compile(r"[ \t]*(?:[-*+]|[0-9]+[.)])(?:[ \t]|$)")
TABLE_ROW = re.compile(r"[ \t]*\|")
# 括弧の中(補足・例・根拠)。長さに上限を置き、閉じない括弧で行末まで読み直さない
PAREN = re.compile(r"[(（][^()（）\n]{0,200}[)）]")

PREAMBLE = re.compile(r"[ \t]*(?:了解|承知|わかりました|分かりました|かしこまりました|まず(?:は)?考え)")
GREETING = re.compile(r"[ \t]*(?:こんにちは|こんばんは|おはようございます|お疲れさまです|お疲れ様です)")
OOPS = re.compile(r"おっと")
CLOSING = re.compile(r"お気軽に|ご不明な?点|何かあれば[^。\n]{0,30}(?:ください|どうぞ)|他に[^。\n]{0,20}あれば")
ESTIMATE = re.compile(r"推定します")
EVIDENCE = re.compile(r"根拠")
HONORIFIC = re.compile(r"させていただ|おっしゃられ")
# 敬体の文末。常体の文末より先に照らす(「ください」「でしょう」を常体の「い」「う」に数えない)
POLITE_END = re.compile(r"(?:です|ます|でした|ました|ません|ください|下さい|でしょう|ましょう|ですか|ますか|ませんか|でしょうか)$")
PLAIN_END = re.compile(r"(?:る|た|だ|い|う|ず)$")
# 応答詞だけの文(「はい。」「推奨: はい。」)。3.10の問いの答えの形で、敬体にしない
ANSWER = re.compile(r"(?:^|[:：][ \t]*)(?:はい|いいえ)$")
SENTENCE_TRAIL = " \t)）」』*_"
# URLの直前に置いてよい文字(空白・行頭・ASCIIの開き括弧と区切り)
URL_OPENERS = " \t(<[\"'"
URL = re.compile(r"(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]*://\S+")
# Markdownのリンクの宛先と自動リンク(`](url)`・`<url>`)。表示にURLが出ないか、区切りが記法で決まる
MD_LINK = re.compile(r"\]\([^()\s]{0,2000}\)")
AUTOLINK = re.compile(r"<[A-Za-z][A-Za-z0-9+.-]*://[^\s<>]{0,2000}>")
# URLの続きに付いた日本語の文字・全角の記号(「。」「)」)。日本語を含むURLも当たるので知らせるにとどめる
NON_ASCII = re.compile(r"[^\x00-\x7f]")
# 伏せた部分に置く文字。日本語・英数字・空白・句読点のどれでもない
FILL = "\x00"


def fill(text: str, pattern: re.Pattern[str], ch: str = FILL) -> str:
    """当たった部分を同じ長さのchにする(当たった位置を元の行のまま保つ)。"""
    return pattern.sub(lambda m: ch * len(m.group(0)), text)


def prose(message: str) -> list[str]:
    """コードフェンスの外で、`>` の引用でない行(元のまま)。"""
    return [line for line in rt.prose_lines(message) if line is not None and not QUOTE_LINE.match(line)]


def plain_text(line: str) -> str:
    """インラインのコードと「」『』の中をFILLにした行。"""
    return fill(fill(rt.blank_code_spans(line), rt.URL), QUOTED)


def first_line(lines: list[str]) -> str:
    return next((line for line in lines if line.strip()), "")


def preamble(lines: list[str]) -> list[Finding]:
    m = PREAMBLE.match(plain_text(first_line(lines)))
    return [Finding(Kind.PREAMBLE, m.group(0).strip())] if m else []


def greeting(lines: list[str]) -> list[Finding]:
    found = []
    m = GREETING.match(plain_text(first_line(lines)))
    if m:
        found.append(Finding(Kind.GREETING, m.group(0).strip()))
    if any(OOPS.search(plain_text(line)) for line in lines):
        found.append(Finding(Kind.GREETING, "おっと"))
    return found


def closing(lines: list[str]) -> list[Finding]:
    last = next((line for line in reversed(lines) if line.strip()), "")
    m = CLOSING.search(plain_text(last))
    return [Finding(Kind.CLOSING, last.strip())] if m else []


def sentences(lines: list[str], parens: bool = False) -> list[tuple[str, str]]:
    """(元の文, 前処理の後の文) を「。」と改行で分けて返す。空の文は数えない。parensなら括弧の中も伏せてから分ける。"""
    found = []
    for line in lines:
        view = fill(plain_text(line), PAREN) if parens else plain_text(line)
        start = 0
        for end in [i + 1 for i, c in enumerate(view) if c == "。"] + [len(view)]:
            if line[start:end].strip():
                found.append((line[start:end], view[start:end]))
            start = end
    return found


def estimates(lines: list[str]) -> list[Finding]:
    found = []
    split = sentences(lines)
    for i, (raw, view) in enumerate(split):
        if not ESTIMATE.search(view) or EVIDENCE.search(raw):
            continue
        if i + 1 < len(split) and EVIDENCE.search(split[i + 1][0]):
            continue
        found.append(Finding(Kind.ESTIMATE, raw.strip()))
    return found


def url_spacing(lines: list[str]) -> list[Finding]:
    found = []
    for line in lines:
        view = fill(fill(fill(rt.blank_code_spans(line), MD_LINK), AUTOLINK), QUOTED)
        for m in URL.finditer(view):
            before = view[m.start() - 1] if m.start() else " "
            if (before not in URL_OPENERS and before != FILL and not before.isascii()) or NON_ASCII.search(m.group(0)):
                found.append(Finding(Kind.URL_SPACING, line[max(0, m.start() - 1):m.end()].strip()))
    return found


def plain_endings(lines: list[str]) -> list[Finding]:
    """箇条・表の外の地の文で、句点で終わる常体の文を返す。括弧の中と応答詞の文は数えない。"""
    found = []
    body_lines = [line for line in lines if not LIST_ITEM.match(line) and not TABLE_ROW.match(line)]
    for raw, view in sentences(body_lines, parens=True):
        text = view.strip()
        if not text.endswith("。"):
            continue
        body = text[:-1].rstrip(SENTENCE_TRAIL + FILL)
        if not body or ANSWER.search(body) or POLITE_END.search(body):
            continue
        if PLAIN_END.search(body):
            found.append(Finding(Kind.PLAIN, raw.strip()))
    return found


def honorifics(lines: list[str]) -> list[Finding]:
    return [Finding(Kind.HONORIFIC, m.group(0)) for line in lines for m in HONORIFIC.finditer(plain_text(line))]


def findings(message: str) -> list[Finding]:
    """当たった語を、型ごとに応答の中の順で返す。"""
    lines = prose(message)
    return (
        closing(lines) + estimates(lines) + url_spacing(lines)
        + preamble(lines) + greeting(lines) + plain_endings(lines) + honorifics(lines)
    )


def shown(finding: Finding) -> str:
    """当たった語をWORD_MAX字で切る。常体の文末と推定は文末を残すため先頭を切る。"""
    text = finding.text
    if len(text) <= WORD_MAX:
        return text
    return "…" + text[-WORD_MAX:] if finding.kind in (Kind.PLAIN, Kind.ESTIMATE) else text[:WORD_MAX] + "…"


def feedback(found: list[Finding]) -> str:
    parts = [HEAD]
    kinds = {f.kind for f in found}
    for kind, guide in GUIDE.items():
        words = [shown(f) for f in found if f.kind is kind][:WORDS_MAX]
        if words:
            parts.append(guide.format(words="・".join(f"「{w}」" for w in words)))
    if kinds & set(FIXABLE):
        parts.append(FIX_TAIL)
    if kinds - set(FIXABLE):
        parts.append(NEXT_TAIL)
    parts.append(TAIL)
    return "".join(parts)


def main() -> int:
    payload = rt.read_payload(sys.stdin.buffer)
    if payload is None or payload.get("stop_hook_active") or os.environ.get(BUILD_ITERATION) == "1":
        return 0
    message = payload.get("last_assistant_message")
    if not isinstance(message, str):
        return 0
    found = findings(message)
    if found:
        json.dump({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": feedback(found)}}, sys.stdout)
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:  # noqa: BLE001  hook自身の不具合で応答に続きを付けない(fail-open)。本文は書かない
        print(f"guard_response_form: 内部エラー {type(e).__name__}", file=sys.stderr)
        code = 1
    sys.exit(code)
