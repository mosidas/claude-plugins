"""check_html.py(write-page の HTML の資料と svg.md 8. の図の閲覧ページの検査)のテスト。

良い例は `fixtures/write-page/page.html` に、収録例の SVG を svg.md 8. のとおり接頭辞を付けて貼って作る。
図の閲覧ページは svg.md 8. の雛形に収録例の SVG をそのまま貼って作る。違反例は、良い例を1か所だけ書き換えて作る。
表示の検査は、測った値を judge() に渡して確かめ、CLI はダミーの Chrome(CHROME_BIN)で確かめる。
実機の Chrome は、起動できるときだけ確かめる。Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import helpers

SCRIPTS = helpers.PLUGIN_ROOT / "skills" / "write-page" / "scripts"
SCRIPT = SCRIPTS / "check_html.py"
EXAMPLES = helpers.PLUGIN_ROOT / "skills" / "draw-diagram" / "references" / "examples"
SVG_MD = helpers.PLUGIN_ROOT / "skills" / "draw-diagram" / "references" / "svg.md"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "write-page" / "page.html"

sys.path.insert(0, str(SCRIPTS))

import check_html  # noqa: E402

SKIPPED = "注意: --static を指定したので"


def prefix_svg(svg: str, name: str) -> str:
    """svg.md 8. のとおり、id と class に図ごとの接頭辞を付け、要素型セレクターと :root を図のルート要素(#fig-<name>)へのセレクターに置き換える。"""
    head, style, tail = re.match(r"(.*?<style>)(.*?)(</style>.*)", svg, re.DOTALL).groups()
    style = re.sub(r"\.([A-Za-z][\w-]*)", rf".\1-{name}", style)
    style = style.replace(":root", f"#fig-{name}")
    style = re.sub(r"(?m)^(\s*)svg \{", rf"\1#fig-{name} {{", style)
    style = re.sub(r"(?m)^(\s*)text \{", rf"\1#fig-{name} text {{", style)
    out = head + style + tail
    out = re.sub(r'class="([^"]*)"', lambda m: 'class="' + " ".join(f"{c}-{name}" for c in m.group(1).split()) + '"', out)
    out = re.sub(r' id="([^"]*)"', rf' id="\1-{name}"', out)
    return re.sub(r"url\(#([\w-]+)\)", rf"url(#\1-{name})", out)


def example(name: str) -> str:
    return (EXAMPLES / f"{name}.svg").read_text(encoding="utf-8")


def good_page(figures: dict[str, str] | None = None) -> str:
    page = FIXTURE.read_text(encoding="utf-8")
    for name in ("mechanism-1", "lane"):
        svg = (figures or {}).get(name, prefix_svg(example(name), name))
        page = page.replace(f"<!-- 図: {name} -->", svg)
    return page


def viewer_page(names: list[str]) -> str:
    """svg.md 8. の雛形に、収録例の SVG をそのまま貼った閲覧ページ。"""
    template = re.search(r"## 8\..*?```html\n(.*?)```", SVG_MD.read_text(encoding="utf-8"), re.DOTALL).group(1)
    start, end = template.index("  <figure"), template.index("</figure>") + len("</figure>")
    figures = "\n".join(f'  <figure class="diagram" id="fig-{n}">\n{example(n)}\n    <figcaption>{n}</figcaption>\n  </figure>' for n in names)
    return template[:start] + figures + template[end:]


def messages(page: str, viewer: bool = False, md: list[Path] = (), svg: list[Path] = ()) -> tuple[list[str], list[str]]:
    """静的な検査の(止める指摘, 注意)を返す。"""
    found, _ = check_html.static_findings(page, viewer, md, svg)
    return [f.message for f in found if f.stop], [f.message for f in found if not f.stop]


class 良い例(helpers.TempDirTestCase):
    def test_良い例は止める指摘も注意も出さずexit_0で終わる(self) -> None:
        page = self.write("page.html", good_page())
        md = self.write("a.md", "# 検査の良い例\n\n## 候補の比較\n\n| 候補 | 費用 |\n| :-- | :-- |\n| 候補A | 月10万円 |\n\n## 図\n")
        svgs = [EXAMPLES / "mechanism-1.svg", EXAMPLES / "lane.svg"]
        proc = helpers.run_script(SCRIPT, page, "--static", "--md", md, "--svg", *svgs)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual([l for l in proc.stderr.splitlines() if not l.startswith(SKIPPED)], [])

    def test_閲覧ページの雛形に収録例を1枚ずつ貼ると何も出さない(self) -> None:
        for svg in sorted(EXAMPLES.glob("*.svg")):
            with self.subTest(svg=svg.name):
                page = self.write(f"{svg.stem}.html", viewer_page([svg.stem]))
                proc = helpers.run_script(SCRIPT, page, "--viewer")
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_閲覧ページの雛形に接頭辞を付けた収録例を2枚貼ると止める指摘を出さない(self) -> None:
        page = viewer_page(["flow", "lane"]).replace(example("flow"), prefix_svg(example("flow"), "flow")).replace(
            example("lane"), prefix_svg(example("lane"), "lane")
        )
        self.assertEqual(messages(page, viewer=True), ([], []))


class 外部の資源(unittest.TestCase):
    def test_外部のCSSとフォントと画像の読み込みを止める(self) -> None:
        cases = {
            "相対パスの stylesheet": '<link rel="stylesheet" href="style.css">',
            "CDN の stylesheet": '<link rel="stylesheet" href="https://cdn.example.com/a.css">',
            "@import": "<style>@import url(base.css);</style>",
            "Web フォント": "<style>@font-face { font-family: X; src: url(https://fonts.example.com/x.woff2); }</style>",
            "CDN の script": '<script src="https://cdn.example.com/a.js"></script>',
            "プロトコル相対の画像": '<img src="//cdn.example.com/a.png" alt="">',
        }
        for name, tag in cases.items():
            with self.subTest(name):
                stops, _ = messages(good_page().replace("</head>", f"{tag}\n</head>"))
                self.assertEqual(len(stops), 1, stops)
                self.assertIn("ネットワークが無くても読める", stops[0])

    def test_インラインのCSSとdataのURLとurlの参照は止めない(self) -> None:
        tag = (
            '<style>.x { background: url(data:image/png;base64,AAAA); } .y { fill: url(#grad); }'
            ' .i { background: url("data:image/svg+xml,%3Csvg%3E%3C/svg%3E"); }</style><img src="data:image/png;base64,AAAA" alt="">'
        )
        self.assertEqual(messages(good_page().replace("</head>", f"{tag}\n</head>"))[0], [])

    def test_図の閲覧ページでは相対パスのstylesheetを注意に留める(self) -> None:
        stops, notes = messages(viewer_page(["flow"]).replace("</head>", '<link rel="stylesheet" href="style.css">\n</head>'), viewer=True)
        self.assertEqual(stops, [])
        self.assertTrue(any("相対パス" in n for n in notes), notes)

    def test_SVGをimgとobjectとCSSのurlで読むと止める(self) -> None:
        cases = {
            "img": '<img src="flow.svg" alt="">',
            "object": '<object data="figures/flow.svg?v=1"></object>',
            "data の SVG": '<img src="data:image/svg+xml,%3Csvg%3E%3C/svg%3E" alt="">',
            "CSS の url()": "<style>.bg { background: url(bg.svg); }</style>",
        }
        for name, tag in cases.items():
            with self.subTest(name):
                stops, _ = messages(good_page().replace("<main>", f"<main>\n{tag}"))
                self.assertEqual(len(stops), 1, stops)
                self.assertIn("インラインで埋め込む", stops[0])

    def test_相対パスのリンクを注意に返しページ内とhttpsのリンクは見ない(self) -> None:
        _, notes = messages(good_page().replace("<main>", '<main>\n<a href="draft.md">下書き</a>'))
        self.assertTrue(any("draft.md" in n for n in notes), notes)
        self.assertEqual(messages(good_page().replace("<main>", '<main>\n<a href="#panel-lane">図</a><a href="https://example.com/">例</a>')), ([], []))


class 複数の図(unittest.TestCase):
    def test_接頭辞の無い図を貼るとidの重複と要素型セレクターとrootを止める(self) -> None:
        stops, _ = messages(good_page({"lane": example("lane"), "mechanism-1": example("mechanism-1")}))
        self.assertTrue(any('"arrow"(2個)' in s for s in stops), stops)
        self.assertTrue(any("`:root`" in s and "`svg`" in s and "`text`" in s for s in stops), stops)

    def test_1つの図に残った要素型セレクターだけを止める(self) -> None:
        lane = prefix_svg(example("lane"), "lane").replace("#fig-lane text {", "text {")
        stops, _ = messages(good_page({"lane": lane}))
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("図2", stops[0])
        self.assertIn("`text`", stops[0])

    def test_mediaの中のrootを止める(self) -> None:
        lane = prefix_svg(example("lane"), "lane")
        lane, count = re.subn(r"(@media \(prefers-color-scheme: dark\) \{\s*)#fig-lane", r"\1:root", lane)
        self.assertEqual(count, 1)
        stops, _ = messages(good_page({"lane": lane}))
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("`:root`", stops[0])

    def test_図が1つならrootと要素型セレクターを止めない(self) -> None:
        page = good_page({"lane": ""})
        page = page.replace(prefix_svg(example("mechanism-1"), "mechanism-1"), example("mechanism-1"))
        self.assertEqual(messages(page)[0], [])

    def test_idで始まるセレクターは図の外に当たるとみなさない(self) -> None:
        lane = prefix_svg(example("lane"), "lane").replace("</style>", ".scroll#fig-lane svg { display: block; }\n</style>", 1)
        self.assertEqual(messages(good_page({"lane": lane})), ([], []))

    def test_idを付けた要素型セレクターは止めない(self) -> None:
        lane = prefix_svg(example("lane"), "lane").replace("#fig-lane {", "svg#fig-lane {", 1)
        self.assertEqual(messages(good_page({"lane": lane}))[0], [])

    def test_図の外に当たるclassを注意に返す(self) -> None:
        mechanism = prefix_svg(example("mechanism-1"), "mechanism-1").replace(".box-mechanism-1 {", ".box {")
        lane = prefix_svg(example("lane"), "lane").replace('class="box-lane', 'class="box box-lane', 1)
        stops, notes = messages(good_page({"mechanism-1": mechanism, "lane": lane}))
        self.assertEqual(stops, [])
        self.assertTrue(any("図1の .box" in n for n in notes), notes)


@unittest.skipUnless(shutil.which("node"), "node が無い")
class スクリプト(unittest.TestCase):
    def test_埋め込んだJavaScriptの構文誤りを行の番号つきで止める(self) -> None:
        page = good_page().replace("show(tabs[0]);", "show(tabs[0];")
        stops, _ = messages(page)
        self.assertEqual(len(stops), 1, stops)
        line = next(i for i, l in enumerate(page.splitlines(), start=1) if "show(tabs[0];" in l)
        self.assertIn(f"HTML の {line} 行め付近", stops[0])

    def test_JSONのscriptとmoduleの構文は正しく読む(self) -> None:
        tags = '<script type="application/json">{"a": 1</script><script type="module">import x from "./x.js"; export const y = x;</script>'
        self.assertEqual(messages(good_page().replace("</body>", f"{tags}\n</body>"))[0], [])

    def test_moduleのscriptはmoduleの構文で読む(self) -> None:
        stops, _ = messages(good_page().replace("</body>", '<script type="module">with (Math) { max(1, 2); }</script>\n</body>'))
        self.assertEqual(len(stops), 1, stops)
        self.assertEqual(messages(good_page().replace("</body>", "<script>with (Math) { max(1, 2); }</script>\n</body>"))[0], [])

    def test_図の閲覧ページのscriptを止める(self) -> None:
        stops, _ = messages(viewer_page(["flow"]).replace("</body>", "<script>1;</script>\n</body>"), viewer=True)
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("CSS だけで書き", stops[0])


class 節と図の欠け(helpers.TempDirTestCase):
    def test_Markdownの表がHTMLより多ければ止め見出しが多ければ注意を返す(self) -> None:
        table = "| a | b |\n| - | - |\n| 1 | 2 |\n"
        md = self.write("a.md", f"# 1\n## 2\n## 3\n## 4\n\n{table}\n{table}")
        stops, notes = messages(good_page(), md=[md])
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("表は2個", stops[0])
        self.assertTrue(any("見出しは4個" in n for n in notes), notes)

    def test_コードの中の表と見出しは数えない(self) -> None:
        md = self.write("a.md", "# 1\n\n```md\n# 2\n| a | b |\n| - | - |\n```\n\n| a | b |\n| - | - |\n")
        self.assertEqual(check_html.count_markdown(md.read_text(encoding="utf-8")), (1, 1))
        self.assertEqual(messages(good_page(), md=[md]), ([], []))

    def test_渡した図がページに無ければ止める(self) -> None:
        stops, _ = messages(good_page(), svg=[EXAMPLES / "mechanism-1.svg", EXAMPLES / "flow.svg"])
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("flow.svg", stops[0])

    def test_渡した図の数より少ないsvgを止める(self) -> None:
        stops, _ = messages(good_page(), svg=[EXAMPLES / "mechanism-1.svg"] * 3)
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("3個渡したが", stops[0])

    def test_接頭辞を付けて貼った図はdata_idで見つける(self) -> None:
        self.assertEqual(messages(good_page(), svg=[EXAMPLES / "mechanism-1.svg", EXAMPLES / "lane.svg"]), ([], []))

    def test_data_idの無い図を注意に返す(self) -> None:
        bare = re.sub(r' data-(?:id|edge)="[^"]*"', "", prefix_svg(example("lane"), "lane"))
        _, notes = messages(good_page({"lane": bare}))
        self.assertTrue(any("図2" in n and "data-id" in n for n in notes), notes)


class 本文の語(unittest.TestCase):
    def test_操作の文のsummaryを注意に返し名詞句は返さない(self) -> None:
        _, notes = messages(good_page().replace("候補Bの対応表", "候補Bの表を開く"))
        self.assertTrue(any("候補Bの表を開く" in n for n in notes), notes)
        self.assertEqual(messages(good_page())[1], [])

    def test_一覧の省略を注意に返し文の中のなどは返さない(self) -> None:
        for tail in ("<li>候補C ほか3件</li>", "<li>候補Cなど</li>", "<li>候補C…</li>"):
            with self.subTest(tail):
                _, notes = messages(good_page().replace("<main>", f"<main>\n<ul><li>候補A</li>{tail}</ul>"))
                self.assertTrue(any("省略" in n for n in notes), notes)
        _, notes = messages(good_page().replace("<main>", "<main>\n<ul><li>候補A</li></ul><p>AやBなどを比べた。</p>"))
        self.assertEqual(notes, [])
        _, notes = messages(good_page().replace("<main>", "<main>\n<ul><li>候補A</li></ul><p>ほかの候補は2. で比べる</p><p>候補A ほか2件</p>"))
        self.assertEqual(notes, [])

    def test_hidden属性で隠した本文を注意に返す(self) -> None:
        _, notes = messages(good_page().replace('<div id="panel-lane" role="tabpanel">', '<div id="panel-lane" role="tabpanel" hidden>'))
        self.assertTrue(any("hidden" in n for n in notes), notes)


def _measured(**changes) -> dict:
    """良い例を幅1280・幅390・JavaScript 無効で測った値の形。"""
    frame = {
        "scrollWidth": 1280,
        "clientWidth": 1280,
        "height": 1400,
        "scripts": 1,
        "overflow": [],
        "tables": [{"text": "候補 費用", "behind": "rgb(255, 255, 255)", "cells": ["rgb(246, 248, 250)"], "border": True}],
        "details": [{"text": "候補Bの対応表", "own": "rgb(246, 248, 250)", "behind": "rgb(255, 255, 255)"}],
        "svgs": [{"index": 1, "width": 960, "viewBoxWidth": 880, "minFont": 11, "scroller": False}, {"index": 2, "width": 1360, "viewBoxWidth": 1360, "minFont": 11, "scroller": True}],
        "narrow": [],
        "hidden": [],
        "tabs": [{"text": "仕組み", "controls": "panel-mechanism", "shown": ["panel-mechanism"]}, {"text": "業務の流れ", "controls": "panel-lane", "shown": ["panel-lane"]}],
    }
    out = {"w1280": copy.deepcopy(frame), "w390": copy.deepcopy(frame) | {"clientWidth": 390, "scrollWidth": 390}, "nojs": copy.deepcopy(frame)}
    for key, value in changes.items():
        fid, field = key.split("__")
        out[fid][field] = value
    return out


def _judged(**changes) -> tuple[list[str], list[str]]:
    found = check_html.judge(_measured(**changes))
    return [f.message for f in found if f.stop], [f.message for f in found if not f.stop]


class 表示の判定(unittest.TestCase):
    def test_良い例の値では何も出さない(self) -> None:
        self.assertEqual(_judged(), ([], []))

    def test_測れなかった表示を止める(self) -> None:
        for fid in ("w1280", "w390", "nojs"):
            with self.subTest(fid):
                measured = _measured()
                measured[fid] = {"error": "TypeError"}
                stops = [f.message for f in check_html.judge(measured) if f.stop]
                self.assertEqual(len(stops), 1, stops)
                self.assertIn("測れなかった", stops[0])

    def test_ページの横スクロールを幅ごとに止める(self) -> None:
        for fid, width in (("w1280", 1280), ("w390", 390)):
            with self.subTest(fid):
                stops, _ = _judged(**{f"{fid}__scrollWidth": width + 300, f"{fid}__overflow": [{"tag": "table", "text": "候補", "right": width + 300}]})
                self.assertEqual(len(stops), 1, stops)
                self.assertIn(f"幅{width}でページが横にスクロールする", stops[0])
                self.assertIn("<table>「候補」", stops[0])
        self.assertEqual(_judged(w390__scrollWidth=391), ([], []))

    def test_表の面か枠線が無ければ止める(self) -> None:
        cases = {
            "面が無い": {"cells": [None]},
            "面が背景と同じ": {"cells": ["rgb(255,255,255)"]},
            "一部のセルだけ面が無い": {"cells": ["rgb(246, 248, 250)", None]},
            "枠線が無い": {"border": False},
        }
        for name, change in cases.items():
            with self.subTest(name):
                table = _measured()["w1280"]["tables"][0] | change
                stops, _ = _judged(w1280__tables=[table])
                self.assertEqual(len(stops), 1, stops)
                self.assertIn("表が本文の背景と区別できない", stops[0])

    def test_カードの上の表は表の後ろの色と比べる(self) -> None:
        table = _measured()["w1280"]["tables"][0] | {"behind": "rgb(246, 248, 250)", "cells": ["rgb(255, 255, 255)"]}
        self.assertEqual(_judged(w1280__tables=[table]), ([], []))
        table = table | {"cells": ["rgb(246, 248, 250)"]}
        self.assertEqual(len(_judged(w1280__tables=[table])[0]), 1)

    def test_折りたたみの面が背景と同じなら注意を返す(self) -> None:
        stops, notes = _judged(w1280__details=[{"text": "候補Bの対応表", "own": None, "behind": "rgb(255, 255, 255)"}])
        self.assertEqual(stops, [])
        self.assertIn("折りたたみの面", notes[0])

    def test_縮んだ図の文字を注意に返しスクロールの枠の中の図は返さない(self) -> None:
        svgs = [{"index": 1, "width": 960, "viewBoxWidth": 1360, "minFont": 11, "scroller": False}]
        stops, notes = _judged(w1280__svgs=svgs)
        self.assertEqual(stops, [])
        self.assertIn("7.8px", notes[0])
        self.assertEqual(_judged(w1280__svgs=[svgs[0] | {"scroller": True}]), ([], []))

    def test_狭く折り返す段落を注意に返す(self) -> None:
        stops, notes = _judged(w1280__narrow=[{"tag": "p", "text": "候補Aと候補Bを比べる"}])
        self.assertEqual(stops, [])
        self.assertIn("本文の行幅", notes[0])

    def test_JavaScript無効で見えない本文を止める(self) -> None:
        stops, _ = _judged(nojs__hidden=[{"tag": "h2", "text": "図"}, {"tag": "svg", "text": ""}])
        self.assertEqual(len(stops), 1, stops)
        self.assertIn("2個", stops[0])

    def test_タブを特定できないか表示先が変わらなければ注意を返す(self) -> None:
        cases = {
            "role=tab が無い": [],
            "aria-controls が無い": [{"text": "仕組み", "controls": None, "shown": []}],
            "表示先が変わらない": [{"text": "業務の流れ", "controls": "panel-lane", "shown": ["panel-mechanism"]}],
            "両方見える": [{"text": "業務の流れ", "controls": "panel-lane", "shown": ["panel-mechanism", "panel-lane"]}],
        }
        for name, tabs in cases.items():
            with self.subTest(name):
                stops, notes = _judged(w1280__tabs=tabs)
                self.assertEqual(stops, [])
                self.assertEqual(len(notes), 1, notes)
        self.assertEqual(_judged(w1280__tabs=[], w1280__scripts=0), ([], []))


# 幅と高さだけが正しい PNG を作る関数。ダミーの Chrome にも同じ本文を書き込む
PNG_CODE = """
import struct, zlib


def _png(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b"")
"""


class ダミーのChrome(helpers.TempDirTestCase):
    """--dump-dom には測った値を、--screenshot には要求された高さか short の高さの PNG を返す Chrome の代わり。"""

    def run_dummy(self, measured: dict, *args: object, short: bool = False) -> subprocess.CompletedProcess:
        values = self.write("measured.json", json.dumps(measured, ensure_ascii=False))
        dummy = self.write(
            "chrome.py",
            f"#!{sys.executable}\n"
            "import html, sys\n"
            + PNG_CODE
            + "args = sys.argv[1:]\n"
            "if '--dump-dom' in args:\n"
            f"    print('<html><body><pre id=\"check-html-result\">' + html.escape(open({str(values)!r}).read()) + '</pre></body></html>')\n"
            "    sys.exit(0)\n"
            "size = next(a for a in args if a.startswith('--window-size=')).split('=')[1].split(',')\n"
            "out = next(a for a in args if a.startswith('--screenshot=')).split('=', 1)[1]\n"
            f"open(out, 'wb').write(_png(int(size[0]), {1 if short else 'int(size[1])'}))\n",
        )
        dummy.chmod(0o755)
        page = self.write("page.html", good_page())
        env = dict(os.environ, CHROME_BIN=str(dummy))
        return subprocess.run([sys.executable, str(SCRIPT), page, *map(str, args)], capture_output=True, text=True, env=env)

    def test_良い例の値ならPNGを撮ってexit_0で終わる(self) -> None:
        png = self.tmp / "out" / "page.png"
        png.parent.mkdir()
        proc = self.run_dummy(_measured(), "--md", self.write("a.md", "# 検査の良い例\n"), "--png", png)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(check_html.png_height(png) >= 1400 * 2, True)

    def test_止める値ならexit_1でもPNGを撮る(self) -> None:
        png = self.tmp / "page.png"
        proc = self.run_dummy(_measured(w390__scrollWidth=700), "--md", self.write("a.md", "# 1\n"), "--png", png)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("幅390でページが横にスクロールする", proc.stderr)
        self.assertTrue(png.exists())

    def test_PNGの高さが足りなければ止める(self) -> None:
        proc = self.run_dummy(_measured(), "--md", self.write("a.md", "# 1\n"), "--png", self.tmp / "page.png", short=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("PNG の高さ", proc.stderr)

    def test_Chromeが無ければ静的な検査だけを行い行わなかった検査を書く(self) -> None:
        page = self.write("page.html", good_page())
        env = dict(os.environ, CHROME_BIN=str(self.tmp / "no-chrome"))
        proc = subprocess.run([sys.executable, str(SCRIPT), page], capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Chrome が見つからない", proc.stderr)
        self.assertIn("--md を渡していない", proc.stderr)

    def test_nodeが無ければ構文を検査していないと書く(self) -> None:
        page = self.write("page.html", good_page().replace("show(tabs[0]);", "show(tabs[0];"))
        empty = self.tmp / "bin"
        empty.mkdir()
        env = dict(os.environ, PATH=str(empty), CHROME_BIN=str(self.tmp / "no-chrome"))
        proc = subprocess.run([sys.executable, str(SCRIPT), page, "--static"], capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("node が見つからないので", proc.stderr)

    def test_PNGの出力先がgitの作業木の中なら止める(self) -> None:
        repo = self.tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=helpers.git_isolated_env())
        proc = self.run_dummy(_measured(), "--md", self.write("a.md", "# 1\n"), "--png", repo / "page.png")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("git の作業木の中", proc.stderr)
        self.assertFalse((repo / "page.png").exists())

    def test_Chromeの出力が読めなければ止める(self) -> None:
        dummy = self.write("chrome.sh", "#!/bin/sh\necho broken\n")
        dummy.chmod(0o755)
        page = self.write("page.html", good_page())
        env = dict(os.environ, CHROME_BIN=str(dummy))
        proc = subprocess.run([sys.executable, str(SCRIPT), page, "--md", self.write("a.md", "# 1\n")], capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Chrome で表示を測れなかった", proc.stderr)


def _chrome_runs() -> bool:
    chrome = os.environ.get("CHROME_BIN", check_html.render.DEFAULT_CHROME)
    return os.path.exists(chrome) and check_html.run_measure("<p>a</p>", chrome, 30)[0] is not None


@unittest.skipUnless(_chrome_runs(), "Chrome を起動できない")
class 実機のChrome(helpers.TempDirTestCase):
    def test_良い例は測っても止めずPNGを撮る(self) -> None:
        page = self.write("page.html", good_page())
        png = self.tmp / "page.png"
        proc = helpers.run_script(SCRIPT, page, "--md", self.write("a.md", "# 検査の良い例\n"), "--png", png)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertGreater(check_html.png_height(png), 1000)

    def test_JavaScriptが無いと隠れる箇条のタブとスクロールの枠の中の縮んだ図は見ない(self) -> None:
        page = good_page().replace('<div class="tablist" role="tablist">', '<ul class="tablist" role="tablist"><li>').replace(
            '業務の流れ</button>\n    </div>', '業務の流れ</button></li>\n    </ul>'
        )
        page = page.replace(".scroll svg { width: 1360px;", ".scroll svg { width: 900px;")
        proc = helpers.run_script(SCRIPT, self.write("page.html", page), "--md", self.write("a.md", "# 1\n"))
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_面の無い表と横にはみ出す要素とJavaScriptが無いと見えない本文を止める(self) -> None:
        page = good_page().replace("th, td { background: var(--surface);", "th, td {")
        page = page.replace("<h2>図</h2>", '<h2>図</h2><div style="width: 1600px">はみ出す帯</div>')
        page = page.replace(".tablist { display: none; }", ".tablist { display: none; } #panel-lane { display: none; }")
        proc = helpers.run_script(SCRIPT, self.write("page.html", page), "--md", self.write("a.md", "# 1\n"))
        self.assertEqual(proc.returncode, 1)
        for needle in ("幅1280でページが横にスクロールする", "幅390でページが横にスクロールする", "表が本文の背景と区別できない", "JavaScript を無効にすると見えない"):
            self.assertIn(needle, proc.stderr)


if __name__ == "__main__":
    unittest.main()
