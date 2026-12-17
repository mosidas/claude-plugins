"""draw-diagram が使う render.py(.mmd と SVG の対応照合)に対する単体テスト。

parse_mmd・parse_svg・compare は直接 import して呼び、exit code とエラー
メッセージが絡む検査はサブプロセスで確かめる(render.py は sys.exit を呼ぶため)。
実機の Chrome は起動せず、ダミーの実行ファイルを CHROME_BIN に指定して
screenshot を検査する。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import unittest
import unittest.mock
import xml.etree.ElementTree as ET

import helpers

SCRIPTS = helpers.PLUGIN_ROOT / "skills" / "draw-diagram" / "scripts"
SCRIPT = SCRIPTS / "render.py"
DIAGRAM = helpers.PLUGIN_ROOT / "skills" / "draw-diagram" / "references"

sys.path.insert(0, str(SCRIPTS))

import render  # noqa: E402


def _svg_text(node_ids: list[str], edges: list[tuple[str, str]], extra: str = "") -> str:
    node_els = "".join(f'<rect data-id="{n}" x="0" y="0" width="1" height="1"/>' for n in node_ids)
    edge_els = "".join(f'<path data-edge="{s}->{d}"/>' for s, d in edges)
    return f'<svg xmlns="http://www.w3.org/2000/svg">{node_els}{edge_els}{extra}</svg>'


def _tokens(tokens: dict[str, str]) -> str:
    return " ".join(f"{k}: {v};" for k, v in tokens.items())


# svg.md 2.・4.・11. に適合する <style> と矢尻
CONFORMANT_STYLE = (
    "<style>"
    f":root {{ {_tokens(render.diagram_checks.LIGHT_TOKENS)} }}"
    f"@media (prefers-color-scheme: dark) {{ :root {{ {_tokens(render.diagram_checks.DARK_TOKENS)} }} }}"
    f"text {{ font-family: {render.diagram_checks.FONT_FAMILY}; font-size: 13px; fill: var(--fg); }}"
    ".box { fill: var(--bg); stroke: var(--fg); stroke-width: 1.5; }"
    ".edge { stroke: var(--fg); stroke-width: 1.5; fill: none; marker-end: url(#arrow); }"
    "</style>"
    '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
    '<path d="M0,0 L10,5 L0,10 z" fill="context-stroke"/></marker></defs>'
)


def _conformant_svg(order: list[str], edges: list[tuple[str, str]]) -> str:
    """svg.md の書式の検査を通る SVG。ノードを order の順に横 1 列に並べ、隣り合うノードの間にだけ辺を引く。"""
    width, height = max(200 * len(order), 200), 140
    paths = []
    for src, dst in edges:
        i, j = order.index(src), order.index(dst)
        assert abs(i - j) == 1, "辺は隣り合うノードの間だけに引く"
        start, end = (40 + 200 * i + 120, 40 + 200 * j - 2) if j > i else (40 + 200 * i, 40 + 200 * j + 122)
        paths.append(f'<path class="edge" data-edge="{src}->{dst}" d="M{start},70 L{end},70"/>')
    boxes = [f'<rect class="box" data-id="{n}" x="{40 + 200 * i}" y="40" width="120" height="60"/>' for i, n in enumerate(order)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="図">'
        f"{CONFORMANT_STYLE}{''.join(paths)}{''.join(boxes)}</svg>"
    )


def _mmd(body: str) -> str:
    """mermaid.md 1. の先頭のコメント 3 行を付けた .mmd。"""
    return "%% 主題\n%% 主体と処理\n%% 範囲\n" + body


class ParseMmdFlowchartTest(unittest.TestCase):
    def test_flowchart_の辺とノードを抽出できる(self) -> None:
        text = (
            "flowchart TD\n"
            "    A[Start] --> B{Decision}\n"
            "    B -->|Yes| C[End]\n"
            "    subgraph Sub\n"
            "        D[Inner]\n"
            "    end\n"
            "    C --> D\n"
        )
        diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(diagram_type, "flowchart")
        self.assertEqual(nodes, {"A", "B", "C", "D"})
        self.assertEqual(edges, {("A", "B"), ("B", "C"), ("C", "D")})

    def test_1行に連なる辺を取りこぼさない(self) -> None:
        text = "flowchart LR\n    A[Start] --> B[Mid] --> C[End]\n"
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "B", "C"})
        self.assertEqual(edges, {("A", "B"), ("B", "C")})

    def test_単独の辺は連鎖の影響を受けない(self) -> None:
        text = "flowchart LR\n    A[Start] --> B[End]\n"
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "B"})
        self.assertEqual(edges, {("A", "B")})

    def test_並列記法_左側の_を展開する(self) -> None:
        text = "flowchart LR\n    A[A] & B[B] --> C[C]\n"
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "B", "C"})
        self.assertEqual(edges, {("A", "C"), ("B", "C")})

    def test_通常の単一ノードの辺は並列記法の影響を受けない(self) -> None:
        text = "flowchart LR\n    A[A] --> C[C]\n"
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "C"})
        self.assertEqual(edges, {("A", "C")})

    def test_ラベル内の_をノード区切りと誤読しない(self) -> None:
        text = "flowchart LR\n    A[Auth & Session] --> B[DB]\n"
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "B"})
        self.assertEqual(edges, {("A", "B")})


class ParseMmdSequenceTest(unittest.TestCase):
    def test_sequenceDiagram_の矢印と_participant_as_を抽出できる(self) -> None:
        text = (
            "sequenceDiagram\n"
            "    participant A as Alice\n"
            "    participant B as Bob\n"
            "    A->>B: Hello\n"
            "    B-->>A: Hi\n"
        )
        diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(diagram_type, "sequenceDiagram")
        self.assertEqual(nodes, {"A", "B"})
        self.assertEqual(edges, {("A", "B"), ("B", "A")})

    def test_メッセージ本文の角括弧をノード宣言と誤読しない(self) -> None:
        text = (
            "sequenceDiagram\n"
            "    participant A as Alice\n"
            "    participant B as Bob\n"
            "    A->>B: fetch data[1]\n"
        )
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "B"})
        self.assertNotIn("data", nodes)
        self.assertEqual(edges, {("A", "B")})

    def test_actor宣言のノードを抽出できる(self) -> None:
        text = (
            "sequenceDiagram\n"
            "    actor A as Alice\n"
            "    participant B as Bob\n"
            "    A->>B: Hello\n"
        )
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"A", "B"})
        self.assertEqual(edges, {("A", "B")})


class ParseMmdStateTest(unittest.TestCase):
    def test_開始と終了の擬似状態を_start_と_endに変換する(self) -> None:
        text = (
            "stateDiagram-v2\n"
            "    [*] --> Idle\n"
            "    Idle --> Running: 開始\n"
            "    Running --> [*]\n"
        )
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {render.START_STATE_ID, "Idle", "Running", render.END_STATE_ID})
        self.assertEqual(
            edges,
            {
                (render.START_STATE_ID, "Idle"),
                ("Idle", "Running"),
                ("Running", render.END_STATE_ID),
            },
        )

    def test_擬似状態を含まない遷移は通常どおり抽出する(self) -> None:
        text = "stateDiagram-v2\n    Idle --> Running: 開始\n"
        _diagram_type, nodes, edges = render.parse_mmd(text)
        self.assertEqual(nodes, {"Idle", "Running"})
        self.assertEqual(edges, {("Idle", "Running")})


class ParseSvgTest(helpers.TempDirTestCase):
    def test_data_id_と_data_edge_を抽出できる(self) -> None:
        path = self.write("d.svg", _svg_text(["A", "B"], [("A", "B")]))
        ids, edges, violations = render.parse_svg(path)
        self.assertEqual(ids, {"A", "B"})
        self.assertEqual(edges, {("A", "B")})
        self.assertEqual(violations, [])

    def test_foreignObject_を検出する(self) -> None:
        content = _svg_text(["A"], [], extra="<foreignObject><div>x</div></foreignObject>")
        path = self.write("d.svg", content)
        _ids, _edges, violations = render.parse_svg(path)
        self.assertTrue(any("foreignObject" in v for v in violations))

    def test_非整形式のSVGを検出する(self) -> None:
        path = self.write("d.svg", "<svg><rect></svg>")
        ids, edges, violations = render.parse_svg(path)
        self.assertEqual(ids, set())
        self.assertEqual(edges, set())
        self.assertTrue(any(v.startswith(render.MALFORMED_PREFIX) for v in violations))

    def test_SVGファイルが存在しないときも日本語メッセージで検出する(self) -> None:
        ids, edges, violations = render.parse_svg(self.tmp / "not-exist.svg")
        self.assertEqual(ids, set())
        self.assertEqual(edges, set())
        self.assertTrue(any(v.startswith(render.MALFORMED_PREFIX) for v in violations))

    def test_プロトコル相対URLの外部参照を検出する(self) -> None:
        content = _svg_text(["A"], [], extra='<a href="//example.com/x"/>')
        path = self.write("d.svg", content)
        _ids, _edges, violations = render.parse_svg(path)
        self.assertTrue(any("外部参照" in v for v in violations))

    def test_ローカルなhref参照は検出しない(self) -> None:
        content = _svg_text(["A"], [], extra='<a href="#A"/>')
        path = self.write("d.svg", content)
        _ids, _edges, violations = render.parse_svg(path)
        self.assertFalse(any("外部参照" in v for v in violations))


def _edge_svg(edge_el: str) -> str:
    """A->B の辺の要素を 1 つだけ持つ SVG を返す。"""
    nodes = '<rect data-id="A" x="0" y="0" width="1" height="1"/><rect data-id="B" x="0" y="0" width="1" height="1"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg">{nodes}{edge_el}</svg>'


class DiagonalSegmentTest(helpers.TempDirTestCase):
    def _violations(self, edge_el: str) -> list[str]:
        path = self.write("d.svg", _edge_svg(edge_el))
        _ids, _edges, violations = render.parse_svg(path)
        return violations

    def assertDiagonal(self, edge_el: str) -> None:
        violations = self._violations(edge_el)
        self.assertTrue(any("斜めの線分" in v and "A->B" in v for v in violations), violations)

    def assertClean(self, edge_el: str) -> None:
        self.assertEqual(self._violations(edge_el), [])

    def assertUnparsable(self, edge_el: str) -> None:
        violations = self._violations(edge_el)
        self.assertTrue(any("解釈できない" in v and "A->B" in v for v in violations), violations)

    def test_絶対座標の斜めのlinetoを検出する(self) -> None:
        self.assertDiagonal('<path data-edge="A->B" d="M0,0 L10,10"/>')

    def test_相対座標の斜めのlinetoを検出する(self) -> None:
        self.assertDiagonal('<path data-edge="A->B" d="m0,0 l10,10"/>')

    def test_moveto_に続く暗黙のlinetoを検出する(self) -> None:
        self.assertDiagonal('<path data-edge="A->B" d="M0,0 10,10"/>')

    def test_Zの戻り線の斜めを検出する(self) -> None:
        self.assertDiagonal('<path data-edge="A->B" d="M0,0 H10 V10 Z"/>')

    def test_複数サブパスのZは直前のmovetoへ戻る線を検出する(self) -> None:
        self.assertDiagonal('<path data-edge="A->B" d="M0,0 h10 M20,20 h5 v5 z"/>')

    def test_斜めのlineを検出する(self) -> None:
        self.assertDiagonal('<line data-edge="A->B" x1="0" y1="0" x2="10" y2="10"/>')

    def test_弧の後も現在点を追跡して斜めを検出する(self) -> None:
        self.assertDiagonal('<path data-edge="A->B" d="M0,0 H92 a8,8 0 0 1 8,8 l10,40"/>')

    def test_座標を含む1行の指摘を出す(self) -> None:
        violations = self._violations('<path data-edge="A->B" d="M0,0 L10,10"/>')
        self.assertEqual(violations, ["data-edge の斜めの線分を検出: 'A->B' (0,0)→(10,10)"])

    def test_絶対座標の弧は検出しない(self) -> None:
        self.assertClean('<path data-edge="A->B" d="M0,0 H92 A8,8 0 0 1 100,8 V50"/>')

    def test_二次ベジェは検出しない(self) -> None:
        self.assertClean('<path data-edge="A->B" d="M0,0 H92 Q100,0 100,8 V50"/>')

    def test_旗を詰めて書いた相対の弧を解釈できる(self) -> None:
        self.assertClean('<path data-edge="A->B" d="M0,0 H92 a8,8 0 018,8 v42"/>')

    def test_指数表記の座標を解釈できる(self) -> None:
        self.assertClean('<path data-edge="A->B" d="M0,0 L1e2,0"/>')

    def test_水平のlineは検出しない(self) -> None:
        self.assertClean('<line data-edge="A->B" x1="0" y1="5" x2="10" y2="5"/>')

    def test_data_edgeを持たない斜めのpathは検出しない(self) -> None:
        self.assertClean('<path data-edge="A->B" d="M0,0 H10"/><path d="M0,0 L10,10"/>')

    def test_dの無いpathは検出しない(self) -> None:
        self.assertClean('<path data-edge="A->B"/>')

    def test_引数が足りないdは解釈できない(self) -> None:
        self.assertUnparsable('<path data-edge="A->B" d="M0,0 L10"/>')

    def test_未知の命令を含むdは解釈できない(self) -> None:
        self.assertUnparsable('<path data-edge="A->B" d="M0,0 X5,5"/>')

    def test_Zの直後の数値は解釈できない(self) -> None:
        self.assertUnparsable('<path data-edge="A->B" d="M0,0 Z 5,5"/>')

    def test_movetoで始まらないdは解釈できない(self) -> None:
        self.assertUnparsable('<path data-edge="A->B" d="L10,10"/>')

    def test_数値でない座標のlineは解釈できない(self) -> None:
        self.assertUnparsable('<line data-edge="A->B" x1="0" y1="0" x2="abc" y2="0"/>')


class CompareTest(unittest.TestCase):
    def test_欠けたノードと辺を検出する(self) -> None:
        mmd = ("flowchart", {"A", "B"}, {("A", "B")})
        svg = ({"A"}, set(), [])
        findings = render.compare(mmd, svg)
        self.assertTrue(any("ノード" in f for f in findings))
        self.assertTrue(any("辺" in f for f in findings))

    def test_一致する対では何も検出しない(self) -> None:
        mmd = ("flowchart", {"A", "B"}, {("A", "B")})
        svg = ({"A", "B"}, {("A", "B")}, [])
        self.assertEqual(render.compare(mmd, svg), [])


class CliTest(helpers.TempDirTestCase):
    def test_辺が欠けたSVGで検出する(self) -> None:
        mmd_path = self.write("d.mmd", "flowchart TD\n    A[Start] --> B[End]\n")
        svg_path = self.write("d.svg", _svg_text(["A", "B"], []))
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 1)
        self.assertAnyContains([proc.stderr], "SVG に無い辺")

    def test_一致する対ではexit_0になる(self) -> None:
        mmd_path = self.write("d.mmd", _mmd("flowchart TD\n    A[Start] --> B[End]\n"))
        svg_path = self.write("d.svg", _conformant_svg(["A", "B"], [("A", "B")]))
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.strip(), "")

    def test_非整形式のSVGでexit_1になる(self) -> None:
        mmd_path = self.write("d.mmd", "flowchart TD\n    A[Start] --> B[End]\n")
        svg_path = self.write("d.svg", "<svg><rect></svg>")
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 1)
        self.assertAnyContains([proc.stderr], render.MALFORMED_PREFIX)

    def test_foreignObjectでexit_1になる(self) -> None:
        mmd_path = self.write("d.mmd", "flowchart TD\n    A[Start] --> B[End]\n")
        svg_content = _svg_text(["A", "B"], [("A", "B")], extra="<foreignObject/>")
        svg_path = self.write("d.svg", svg_content)
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 1)
        self.assertAnyContains([proc.stderr], "foreignObject")

    def test_classDiagramは照合を飛ばしてexit_0になる(self) -> None:
        mmd_path = self.write(
            "d.mmd",
            _mmd("classDiagram\n    class Animal\n    Animal <|-- Dog\n"),
        )
        svg_path = self.write("d.svg", _conformant_svg([], []))
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 0)
        self.assertAnyContains([proc.stdout], "照合対象外")

    def test_連鎖する辺を正しく拾ったSVGはexit_0になる(self) -> None:
        mmd_path = self.write(
            "d.mmd", _mmd("flowchart LR\n    A[Start] --> B[Mid] --> C[End]\n")
        )
        svg_path = self.write(
            "d.svg", _conformant_svg(["A", "B", "C"], [("A", "B"), ("B", "C")])
        )
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.strip(), "")

    def test_並列記法を正しく拾ったSVGはexit_0になる(self) -> None:
        mmd_path = self.write("d.mmd", _mmd("flowchart LR\n    A[A] & B[B] --> C[C]\n"))
        svg_path = self.write(
            "d.svg", _conformant_svg(["A", "C", "B"], [("A", "C"), ("B", "C")])
        )
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.strip(), "")

    def test_擬似状態を正しく拾ったSVGはexit_0になる(self) -> None:
        mmd_path = self.write(
            "d.mmd", _mmd("stateDiagram-v2\n    [*] --> Idle\n    Idle --> [*]\n")
        )
        svg_path = self.write(
            "d.svg",
            _conformant_svg(
                [render.START_STATE_ID, "Idle", render.END_STATE_ID],
                [(render.START_STATE_ID, "Idle"), ("Idle", render.END_STATE_ID)],
            ),
        )
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.strip(), "")

    def test_メッセージ内角括弧を含むsequenceDiagramはexit_0になる(self) -> None:
        mmd_path = self.write(
            "d.mmd",
            _mmd(
                "sequenceDiagram\n"
                "    participant A as Alice\n"
                "    participant B as Bob\n"
                "    A->>B: fetch data[1]\n"
            ),
        )
        svg_path = self.write("d.svg", _conformant_svg(["A", "B"], [("A", "B")]))
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stderr.strip(), "")

    def test_斜めの辺でexit_1になる(self) -> None:
        mmd_path = self.write("d.mmd", "flowchart TD\n    A[Start] --> B[End]\n")
        svg_path = self.write("d.svg", _edge_svg('<path data-edge="A->B" d="M0,0 L10,10"/>'))
        proc = helpers.run_script(SCRIPT, mmd_path, svg_path)
        self.assertEqual(proc.returncode, 1)
        self.assertAnyContains([proc.stderr], "斜めの線分")
        self.assertAnyContains([proc.stderr], "A->B")

    def test_収録例はmmdとsvgの対でそろい全対がexit_0になる(self) -> None:
        """図の playbook は雛形の .svg を Read させるため、規範が名指す雛形が欠けず、どの対も照合を通る。"""
        examples = DIAGRAM / "examples"
        mmds = {p.stem for p in examples.glob("*.mmd")}
        svgs = {p.stem for p in examples.glob("*.svg")}
        named = {
            m.group(1)
            for doc in (helpers.PLUGIN_ROOT / "skills").rglob("*.md")
            for m in re.finditer(r"examples/([\w-]+)\.(?:mmd|svg)\b", doc.read_text(encoding="utf-8"))
        }
        with self.subTest("同名の .svg が無い .mmd"):
            self.assertEqual(sorted(mmds - svgs), [])
        with self.subTest("同名の .mmd が無い .svg"):
            self.assertEqual(sorted(svgs - mmds), [])
        with self.subTest("規範が名指すのに .mmd と .svg の対が無い雛形"):
            self.assertEqual(sorted(named - (mmds & svgs)), [])
        for stem in sorted(mmds & svgs):
            with self.subTest(stem=stem):
                proc = helpers.run_script(SCRIPT, examples / f"{stem}.mmd", examples / f"{stem}.svg")
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_収録例と閲覧ページの雛形は検査と同じ書体を指定する(self) -> None:
        """雛形から写した図の書体が render.py の書体の検査とずれないよう、雛形と svg.md 8. の閲覧ページが同じ書体を指定する。"""
        expected = f"font-family: {render.diagram_checks.FONT_FAMILY};"
        with self.subTest("svg.md 8. の閲覧ページの雛形"):
            self.assertIn(expected, (DIAGRAM / "svg.md").read_text(encoding="utf-8"))
        for svg in sorted((DIAGRAM / "examples").glob("*.svg")):
            with self.subTest(svg=svg.name):
                self.assertIn(expected, svg.read_text(encoding="utf-8"))

    def test_収録例の部品のclassはsvg_mdの11に載りノードの補足の行はsubで書く(self) -> None:
        """雛形から写した class の意味を svg.md 11. で引けるよう、雛形の class が 11. の導入の文か表の 1 列目に載り、ノードの名前の下の補足の行が `sub` である。"""
        svg_md = (DIAGRAM / "svg.md").read_text(encoding="utf-8")
        section = re.search(r"^## 11\. .*?(?=^## 12\. )", svg_md, re.M | re.S)
        self.assertIsNotNone(section, "svg.md に 11. が無い")
        intro = re.search(r"の ?class\(([^)]*)\)に加えて", section.group(0))
        self.assertIsNotNone(intro, "svg.md 11. の導入の文に flow.svg の class の一覧が無い")
        listed = set(re.findall(r"`([a-z][\w-]*)`", intro.group(1)))
        for cell in re.findall(r"^\| ([^|]+?) \|", section.group(0), re.M):
            names = re.findall(r"`([a-z][\w-]*)`", cell)
            span = re.fullmatch(r"`([a-z-]+)(\d+)`〜`\1(\d+)`", cell)
            if span:
                names = [f"{span.group(1)}{i}" for i in range(int(span.group(2)), int(span.group(3)) + 1)]
            listed |= set(names)
        svg_text = "{http://www.w3.org/2000/svg}text"
        for svg in sorted((DIAGRAM / "examples").glob("*.svg")):
            root = ET.parse(svg).getroot()
            used = {c for el in root.iter() for c in el.get("class", "").split()}
            with self.subTest(svg=svg.name, check="svg.md 11. に無い class"):
                self.assertEqual(sorted(used - listed), [])
            # ノードの名前(class なし)か補足の行(sub)の直後に同じ x で並ぶ .label は、ノードの補足の行である。辺のラベルは x がずれる
            misplaced = [
                after.text
                for parent in root.iter()
                for before, after in zip(list(parent), list(parent)[1:])
                if before.tag == after.tag == svg_text
                and before.get("class", "sub") == "sub"
                and after.get("class") == "label"
                and before.get("x") == after.get("x")
            ]
            with self.subTest(svg=svg.name, check="ノードの補足の行の .label"):
                self.assertEqual(misplaced, [])


class ScreenshotTimeoutTest(helpers.TempDirTestCase):
    """Chrome が終了しなくても PNG の出現で撮影を早く終える検査。"""

    def _write_png_then_sleep(self, seconds: int) -> "Path":
        # IEND チャンクまで書き終えた完成品の PNG として扱われるよう、末尾に
        # 正しい IEND チャンクを持たせる(シグネチャ8バイト + 任意の内容 + IEND 12バイト)。
        # dash の printf は \x を解釈しないため 8 進で書く。
        return self.write(
            "dummy-chrome.sh",
            "#!/bin/sh\n"
            'for arg in "$@"; do\n'
            '  case "$arg" in\n'
            "    --screenshot=*) png=\"${arg#--screenshot=}\" ;;\n"
            "  esac\n"
            "done\n"
            'printf \'\\211PNG\\015\\012\\032\\012\' > "$png"\n'
            'printf \'\\000\\000\\000\\000IEND\\256\\102\\140\\202\' >> "$png"\n'
            f"sleep {seconds}\n",
        )

    def _write_incomplete_png_then_sleep(self, seconds: int) -> "Path":
        # PNG シグネチャだけを書き、IEND を書かないまま眠る(撮影途中を模す)。
        return self.write(
            "dummy-chrome-incomplete.sh",
            "#!/bin/sh\n"
            'for arg in "$@"; do\n'
            '  case "$arg" in\n'
            "    --screenshot=*) png=\"${arg#--screenshot=}\" ;;\n"
            "  esac\n"
            "done\n"
            'printf \'\\211PNG\\015\\012\\032\\012\' > "$png"\n'
            f"sleep {seconds}\n",
        )

    def test_PNGの出現でタイムアウトを待たずに終了する(self) -> None:
        dummy_chrome = self._write_png_then_sleep(30)
        dummy_chrome.chmod(0o755)
        svg_path = self.write("d.svg", _svg_text(["A"], []))
        png_path = self.tmp / "out.png"

        with unittest.mock.patch.dict(os.environ, {"CHROME_BIN": str(dummy_chrome)}):
            started = time.monotonic()
            errors = render.screenshot(str(svg_path), str(png_path), timeout=30)
            elapsed = time.monotonic() - started

        self.assertEqual(errors, [])
        self.assertTrue(png_path.exists())
        self.assertGreater(png_path.stat().st_size, 0)
        self.assertLess(elapsed, 15)

    def test_PNGが書けないダミーはタイムアウトで失敗になる(self) -> None:
        dummy_chrome = self.write("dummy-chrome-noop.sh", "#!/bin/sh\nsleep 5\n")
        dummy_chrome.chmod(0o755)
        svg_path = self.write("d.svg", _svg_text(["A"], []))
        png_path = self.tmp / "out.png"

        with unittest.mock.patch.dict(os.environ, {"CHROME_BIN": str(dummy_chrome)}):
            errors = render.screenshot(str(svg_path), str(png_path), timeout=2)

        self.assertTrue(any("タイムアウト" in e for e in errors))

    def test_古いPNGをPNGを書かないダミーの成果と誤認しない(self) -> None:
        dummy_chrome = self.write("dummy-chrome-noop.sh", "#!/bin/sh\nsleep 5\n")
        dummy_chrome.chmod(0o755)
        svg_path = self.write("d.svg", _svg_text(["A"], []))
        png_path = self.tmp / "out.png"
        png_path.write_text("古いPNG", encoding="utf-8")

        with unittest.mock.patch.dict(os.environ, {"CHROME_BIN": str(dummy_chrome)}):
            errors = render.screenshot(str(svg_path), str(png_path), timeout=2)

        self.assertTrue(any("タイムアウト" in e for e in errors))

    def test_IENDを持たない不完全なPNGは完成と判定されずタイムアウトになる(self) -> None:
        dummy_chrome = self._write_incomplete_png_then_sleep(30)
        dummy_chrome.chmod(0o755)
        svg_path = self.write("d.svg", _svg_text(["A"], []))
        png_path = self.tmp / "out.png"

        with unittest.mock.patch.dict(os.environ, {"CHROME_BIN": str(dummy_chrome)}):
            errors = render.screenshot(str(svg_path), str(png_path), timeout=2)

        self.assertTrue(any("タイムアウト" in e for e in errors))

    def test_stderrを大量に出しても撮影を妨げない(self) -> None:
        # PIPE のまま誰も読まないと、stderr がパイプのバッファ(64KB)を埋めた時点で
        # Chrome の書き込みがブロックし、撮影(PNG 書き出し)に到達できなくなる。
        dummy_chrome = self.write(
            "dummy-chrome-noisy.sh",
            "#!/bin/sh\n"
            'for arg in "$@"; do\n'
            '  case "$arg" in\n'
            "    --screenshot=*) png=\"${arg#--screenshot=}\" ;;\n"
            "  esac\n"
            "done\n"
            "head -c 262144 /dev/urandom 1>&2\n"
            'printf \'\\211PNG\\015\\012\\032\\012\' > "$png"\n'
            'printf \'\\000\\000\\000\\000IEND\\256\\102\\140\\202\' >> "$png"\n'
            "exit 0\n",
        )
        dummy_chrome.chmod(0o755)
        svg_path = self.write("d.svg", _svg_text(["A"], []))
        png_path = self.tmp / "out.png"

        with unittest.mock.patch.dict(os.environ, {"CHROME_BIN": str(dummy_chrome)}):
            started = time.monotonic()
            errors = render.screenshot(str(svg_path), str(png_path), timeout=30)
            elapsed = time.monotonic() - started

        self.assertEqual(errors, [])
        self.assertTrue(png_path.exists())
        self.assertLess(elapsed, 15)

    def test_非ゼロ終了時はstderrの内容がメッセージに載る(self) -> None:
        dummy_chrome = self.write(
            "dummy-chrome-fail.sh",
            "#!/bin/sh\necho '想定外のエラーです' 1>&2\nexit 1\n",
        )
        dummy_chrome.chmod(0o755)
        svg_path = self.write("d.svg", _svg_text(["A"], []))
        png_path = self.tmp / "out.png"

        with unittest.mock.patch.dict(os.environ, {"CHROME_BIN": str(dummy_chrome)}):
            errors = render.screenshot(str(svg_path), str(png_path), timeout=5)

        self.assertTrue(any("想定外のエラーです" in e for e in errors))


class ScreenshotTimeoutEnvTest(helpers.TempDirTestCase):
    """DRAW_DIAGRAM_CHROME_TIMEOUT が不正値でも照合だけの実行は落ちない検査。"""

    def test_不正な環境変数でも_png無しの照合はexit_0になる(self) -> None:
        mmd_path = self.write("d.mmd", _mmd("flowchart TD\n    A[Start] --> B[End]\n"))
        svg_path = self.write("d.svg", _conformant_svg(["A", "B"], [("A", "B")]))
        env = dict(os.environ, DRAW_DIAGRAM_CHROME_TIMEOUT="abc")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(mmd_path), str(svg_path)],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
