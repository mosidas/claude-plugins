#!/usr/bin/env python3
"""check_html.py — HTML の資料と図の閲覧ページを検査し、撮影する。標準ライブラリだけで動く。

使い方:
    python3 check_html.py <page.html> [--md SECTION.md ...] [--svg FIGURE.svg ...] [--png OUT.png]
        [--viewer] [--static] [--timeout SEC]

静的な検査(HTML を読むだけ):
    外部の資源の読み込み・SVG をインラインで埋め込まない形・1ページの中の id の重複・
    複数の図の <style> の要素型セレクターと :root・<script> の構文(node --check)・
    節の .md と図の .svg に対する表と図の欠け、を止める。
    見出しの欠け・相対パスの参照・JavaScript が付けないと見えない本文・<summary> の操作の語・
    一覧の省略の語・data-id の無い図・図の外に当たる class、を注意に返す。
    --viewer は draw-diagram の svg.md 8. の図の閲覧ページとして静的な検査だけを行い、<script> を止める。

表示の検査(Chrome で開く。--static か Chrome が無ければ行わない):
    幅1280・幅390のページの横スクロール、表の面と枠線、JavaScript を無効にした表示で見えない本文を止める。
    折りたたみの面・図の縮小による文字の潰れ・本文の行幅・タブの表示先を注意に返す。
    --png を渡すと、幅1280と幅390と JavaScript 無効の幅1280を並べた1枚を、draw-diagram の
    render.py の screenshot() でウィンドウ幅1700で撮る。止める指摘があっても撮る。

止める指摘があれば exit 1、無ければ exit 0。注意と、行わなかった検査は標準エラーに `注意:` の行で出す。
"""

from __future__ import annotations

import argparse
import dataclasses
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

_SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SKILLS / "draw-diagram" / "scripts"))
sys.path.insert(0, str(_SKILLS / "write" / "scripts"))
import lint  # noqa: E402
import render  # noqa: E402

FRAME_WIDTHS = (1280, 390)
WINDOW_WIDTH = 1700
MIN_FONT_PX = 11  # svg.md 10. の本文の文字の下限


@dataclasses.dataclass(frozen=True)
class Finding:
    stop: bool
    message: str


# ---------------------------------------------------------------------------
# HTML の木
# ---------------------------------------------------------------------------

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# 閉じタグを省いても次の同じ要素の開始で閉じる要素
_AUTO_CLOSE = {"li": {"li"}, "p": {"p"}, "td": {"td", "th"}, "th": {"td", "th"}, "tr": {"tr"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "option": {"option"}}
_NO_TEXT = {"script", "style", "template"}


@dataclasses.dataclass(eq=False)
class Node:
    tag: str
    attrs: dict[str, str]
    parent: Node | None = None
    line: int = 0
    children: list = dataclasses.field(default_factory=list)  # Node か str

    def iter(self):
        yield self
        for c in self.children:
            if isinstance(c, Node):
                yield from c.iter()

    def ancestors(self):
        p = self.parent
        while p is not None:
            yield p
            p = p.parent

    def raw_text(self) -> str:
        return "".join(c for c in self.children if isinstance(c, str))

    def text(self) -> str:
        parts = []
        for c in self.children:
            if isinstance(c, str):
                parts.append(c)
            elif c.tag not in _NO_TEXT:
                parts.append(c.text())
        return " ".join("".join(parts).split())

    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", {})
        self.cur = self.root

    def handle_starttag(self, tag: str, attrs: list) -> None:
        closes = _AUTO_CLOSE.get(tag)
        if closes and self.cur.tag in closes:
            self.cur = self.cur.parent or self.root
        node = Node(tag, {k: v or "" for k, v in attrs}, self.cur, self.getpos()[0])
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.cur.children.append(Node(tag, {k: v or "" for k, v in attrs}, self.cur, self.getpos()[0]))

    def handle_endtag(self, tag: str) -> None:
        for node in [self.cur, *self.cur.ancestors()]:
            if node.tag == tag:
                self.cur = node.parent or self.root
                return

    def handle_data(self, data: str) -> None:
        self.cur.children.append(data)


def parse_html(text: str) -> Node:
    builder = _Builder()
    builder.feed(text)
    builder.close()
    return builder.root


def root_svgs(doc: Node) -> list[Node]:
    return [n for n in doc.iter() if n.tag == "svg" and not any(a.tag == "svg" for a in n.ancestors())]


# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------

_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_GROUP_AT_RULES = {"media", "supports", "layer", "container", "document"}
_CSS_URL = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE)
_CSS_IMPORT = re.compile(r"@import\b", re.IGNORECASE)


def css_rules(css: str) -> list[str]:
    """CSS の規則のセレクターを順に返す。@media などの中にも入り、@keyframes・@font-face は読まない。"""
    css = _CSS_COMMENT.sub("", css)
    out: list[str] = []
    i = 0
    while True:
        j = css.find("{", i)
        if j < 0:
            return out
        prelude = css[i:j].rsplit(";", 1)[-1].rsplit("}", 1)[-1].strip()
        depth, k = 1, j + 1
        while k < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        body = css[j + 1 : k - 1]
        if prelude.startswith("@"):
            name = re.match(r"@([\w-]+)", prelude)
            if name and name.group(1).lower() in _GROUP_AT_RULES:
                out += css_rules(body)
        elif prelude:
            out.append(prelude)
        i = k


def _split_top(text: str, seps: str) -> list[str]:
    """括弧の外の区切りで分ける。"""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif depth == 0 and ch in seps:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def leftmost_compound(selector: str) -> str:
    """セレクターの最も左の複合セレクター(子孫・子・兄弟の結合子の前)を返す。"""
    selector = selector.strip()
    return _split_top(selector, " >+~\t\n")[0]


def unscoped_reason(selector: str) -> str | None:
    """図の外にも当たる書き方なら、その部分(`text`・`:root` など)を返す。id で始まるセレクターは図の中に留まる。"""
    compound = leftmost_compound(selector)
    if ":root" in compound:
        return ":root"
    if "#" in compound:
        return None
    m = re.match(r"[A-Za-z][\w-]*|\*", compound)
    return m.group() if m else None


# ---------------------------------------------------------------------------
# URL
# ---------------------------------------------------------------------------

_SCHEME = re.compile(r"^\s*([A-Za-z][A-Za-z0-9+.-]*):")
_INLINE_SCHEMES = {"data", "about", "javascript", "blob"}
_NO_LOAD_SCHEMES = {"mailto", "tel"}


def url_kind(url: str) -> str:
    """inline(# か data: など)・network(ネットワークから読む)・local(相対パスか file:)・other のどれか。"""
    url = url.strip()
    if not url or url.startswith("#"):
        return "inline"
    if url.startswith("//"):
        return "network"
    m = _SCHEME.match(url)
    if not m:
        return "local"
    scheme = m.group(1).lower()
    if scheme in _INLINE_SCHEMES:
        return "inline"
    if scheme == "file":
        return "local"
    if scheme in _NO_LOAD_SCHEMES:
        return "other"
    return "network"


def is_svg_url(url: str) -> bool:
    url = url.strip()
    if url.lower().startswith("data:image/svg+xml"):
        return True
    return url_kind(url) != "inline" and re.sub(r"[?#].*$", "", url).lower().endswith(".svg")


_LOAD_RELS = {"stylesheet", "icon", "shortcut", "apple-touch-icon", "preload", "prefetch", "modulepreload", "preconnect", "dns-prefetch", "manifest"}
_LOAD_ATTRS = ("src", "data", "poster")
_JS_TYPES = {"", "text/javascript", "application/javascript", "module", "text/ecmascript", "application/ecmascript"}


def _srcset_urls(value: str) -> list[str]:
    return [part.strip().split()[0] for part in value.split(",") if part.strip()]


# ---------------------------------------------------------------------------
# 静的な検査
# ---------------------------------------------------------------------------

MSG_INLINE = "配布先でネットワークが無くても読めるよう、CSS は <style> に、画像とフォントは data: か本文に入れる"
MSG_SVG_INLINE = "SVG は <img>・<object>・CSS の url() で読まず、<svg> を HTML にインラインで埋め込む"


def _resource_findings(doc: Node, viewer: bool) -> list[Finding]:
    found: list[Finding] = []
    local: list[str] = []
    for n in doc.iter():
        urls: list[tuple[str, str]] = []  # (属性の書き方, URL)
        if n.tag == "link":
            rels = set((n.attrs.get("rel") or "").lower().split())
            href = n.attrs.get("href", "")
            if "stylesheet" in rels and not viewer and url_kind(href) != "inline":
                found.append(Finding(True, f"<link rel=\"stylesheet\" href=\"{href}\"> で CSS を読み込んでいる(HTML の {n.line} 行め)。{MSG_INLINE}"))
                continue
            if rels & _LOAD_RELS:
                urls.append((f"<link rel=\"{n.attrs.get('rel')}\" href>", href))
        if n.tag not in {"a", "link"}:
            for attr in _LOAD_ATTRS:
                if attr in n.attrs:
                    urls.append((f"<{n.tag} {attr}>", n.attrs[attr]))
            if "srcset" in n.attrs:
                urls += [(f"<{n.tag} srcset>", u) for u in _srcset_urls(n.attrs["srcset"])]
            for attr in ("href", "xlink:href"):
                if n.tag in {"image", "use", "feimage"} and attr in n.attrs:
                    urls.append((f"<{n.tag} {attr}>", n.attrs[attr]))
        if n.tag == "a" and "href" in n.attrs and url_kind(n.attrs["href"]) == "local":
            local.append(f"<a href=\"{n.attrs['href']}\">")
        css = n.raw_text() if n.tag == "style" else n.attrs.get("style", "")
        where = "<style>" if n.tag == "style" else f"<{n.tag} style>"
        if css:
            if _CSS_IMPORT.search(_CSS_COMMENT.sub("", css)):
                found.append(Finding(True, f"{where} の @import で CSS を読み込んでいる(HTML の {n.line} 行め)。{MSG_INLINE}"))
            urls += [(f"{where} の url()", m.group(2)) for m in _CSS_URL.finditer(_CSS_COMMENT.sub("", css))]
        for how, url in urls:
            kind = url_kind(url)
            if n.tag in {"img", "object", "embed", "iframe", "source", "input", "image"} or "url()" in how:
                if is_svg_url(url) and not (url.lower().startswith("data:") and "url()" in how):
                    found.append(Finding(True, f"{how} が SVG を指す: {url[:60]}(HTML の {n.line} 行め)。{MSG_SVG_INLINE}"))
                    continue
            if kind == "network":
                found.append(Finding(True, f"{how} がネットワークの資源を読み込む: {url[:80]}(HTML の {n.line} 行め)。{MSG_INLINE}"))
            elif kind == "local":
                local.append(f"{how} {url[:60]}")
    if local:
        shown = "、".join(local[:5]) + (f" ほか{len(local) - 5}件" if len(local) > 5 else "")
        found.append(Finding(False, f"相対パスか file: の参照がある: {shown}。読み手は作業の途中のファイルを開けないので、中間ファイルを参照していないかを確かめる"))
    return found


def _id_findings(doc: Node) -> list[Finding]:
    seen: dict[str, int] = {}
    for n in doc.iter():
        if "id" in n.attrs:
            seen[n.attrs["id"]] = seen.get(n.attrs["id"], 0) + 1
    dup = [f"\"{k}\"({v}個)" for k, v in seen.items() if v > 1]
    if not dup:
        return []
    return [
        Finding(
            True,
            "1ページの中で id が重複している: " + "、".join(dup[:10])
            + "。id を1ページの中で一意にする。図の id は、それを指す url(#…)・href と一緒に図ごとの接頭辞(arrow-mechanism-3 など)を付ける",
        )
    ]


def _svg_style_findings(doc: Node) -> list[Finding]:
    svgs = root_svgs(doc)
    if len(svgs) < 2:
        return []
    found: list[Finding] = []
    leaks: list[str] = []
    for no, svg in enumerate(svgs, start=1):
        bad: list[str] = []
        outside = [n for n in doc.iter() if n is not svg and svg not in n.ancestors() and n is not doc]
        for style in (n for n in svg.iter() if n.tag == "style"):
            for prelude in css_rules(style.raw_text()):
                for selector in _split_top(prelude, ","):
                    reason = unscoped_reason(selector)
                    if reason:
                        bad.append(reason)
                        continue
                    compound = leftmost_compound(selector)
                    if "#" in compound:
                        continue
                    classes = set(re.findall(r"\.([\w-]+)", compound))
                    if classes and any(classes <= n.classes() for n in outside):
                        leaks.append(f"図{no}の .{'.'.join(sorted(classes))}")
        if bad:
            names = "、".join(dict.fromkeys(f"`{b}`" for b in bad))
            found.append(
                Finding(
                    True,
                    f"1ページに図が{len(svgs)}つあり、図{no}(HTML の {svg.line} 行めの <svg>)の <style> が {names} を使う。"
                    "要素型セレクターと :root はほかの図とページにも当たる。接頭辞付きの class と図のルート要素(#fig-<basename>)へのセレクターに置き換える",
                )
            )
    if leaks:
        found.append(
            Finding(
                False,
                "図の <style> の class が図の外の要素にも当たる: " + "、".join(dict.fromkeys(leaks))
                + "。class に図ごとの接頭辞(box-mechanism-3 など)を付ける",
            )
        )
    return found


def _script_findings(doc: Node, viewer: bool) -> tuple[list[Finding], list[str]]:
    scripts = [n for n in doc.iter() if n.tag == "script"]
    if viewer:
        return [
            Finding(True, f"図の閲覧ページに <script> がある(HTML の {n.line} 行め)。図の閲覧ページは CSS だけで書き、<script> を使わない")
            for n in scripts
        ], []
    inline = [n for n in scripts if "src" not in n.attrs and (n.attrs.get("type") or "").strip().lower() in _JS_TYPES and n.raw_text().strip()]
    if not inline:
        return [], []
    node = shutil.which("node")
    if node is None:
        return [], ["node が見つからないので、<script> の構文を検査していない"]
    found = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, n in enumerate(inline, start=1):
            module = (n.attrs.get("type") or "").strip().lower() == "module"
            path = Path(tmp) / f"script{k}.{'mjs' if module else 'js'}"
            path.write_text(n.raw_text(), encoding="utf-8")
            proc = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            if proc.returncode != 0:
                m = re.search(rf"{re.escape(path.name)}:(\d+)", proc.stderr)
                line = n.line + int(m.group(1)) - 1 if m else n.line
                error = next((l for l in proc.stderr.splitlines() if re.match(r"\w*Error\b", l)), proc.stderr.strip()[-200:])
                found.append(
                    Finding(True, f"<script>(HTML の {n.line} 行めから)に構文誤りがある: HTML の {line} 行め付近、{error}。生成スクリプトの埋め込む JavaScript を直す")
                )
    return found, []


_ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
_TABLE_DELIM = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")


def count_markdown(text: str) -> tuple[int, int]:
    """Markdown の見出し(ATX)と表の数を返す。コードの中は数えない。"""
    lines = lint.mask(text.replace("\r\n", "\n"), " ", quotes=False).split("\n")
    headings = sum(1 for line in lines if _ATX.match(line))
    tables = sum(
        1
        for i in range(1, len(lines))
        if "|" in lines[i] and _TABLE_DELIM.match(lines[i]) and "|" in lines[i - 1] and not _TABLE_DELIM.match(lines[i - 1])
    )
    return headings, tables


def _svg_ids(path: Path) -> set[str]:
    root = ET.parse(path).getroot()
    return {e.get("data-id") for e in root.iter() if e.get("data-id")}


def _coverage_findings(doc: Node, md_paths: list[Path], svg_paths: list[Path]) -> list[Finding]:
    found: list[Finding] = []
    body_nodes = [n for n in doc.iter() if not any(a.tag in _NO_TEXT for a in n.ancestors())]
    if md_paths:
        md_headings = md_tables = 0
        for p in md_paths:
            h, t = count_markdown(lint.read(p))
            md_headings += h
            md_tables += t
        html_headings = sum(1 for n in body_nodes if re.fullmatch(r"h[1-6]", n.tag))
        html_tables = sum(1 for n in body_nodes if n.tag == "table")
        if html_tables < md_tables:
            found.append(
                Finding(True, f"節の Markdown の表は{md_tables}個あるが、HTML の <table> は{html_tables}個しかない。生成スクリプトが表を落としていないかを直し、すべての節・表・図を HTML に入れる")
            )
        if html_headings < md_headings:
            found.append(
                Finding(False, f"節の Markdown の見出しは{md_headings}個あるが、HTML の見出し(h1〜h6)は{html_headings}個しかない。タブの名前に移した見出しでなければ、節を落としていないかを確かめる")
            )
    if svg_paths:
        svgs = root_svgs(doc)
        inline_ids = [{e.attrs["data-id"] for e in s.iter() if e.attrs.get("data-id")} for s in svgs]
        missing = []
        for p in svg_paths:
            try:
                ids = _svg_ids(p)
            except (ET.ParseError, OSError):
                ids = set()
            if ids and not any(ids <= got for got in inline_ids):
                missing.append(p.name)
        if missing:
            found.append(
                Finding(True, "図の SVG がページに無い(data-id がそろう <svg> が無い): " + "、".join(missing) + "。照合済みの SVG をそのままインラインで埋め込む")
            )
        elif len(svgs) < len(svg_paths):
            found.append(
                Finding(True, f"図の SVG を{len(svg_paths)}個渡したが、ページの <svg> は{len(svgs)}個しかない。すべての図をインラインで埋め込む")
            )
    return found


_SUMMARY_VERB = re.compile(r"(?:開く|表示|表示する|見る|閉じる|クリック)[。.]?$")
_OMISSION = re.compile(r"(?:(?:ほか|など)|(?:ほか|他)\s*\d+\s*件|…|\.\.\.)[。.]?$")


def _text_findings(doc: Node) -> list[Finding]:
    found: list[Finding] = []
    for n in doc.iter():
        if n.tag == "summary" and _SUMMARY_VERB.search(n.text()):
            found.append(
                Finding(False, f"<summary> のラベル「{n.text()[:40]}」が操作の文になっている。開いたときに現れる内容を特定する名詞句にする(「候補Bの表を開く」→「候補Bの対応表」)")
            )
    omitted = []
    for n in doc.iter():
        if n.tag in {"li", "td"} and _OMISSION.search(n.text()):
            omitted.append(n.text()[-30:])
        if n.tag in {"ul", "ol"} and n.parent is not None:
            siblings = [c for c in n.parent.children if isinstance(c, Node)]
            k = siblings.index(n)
            if k + 1 < len(siblings) and siblings[k + 1].tag == "p" and _OMISSION.search(siblings[k + 1].text()):
                omitted.append(siblings[k + 1].text()[-30:])
    if omitted:
        found.append(
            Finding(False, "一覧を「ほか」「など」「n件」「…」で省略しているかもしれない: " + "、".join(f"「{t}」" for t in omitted[:5]) + "。一覧は全件を並べる")
        )
    for no, svg in enumerate(root_svgs(doc), start=1):
        has_text = any(e.tag == "text" for e in svg.iter())
        if has_text and not any("data-id" in e.attrs or "data-edge" in e.attrs for e in svg.iter()):
            found.append(
                Finding(False, f"図{no}(HTML の {svg.line} 行めの <svg>)に data-id も data-edge も無い。render.py で照合した SVG をそのまま使っているかを確かめる")
            )
    return found


def _hidden_static_findings(doc: Node) -> list[Finding]:
    hidden = []
    for n in doc.iter():
        style = (n.attrs.get("style") or "").replace(" ", "").lower()
        if ("hidden" in n.attrs or "display:none" in style) and n.text():
            hidden.append(f"<{n.tag}>(HTML の {n.line} 行め)")
    if not hidden:
        return []
    return [
        Finding(False, "hidden 属性か display:none で隠した本文がある: " + "、".join(hidden[:5]) + "。JavaScript が動かなくてもすべての本文と図が見える形にする")
    ]


def static_findings(text: str, viewer: bool = False, md_paths: list[Path] = (), svg_paths: list[Path] = (), chrome: bool = False) -> tuple[list[Finding], list[str]]:
    """静的な検査の指摘と、行わなかった検査の一覧を返す。"""
    doc = parse_html(text)
    found = _resource_findings(doc, viewer) + _id_findings(doc) + _svg_style_findings(doc)
    script_found, skipped = _script_findings(doc, viewer)
    found += script_found + _coverage_findings(doc, list(md_paths), list(svg_paths)) + _text_findings(doc)
    if not chrome:
        found += _hidden_static_findings(doc)
    return found, skipped


# ---------------------------------------------------------------------------
# 表示の検査(Chrome)
# ---------------------------------------------------------------------------

RESULT_ID = "check-html-result"

# 検査のページで動かす。判定はせず、測った値だけを JSON にして書き出す。
MEASURE_JS = r"""
(() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const clear = c => !c || c === 'transparent' || /^rgba\(.*,\s*0\)$/.test(c);
  function frame(id) {
    const f = document.getElementById(id), w = f.contentWindow, d = f.contentDocument, de = d.documentElement;
    const cs = e => w.getComputedStyle(e);
    const own = (el, stop) => { for (let e = el; e; e = e.parentElement) { const c = cs(e).backgroundColor; if (!clear(c)) return c; if (e === stop) break; } return null; };
    const behind = el => { for (let e = el; e; e = e.parentElement) { const c = cs(e).backgroundColor; if (!clear(c)) return c; } return 'rgb(255, 255, 255)'; };
    const border = el => { const s = cs(el); return ['Top', 'Right', 'Bottom', 'Left'].some(k => parseFloat(s['border' + k + 'Width']) > 0 && !['none', 'hidden'].includes(s['border' + k + 'Style'])); };
    const visible = el => el.getClientRects().length > 0 && cs(el).visibility !== 'hidden';
    const scroller = el => { for (let e = el.parentElement; e && e !== d.body; e = e.parentElement) { if (['auto', 'scroll'].includes(cs(e).overflowX)) return true; } return false; };
    const r = { scrollWidth: de.scrollWidth, clientWidth: de.clientWidth, height: Math.ceil(Math.max(de.scrollHeight > de.clientHeight ? de.scrollHeight : 0, d.body ? d.body.getBoundingClientRect().bottom + parseFloat(cs(d.body).marginBottom) : 0)), scripts: d.querySelectorAll('script').length };
    r.overflow = [...d.body.querySelectorAll('*')].filter(e => { const b = e.getBoundingClientRect(); return b.right > de.clientWidth + 1 && !scroller(e) && e.parentElement.getBoundingClientRect().right <= de.clientWidth + 1; }).slice(0, 3).map(e => ({ tag: e.tagName.toLowerCase(), text: clean(e.textContent).slice(0, 30), right: Math.round(e.getBoundingClientRect().right) }));
    r.tables = [...d.querySelectorAll('table')].map(t => { const cells = [...t.querySelectorAll('td, th')]; return { text: clean(t.textContent).slice(0, 30), behind: behind(t.parentElement), cells: [...new Set(cells.map(c => own(c, t)))], border: border(t) || cells.some(border) }; });
    r.details = [...d.querySelectorAll('details')].map(e => { const s = e.querySelector('summary'); return { text: clean(s ? s.textContent : '').slice(0, 30), own: own(e, e) || (s ? own(s, s) : null), behind: behind(e.parentElement) }; });
    const roots = [...d.querySelectorAll('svg')].filter(s => !s.parentElement.closest('svg'));
    r.svgs = roots.map((s, i) => { const fonts = [...s.querySelectorAll('text')].map(t => parseFloat(cs(t).fontSize)).filter(x => x > 0); return { index: i + 1, width: s.getBoundingClientRect().width, viewBoxWidth: s.viewBox && s.viewBox.baseVal ? s.viewBox.baseVal.width : 0, minFont: fonts.length ? Math.min(...fonts) : 0, scroller: scroller(s) }; });
    r.narrow = [...d.querySelectorAll('p, li')].filter(e => clean(e.textContent) && !e.closest('table, figure, figcaption, nav, aside, header, footer, summary, blockquote, svg') && visible(e)).filter(e => { const p = e.parentElement, ps = cs(p); if (!['block', 'list-item'].includes(ps.display)) return false; const inner = p.clientWidth - parseFloat(ps.paddingLeft) - parseFloat(ps.paddingRight); return e.getBoundingClientRect().width < inner - 2; }).slice(0, 5).map(e => ({ tag: e.tagName.toLowerCase(), text: clean(e.textContent).slice(0, 30) }));
    r.hidden = [...d.body.querySelectorAll('h1, h2, h3, h4, h5, h6, table, svg, figure, p, li')].filter(e => !(e.tagName.toLowerCase() === 'svg' && e.parentElement.closest('svg')) && (e.tagName.toLowerCase() === 'svg' || clean(e.textContent)) && !(e.closest('details:not([open])') && !e.closest('summary')) && !e.closest('[role="tablist"], button, dialog, [popover], [aria-hidden="true"]') && !visible(e)).map(e => ({ tag: e.tagName.toLowerCase(), text: clean(e.textContent).slice(0, 30) }));
    const tabs = [...d.querySelectorAll('[role="tab"]')];
    r.tabs = tabs.map(t => { const group = tabs.filter(o => o.closest('[role="tablist"]') === t.closest('[role="tablist"]')); t.click(); return { text: clean(t.textContent).slice(0, 30), controls: t.getAttribute('aria-controls'), shown: group.map(o => o.getAttribute('aria-controls')).filter(c => c && d.getElementById(c) && visible(d.getElementById(c))) }; });
    return r;
  }
  window.addEventListener('load', () => {
    const out = {};
    for (const id of ['w1280', 'w390', 'nojs']) { try { out[id] = frame(id); } catch (e) { out[id] = { error: String(e) }; } }
    document.getElementById('RESULT_ID').textContent = JSON.stringify(out);
  });
})();
""".replace("RESULT_ID", RESULT_ID)


def _iframe(frame_id: str, width: int, height: int, page: str, scripts: bool) -> str:
    sandbox = "" if scripts else ' sandbox="allow-same-origin"'
    return f'<iframe id="{frame_id}"{sandbox} style="width:{width}px;height:{height}px;border:1px solid #888;display:block" srcdoc="{html.escape(page, quote=True)}"></iframe>'


def _head(base: str) -> str:
    # srcdoc の iframe は親の base で相対パスを解決するので、ページのディレクトリを base にする
    return f'<head><meta charset="utf-8"><base href="{html.escape(base, quote=True)}"></head>'


def measure_page(page: str, base: str) -> str:
    frames = "".join(
        _iframe(fid, w, 900, page, scripts)
        for fid, w, scripts in (("w1280", 1280, True), ("w390", 390, True), ("nojs", 1280, False))
    )
    return f'<!doctype html><html>{_head(base)}<body>{frames}<pre id="{RESULT_ID}"></pre><script>{MEASURE_JS}</script></body></html>'


def frames_page(page: str, base: str, heights: dict[str, int]) -> tuple[str, int]:
    """撮影用の frames.html と、撮るのに要るウィンドウの高さを返す。"""
    label = 'style="font:13px system-ui,sans-serif;margin:8px 0 4px"'
    top = max(heights["w1280"], heights["w390"])
    body = (
        '<body style="margin:8px;background:#fff">'
        f'<div style="display:flex;gap:12px;align-items:flex-start">'
        f'<div><p {label}>幅1280</p>{_iframe("w1280", 1280, heights["w1280"], page, True)}</div>'
        f'<div><p {label}>幅390</p>{_iframe("w390", 390, heights["w390"], page, True)}</div></div>'
        f'<p {label}>幅1280・JavaScript無効</p>{_iframe("nojs", 1280, heights["nojs"], page, False)}</body>'
    )
    total = top + heights["nojs"] + 120  # 見出しの行・枠線・余白の分を足す
    return f'<!doctype html><html>{_head(base)}{body}</html>', total


def run_measure(page: str, chrome: str, timeout: float, base: str = "about:blank") -> tuple[dict | None, str | None]:
    """Chrome で検査のページを開き、測った値を返す。失敗なら (None, 理由)。"""
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "measure.html"
        harness.write_text(measure_page(page, base), encoding="utf-8")
        try:
            proc = subprocess.run(
                [
                    chrome,
                    "--headless=new",
                    "--disable-gpu",
                    "--disable-crash-reporter",
                    "--hide-scrollbars",
                    f"--user-data-dir={tmp}/profile",
                    f"--window-size={WINDOW_WIDTH},1000",
                    "--virtual-time-budget=5000",
                    "--dump-dom",
                    harness.as_uri(),
                ],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return None, f"Chrome が{timeout:.0f}秒で終わらなかった"
        except OSError as e:
            return None, f"Chrome の起動に失敗した: {e}"
    m = re.search(rf'<pre id="{RESULT_ID}">(.*?)</pre>', proc.stdout, re.DOTALL)
    if not m or not m.group(1).strip():
        tail = "\n".join(proc.stderr.strip().splitlines()[-3:])
        return None, f"Chrome から測った値を読めなかった(exit={proc.returncode}): {tail}"
    try:
        return json.loads(html.unescape(m.group(1))), None
    except json.JSONDecodeError as e:
        return None, f"Chrome から測った値を読めなかった: {e}"


def _color(value: str | None) -> str | None:
    return None if value is None else re.sub(r"\s+", "", value)


def judge(measured: dict) -> list[Finding]:
    """Chrome で測った値から指摘を作る。"""
    found: list[Finding] = []
    for fid, width in (("w1280", 1280), ("w390", 390)):
        r = measured.get(fid) or {}
        if "error" in r:
            found.append(Finding(True, f"幅{width}の表示を測れなかった: {r['error']}"))
            continue
        if r.get("scrollWidth", 0) > r.get("clientWidth", 0) + 1:
            culprits = "、".join(f"<{o['tag']}>「{o['text']}」" for o in r.get("overflow", [])) or "不明"
            found.append(
                Finding(
                    True,
                    f"幅{width}でページが横にスクロールする(内容の幅{r['scrollWidth']}px > {r['clientWidth']}px。はみ出す要素: {culprits})。"
                    "要素を本文の幅に収める。参照用の大きな図は図の枠(overflow-x: auto)の中だけをスクロールさせ、ページの本文は横にスクロールさせない",
                )
            )
    main = measured.get("w1280") or {}
    bad_tables = []
    for t in main.get("tables", []):
        behind = _color(t["behind"])
        no_face = any(c is None or _color(c) == behind for c in t["cells"])
        if no_face or not t["border"]:
            what = "・".join(x for x, bad in (("面", no_face), ("枠線", not t["border"])) if bad)
            bad_tables.append(f"「{t['text']}」の{what}")
    if bad_tables:
        found.append(
            Finding(
                True,
                "表が本文の背景と区別できない: " + "、".join(bad_tables[:5])
                + "。すべての表のセルに本文の背景と違う面の色(トークンの表と折りたたみの面)を塗り、枠線を付ける",
            )
        )
    plain_details = [d["text"] for d in main.get("details", []) if d["own"] is None or _color(d["own"]) == _color(d["behind"])]
    if plain_details:
        found.append(
            Finding(False, "折りたたみの面が本文の背景と同じ: " + "、".join(f"「{t}」" for t in plain_details[:5]) + "。トークンの表と折りたたみの面の色を塗るかを確かめる")
        )
    for s in main.get("svgs", []):
        if s["scroller"] or not s["viewBoxWidth"] or not s["minFont"]:
            continue
        shown = s["width"] / s["viewBoxWidth"] * s["minFont"]
        if shown < MIN_FONT_PX - 0.05:
            found.append(
                Finding(
                    False,
                    f"幅1280で図{s['index']}の最小の文字が{shown:.1f}pxに縮む({MIN_FONT_PX}px 未満)。"
                    "図を縦のスイムレーンに組み替えるか分ける。参照用の大きな図なら縮めずに載せ、図の枠だけを横にスクロールさせる",
                )
            )
    if main.get("narrow"):
        found.append(
            Finding(False, "本文の幅より狭く折り返す段落か箇条がある: " + "、".join(f"<{n['tag']}>「{n['text']}」" for n in main["narrow"]) + "。本文の行幅をページの本文の幅と同じにする")
        )
    nojs = measured.get("nojs") or {}
    if "error" in nojs:
        found.append(Finding(True, f"JavaScript を無効にした表示を測れなかった: {nojs['error']}"))
    elif nojs.get("hidden"):
        items = "、".join(f"<{h['tag']}>「{h['text']}」" for h in nojs["hidden"][:5])
        found.append(
            Finding(
                True,
                f"JavaScript を無効にすると見えない本文・表・図が{len(nojs['hidden'])}個ある: {items}。"
                "JavaScript が付ける class の下でだけ隠し、JavaScript が動かなくてもすべての本文と図が縦に並んで読める形にする",
            )
        )
    tabs = main.get("tabs", [])
    if not tabs and main.get("scripts"):
        found.append(Finding(False, "<script> があるが role=\"tab\" の要素が無く、タブを特定できない。タブがあれば、ブラウザーで開いて各タブを押し、表示先が変わることを確かめる"))
    for t in tabs:
        if not t["controls"]:
            found.append(Finding(False, f"タブ「{t['text']}」に aria-controls が無く、表示先を特定できない。ブラウザーで開いて押し、表示先が変わることを確かめる"))
        elif t["shown"] != [t["controls"]]:
            found.append(Finding(False, f"タブ「{t['text']}」を押した後に見える表示先が {t['shown']} で、指す {t['controls']} だけになっていない。切り替えの JavaScript を確かめる"))
    return found


def png_height(path: Path) -> int:
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">I", head[20:24])[0] if head[:8] == b"\x89PNG\r\n\x1a\n" else 0


def shoot(page: str, base: str, measured: dict, png: Path, timeout: float | None) -> list[Finding]:
    heights = {fid: int((measured.get(fid) or {}).get("height") or 900) for fid in ("w1280", "w390", "nojs")}
    frames, total = frames_page(page, base, heights)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "frames.html"
        path.write_text(frames, encoding="utf-8")
        errors = render.screenshot(str(path), str(png), WINDOW_WIDTH, total, timeout)
    if errors:
        return [Finding(True, f"撮影に失敗した: {e}") for e in errors]
    got = png_height(png)
    if got < total:
        return [Finding(True, f"PNG の高さ({got}px)がページ全体({total}px)に足りない。--timeout を延ばして撮り直す")]
    return []


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="HTML の資料と図の閲覧ページを検査し、撮影する")
    parser.add_argument("html", type=Path, help="生成した HTML")
    parser.add_argument("--md", type=Path, nargs="+", default=[], help="節の Markdown。見出しと表の数を照合する")
    parser.add_argument("--svg", type=Path, nargs="+", default=[], help="図の SVG。ページに埋め込まれているかを照合する")
    parser.add_argument("--viewer", action="store_true", help="draw-diagram の svg.md 8. の図の閲覧ページとして静的な検査だけを行う")
    parser.add_argument("--static", action="store_true", help="Chrome を使わず、静的な検査だけを行う")
    parser.add_argument("--png", type=Path, help="幅1280・幅390・JavaScript 無効の表示を並べた PNG の出力先")
    parser.add_argument("--timeout", type=float, help="Chrome の待ち時間の秒数(既定は DRAW_DIAGRAM_CHROME_TIMEOUT 環境変数か60秒)")
    args = parser.parse_args(argv)

    try:
        page = lint.read(args.html)
    except (OSError, UnicodeDecodeError) as e:
        print(f"HTML を読めない: {e}", file=sys.stderr)
        return 1

    chrome = os.environ.get("CHROME_BIN", render.DEFAULT_CHROME)
    # 図の閲覧ページの規則(svg.md 8.)は HTML を読めば決まるので、Chrome を使わない
    use_chrome = not args.static and not args.viewer and os.path.exists(chrome)
    found, skipped = static_findings(page, args.viewer, args.md, args.svg, chrome=use_chrome)
    if not args.viewer and not args.md:
        skipped.append("--md を渡していないので、節の見出しと表の数を照合していない")
    if args.png and render.png_in_worktree(args.png):
        found.append(Finding(True, f"PNG の出力先 {args.png} が git の作業木の中にある。PNG は生成物なので、リポジトリの外の一時ディレクトリへ出す"))

    if args.viewer and args.png:
        skipped.append("図の閲覧ページは撮影しない。図は render.py の --png で撮る")
    if use_chrome:
        timeout = render._default_chrome_timeout() if args.timeout is None else args.timeout
        base = args.html.resolve().parent.as_uri() + "/"
        measured, error = run_measure(page, chrome, timeout, base)
        if measured is None:
            found.append(Finding(True, f"Chrome で表示を測れなかった: {error}。サンドボックスの外で実行するか、--static で静的な検査だけを行う"))
        else:
            found += judge(measured)
            # 止める指摘があっても撮る。直す箇所を PNG で見られるようにする
            if args.png and not render.png_in_worktree(args.png):
                found += shoot(page, base, measured, args.png, timeout)
    elif not args.viewer:
        why = "--static を指定した" if args.static else f"Chrome が見つからない({chrome})"
        skipped.append(f"{why}ので、表示の検査(横スクロール・表の面・JavaScript 無効の表示・図の文字・行幅・タブ)と撮影をしていない")

    if args.png and args.png.exists() and use_chrome:
        print(f"PNG: {args.png}")
    for f in found:
        if f.stop:
            print(f.message, file=sys.stderr)
    for f in found:
        if not f.stop:
            print(f"注意: {f.message}", file=sys.stderr)
    for s in skipped:
        print(f"注意: {s}", file=sys.stderr)
    if any(f.stop for f in found):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
