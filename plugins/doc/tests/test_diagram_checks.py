"""render.py が照合の後に当てる書式の検査(skills/draw-diagram/scripts/diagram_checks.py)のテスト。

収録例の写しを一時ディレクトリに置き、1か所だけ規則に反するよう書き換えた図で検出し、元の図で検出しないことを対で確かめる。
exit code と標準エラーは render.py をサブプロセスで走らせて確かめる。Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import helpers

SKILL = helpers.PLUGIN_ROOT / "skills" / "draw-diagram"
SCRIPT = SKILL / "scripts" / "render.py"
EXAMPLES = SKILL / "references" / "examples"
SVG_MD = SKILL / "references" / "svg.md"

sys.path.insert(0, str(SKILL / "scripts"))

import diagram_checks  # noqa: E402

# SKILL.md 4. のとおり、収録例ごとに渡す形式と対の図
EXAMPLE_ARGS = {
    "concept-2x2": ["--form", "single"],
    "concept-callout": ["--form", "single"],
    "flow": ["--form", "doc"],
    "lane": ["--form", "doc"],
    "mechanism-1": ["--form", "doc"],
    "mechanism-2": ["--form", "doc"],
    "mechanism-3": ["--form", "doc"],
    "mechanism-slide-1": ["--form", "slide"],
    "mechanism-slide-2": ["--form", "slide"],
    "mechanism-slide-3": ["--form", "slide"],
    "structure-as-is": ["--form", "doc", "--pair", "structure-to-be.svg"],
    "structure-to-be": ["--form", "doc", "--pair", "structure-as-is.svg"],
}


def split(stderr: str) -> tuple[list[str], list[str]]:
    """標準エラーを (止める指摘, 注意) に分ける。"""
    lines = [line for line in stderr.splitlines() if line.strip()]
    notes = [line for line in lines if line.startswith("注意: ")]
    return [line for line in lines if not line.startswith("注意: ")], notes


class ExampleTest(unittest.TestCase):
    def test_収録例12対はSKILL_mdの引数で止める指摘も注意も出さない(self) -> None:
        stems = sorted(p.stem for p in EXAMPLES.glob("*.svg"))
        self.assertEqual(stems, sorted(EXAMPLE_ARGS))
        for stem, args in EXAMPLE_ARGS.items():
            with self.subTest(stem=stem):
                args = [str(EXAMPLES / a) if a.endswith(".svg") else a for a in args]
                proc = helpers.run_script(SCRIPT, EXAMPLES / f"{stem}.mmd", EXAMPLES / f"{stem}.svg", *args)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(split(proc.stderr), ([], []))

    def test_収録例は引数なしでも止める指摘を出さない(self) -> None:
        for stem in EXAMPLE_ARGS:
            with self.subTest(stem=stem):
                proc = helpers.run_script(SCRIPT, EXAMPLES / f"{stem}.mmd", EXAMPLES / f"{stem}.svg")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                stops, notes = split(proc.stderr)
                self.assertEqual(stops, [])
                # As-Is の図の右の空きは、--pair で To-Be と合わせて見るときだけ規則に当たらない(svg.md 14.)
                expected = 1 if stem == "structure-as-is" else 0
                self.assertEqual(len(notes), expected, notes)


class ConstantsTest(unittest.TestCase):
    """検査が持つ svg.md の値が、svg.md の本文と一致する。"""

    text = SVG_MD.read_text(encoding="utf-8")

    def test_色トークンはsvg_mdの2のrootと一致する(self) -> None:
        roots = re.findall(r":root\s*\{([^}]*)\}", self.text)
        light = dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})", roots[0]))
        dark = dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})", roots[1]))
        self.assertEqual(diagram_checks.LIGHT_TOKENS, light)
        self.assertEqual(diagram_checks.DARK_TOKENS, dark)

    def test_書体はsvg_mdの8の閲覧ページの雛形と一致する(self) -> None:
        self.assertIn(f"font-family: {diagram_checks.FONT_FAMILY};", self.text)

    def test_部品のclassはsvg_mdの11の導入の文と表の1列目と一致する(self) -> None:
        section = re.search(r"^## 11\. .*?(?=^## 12\. )", self.text, re.M | re.S).group(0)
        intro = re.search(r"の ?class\(([^)]*)\)に加えて", section).group(1)
        self.assertEqual(set(re.findall(r"`([a-z][\w-]*)`", intro)), set(diagram_checks.BASE_CLASSES))
        listed = set()
        for cell in re.findall(r"^\| `([^|]+?) \|", section, re.M):
            cell = "`" + cell
            span = re.fullmatch(r"`([a-z-]+)(\d+)`〜`\1(\d+)`", cell)
            listed |= {f"{span.group(1)}{i}" for i in range(int(span.group(2)), int(span.group(3)) + 1)} if span else set(
                re.findall(r"`([a-z][\w-]*)`", cell)
            )
        self.assertEqual(listed, set(diagram_checks.PART_CLASSES))

    def test_部品のclassの塗りと線はsvg_mdの11の表と一致する(self) -> None:
        section = re.search(r"^## 11\. .*?(?=^## 12\. )", self.text, re.M | re.S).group(0)
        for row in re.findall(r"^\| `([a-z][\w-]*)`[^|]*\|[^|]*\| ([^|]*) \|", section, re.M):
            name, paint = row
            if name == "actor-1":
                continue
            spec = diagram_checks.PART_CLASSES[name]
            # hot の塗り --hot-bg は box・chip と併記したときだけなので、検査が別に見る
            tokens = [t for t in re.findall(r"`(--[\w-]+)`", paint) if not (name == "hot" and t == "--hot-bg")]
            with self.subTest(name=name):
                for token in tokens:
                    self.assertIn(f"var:{token}", spec.values())


class ModelTest(unittest.TestCase):
    def test_位置を持つtspanは1行ずつの文字にする(self) -> None:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            '<text x="10" y="20">頭<tspan x="10" dy="16">一</tspan><tspan x="30" y="60">二</tspan></text></svg>'
        )
        texts = diagram_checks.build_model(text=svg).texts
        self.assertEqual([(t.content, t.x, t.y) for t in texts], [("頭", 10, 20), ("一", 10, 36), ("二", 30, 60)])

    def test_二次ベジェの外形は制御点の側へ曲がる(self) -> None:
        (seg,) = diagram_checks.path_segments("M0,0 Q10,0 10,10")
        self.assertEqual(seg.cmd, "Q")
        self.assertEqual(len(seg.points), 12)
        self.assertAlmostEqual(seg.points[5][0], 7.5)
        self.assertAlmostEqual(seg.points[5][1], 2.5)


class MutationCase(helpers.TempDirTestCase):
    """収録例を写して書き換え、render.py を走らせる。"""

    def copy(self, *stems: str) -> None:
        for stem in stems:
            for ext in (".mmd", ".svg"):
                shutil.copy(EXAMPLES / f"{stem}{ext}", self.tmp / f"{stem}{ext}")

    def edit(self, name: str, old: str, new: str, count: int = 1) -> None:
        path = self.tmp / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text, f"{name} に書き換える箇所が無い")
        path.write_text(text.replace(old, new, count), encoding="utf-8")

    def run_render(self, stem: str, *args: object, env: dict | None = None) -> tuple[int, list[str], list[str]]:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.tmp / f"{stem}.mmd"), str(self.tmp / f"{stem}.svg"), *map(str, args)],
            capture_output=True,
            text=True,
            env=env,
        )
        stops, notes = split(proc.stderr)
        return proc.returncode, stops, notes

    def assertStop(self, stem: str, needle: str, *args: object) -> None:
        code, stops, _notes = self.run_render(stem, *args)
        self.assertEqual(code, 1, stops)
        self.assertAnyContains(stops, needle)

    def assertNote(self, stem: str, needle: str, *args: object) -> None:
        code, stops, notes = self.run_render(stem, *args)
        self.assertEqual((code, stops), (0, []))
        self.assertAnyContains(notes, needle)

    def assertClean(self, stem: str, *args: object) -> None:
        code, stops, notes = self.run_render(stem, *args)
        self.assertEqual((code, stops, notes), (0, [], []))


class MmdCheckTest(MutationCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy("flow")

    def test_見た目の記述の行とinitを止める(self) -> None:
        for line in ("  style pr fill:#f00", "  classDef hot fill:#f00", "  class pr hot", "  linkStyle 0 stroke:#f00", "  click pr call x()", "%%{init: {'theme': 'dark'}}%%"):
            with self.subTest(line=line):
                self.copy("flow")
                self.edit("flow.mmd", "  request -->", f"{line}\n  request -->")
                self.assertStop("flow", "見た目")
        self.copy("flow")
        self.edit("flow.mmd", '  pr["実装して PR を作る"]', '  pr["実装して PR を作る"]:::hot')
        self.assertStop("flow", "見た目の記述 `:::`")

    def test_idがstyleやclickのノードの行は見た目の記述とみなさない(self) -> None:
        for line in ('  click["押す"]', '  click["押す"] --> pr', "  style --> pr", "  class --- pr", "  pr --> click"):
            with self.subTest(line=line):
                text = (EXAMPLES / "flow.mmd").read_text(encoding="utf-8").replace("  request -->", f"{line}\n  request -->", 1)
                self.assertEqual([f.message for f in diagram_checks.check_mmd(text) if "見た目" in f.message], [])

    def test_ノードのラベルのclassという語は見た目の記述とみなさない(self) -> None:
        self.edit("flow.mmd", '"作業を依頼する"', '"class を依頼する"')
        self.assertClean("flow", "--form", "doc")

    def test_括弧を含む辺ラベルが二重引用符の外なら止める(self) -> None:
        self.edit("flow.mmd", '-->|"依頼"|', "-->|依頼(仮)|")
        self.assertStop("flow", "二重引用符で囲まれていない")

    def test_括弧を含む辺ラベルを二重引用符で囲めば止めない(self) -> None:
        self.edit("flow.mmd", '-->|"依頼"|', '-->|"依頼(仮)"|')
        self.assertClean("flow", "--form", "doc")

    def test_先頭のコメントが3行未満なら知らせる(self) -> None:
        text = (self.tmp / "flow.mmd").read_text(encoding="utf-8")
        (self.tmp / "flow.mmd").write_text("\n".join(text.splitlines()[2:]) + "\n", encoding="utf-8")
        self.assertNote("flow", "先頭のコメント(%%)が 2 行")

    def test_番号で始まる辺ラベルを知らせ番号の続く語は知らせない(self) -> None:
        self.edit("flow.mmd", '-->|"依頼"|', '-->|"1 依頼"|')
        self.assertNote("flow", "番号で始まる")
        self.copy("flow")
        self.edit("flow.mmd", '-->|"依頼"|', '-->|"2件の依頼"|')
        self.assertClean("flow", "--form", "doc")

    def test_ひし形の分岐がはいといいえでなければ知らせる(self) -> None:
        self.edit("flow.mmd", '"はい: 通す"', '"通す"')
        self.assertNote("flow", "ひし形 check")


class RootAndStyleTest(MutationCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy("flow")

    def test_mermaidの描画の出力を止める(self) -> None:
        self.edit("flow.svg", "<svg ", '<svg aria-roledescription="flowchart-v2" ')
        self.assertStop("flow", "mermaid の描画")

    def test_viewBoxが無ければ止める(self) -> None:
        self.edit("flow.svg", 'viewBox="0 0 1360 600" ', "")
        self.assertStop("flow", "viewBox が無い")

    def test_widthとheightがviewBoxと違えば止める(self) -> None:
        self.edit("flow.svg", 'width="1360"', 'width="100%"')
        self.assertStop("flow", "width・height")

    def test_roleとaria_labelが無ければ止める(self) -> None:
        self.edit("flow.svg", 'role="img" ', "")
        self.assertStop("flow", 'role="img"')

    def test_ダークのrootが無ければ止める(self) -> None:
        text = (self.tmp / "flow.svg").read_text(encoding="utf-8")
        (self.tmp / "flow.svg").write_text(re.sub(r"    @media \(prefers-color-scheme: dark\).*\n", "", text), encoding="utf-8")
        self.assertStop("flow", "prefers-color-scheme: dark")

    def test_ライトのrootが無ければ止める(self) -> None:
        text = (self.tmp / "flow.svg").read_text(encoding="utf-8")
        (self.tmp / "flow.svg").write_text(re.sub(r"    :root \{[^}]*\}\n", "", text, count=1), encoding="utf-8")
        self.assertStop("flow", "色トークンの :root が無い")

    def test_トークンの値と集合がsvg_mdと違えば止める(self) -> None:
        self.edit("flow.svg", "--accent: #0969da", "--accent: #0000ff")
        self.assertStop("flow", "--accent: #0000ff(svg.md は #0969da)")
        self.copy("flow")
        self.edit("flow.svg", "--old-bg: #2a2f36; }", "}")
        self.assertStop("flow", "ダークに無い --old-bg")
        self.copy("flow")

    def test_svg_mdに無いトークンは知らせる(self) -> None:
        self.edit("flow.svg", "--old-bg: #e7ebef;", "--old-bg: #e7ebef; --brand: #123456;")
        self.edit("flow.svg", "--old-bg: #2a2f36;", "--old-bg: #2a2f36; --brand: #654321;")
        self.assertNote("flow", "svg.md 2. に無いトークンがある: --brand")

    def test_書体の指定が違えば止める(self) -> None:
        self.edit("flow.svg", '"LINE Seed JP", system-ui', "system-ui")
        self.assertStop("flow", "書体の指定が無い")

    def test_font_faceを止める(self) -> None:
        self.edit("flow.svg", "    svg {", "    @font-face { font-family: X; src: local(X); }\n    svg {")
        self.assertStop("flow", "@font-face")

    def test_矢尻のmarkerとmarker_endが無ければ止める(self) -> None:
        self.edit("flow.svg", ' fill="context-stroke"', "")
        self.assertStop("flow", "context-stroke")
        self.copy("flow")
        self.edit("flow.svg", " marker-end: url(#arrow);", "")
        self.assertStop("flow", "marker-end の無い辺")

    def test_矢尻の無い辺にはmarkerを求めない(self) -> None:
        self.edit("flow.svg", ' fill="context-stroke"', "")
        self.edit("flow.svg", " marker-end: url(#arrow);", "")
        self.edit("flow.mmd", "-->", "---", -1)
        _code, stops, _notes = self.run_render("flow")
        self.assertNoneContains(stops, "context-stroke")
        self.assertNoneContains(stops, "marker-end")

    def test_矢尻の無い辺だけがmarker_endを持たなくても止めない(self) -> None:
        self.edit("flow.mmd", '  request -->|"依頼"| pr', '  request ---|"依頼"| pr')
        self.edit("flow.svg", 'data-edge="request->pr" d=', 'data-edge="request->pr" style="marker-end: none" d=')
        _code, stops, _notes = self.run_render("flow")
        self.assertNoneContains(stops, "marker-end")
        self.edit("flow.mmd", '  request ---|"依頼"| pr', '  request -->|"依頼"| pr')
        self.assertStop("flow", "marker-end の無い辺がある: request->pr")

    def test_dest_styleを付けるとトークンと書体の指摘を注意に下げる(self) -> None:
        self.edit("flow.svg", "--accent: #0969da", "--accent: #0000ff")
        self.edit("flow.svg", '"LINE Seed JP", system-ui', "system-ui")
        code, stops, notes = self.run_render("flow", "--dest-style")
        self.assertEqual((code, stops), (0, []))
        self.assertAnyContains(notes, "--accent: #0000ff")
        self.assertAnyContains(notes, "書体の指定が無い")

    def test_dest_styleを付けても幾何の指摘は止める(self) -> None:
        self.edit("flow.svg", 'd="M160,130 L278,130"', 'd="M160,130 L260,130"')
        self.assertStop("flow", "枠線から", "--dest-style")


class ClassTest(MutationCase):
    def test_表に無いclassを知らせる(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", '<rect class="box" data-id="request"', '<rect class="box shadow" data-id="request"')
        self.assertNote("flow", "svg.md 11. に無い class を使っている: shadow")

    def test_ghostの宣言が表と違えば止める(self) -> None:
        self.copy("structure-to-be")
        self.edit("structure-to-be.svg", ".ghost { fill: var(--bg); stroke: var(--muted); stroke-dasharray: 6 4; }",
                  ".ghost { fill: var(--old-bg); stroke: var(--muted); stroke-dasharray: 6 4; }")
        self.assertStop("structure-to-be", "class ghost の要素が svg.md 11. の表と違う: 塗り --bg")

    def test_actorをboxと併記しなければ止める(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", '<rect class="box actor-1" x="20"', '<rect class="actor-1" x="20"')
        self.assertStop("lane", "併記する box")

    def test_上書きのclassをboxより前に書くと止める(self) -> None:
        self.copy("structure-to-be")
        rule = "    .ghost { fill: var(--bg); stroke: var(--muted); stroke-dasharray: 6 4; }\n"
        self.edit("structure-to-be.svg", rule, "")
        self.edit("structure-to-be.svg", "    .box {", rule + "    .box {")
        self.assertStop("structure-to-be", ".ghost が .box・.chip・.edge より前")

    def test_ghostとframeの破線が同じなら止める(self) -> None:
        self.copy("structure-to-be")
        self.edit("structure-to-be.svg", "stroke-width: 1; stroke-dasharray: 4 4;", "stroke-width: 1; stroke-dasharray: 6 4;")
        self.assertStop("structure-to-be", "ghost の破線(6 4)")

    def test_frameが点線でなければ止める(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", " stroke-dasharray: 4 4;", "")
        self.assertStop("flow", "グループ枠(class frame)")

    def test_panelの塗りがpanelでなければ止める(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", ".panel { fill: var(--panel); }", ".panel { fill: var(--old-bg); }")
        self.assertStop("flow", "class panel の塗りが --panel でない")

    def test_subの大きさがlabelと違えば止める(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", ".sub { font-size: 11px; }", ".sub { font-size: 12px; }")
        self.assertStop("flow", "class sub の文字の大きさ(12px)")

    def test_hotを併記したchipはchipの塗りと線を問わない(self) -> None:
        self.copy("mechanism-3")
        self.assertClean("mechanism-3", "--form", "doc")


class ColorTest(MutationCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy("flow")

    def add(self, element: str) -> None:
        self.edit("flow.svg", "\n  <!-- 辺のラベル -->", f"\n  {element}\n  <!-- 辺のラベル -->")

    def test_強調の塗りに強調の線が無ければ止め有れば止めない(self) -> None:
        self.add('<rect x="1140" y="500" width="40" height="20" style="fill: var(--hot-bg); stroke: var(--fg)"/>')
        self.assertStop("flow", "塗り --hot-bg の図形の線が --accent でない")
        self.copy("flow")
        self.add('<rect x="1140" y="500" width="40" height="20" style="fill: var(--hot-bg); stroke: var(--accent)"/>')
        code, stops, _ = self.run_render("flow")
        self.assertEqual((code, stops), (0, []))

    def test_labelでないmutedの文字を止める(self) -> None:
        self.edit("flow.svg", '<text class="label" x="200" y="122"', '<text style="fill: var(--muted)" x="200" y="122"')
        self.assertStop("flow", "--muted の文字が .label でない要素にある(1 件")

    def test_線の色だけで区別したノードを知らせる(self) -> None:
        self.edit("flow.svg", '<rect class="box" data-id="request"', '<rect class="box" style="stroke: var(--accent)" data-id="request"')
        self.assertNote("flow", "線の色だけが違う")

    def test_主体の塗りの上のmutedのlabelを知らせる(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", "\n  <!-- 凡例 -->", '\n  <text class="label" x="1220" y="560">補足</text>\n  <!-- 凡例 -->')
        self.assertNote("lane", "主体の塗りか --callout-bg の上")

    def test_塗りが4種を超えると知らせる(self) -> None:
        for i, node in enumerate(("request", "approve", "pr", "launch")):
            color = ["--panel", "--old-bg", "--hot-bg", "--danger-bg"][i]
            stroke = {"--hot-bg": "--accent", "--danger-bg": "--danger"}.get(color, "--fg")
            self.edit("flow.svg", f'<rect class="box" data-id="{node}"', f'<rect class="box" style="fill: var({color}); stroke: var({stroke})" data-id="{node}"')
        self.assertNote("flow", "ノードの塗りが 5 種")


class GeometryTest(MutationCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy("flow")

    def test_終点が枠線から離れると止め2px以内なら止めない(self) -> None:
        self.edit("flow.svg", 'd="M160,130 L278,130"', 'd="M160,130 L272,130"')
        self.assertStop("flow", "request->pr の終点 (272,130) が pr の枠線から 8.0px")
        self.copy("flow")
        self.edit("flow.svg", 'd="M160,130 L278,130"', 'd="M160,130 L280,130"')
        self.assertClean("flow", "--form", "doc")

    def test_始点は枠線の上に置く(self) -> None:
        self.edit("flow.svg", 'd="M160,130 L278,130"', 'd="M162,130 L278,130"')
        self.assertStop("flow", "request->pr の始点")

    def test_ひし形と円筒の端点も枠線で判定する(self) -> None:
        self.edit("flow.svg", 'd="M480,430 L878,430"', 'd="M480,430 L870,430"')
        self.assertStop("flow", "merge->check の終点")
        self.copy("flow")
        self.edit("flow.svg", 'd="M1060,230 L1138,230"', 'd="M1060,230 L1130,230"')
        self.assertStop("flow", "record->state の終点")

    def test_つながない箱を横切る線を止め破線なら止めない(self) -> None:
        self.edit("flow.mmd", "  approve -->|", "  request --> merge\n  approve -->|")
        edge = '<path class="edge" data-edge="request->merge" d="M60,160 L60,442 Q60,450 68,450 L278,450"/>'
        self.edit("flow.svg", '  <path class="edge" data-edge="approve->merge"', f"  {edge}\n  <path class=\"edge\" data-edge=\"approve->merge\"")
        self.assertStop("flow", "辺 request->merge が始点・終点でない箱 approve の上を通る")
        self.edit("flow.svg", 'data-edge="request->merge" d=', 'data-edge="request->merge" style="stroke-dasharray: 4 2" d=')
        code, stops, _ = self.run_render("flow")
        self.assertEqual(stops, [])

    def test_角丸の無い曲がりを止める(self) -> None:
        self.edit("flow.svg", "L100,422 Q100,430 108,430 L278,430", "L100,430 L278,430")
        self.assertStop("flow", "approve->merge に角丸の無い曲がりが 1 か所")

    def test_箱の角から8px未満の端点を止める(self) -> None:
        self.edit("flow.svg", 'd="M380,160 L380,198"', 'd="M476,160 L476,198"')
        self.assertStop("flow", "pr->launch の始点が pr の角から 4.0px")

    def test_箱の辺に垂直でない端の線分を止める(self) -> None:
        self.edit("flow.svg", 'd="M380,160 L380,198"', 'd="M300,160 L380,160 Q388,160 388,168 L388,198"')
        self.assertStop("flow", "辺 pr->launch の始点の線分が pr の辺に垂直でない")

    def test_同じ辺の接続点が12px未満なら止め位置のずれは知らせる(self) -> None:
        # pr の下の辺に 2 本目の辺をつなぐ
        self.edit("flow.mmd", "  pr -->|", "  pr --> done\n  pr -->|")
        self.edit("flow.svg", '<path class="edge" data-edge="pr->launch"', '<path class="edge" data-edge="pr->done" d="M390,160 L390,170 Q390,178 398,178 L500,178"/>\n  <path class="edge" data-edge="pr->launch"')
        code, stops, _ = self.run_render("flow")
        self.assertAnyContains(stops, "pr の下の辺につなぐ点の間隔が 10.0px")

    def test_接続点が等分の位置からずれると知らせる(self) -> None:
        self.edit("flow.mmd", "  pr -->|", "  pr --> done\n  pr -->|")
        self.edit("flow.svg", '<path class="edge" data-edge="pr->launch"', '<path class="edge" data-edge="pr->done" d="M420,160 L420,170 Q420,178 428,178 L500,178"/>\n  <path class="edge" data-edge="pr->launch"')
        _code, stops, notes = self.run_render("flow")
        self.assertNoneContains(stops, "間隔")
        self.assertAnyContains(notes, "pr の下の辺につなぐ 2 本の点が、辺の長さ × k ÷ (N + 1) の位置から最大 33.3px")

    def test_同じ経路に重なる線と12px未満の平行な線を止める(self) -> None:
        self.edit("flow.mmd", "  pr -->|", "  pr --> ask\n  pr -->|")
        self.edit("flow.svg", '<path class="edge" data-edge="pr->launch"', '<path class="edge" data-edge="pr->ask" d="M300,160 L300,298"/>\n  <path class="edge" data-edge="pr->launch"')
        code, stops, _ = self.run_render("flow")
        self.assertNoneContains(stops, "重なる")
        self.assertNoneContains(stops, "平行")
        self.edit("flow.svg", 'd="M300,160 L300,298"', 'd="M440,160 L440,170 Q440,178 448,178 L490,178 Q498,178 498,186 L498,322 Q498,330 490,330 L482,330"')
        self.assertStop("flow", "12px未満の間隔で平行")

    def test_同じ経路に重なる線を止める(self) -> None:
        self.edit("flow.mmd", "  pr -->|", "  pr --> ask\n  pr -->|")
        self.edit("flow.svg", '<path class="edge" data-edge="pr->launch"', '<path class="edge" data-edge="pr->ask" d="M440,160 L440,170 Q440,178 448,178 L492,178 Q500,178 500,186 L500,322 Q500,330 492,330 L482,330"/>\n  <path class="edge" data-edge="pr->launch"')
        self.assertStop("flow", "辺 pr->ask と check->launch が同じ経路に重なる")

    def test_幾何の検査はflowchartとgraphだけに当てる(self) -> None:
        self.edit("flow.svg", 'd="M160,130 L278,130"', 'd="M160,130 L260,130"')
        self.assertStop("flow", "request->pr の終点")
        self.edit("flow.mmd", "flowchart TB", "graph TB")
        self.assertStop("flow", "request->pr の終点")
        self.edit("flow.mmd", "graph TB", "stateDiagram-v2")
        _code, stops, _notes = self.run_render("flow")
        self.assertNoneContains(stops, "request->pr の終点")

    def test_跨ぎの弧なしの交差を止め弧で跨げば止めない(self) -> None:
        self.assertClean("flow", "--form", "doc")  # check->launch は弧で review->ask を跨ぐ
        self.edit("flow.svg", "L500,336 A6,6 0 0 0 500,324 L500,248", "L500,248")
        self.assertStop("flow", "跨ぎの弧なしで交差")


class LayoutTest(MutationCase):
    def test_viewBoxの外の図形を止める(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", '<rect class="frame" x="20" y="20" width="1320"', '<rect class="frame" x="20" y="20" width="1400"')
        self.assertStop("flow", "viewBox の外にはみ出す図形")

    def test_見積もりでviewBoxの外にはみ出す文字を知らせる(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", '<text class="title" x="1116" y="44">コンテキストの外</text>', '<text class="title" x="1300" y="44">コンテキストの外</text>')
        self.assertNote("flow", "見積もりで viewBox の外にはみ出す文字がある(1 件: 「コンテキストの外」")

    def test_途中のコマは余白を見ず最後のコマは見る(self) -> None:
        for name in ("s-1", "s-2"):
            for ext in (".mmd", ".svg"):
                shutil.copy(EXAMPLES / f"flow{ext}", self.tmp / f"{name}{ext}")
        self.edit("s-1.svg", 'viewBox="0 0 1360 600" width="1360"', 'viewBox="0 0 1460 600" width="1460"')
        self.edit("s-2.svg", 'viewBox="0 0 1360 600" width="1360"', 'viewBox="0 0 1460 600" width="1460"')
        _code, _stops, notes = self.run_render("s-1", "--form", "slide")
        self.assertNoneContains(notes, "余白")
        _code, _stops, notes = self.run_render("s-2", "--form", "slide")
        self.assertAnyContains(notes, "余白")

    def test_余白がそろわないと知らせpairでTo_Beと合わせればそろう(self) -> None:
        self.copy("structure-as-is", "structure-to-be")
        self.assertNote("structure-as-is", "左 20・右 280px")
        self.assertClean("structure-as-is", "--pair", self.tmp / "structure-to-be.svg")

    def test_グリッドにのらない箱を知らせる(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", 'data-id="request" x="40"', 'data-id="request" x="41"')
        self.edit("flow.svg", 'd="M160,130 L278,130"', 'd="M161,130 L278,130"')
        self.assertNote("flow", "グリッドにのらない: request")

    def test_円筒は楕円の上端か側面の上端がグリッドにのればよい(self) -> None:
        self.copy("mechanism-slide-1")
        self.assertClean("mechanism-slide-1", "--form", "slide")
        self.edit("mechanism-slide-1.svg", 'd="M1140,240 v160', 'd="M1140,245 v160')
        code, stops, notes = self.run_render("mechanism-slide-1", "--form", "slide")
        self.assertAnyContains(notes, "グリッドにのらない: storage")

    def test_1行の文字の基準線のずれを知らせる(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", '<text x="100" y="134" text-anchor="middle">作業を依頼する</text>', '<text x="100" y="140" text-anchor="middle">作業を依頼する</text>')
        self.assertNote("flow", "基準線が箱の中央から文字の大きさの3分の1だけ下にない: request")

    def test_見積もりで箱の幅を超える文字を知らせる(self) -> None:
        self.copy("flow")
        self.edit("flow.svg", ">作業を依頼する<", ">作業をとても丁寧に依頼する<")
        self.assertNote("flow", "見積もった文字の幅が箱の幅を超える: request")

    def test_半角の空白は小文字より狭く見積もる(self) -> None:
        self.assertEqual(diagram_checks.estimate_width("a b", 10), 6 + 3 + 6)
        self.assertEqual(diagram_checks.estimate_width("Aあ1", 12), 9 + 12 + 9)


class TextPlacementTest(MutationCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy("flow")

    def test_辺のラベルが線から6px未満なら知らせる(self) -> None:
        self.edit("flow.svg", '<text class="label" x="200" y="122"', '<text class="label" x="200" y="126"')
        self.assertNote("flow", "辺のラベルと線の間が6px未満(見積もり): 「依頼」")

    def test_辺のラベルが箱に重なれば知らせる(self) -> None:
        self.edit("flow.svg", '<text class="label" x="200" y="122" text-anchor="middle">依頼</text>', '<text class="label" x="260" y="112" text-anchor="middle">依頼の文書</text>')
        self.assertNote("flow", "辺のラベルが箱に重なる(見積もり): 「依頼の文書」と pr")

    def test_箱の中のlabelは辺のラベルとみなさない(self) -> None:
        self.edit("flow.svg", '<text class="sub" x="380" y="144"', '<text class="label" x="380" y="144"')
        code, stops, notes = self.run_render("flow")
        self.assertNoneContains(notes, "辺のラベル")

    def test_重なる文字を知らせる(self) -> None:
        self.edit("flow.svg", '<text class="label" x="1080" y="422"', '<text class="label" x="1080" y="422">読む</text><text class="label" x="1084" y="420"')
        self.assertNote("flow", "見積もりで重なる文字")


class OrderTest(MutationCase):
    def setUp(self) -> None:
        super().setUp()
        self.copy("flow")

    def test_箱より後の辺の線を止める(self) -> None:
        line = '  <path class="edge" data-edge="request->pr" d="M160,130 L278,130"/>\n'
        self.edit("flow.svg", line, "")
        self.edit("flow.svg", "  <!-- 辺のラベル -->", line + "  <!-- 辺のラベル -->")
        self.assertStop("flow", "辺 request->pr の線が最初の箱より後")

    def test_箱より前の辺のラベルを知らせる(self) -> None:
        label = '  <text class="label" x="200" y="122" text-anchor="middle">依頼</text>\n'
        self.edit("flow.svg", label, "")
        self.edit("flow.svg", "  <!-- 箱とノード名 -->", label + "  <!-- 箱とノード名 -->")
        self.assertNote("flow", "辺のラベル「依頼」などが箱より前")


class FormTest(MutationCase):
    def test_文書に埋め込む図の文字の大きさ(self) -> None:
        self.copy("flow")
        self.assertClean("flow", "--form", "doc")
        self.edit("flow.svg", ".label { font-size: 11px;", ".label { font-size: 10px;")
        self.edit("flow.svg", ".sub { font-size: 11px; }", ".sub { font-size: 10px; }")
        self.assertStop("flow", "文書に埋め込む図の文字が11〜13pxの外にある: 10px", "--form", "doc")

    def test_スライドの図の文字の大きさと幅(self) -> None:
        self.copy("flow")
        self.assertStop("flow", "スライドの図の文字が17〜24pxの外", "--form", "slide")
        self.copy("mechanism-slide-1")
        self.assertClean("mechanism-slide-1", "--form", "slide")

    def test_スライドの図のviewBoxの幅が1500前後でなければ知らせる(self) -> None:
        self.copy("mechanism-1")
        self.edit("mechanism-1.svg", ".label { font-size: 11px;", ".label { font-size: 18px;")
        for old in ("font-size: 13px;", "font-size: 12px;", ".sub { font-size: 11px; }"):
            self.edit("mechanism-1.svg", old, {"font-size: 13px;": "font-size: 18px;", "font-size: 12px;": "font-size: 18px;"}.get(old, ".sub { font-size: 18px; }"))
        code, stops, notes = self.run_render("mechanism-1", "--form", "slide")
        self.assertAnyContains(notes, "viewBox の幅が 880")

    def test_1枚で読む図の本文と題の大きさ(self) -> None:
        self.copy("concept-2x2")
        self.edit("concept-2x2.svg", ".label { font-size: 13px;", ".label { font-size: 12px;")
        self.assertStop("concept-2x2", "1枚で読む図の文字が13px未満である: 12px", "--form", "single")
        self.copy("concept-2x2")
        self.edit("concept-2x2.svg", ".heading { font-size: 16px;", ".heading { font-size: 18px;")
        self.assertStop("concept-2x2", "題(.heading)が15〜16pxの外にある: 18px", "--form", "single")

    def test_HTMLの資料の図は11から13pxの外を知らせる(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", "font-size: 12px; fill: var(--fg)", "font-size: 14px; fill: var(--fg)")
        self.assertNote("lane", "HTMLの資料の図の文字が11〜13pxの外にある: 14px", "--form", "html")

    def test_本文の幅を超える図を止める(self) -> None:
        self.copy("flow")
        self.assertStop("flow", "本文の幅 1000px を超える", "--body-width", "1000")
        code, stops, _ = self.run_render("flow", "--body-width", "1400")
        self.assertEqual((code, stops), (0, []))


class ContentTest(MutationCase):
    def test_例が2か所にあれば知らせる(self) -> None:
        self.copy("concept-callout")
        self.edit("concept-callout.svg", ">どこで曲がるの?<", ">例: どこで曲がるの?<")
        self.assertNote("concept-callout", "「例:」が 2 か所")

    def test_2x2に辺があれば知らせる(self) -> None:
        self.copy("concept-2x2")
        self.edit("concept-2x2.mmd", "  end\n", "  end\n  q_kk --> q_uk\n", 1)
        self.edit("concept-2x2.svg", '  <rect class="box" data-id="q_kk"', '  <path class="edge" data-edge="q_kk->q_uk" d="M580,280 L598,280"/>\n  <rect class="box" data-id="q_kk"')
        _code, _stops, notes = self.run_render("concept-2x2")
        self.assertAnyContains(notes, "分類の2×2")

    def test_凡例の文に塗りや色名があれば知らせる(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", '<text x="52" y="777">申請者</text>', '<text x="52" y="777">緑: 申請者</text>')
        self.assertNote("lane", "凡例の文に見本を見れば分かること")

    def test_凡例でない文の色名は知らせない(self) -> None:
        self.copy("concept-callout")
        self.assertClean("concept-callout", "--form", "single")  # 「青い看板」は凡例でない

    def test_レーン図のghostでないノードの補足の行を止める(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", "<!-- 辺のラベル", '<text class="sub" x="210" y="146" text-anchor="middle">補足</text>\n  <!-- 辺のラベル')
        self.assertStop("lane", "レーン図のノード n1 に補足の行(sub)がある")

    def test_レーン図のノードの番号の重なりと円筒とghostの番号を止める(self) -> None:
        self.copy("lane")
        self.edit("lane.mmd", '"6 権限を確認する"', '"5 権限を確認する"')
        self.assertStop("lane", "番号が重なる: 5(n4, n5)")
        self.copy("lane")
        self.edit("lane.mmd", "req[(申請の記録)]", "req[(12 申請の記録)]")
        self.assertStop("lane", "記録の円筒か ghost の箱 req に番号がある")
        self.copy("lane")
        self.edit("lane.mmd", '"初回ログイン(共通の認証の仕組み)"', '"12 初回ログイン"')
        self.assertStop("lane", "記録の円筒か ghost の箱 login に番号がある")

    def test_差し戻しの凡例の見本が無ければ知らせる(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", '<path class="edge return" d="M670,772 L702,772"/>', "")
        self.assertNote("lane", "差し戻しの辺(return)があるのに凡例の見本が無い")

    def test_レーンの名前の欄の隙間を知らせる(self) -> None:
        self.copy("lane")
        self.edit("lane.svg", '<rect class="head" x="20" y="200" width="100" height="140"/>', '<rect class="head" x="20" y="200" width="100" height="120"/>')
        self.assertNote("lane", "名前の欄(head)の間に 20px の隙間")

    def test_同じレーンの中の辺のラベルを知らせひし形からの辺は知らせない(self) -> None:
        self.copy("lane")
        self.edit("lane.mmd", "  n5 --> n6", '  n5 -->|"指示"| n6')
        self.assertNote("lane", "同じレーンの中の辺 n5->n6")

    def test_ひし形から出る同じレーンの辺のラベルは知らせない(self) -> None:
        self.copy("lane")
        self.edit("lane.mmd", "  n3 --> ok", '  n3 --> ok\n  ok -->|"保留"| n3')
        _code, _stops, notes = self.run_render("lane")
        self.assertNoneContains(notes, "同じレーンの中の辺")

    def test_円筒の宣言とSVGの円筒の食い違いを知らせる(self) -> None:
        self.copy("flow")
        self.edit("flow.mmd", "state[(ゲートの判定の記録)]", 'state["ゲートの判定の記録"]')
        self.assertNote("flow", "SVG で円筒のノード state が .mmd で [(…)] でない")
        self.copy("flow")
        self.edit("flow.mmd", 'record["判定を記録に書く"]', "record[(判定を記録に書く)]")
        self.assertNote("flow", ".mmd で円筒 [(…)] のノード record が SVG で円筒でない")

    def test_角丸の矩形のpathは円筒とみなさない(self) -> None:
        segs = diagram_checks.path_segments("M46,40 H154 A6,6 0 0 1 160,46 V94 A6,6 0 0 1 154,100 H46 A6,6 0 0 1 40,94 V46 A6,6 0 0 1 46,40 Z")
        self.assertEqual(sum(1 for s in segs if s.cmd == "A"), 4)
        self.copy("flow")
        self.edit("flow.svg", '<rect class="box" data-id="request" x="40" y="100" width="120" height="60" rx="6"/>',
                  '<path class="box" data-id="request" d="M46,100 H154 A6,6 0 0 1 160,106 V154 A6,6 0 0 1 154,160 H46 A6,6 0 0 1 40,154 V106 A6,6 0 0 1 46,100 Z"/>')
        code, stops, notes = self.run_render("flow")
        self.assertNoneContains(notes, "円筒")


class FramesAndPairTest(MutationCase):
    def test_コマ送りの前のコマと座標とviewBoxが違えば止める(self) -> None:
        self.copy("mechanism-slide-1", "mechanism-slide-2")
        self.assertClean("mechanism-slide-2", "--form", "slide")
        self.edit("mechanism-slide-2.svg", 'data-id="browser" x="120"', 'data-id="browser" x="140"')
        self.assertStop("mechanism-slide-2", "前のコマ mechanism-slide-1.svg と共通のノード browser の座標が違う", "--form", "slide")

    def test_コマ送りの前のコマとviewBoxが違えば止める(self) -> None:
        self.copy("mechanism-slide-1", "mechanism-slide-2")
        self.edit("mechanism-slide-1.svg", 'viewBox="0 0 1500 820" width="1500"', 'viewBox="0 0 1520 820" width="1520"')
        self.assertStop("mechanism-slide-2", "コマの viewBox が前のコマ mechanism-slide-1.svg と違う", "--form", "slide")

    def test_コマ送りで前のコマのノードが無ければ止める(self) -> None:
        self.copy("mechanism-slide-1", "mechanism-slide-2")
        self.edit("mechanism-slide-1.mmd", "  end\n", "  end\n  extra[\"追加\"]\n", 1)
        self.edit("mechanism-slide-1.svg", "</svg>", '<rect class="box" data-id="extra" x="120" y="600" width="80" height="40"/></svg>')
        self.assertStop("mechanism-slide-2", "ノード extra がこのコマに無い", "--form", "slide")

    def test_コマ送りの検査はslideの形式だけで行う(self) -> None:
        self.copy("mechanism-1", "mechanism-2")
        code, stops, _ = self.run_render("mechanism-2", "--form", "doc")
        self.assertEqual((code, stops), (0, []))

    def test_As_IsとTo_BeのviewBoxと共通の座標が違えば止める(self) -> None:
        self.copy("structure-as-is", "structure-to-be")
        self.edit("structure-to-be.svg", 'viewBox="0 0 960 480" width="960" height="480"', 'viewBox="0 0 980 480" width="980" height="480"')
        self.assertStop("structure-as-is", "viewBox の寸法が違う", "--pair", self.tmp / "structure-to-be.svg")
        self.copy("structure-to-be")
        self.edit("structure-to-be.svg", 'data-id="staff" x="260"', 'data-id="staff" x="240"')
        self.assertStop("structure-as-is", "共通のノード staff の座標が違う", "--pair", self.tmp / "structure-to-be.svg")

    def test_To_Beで増えた部品が共通の要素より左なら知らせる(self) -> None:
        self.copy("structure-as-is", "structure-to-be")
        self.edit("structure-to-be.svg", '<path class="box ghost" data-id="faq" d="M800,350', '<path class="box ghost" data-id="faq" d="M20,410')
        code, stops, notes = self.run_render("structure-as-is", "--pair", self.tmp / "structure-to-be.svg")
        self.assertAnyContains(notes, "増えた部品 faq が共通の要素の右端")


class CliOptionTest(MutationCase):
    def test_basenameの違う対を止める(self) -> None:
        self.copy("flow")
        shutil.copy(self.tmp / "flow.svg", self.tmp / "other.svg")
        proc = helpers.run_script(SCRIPT, self.tmp / "flow.mmd", self.tmp / "other.svg")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("basename が違う: flow と other", proc.stderr)

    def test_PNGの出力先がgitの作業木の中なら撮らずに止める(self) -> None:
        self.copy("flow")
        repo = self.tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=helpers.git_isolated_env())
        env = {**helpers.git_isolated_env(), "CHROME_BIN": str(self.tmp / "no-chrome")}
        proc = subprocess.run([sys.executable, str(SCRIPT), str(self.tmp / "flow.mmd"), str(self.tmp / "flow.svg"), "--png", str(repo / "out" / "flow.png")],
                              capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("git の作業木の中にある", proc.stderr)
        self.assertNotIn("Chrome", proc.stderr)

    def test_PNGの出力先が作業木の外なら止めずに撮りに行く(self) -> None:
        self.copy("flow")
        repo = self.tmp / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=helpers.git_isolated_env())
        # hook やテストから継いだ GIT_DIR が別のリポジトリを指していても、出力先のディレクトリで判定する
        env = {**helpers.git_isolated_env(), "CHROME_BIN": str(self.tmp / "no-chrome"), "GIT_DIR": str(repo / ".git")}
        proc = subprocess.run([sys.executable, str(SCRIPT), str(self.tmp / "flow.mmd"), str(self.tmp / "flow.svg"), "--png", str(self.tmp / "flow.png")],
                              capture_output=True, text=True, env=env)
        self.assertNotIn("git の作業木", proc.stderr)
        self.assertIn("Chrome の実行ファイルが見つからない", proc.stderr)


if __name__ == "__main__":
    unittest.main()
