"""diagram_checks.py — render.py が照合の後に当てる、SVG と .mmd の書式の検査。

`references/svg.md`・`references/mermaid.md`・`../SKILL.md` の決まりのうち、属性・座標・宣言から機械で判定できるものを見る。
指摘は「止める」(render.py が exit 1 で返す)と「注意」(exit 0 のまま標準エラーに `注意:` の行を出す)に分ける。
決定的な規則は止め、文字の幅の見積もりや凡例の推定のように誤検出のありうる判定は注意にとどめる。

幾何の検査(端点・横切り・重なり・角丸)は、flowchart・graph の図で、`<defs>` の外にあり transform の付いた要素の中に無い
data-id の図形と data-edge の線だけに当てる。図形の外形を解釈できない要素(transform の中など)は飛ばす。
標準ライブラリのみで動く。
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# svg.md の値(テストが svg.md の本文と一致することを確かめる)
# ---------------------------------------------------------------------------

LIGHT_TOKENS = {
    "--fg": "#1f2328", "--bg": "#ffffff", "--accent": "#0969da", "--muted": "#59636e", "--panel": "#f6f8fa",
    "--hot-bg": "#ddf4ff", "--old-bg": "#e7ebef", "--danger": "#cf222e", "--danger-bg": "#ffebe9",
    "--actor-1-bg": "#caf7ca", "--actor-2-bg": "#f1e5ff", "--actor-3-bg": "#ffe7d1", "--actor-4-bg": "#c7f5ef",
    "--actor-5-bg": "#ffe5f1", "--callout": "#9a6700", "--callout-bg": "#ffec9e",
}
DARK_TOKENS = {
    "--fg": "#e6edf3", "--bg": "#0d1117", "--accent": "#58a6ff", "--muted": "#9198a1", "--panel": "#161b22",
    "--hot-bg": "#0f2a4d", "--old-bg": "#2a2f36", "--danger": "#f85149", "--danger-bg": "#3c1618",
    "--actor-1-bg": "#1b3724", "--actor-2-bg": "#442f6e", "--actor-3-bg": "#452814", "--actor-4-bg": "#0e353b",
    "--actor-5-bg": "#5c2648", "--callout": "#d29922", "--callout-bg": "#3f2e10",
}
FONT_FAMILY = '"LINE Seed JP", system-ui, "Hiragino Sans", "Noto Sans JP", sans-serif'

# flow.svg の class(svg.md 11. の導入の文)
BASE_CLASSES = ("box", "edge", "label", "title", "frame", "panel")

# svg.md 11. の表。値は (性質, 期待する値)。"var:--x" はトークン、"bold" は太字、数値は px。
PART_CLASSES: dict[str, dict[str, str]] = {
    **{f"actor-{n}": {"fill": f"var:--actor-{n}-bg"} for n in range(1, 6)},
    "ghost": {"fill": "var:--bg", "stroke": "var:--muted", "stroke-dasharray": "6 4"},
    "return": {"stroke": "var:--danger"},
    "hot": {"stroke": "var:--accent"},
    "chip": {"fill": "var:--bg", "stroke": "var:--muted", "stroke-width": "1"},
    "zone": {"fill": "var:--hot-bg", "stroke": "var:--accent"},
    "claim": {"fill": "var:--fg", "font-weight": "bold", "font-size": "20"},
    "icon": {"fill": "none", "stroke": "var:--fg"},
    "icon-dot": {"fill": "var:--panel", "stroke": "var:--fg"},
    "sub": {"fill": "var:--fg"},
    "lane": {"fill": "var:--panel"},
    "head": {"fill": "var:--old-bg"},
    "heading": {"fill": "var:--fg", "font-weight": "bold", "font-size": "16"},
    "name": {"fill": "var:--fg", "font-weight": "bold", "font-size": "16"},
    "divider": {"stroke": "var:--muted"},
    "person": {"fill": "var:--bg", "stroke": "var:--fg"},
    "callout": {"fill": "var:--callout-bg", "stroke": "var:--callout"},
    "leader": {"stroke": "var:--callout", "marker-end": "none"},
    "connector": {"fill": "var:--bg", "stroke": "var:--fg"},
}
# 併記する class(svg.md 11. の表の部品の列)
COMPANION = {
    **{f"actor-{n}": ("box",) for n in range(1, 6)},
    "ghost": ("box",),
    "return": ("edge",),
    "hot": ("box", "chip", "edge"),
}
OVERRIDE_CLASSES = {*(f"actor-{n}" for n in range(1, 6)), "ghost", "return", "hot"}
OVERRIDDEN_CLASSES = {"box", "chip", "edge"}

# svg.md 10. の文字の大きさ
FORMS = ("doc", "slide", "html", "single")

GRID = 20
CYLINDER_RY = 10

# ---------------------------------------------------------------------------
# 指摘
# ---------------------------------------------------------------------------


@dataclass
class Finding:
    stop: bool
    message: str
    # "style"(トークン・書体・マーカー)と "class"(部品の class の宣言)は、--dest-style で注意に下げる
    group: str = ""


def _stop(message: str, group: str = "") -> Finding:
    return Finding(True, message, group)


def _note(message: str, group: str = "") -> Finding:
    return Finding(False, message, group)


def _f(v: float) -> str:
    return f"{v:g}" if abs(v - round(v)) > 1e-6 else str(int(round(v)))


# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------

_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)


@dataclass
class Rule:
    selectors: list[str]
    decls: dict[str, str]
    dark: bool
    order: int


@dataclass
class Stylesheet:
    rules: list[Rule] = field(default_factory=list)
    font_faces: int = 0
    light_root: dict[str, str] = field(default_factory=dict)
    dark_root: dict[str, str] | None = None


def _parse_decls(body: str) -> dict[str, str]:
    decls: dict[str, str] = {}
    for part in body.split(";"):
        if ":" in part:
            name, value = part.split(":", 1)
            decls[name.strip().lower()] = value.strip()
    return decls


def _parse_blocks(text: str, sheet: Stylesheet, dark: bool) -> None:
    pos = 0
    while True:
        brace = text.find("{", pos)
        if brace < 0:
            return
        prelude = text[pos:brace].strip()
        depth, end = 1, brace + 1
        while end < len(text) and depth:
            if text[end] == "{":
                depth += 1
            elif text[end] == "}":
                depth -= 1
            end += 1
        body = text[brace + 1 : end - 1]
        pos = end
        lowered = prelude.lower()
        if lowered.startswith("@font-face"):
            sheet.font_faces += 1
        elif lowered.startswith("@media"):
            _parse_blocks(body, sheet, dark or "prefers-color-scheme" in lowered and "dark" in lowered)
        elif lowered.startswith("@"):
            continue
        else:
            selectors = [s.strip() for s in prelude.split(",") if s.strip()]
            decls = _parse_decls(body)
            sheet.rules.append(Rule(selectors, decls, dark, len(sheet.rules)))
            if ":root" in selectors:
                tokens = {k: v.lower() for k, v in decls.items() if k.startswith("--")}
                if dark:
                    sheet.dark_root = {**(sheet.dark_root or {}), **tokens}
                else:
                    sheet.light_root.update(tokens)


def parse_css(text: str) -> Stylesheet:
    sheet = Stylesheet()
    _parse_blocks(_CSS_COMMENT.sub("", text), sheet, False)
    return sheet


_COMPOUND_RE = re.compile(r"^(?P<tag>[A-Za-z][\w-]*|\*)?(?P<rest>(?:[.#:][\w-]+)*)$")


def _compound(sel: str) -> tuple[str | None, list[str], list[str], list[str]] | None:
    m = _COMPOUND_RE.match(sel)
    if not m:
        return None
    rest = m.group("rest")
    classes = re.findall(r"\.([\w-]+)", rest)
    ids = re.findall(r"#([\w-]+)", rest)
    pseudos = re.findall(r":([\w-]+)", rest)
    return m.group("tag"), classes, ids, pseudos


def _specificity(selector: str) -> tuple[int, int, int]:
    a = b = c = 0
    for part in selector.split():
        comp = _compound(part)
        if not comp:
            continue
        tag, classes, ids, pseudos = comp
        a += len(ids)
        b += len(classes) + len(pseudos)
        c += 1 if tag and tag != "*" else 0
    return a, b, c


# ---------------------------------------------------------------------------
# SVG のモデル
# ---------------------------------------------------------------------------

INHERITED = ("fill", "stroke", "stroke-width", "stroke-dasharray", "font-size", "font-weight", "font-family",
             "marker-end", "text-anchor")
PRESENTATION = INHERITED


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _classes(elem: ET.Element) -> list[str]:
    return (elem.get("class") or "").split()


def _num(value: str | None, default: float = 0.0) -> float:
    if value is None:
        return default
    m = re.match(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)", value)
    return float(m.group(1)) if m else default


def token_of(value: str | None) -> str | None:
    """`var(--x)` なら `--x`、それ以外は None。"""
    if not value:
        return None
    m = re.fullmatch(r"\s*var\(\s*(--[\w-]+)\s*(?:,[^)]*)?\)\s*", value)
    return m.group(1) if m else None


@dataclass
class Shape:
    id: str
    elem: ET.Element
    kind: str  # rect / polygon / path / circle / ellipse
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1
    outline: list[tuple[float, float]]  # 外形を折れ線で近似した点の列(閉じる)
    arcs: int = 0
    rect: tuple[float, float, float, float] | None = None  # x, y, w, h(rect のとき)
    cylinder: tuple[float, float, float, float] | None = None  # x, y, w, h(svg.md 3. の円筒のとき)
    order: int = 0

    def inside(self, x: float, y: float, margin: float = 1.0) -> bool:
        x0, y0, x1, y1 = self.bbox
        if not (x0 + margin < x < x1 - margin and y0 + margin < y < y1 - margin):
            return False
        if self.kind in ("rect", "path"):
            return True
        if not _point_in_polygon(x, y, self.outline):
            return False
        return _distance_to_outline(x, y, self.outline) > margin

    def boundary_distance(self, x: float, y: float) -> float:
        if self.rect:
            rx, ry, rw, rh = self.rect
            dx = max(rx - x, 0.0, x - (rx + rw))
            dy = max(ry - y, 0.0, y - (ry + rh))
            if dx or dy:
                return math.hypot(dx, dy)
            return min(x - rx, rx + rw - x, y - ry, ry + rh - y)
        return _distance_to_outline(x, y, self.outline)


@dataclass
class Seg:
    cmd: str  # "L" は直線、ほかは曲線の命令(A・Q・C・S・T)
    x0: float
    y0: float
    x1: float
    y1: float
    sub: int  # サブパスの番号
    points: list[tuple[float, float]] = field(default_factory=list)  # 曲線の近似の点
    radii: tuple[float, float] = (0.0, 0.0)  # 弧の半径(rx, ry)


@dataclass
class Edge:
    src: str
    dst: str
    name: str
    elem: ET.Element
    segs: list[Seg]
    dashed: bool
    marker_end: bool
    order: int

    @property
    def lines(self) -> list[Seg]:
        return [s for s in self.segs if s.cmd == "L" and (abs(s.x1 - s.x0) > 1e-6 or abs(s.y1 - s.y0) > 1e-6)]

    @property
    def start(self) -> tuple[float, float]:
        return self.segs[0].x0, self.segs[0].y0

    @property
    def end(self) -> tuple[float, float]:
        return self.segs[-1].x1, self.segs[-1].y1


@dataclass
class Text:
    elem: ET.Element
    x: float
    y: float
    size: float
    anchor: str
    content: str
    classes: list[str]
    fill: str | None
    order: int
    width: float = 0.0

    @property
    def box(self) -> tuple[float, float, float, float]:
        if self.anchor == "middle":
            x0 = self.x - self.width / 2
        elif self.anchor == "end":
            x0 = self.x - self.width
        else:
            x0 = self.x
        # 和文の仮想ボディ(上 0.88・下 0.12)で高さを見積もる
        return x0, self.y - self.size * 0.88, x0 + self.width, self.y + self.size * 0.12


@dataclass
class Model:
    root: ET.Element
    viewbox: tuple[float, float, float, float] | None
    sheet: Stylesheet
    computed: dict[ET.Element, dict[str, str]]
    order: dict[ET.Element, int]
    geometric: set[ET.Element]  # <defs> の外で transform の中に無い要素
    shapes: dict[str, list[Shape]]
    edges: list[Edge]
    texts: list[Text]
    used_classes: dict[str, list[ET.Element]]
    unparsed_edges: list[str]

    def all_shapes(self) -> list[Shape]:
        return [s for group in self.shapes.values() for s in group]


def estimate_width(text: str, size: float) -> float:
    """svg.md 2.・10. の目安で文字の幅を見積もる。全角は文字の大きさ、大文字・数字は 0.75 倍、半角のほかは 0.6 倍。

    半角の空白は目安に無く、実際の書体で小文字より狭いので 0.3 倍で見積もる。
    """
    width = 0.0
    for ch in text:
        if ord(ch) > 0xFF:
            width += size
        elif ch.isupper() or ch.isdigit():
            width += size * 0.75
        elif ch == " ":
            width += size * 0.3
        else:
            width += size * 0.6
    return width


# --- path ------------------------------------------------------------------

_PATH_SEP_RE = re.compile(r"[\s,]*")
_PATH_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PATH_FLAG_RE = re.compile(r"[01]")
_PATH_CMD_RE = re.compile(r"[A-Za-z]")
_PATH_ARGC = {"M": 2, "L": 2, "T": 2, "H": 1, "V": 1, "Q": 4, "S": 4, "C": 6, "A": 7, "Z": 0}


def _arc_points(x0, y0, rx, ry, phi_deg, large, sweep, x1, y1, steps=24) -> list[tuple[float, float]]:
    """SVG の弧(端点の形)を中心の形に直し、近似の点の列を返す(SVG 1.1 付録 F.6.5)。"""
    if rx == 0 or ry == 0 or (x0 == x1 and y0 == y1):
        return [(x1, y1)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(phi_deg)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    x1p = cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(num / den, 0.0)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp, cyp = coef * rx * y1p / ry, -coef * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x0 + x1) / 2
    cy = sin_p * cxp + cos_p * cyp + (y0 + y1) / 2

    def angle(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    pts = []
    for i in range(1, steps + 1):
        t = t1 + dt * i / steps
        px, py = rx * math.cos(t), ry * math.sin(t)
        pts.append((cos_p * px - sin_p * py + cx, sin_p * px + cos_p * py + cy))
    return pts


def _bezier(points: list[tuple[float, float]], steps=12) -> list[tuple[float, float]]:
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        pts = list(points)
        while len(pts) > 1:
            pts = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(pts, pts[1:])]
        out.append(pts[0])
    return out


def path_segments(d: str) -> list[Seg]:
    """path の d を線分と曲線の列にする。解釈できなければ ValueError。"""
    segs: list[Seg] = []
    x = y = start_x = start_y = 0.0
    cmd = ""
    sub = -1
    last_ctrl: tuple[str, float, float] | None = None
    pos = _PATH_SEP_RE.match(d).end()
    if pos < len(d) and d[pos] not in "Mm":
        raise ValueError("先頭が M/m でない")
    while pos < len(d):
        m = _PATH_CMD_RE.match(d, pos)
        if m:
            cmd = m.group()
            if cmd.upper() not in _PATH_ARGC:
                raise ValueError(f"未知の命令 {cmd!r}(位置 {pos})")
            pos = _PATH_SEP_RE.match(d, m.end()).end()
        elif not cmd or cmd.upper() == "Z":
            raise ValueError(f"命令の無い引数がある(位置 {pos})")
        upper = cmd.upper()
        args: list[float] = []
        for i in range(_PATH_ARGC[upper]):
            arg_re = _PATH_FLAG_RE if upper == "A" and i in (3, 4) else _PATH_NUM_RE
            am = arg_re.match(d, pos)
            if not am:
                raise ValueError(f"{cmd} の引数が足りない(位置 {pos})")
            args.append(float(am.group()))
            pos = _PATH_SEP_RE.match(d, am.end()).end()
        rel = cmd.islower()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if upper == "M":
            x = start_x = ox + args[0]
            y = start_y = oy + args[1]
            sub += 1
            cmd = "l" if rel else "L"
            last_ctrl = None
            continue
        if upper == "Z":
            segs.append(Seg("L", x, y, start_x, start_y, sub))
            x, y = start_x, start_y
            last_ctrl = None
            continue
        if upper == "H":
            nx, ny = ox + args[0], y
        elif upper == "V":
            nx, ny = x, oy + args[0]
        else:
            nx, ny = ox + args[-2], oy + args[-1]
        if upper in ("L", "H", "V"):
            segs.append(Seg("L", x, y, nx, ny, sub))
            last_ctrl = None
        elif upper == "A":
            pts = _arc_points(x, y, args[0], args[1], args[2], int(args[3]), int(args[4]), nx, ny)
            segs.append(Seg("A", x, y, nx, ny, sub, pts, (abs(args[0]), abs(args[1]))))
            last_ctrl = None
        else:
            if upper == "Q":
                c = [(ox + args[0], oy + args[1])]
            elif upper == "T":
                c = [(2 * x - last_ctrl[1], 2 * y - last_ctrl[2])] if last_ctrl and last_ctrl[0] == "Q" else [(x, y)]
            elif upper == "C":
                c = [(ox + args[0], oy + args[1]), (ox + args[2], oy + args[3])]
            else:  # S
                c1 = (2 * x - last_ctrl[1], 2 * y - last_ctrl[2]) if last_ctrl and last_ctrl[0] == "C" else (x, y)
                c = [c1, (ox + args[0], oy + args[1])]
            pts = _bezier([(x, y), *c, (nx, ny)])
            segs.append(Seg(upper, x, y, nx, ny, sub, pts))
            kind = "Q" if upper in ("Q", "T") else "C"
            last_ctrl = (kind, c[-1][0], c[-1][1])
        x, y = nx, ny
    return segs


def _outline_from_segs(segs: list[Seg]) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for s in segs:
        if not pts or (pts[-1] != (s.x0, s.y0)):
            pts.append((s.x0, s.y0))
        pts.extend(s.points if s.points else [(s.x1, s.y1)])
    return pts


def _point_in_polygon(x: float, y: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < xi:
                inside = not inside
    return inside


def _seg_point_distance(px, py, x0, y0, x1, y1) -> float:
    dx, dy = x1 - x0, y1 - y0
    if dx == dy == 0:
        return math.hypot(px - x0, py - y0)
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def _distance_to_outline(x: float, y: float, pts: list[tuple[float, float]]) -> float:
    if not pts:
        return math.inf
    n = len(pts)
    return min(_seg_point_distance(x, y, *pts[i], *pts[(i + 1) % n]) for i in range(n))


def _bbox(pts: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _ellipse_outline(cx, cy, rx, ry, steps=48) -> list[tuple[float, float]]:
    return [(cx + rx * math.cos(2 * math.pi * i / steps), cy + ry * math.sin(2 * math.pi * i / steps)) for i in range(steps)]


def _shape_geometry(elem: ET.Element, tag: str) -> tuple[str, list[tuple[float, float]], int, tuple | None, tuple | None] | None:
    """(種類, 外形の点, 弧の数, rect, 円筒) を返す。解釈できなければ None。"""
    try:
        if tag == "rect":
            x, y = _num(elem.get("x")), _num(elem.get("y"))
            w, h = _num(elem.get("width")), _num(elem.get("height"))
            return "rect", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], 0, (x, y, w, h), None
        if tag == "polygon":
            nums = [float(v) for v in _PATH_NUM_RE.findall(elem.get("points") or "")]
            pts = list(zip(nums[0::2], nums[1::2]))
            return ("polygon", pts, 0, None, None) if len(pts) >= 3 else None
        if tag == "circle":
            cx, cy, r = _num(elem.get("cx")), _num(elem.get("cy")), _num(elem.get("r"))
            return "circle", _ellipse_outline(cx, cy, r, r), 0, None, None
        if tag == "ellipse":
            cx, cy = _num(elem.get("cx")), _num(elem.get("cy"))
            rx, ry = _num(elem.get("rx")), _num(elem.get("ry"))
            return "ellipse", _ellipse_outline(cx, cy, rx, ry), 0, None, None
        if tag == "path":
            segs = path_segments(elem.get("d") or "")
            if not segs:
                return None
            # 円筒の楕円の弧だけを数える(角丸の矩形の弧は rx と ry が等しい)
            arcs = sum(1 for s in segs if s.cmd == "A" and s.radii[0] >= 2 * s.radii[1] > 0)
            cyl = _cylinder(segs)
            return "path", _outline_from_segs(segs), arcs, None, cyl
    except (ValueError, TypeError):
        return None
    return None


def _cylinder(segs: list[Seg]) -> tuple[float, float, float, float] | None:
    """svg.md 3. の円筒の雛形(縦の線・弧・縦の線・弧・弧)なら (x, y, w, h) を返す。"""
    cmds = [s.cmd for s in segs]
    if cmds != ["L", "A", "L", "A", "A"]:
        return None
    side = segs[0]
    if abs(side.x1 - side.x0) > 1e-6:
        return None
    x = side.x0
    w = segs[1].x1 - segs[1].x0
    top = side.y0
    pts = [p for s in segs for p in s.points]
    ry = max(abs(p[1] - top) for p in pts if abs(p[1] - top) < abs(p[1] - side.y1) + 1e-6) if pts else CYLINDER_RY
    ry = round(ry)
    return x, top - ry, w, side.y1 - side.y0 + 2 * ry


def _parse_points_attr(elem: ET.Element) -> list[Seg]:
    nums = [float(v) for v in _PATH_NUM_RE.findall(elem.get("points") or "")]
    pts = list(zip(nums[0::2], nums[1::2]))
    return [Seg("L", *a, *b, 0) for a, b in zip(pts, pts[1:])]


def build_model(path: str | Path | None = None, text: str | None = None) -> Model:
    root = ET.fromstring(text) if text is not None else ET.parse(path).getroot()
    vb = None
    parts = (root.get("viewBox") or "").replace(",", " ").split()
    if len(parts) == 4:
        try:
            vb = tuple(float(p) for p in parts)
        except ValueError:
            vb = None

    css = "".join("".join(e.itertext()) for e in root.iter() if _local(e.tag) == "style")
    sheet = parse_css(css)

    parent: dict[ET.Element, ET.Element] = {}
    for p in root.iter():
        for c in p:
            parent[c] = p

    def matches(elem: ET.Element, selector: str) -> bool:
        parts = selector.split()
        if not parts or any(_compound(p) is None for p in parts if p != ">"):
            return False
        parts = [p for p in parts if p != ">"]

        def match_one(e: ET.Element, part: str) -> bool:
            tag, classes, ids, pseudos = _compound(part)
            if tag and tag != "*" and _local(e.tag) != tag:
                return False
            cls = set(_classes(e))
            if any(c not in cls for c in classes):
                return False
            if any(e.get("id") != i for i in ids):
                return False
            for p in pseudos:
                if p == "root":
                    if e is not root:
                        return False
                else:
                    return False
            return True

        if not match_one(elem, parts[-1]):
            return False
        e = elem
        for part in reversed(parts[:-1]):
            e = parent.get(e)
            while e is not None and not match_one(e, part):
                e = parent.get(e)
            if e is None:
                return False
        return True

    light_rules = sorted(
        ((sel, r) for r in sheet.rules if not r.dark for sel in r.selectors),
        key=lambda t: (_specificity(t[0]), t[1].order),
    )

    computed: dict[ET.Element, dict[str, str]] = {}
    order: dict[ET.Element, int] = {}
    geometric: set[ET.Element] = set()
    used: dict[str, list[ET.Element]] = {}

    def visit(elem: ET.Element, inherited: dict[str, str], geo: bool) -> None:
        order[elem] = len(order)
        tag = _local(elem.tag)
        own: dict[str, str] = {}
        for name in PRESENTATION:
            if elem.get(name) is not None:
                own[name] = elem.get(name)
        for sel, rule in light_rules:
            if matches(elem, sel):
                own.update({k: v for k, v in rule.decls.items() if not k.startswith("--")})
        if elem.get("style"):
            own.update(_parse_decls(elem.get("style")))
        props = {**{k: v for k, v in inherited.items()}, **own}
        computed[elem] = props
        geo = geo and tag not in ("defs", "marker", "symbol", "clipPath", "mask", "pattern") and not elem.get("transform")
        if geo:
            geometric.add(elem)
        for c in _classes(elem):
            used.setdefault(c, []).append(elem)
        child_inherit = {k: v for k, v in props.items() if k in INHERITED}
        for child in elem:
            visit(child, child_inherit, geo)

    visit(root, {}, True)

    shapes: dict[str, list[Shape]] = {}
    edges: list[Edge] = []
    unparsed: list[str] = []
    texts: list[Text] = []
    for elem in root.iter():
        tag = _local(elem.tag)
        if elem not in geometric:
            continue
        data_id = elem.get("data-id")
        if data_id:
            geom = _shape_geometry(elem, tag)
            if geom:
                kind, outline, arcs, rect, cyl = geom
                shapes.setdefault(data_id, []).append(
                    Shape(data_id, elem, kind, _bbox(outline), outline, arcs, rect, cyl, order[elem])
                )
        data_edge = elem.get("data-edge")
        if data_edge and "->" in data_edge:
            src, dst = data_edge.split("->", 1)
            try:
                if tag == "path":
                    segs = path_segments(elem.get("d") or "")
                elif tag == "line":
                    segs = [Seg("L", *(float(elem.get(k) or 0) for k in ("x1", "y1", "x2", "y2")), 0)]
                elif tag == "polyline":
                    segs = _parse_points_attr(elem)
                else:
                    segs = []
            except (ValueError, TypeError):
                segs = []
            props = computed[elem]
            dash = (props.get("stroke-dasharray") or "none").strip()
            if segs:
                edges.append(Edge(src, dst, data_edge, elem, segs, dash not in ("none", "0", ""),
                                  (props.get("marker-end") or "none").strip() != "none", order[elem]))
            else:
                unparsed.append(data_edge)
        if tag == "text":
            texts.extend(_texts(elem, computed, order))
    return Model(root, vb, sheet, computed, order, geometric, shapes, edges, texts, used, unparsed)


def _font_size(props: dict[str, str]) -> float:
    return _num(props.get("font-size"), 16.0) or 16.0


def _texts(elem: ET.Element, computed, order) -> list[Text]:
    props = computed[elem]
    base_x, base_y = _num(elem.get("x")), _num(elem.get("y"))
    anchor = (props.get("text-anchor") or "start").strip()
    out: list[Text] = []
    tspans = [c for c in elem if _local(c.tag) == "tspan"]
    positioned = [t for t in tspans if t.get("x") is not None or t.get("y") is not None or t.get("dy") is not None]
    if positioned:
        head = (elem.text or "").strip()
        x, y = base_x, base_y
        if head:
            out.append(_make_text(elem, x, y, props, anchor, head, order))
        for t in tspans:
            tp = computed.get(t, props)
            x = _num(t.get("x"), x) if t.get("x") is not None else x
            y = _num(t.get("y"), y) if t.get("y") is not None else y + _num(t.get("dy"), 0.0)
            content = "".join(t.itertext()).strip()
            if content:
                out.append(_make_text(t, x, y, tp, (tp.get("text-anchor") or anchor).strip(), content, order, elem))
        return out
    content = "".join(elem.itertext()).strip()
    if content:
        out.append(_make_text(elem, base_x, base_y, props, anchor, content, order))
    return out


def _make_text(elem, x, y, props, anchor, content, order, owner=None) -> Text:
    size = _font_size(props)
    owner = owner if owner is not None else elem
    classes = _classes(owner) + ([c for c in _classes(elem) if c not in _classes(owner)] if owner is not elem else [])
    t = Text(elem, x, y, size, anchor, content, classes, props.get("fill"), order[owner])
    t.width = estimate_width(content, size)
    return t


# ---------------------------------------------------------------------------
# .mmd の詳細(flowchart)
# ---------------------------------------------------------------------------

NODE_ID = r"[A-Za-z0-9_]+"
_SHAPE = r"\[\(.*?\)\]|\(\[.*?\]\)|\[.*?\]|\(.*?\)|\{.*?\}"
_NODE_DECL = re.compile(rf"({NODE_ID})({_SHAPE})")
_ARROW = r"-\.->|-->|---|==>|===|-\.-"
_EDGE_RE = re.compile(rf"({NODE_ID})(?:{_SHAPE})?\s*({_ARROW})\s*(?:\|([^|]*)\|\s*)?(?=({NODE_ID}))")
_LABEL_RE = re.compile(r"\|([^|]*)\|")


@dataclass
class MmdNode:
    id: str
    shape: str  # cyl / diamond / other
    label: str
    group: str | None


@dataclass
class MmdDetail:
    kind: str
    nodes: dict[str, MmdNode]
    edges: list[tuple[str, str, str | None]]  # (src, dst, ラベル)
    raw_labels: list[tuple[int, str]]  # (行番号, |…| の中身)
    lines: list[str]
    undirected: set[str] = field(default_factory=set)  # 矢尻の無い辺(---・===・-.-)の "src->dst"


def _strip_label(raw: str) -> str:
    s = raw.strip()
    for o, c in (("[(", ")]"), ("([", "])"), ("[", "]"), ("(", ")"), ("{", "}")):
        if s.startswith(o) and s.endswith(c):
            s = s[len(o) : -len(c)]
            break
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        s = s[1:-1]
    return s


def parse_mmd_detail(text: str) -> MmdDetail:
    lines = text.splitlines()
    kind = ""
    for line in lines:
        s = line.strip()
        if s and not s.startswith("%%"):
            kind = s.split()[0]
            break
    nodes: dict[str, MmdNode] = {}
    edges: list[tuple[str, str, str | None]] = []
    raw_labels: list[tuple[int, str]] = []
    undirected: set[str] = set()
    stack: list[str] = []
    if kind not in ("flowchart", "graph"):
        return MmdDetail(kind, nodes, edges, raw_labels, lines)
    for no, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        first = line.split()[0]
        if first == "subgraph":
            m = re.match(rf"subgraph\s+({NODE_ID})", line)
            stack.append(m.group(1) if m else line)
            continue
        if first == "end":
            if stack:
                stack.pop()
            continue
        if first in ("flowchart", "graph", "direction"):
            continue
        for lm in _LABEL_RE.finditer(line):
            raw_labels.append((no, lm.group(1)))
        no_labels = _LABEL_RE.sub("", line)
        for m in _NODE_DECL.finditer(no_labels):
            nid, shape = m.group(1), m.group(2)
            if nid not in nodes:
                kind_s = "cyl" if shape.startswith("[(") else "diamond" if shape.startswith("{") else "other"
                nodes[nid] = MmdNode(nid, kind_s, _strip_label(shape), stack[-1] if stack else None)
        for m in _EDGE_RE.finditer(line):
            src, arrow, label, dst = m.group(1), m.group(2), m.group(3), m.group(4)
            edges.append((src, dst, _strip_label(label) if label is not None else None))
            if not arrow.endswith(">"):
                undirected.add(f"{src}->{dst}")
            for nid in (src, dst):
                if nid not in nodes:
                    nodes[nid] = MmdNode(nid, "other", nid, stack[-1] if stack else None)
    return MmdDetail(kind, nodes, edges, raw_labels, lines, undirected)


# ---------------------------------------------------------------------------
# 検査: .mmd
# ---------------------------------------------------------------------------

# id が style・class・click のノードの行(`click[…] --> x`)を除くため、キーワードの後が空白と識別子の行に限る
_STYLE_LINE = re.compile(r"^(style|classDef|class|linkStyle|click)\s+[A-Za-z0-9_,]+(?:\s|$)")


def check_mmd(text: str) -> list[Finding]:
    out: list[Finding] = []
    lines = text.splitlines()
    kind = ""
    head_comments = 0
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("%%"):
            if not kind:
                head_comments += 1
            continue
        kind = s.split()[0]
        break

    if kind in ("flowchart", "graph", "stateDiagram-v2", "sequenceDiagram"):
        for no, raw in enumerate(lines, 1):
            s = raw.strip()
            if s.startswith("%%{") and "init" in s:
                out.append(_stop(f".mmd の {no} 行目に見た目の設定 `%%{{init}}` がある。.mmd にはノードと辺だけを書き、色・線・配置は SVG で決める"))
            elif _STYLE_LINE.match(s) or ":::" in s:
                word = ":::" if ":::" in s and not _STYLE_LINE.match(s) else _STYLE_LINE.match(s).group(1)
                out.append(_stop(f".mmd の {no} 行目に見た目の記述 `{word}` がある。.mmd にはノードと辺だけを書き、色・線・配置は SVG で決める"))

    if head_comments < 3:
        out.append(_note(f".mmd の先頭のコメント(%%)が {head_comments} 行しかない。図の主題・主体と処理の対応・図の範囲の3つを書く(mermaid.md 1.)"))

    detail = parse_mmd_detail(text)
    if detail.kind not in ("flowchart", "graph"):
        return out
    for no, label in detail.raw_labels:
        s = label.strip()
        if re.search(r"[()()]", s) and not (len(s) >= 2 and s[0] == s[-1] == '"'):
            out.append(_stop(f".mmd の {no} 行目の辺ラベル |{label}| が括弧を含むのに二重引用符で囲まれていない。|\"{s}\"| のように囲む。囲まないと mermaid の構文エラーになる"))
    for src, dst, label in detail.edges:
        if label and re.match(r"^\d+(?:\s|\.|。|、|$)", label):
            out.append(_note(f"辺 {src}->{dst} のラベル「{label}」が番号で始まる。順序は辺とひし形の分岐で示し、番号つきの矢印で示さない(mermaid.md 3.)"))
    for node in detail.nodes.values():
        if node.shape != "diamond":
            continue
        outs = [lab or "" for s, _d, lab in detail.edges if s == node.id]
        ok = len(outs) == 2 and sorted(outs, key=lambda l: l.startswith("いいえ"))[0].startswith("はい") and any(
            l.startswith("いいえ") for l in outs
        )
        if not ok:
            out.append(_note(f"ひし形 {node.id} から出る辺が「はい」「いいえ」の2本でない({len(outs)} 本)。判定は「はい」と「いいえ」の2本に分ける(mermaid.md 3.)"))
    return out


# ---------------------------------------------------------------------------
# 検査: SVG のルートと <style>
# ---------------------------------------------------------------------------


def check_root(model: Model) -> list[Finding]:
    out: list[Finding] = []
    root = model.root
    if root.get("aria-roledescription") is not None or (root.get("id") or "").startswith("mermaid"):
        out.append(_stop("SVG が mermaid の描画の出力である(ルートの aria-roledescription か id=\"mermaid-…\")。mermaid の描画を埋め込まず、.mmd を元に SVG を書く(SKILL.md 2.)"))
    if model.viewbox is None:
        out.append(_stop("ルートの <svg> に viewBox が無い。viewBox で寸法を指定し、width・height を同じ数値にする"))
    else:
        _, _, vw, vh = model.viewbox
        w, h = root.get("width"), root.get("height")
        if w is None or h is None or abs(_num(w, -1) - vw) > 1e-6 or abs(_num(h, -1) - vh) > 1e-6:
            out.append(_stop(f"ルートの width・height({w}・{h})が viewBox の幅・高さ({_f(vw)}・{_f(vh)})と違う。width・height は viewBox と同じ数値にし、埋め込み先で拡大縮小できるようにする"))
    if root.get("role") != "img" or not (root.get("aria-label") or "").strip():
        out.append(_stop("ルートの <svg> に role=\"img\" と空でない aria-label が無い。aria-label には図が伝える内容を1文で書く(svg.md 5.)"))
    return out


def _norm_family(v: str) -> str:
    return re.sub(r"\s*,\s*", ",", v.strip().replace("'", '"'))


def check_style(model: Model, undirected: set[str] | frozenset[str] = frozenset()) -> list[Finding]:
    out: list[Finding] = []
    sheet = model.sheet

    def stop(msg: str) -> None:
        out.append(_stop(msg, "style"))

    if not sheet.light_root:
        stop("<style> に色トークンの :root が無い。svg.md 2. の :root を写す(svg.md 2.)")
    if sheet.dark_root is None:
        stop("<style> に @media (prefers-color-scheme: dark) の内側の :root が無い。ダークの値で上書きする(svg.md 2.)")
    elif sheet.light_root:
        missing = sorted(set(sheet.light_root) - set(sheet.dark_root))
        extra = sorted(set(sheet.dark_root) - set(sheet.light_root))
        if missing or extra:
            stop("ライトとダークの :root のトークンがそろわない(" + "・".join(
                ([f"ダークに無い {', '.join(missing)}"] if missing else []) + ([f"ライトに無い {', '.join(extra)}"] if extra else [])
            ) + ")。両方で同じトークンを定義する(svg.md 2.)")
    for theme, defined, expect in (("ライト", sheet.light_root, LIGHT_TOKENS), ("ダーク", sheet.dark_root or {}, DARK_TOKENS)):
        wrong = [f"{k}: {v}(svg.md は {expect[k]})" for k, v in defined.items() if k in expect and v != expect[k]]
        unknown = [k for k in defined if k not in expect]
        if wrong:
            stop(f"{theme}の :root の値が svg.md 2. と違う: " + "、".join(wrong) + "。svg.md 2. の値を写す(svg.md 2.)")
        if unknown:
            out.append(_note(f"{theme}の :root に svg.md 2. に無いトークンがある: " + "、".join(unknown) + "。色は svg.md 2. のトークンで足りないかを確かめる(svg.md 2.)", "style"))
    families = [r.decls["font-family"] for r in sheet.rules if "font-family" in r.decls]
    if not any(_norm_family(f) == _norm_family(FONT_FAMILY) for f in families):
        stop(f"<style> に書体の指定が無い。text に font-family: {FONT_FAMILY} を指定する")
    if sheet.font_faces:
        stop("<style> に @font-face がある。書体は埋め込まず、読み手の環境に無ければ font-family の後ろの書体で表示させる")
    if any(e.get("data-edge") and e.get("data-edge") not in undirected for e in model.root.iter()):
        markers = [e for e in model.root.iter() if _local(e.tag) == "marker"]
        ok = any(
            (c.get("fill") or "") == "context-stroke" or "context-stroke" in (c.get("style") or "")
            for m in markers for c in m.iter() if c is not m
        )
        if not ok:
            stop("辺があるのに、<defs> に fill=\"context-stroke\" の矢尻を持つ <marker> が無い。svg.md 4. の <marker> を写す(svg.md 4.)")
        no_marker = [e.name for e in model.edges if not e.marker_end and e.name not in undirected]
        if no_marker:
            stop("marker-end の無い辺がある: " + ", ".join(no_marker) + "。矢印の辺(.mmd の -->・==>・-.->)の要素には marker-end: url(#arrow) を指定する")
    return out


# ---------------------------------------------------------------------------
# 検査: 部品の class
# ---------------------------------------------------------------------------


def _value_matches(prop: str, expected: str, actual: str | None) -> bool:
    actual = (actual or "").strip()
    if expected.startswith("var:"):
        return token_of(actual) == expected[4:]
    if prop == "font-weight":
        return actual in ("bold", "bolder") or _num(actual, 0) >= 600
    if prop in ("font-size", "stroke-width"):
        return abs(_num(actual, -1) - float(expected)) < 1e-6
    if prop == "stroke-dasharray":
        return re.sub(r"[\s,]+", " ", actual) == expected
    if prop == "marker-end":
        return actual in ("", "none")
    return actual == expected


def _describe(prop: str, expected: str) -> str:
    names = {"fill": "塗り", "stroke": "線", "stroke-width": "線の太さ", "stroke-dasharray": "破線",
             "font-size": "文字の大きさ", "font-weight": "太さ", "marker-end": "矢尻"}
    if expected.startswith("var:"):
        value = expected[4:]
    elif prop == "marker-end":
        value = "なし"
    elif prop == "font-weight":
        value = "太字"
    elif prop in ("font-size", "stroke-width"):
        value = f"{expected}px"
    else:
        value = expected
    return f"{names.get(prop, prop)} {value}"


def check_classes(model: Model) -> list[Finding]:
    out: list[Finding] = []

    def stop(msg: str) -> None:
        out.append(_stop(msg, "class"))

    known = set(BASE_CLASSES) | set(PART_CLASSES)
    unknown = sorted(c for c in model.used_classes if c not in known)
    if unknown:
        out.append(_note("svg.md 11. に無い class を使っている: " + ", ".join(unknown) + "。部品は flow.svg と svg.md 11. の class で描く(svg.md 11.)"))

    for cls, spec in PART_CLASSES.items():
        elems = model.used_classes.get(cls, [])
        if not elems:
            continue
        bad: dict[str, int] = {}
        for elem in elems:
            props = model.computed[elem]
            classes = set(_classes(elem))
            if cls == "chip" and "hot" in classes:
                continue  # hot は chip の塗りと線を上書きする(svg.md 11.)
            for prop, expected in spec.items():
                if not _value_matches(prop, expected, props.get(prop)):
                    bad[_describe(prop, expected)] = bad.get(_describe(prop, expected), 0) + 1
            if cls == "hot" and classes & {"box", "chip"} and token_of(props.get("fill")) != "--hot-bg":
                bad["塗り --hot-bg"] = bad.get("塗り --hot-bg", 0) + 1
            if cls in COMPANION and not classes & set(COMPANION[cls]):
                bad["併記する " + "・".join(COMPANION[cls])] = bad.get("併記する " + "・".join(COMPANION[cls]), 0) + 1
        if bad:
            stop(f"class {cls} の要素が svg.md 11. の表と違う: " + "、".join(f"{k}({v} 要素)" for k, v in bad.items())
                 + f"。{cls} は表の塗りと線で描く(svg.md 11.)")
    if "sub" in model.used_classes and "label" in model.used_classes:
        sub_sizes = {_font_size(model.computed[e]) for e in model.used_classes["sub"]}
        label_sizes = {_font_size(model.computed[e]) for e in model.used_classes["label"]}
        if sub_sizes != label_sizes:
            stop(f"class sub の文字の大きさ({', '.join(_f(s) for s in sorted(sub_sizes))}px)が label({', '.join(_f(s) for s in sorted(label_sizes))}px)と違う。sub は label と同じ大きさにする(svg.md 11.)")
    for elem in model.used_classes.get("frame", []):
        props = model.computed[elem]
        dash = (props.get("stroke-dasharray") or "none").strip()
        fill = (props.get("fill") or "").strip()
        if dash in ("none", "") or not (fill == "none" or token_of(fill) == "--panel"):
            stop("グループ枠(class frame)が点線でないか、塗りが none・--panel でない。グループ枠は --panel の薄い塗りに点線の枠、または塗り無しの点線にする(svg.md 3.)")
            break
    for elem in model.used_classes.get("panel", []):
        if token_of(model.computed[elem].get("fill")) != "--panel":
            stop("class panel の塗りが --panel でない。グループ枠の塗りは --panel にする(svg.md 3.)")
            break
    ghosts = {re.sub(r"[\s,]+", " ", (model.computed[e].get("stroke-dasharray") or "").strip()) for e in model.used_classes.get("ghost", [])}
    frames = {re.sub(r"[\s,]+", " ", (model.computed[e].get("stroke-dasharray") or "").strip()) for e in model.used_classes.get("frame", [])}
    if ghosts & frames - {"", "none"}:
        stop("class ghost の破線とグループ枠(frame)の点線の間隔が同じである。ghost の破線(6 4)は間隔を変えてグループ枠の点線と見分ける")
    # 上書きの class は <style> で box・chip・edge より後に書く
    single = [(r.order, sel[1:]) for r in model.sheet.rules if not r.dark for sel in r.selectors if re.fullmatch(r"\.[\w-]+", sel)]
    last_base = max((o for o, c in single if c in OVERRIDDEN_CLASSES), default=-1)
    early = sorted({c for o, c in single if c in OVERRIDE_CLASSES and o < last_base})
    if early:
        stop("<style> で " + ", ".join(f".{c}" for c in early) + " が .box・.chip・.edge より前にある。actor-1〜actor-5・ghost・return・hot は box・chip・edge の塗りと線を上書きするので、<style> でそれらより後に書く")
    return out


# ---------------------------------------------------------------------------
# 検査: 塗りと文字の色
# ---------------------------------------------------------------------------


def _shape_elems(model: Model) -> list[ET.Element]:
    return [e for e in model.root.iter() if _local(e.tag) in ("rect", "path", "polygon", "circle", "ellipse")]


def check_colors(model: Model) -> list[Finding]:
    out: list[Finding] = []
    pairs = {"--hot-bg": "--accent", "--danger-bg": "--danger"}
    bad: dict[str, int] = {}
    for elem in _shape_elems(model):
        props = model.computed[elem]
        fill = token_of(props.get("fill"))
        if fill in pairs and token_of(props.get("stroke")) != pairs[fill]:
            key = f"塗り {fill} の図形の線が {pairs[fill]} でない"
            bad[key] = bad.get(key, 0) + 1
    for k, v in bad.items():
        out.append(_stop(f"{k}({v} 個)。強調と脅威は塗りの差が小さいので、塗りと線の色を併用する"))

    muted = [t for t in model.texts if token_of(t.fill) == "--muted" and "label" not in t.classes]
    if muted:
        sample = "、".join(f"「{t.content[:12]}」" for t in muted[:3])
        out.append(_stop(f"--muted の文字が .label でない要素にある({len(muted)} 件: {sample})。ノード名と補足の行は --fg にし、--muted は辺のラベルと凡例の文字(.label)に限る(svg.md 3.)"))

    fg_only = [e for c in [*(f"actor-{n}" for n in range(1, 6)), "callout"] for e in model.used_classes.get(c, []) if e in model.geometric]
    regions = [g for g in (_shape_geometry(e, _local(e.tag)) for e in fg_only) if g]
    hits = [t for t in model.texts if "label" in t.classes and token_of(t.fill) == "--muted"
            and any(_point_in_polygon(t.x, t.y - t.size / 3, g[1]) for g in regions)]
    if hits:
        out.append(_note(f"主体の塗りか --callout-bg の上に --muted の .label がある({len(hits)} 件)。ダークでコントラストが足りないので --fg にする(svg.md 3.)"))

    node_elems = [s.elem for s in model.all_shapes()]
    styles = {}
    for e in node_elems:
        p = model.computed[e]
        styles.setdefault(((p.get("fill") or "").strip(), (p.get("stroke-dasharray") or "none").strip()), set()).add((p.get("stroke") or "").strip())
    if any(len(strokes) > 1 for strokes in styles.values()):
        out.append(_note("塗りと線種が同じで線の色だけが違うノードがある。要素の区別は枠線の色でなく塗りで付ける(svg.md 3.)"))
    fills = {(model.computed[e].get("fill") or "").strip() for e in node_elems}
    meaning = any(c in model.used_classes for c in [*(f"actor-{n}" for n in range(1, 6)), "callout"])
    if len(fills) > 4 and not meaning:
        out.append(_note(f"ノードの塗りが {len(fills)} 種ある。塗りに意味を持たせる図(主体ごとの塗り分けなど)のほかは、塗りを4種までにする(svg.md 3.)"))
    return out


# ---------------------------------------------------------------------------
# 検査: 線の幾何
# ---------------------------------------------------------------------------

END_TOLERANCE = 2.5
START_TOLERANCE = 0.5
CORNER_MIN = 8.0
GAP_MIN = 12.0
PARALLEL_MIN = 12.0


def _horizontal(s: Seg) -> bool:
    return abs(s.y1 - s.y0) < 1e-6 and abs(s.x1 - s.x0) > 1e-6


def _vertical(s: Seg) -> bool:
    return abs(s.x1 - s.x0) < 1e-6 and abs(s.y1 - s.y0) > 1e-6


def _rect_side(rect, x, y) -> tuple[str, float, float] | None:
    """点がのる矩形の辺(top/bottom/left/right)と、辺の端からの位置・辺の長さ。"""
    rx, ry, rw, rh = rect
    cands = [
        (abs(y - ry), "top", x - rx, rw, rx - END_TOLERANCE <= x <= rx + rw + END_TOLERANCE),
        (abs(y - (ry + rh)), "bottom", x - rx, rw, rx - END_TOLERANCE <= x <= rx + rw + END_TOLERANCE),
        (abs(x - rx), "left", y - ry, rh, ry - END_TOLERANCE <= y <= ry + rh + END_TOLERANCE),
        (abs(x - (rx + rw)), "right", y - ry, rh, ry - END_TOLERANCE <= y <= ry + rh + END_TOLERANCE),
    ]
    cands = [c for c in cands if c[4] and c[0] <= END_TOLERANCE]
    if not cands:
        return None
    d, side, pos, length, _ = min(cands)
    return side, pos, length


def check_geometry(model: Model, kind: str) -> list[Finding]:
    out: list[Finding] = []
    if kind not in ("flowchart", "graph"):
        return out
    shapes = model.shapes
    all_shapes = model.all_shapes()

    # 端点(svg.md 1.)
    for e in model.edges:
        for label, (px, py), node, tol in (("始点", e.start, e.src, START_TOLERANCE), ("終点", e.end, e.dst, END_TOLERANCE)):
            cands = shapes.get(node)
            if not cands:
                continue
            dist = min(s.boundary_distance(px, py) for s in cands)
            if dist > tol + 1e-6:
                out.append(_stop(f"辺 {e.name} の{label} ({_f(px)},{_f(py)}) が {node} の枠線から {dist:.1f}px 離れている。辺の端点は箱の枠線の上に置き、矢尻の側だけ 2px 程度を引いてよい(svg.md 1.)"))

    # 箱を横切る線(svg.md 9. の5)
    for e in model.edges:
        if e.dashed:
            continue
        crossed: list[str] = []
        for s in e.lines:
            for shp in all_shapes:
                if shp.id in (e.src, e.dst) or shp.id in crossed:
                    continue
                x0, y0, x1, y1 = shp.bbox
                sx0, sx1 = sorted((s.x0, s.x1))
                sy0, sy1 = sorted((s.y0, s.y1))
                if sx1 < x0 or sx0 > x1 or sy1 < y0 or sy0 > y1:
                    continue
                if _segment_enters(s, shp):
                    crossed.append(shp.id)
        if crossed:
            out.append(_stop(f"辺 {e.name} が始点・終点でない箱 {', '.join(crossed)} の上を通る。線を迂回させ、迂回できないときだけ破線にする(svg.md 9.)"))

    # 曲がりの角丸と、端の線分の向きと、角からの距離(svg.md 9. の1)
    for e in model.edges:
        corners = 0
        for a, b in zip(e.segs, e.segs[1:]):
            if a.sub != b.sub or a.cmd != "L" or b.cmd != "L":
                continue
            if (_horizontal(a) and _vertical(b)) or (_vertical(a) and _horizontal(b)):
                corners += 1
        if corners:
            out.append(_stop(f"辺 {e.name} に角丸の無い曲がりが {corners} か所ある。曲がりは半径8px程度の角丸の直角(Q か A)にする"))
        for label, (px, py), node, seg in (("始点", e.start, e.src, e.segs[0]), ("終点", e.end, e.dst, e.segs[-1])):
            for shp in shapes.get(node, []):
                if not shp.rect:
                    continue
                side = _rect_side(shp.rect, px, py)
                if not side:
                    continue
                name, pos, length = side
                if min(pos, length - pos) < CORNER_MIN - 1e-6:
                    out.append(_stop(f"辺 {e.name} の{label}が {node} の角から {min(pos, length - pos):.1f}px にある。線は箱の角から8px以上離れた点でつなぐ"))
                elif seg.cmd == "L" and ((name in ("top", "bottom") and not _vertical(seg)) or (name in ("left", "right") and not _horizontal(seg))):
                    out.append(_stop(f"辺 {e.name} の{label}の線分が {node} の辺に垂直でない。線は箱の辺に垂直に出入りさせる"))

    # 同じ辺の接続点の間隔と位置(svg.md 9. の4)
    ends: dict[tuple[int, str], list[tuple[float, float, str]]] = {}
    for e in model.edges:
        for (px, py), node in ((e.start, e.src), (e.end, e.dst)):
            for i, shp in enumerate(shapes.get(node, [])):
                if not shp.rect:
                    continue
                side = _rect_side(shp.rect, px, py)
                if side:
                    ends.setdefault((id(shp), f"{node} の{ {'top': '上', 'bottom': '下', 'left': '左', 'right': '右'}[side[0]] }の辺"), []).append((side[1], side[2], e.name))
    for (_, where), pts in ends.items():
        if len(pts) < 2:
            continue
        pts.sort()
        gaps = [b[0] - a[0] for a, b in zip(pts, pts[1:])]
        if min(gaps) < GAP_MIN - 1e-6:
            out.append(_stop(f"{where}につなぐ点の間隔が {min(gaps):.1f}px しかない。同じ辺につなぐ点は12px以上空け、空けられないときは箱を広げる(svg.md 9.)"))
            continue
        n, length = len(pts), pts[0][1]
        dev = max(abs(p[0] - length * (k + 1) / (n + 1)) for k, p in enumerate(pts))
        if dev > 4:
            out.append(_note(f"{where}につなぐ {n} 本の点が、辺の長さ × k ÷ (N + 1) の位置から最大 {dev:.1f}px ずれている(svg.md 9.)"))

    # 線どうしの重なり・平行・交差(svg.md 9. の3)
    overlaps: set[tuple[str, str]] = set()
    parallels: set[tuple[str, str]] = set()
    crosses: set[tuple[str, str]] = set()
    edges = model.edges
    for i, a in enumerate(edges):
        for b in edges[i + 1 :]:
            key = (a.name, b.name)
            for s in a.lines:
                for t in b.lines:
                    rel = _segment_relation(s, t)
                    if rel == "overlap":
                        overlaps.add(key)
                    elif rel == "parallel":
                        parallels.add(key)
                    elif rel == "cross":
                        crosses.add(key)
    for a, b in sorted(overlaps):
        out.append(_stop(f"辺 {a} と {b} が同じ経路に重なる。2本の線を同じ経路に重ねない(svg.md 9.)"))
    for a, b in sorted(parallels - overlaps):
        out.append(_stop(f"辺 {a} と {b} が12px未満の間隔で平行に走る。平行に走る線は12px以上離す(svg.md 9.)"))
    for a, b in sorted(crosses):
        out.append(_stop(f"辺 {a} と {b} が跨ぎの弧なしで交差する。交差するときは、跨ぐ側の線に半径6px程度の弧(A)を挟んで跨ぎを示す"))
    return out


def _segment_enters(s: Seg, shp: Shape) -> bool:
    length = math.hypot(s.x1 - s.x0, s.y1 - s.y0)
    steps = max(int(length), 1)
    for i in range(steps + 1):
        t = i / steps
        if shp.inside(s.x0 + (s.x1 - s.x0) * t, s.y0 + (s.y1 - s.y0) * t, 1.0):
            return True
    return False


def _segment_relation(s: Seg, t: Seg) -> str | None:
    if _horizontal(s) and _horizontal(t):
        lo = max(min(s.x0, s.x1), min(t.x0, t.x1))
        hi = min(max(s.x0, s.x1), max(t.x0, t.x1))
        if hi - lo <= 1:
            return None
        dy = abs(s.y0 - t.y0)
        return "overlap" if dy < 0.5 else "parallel" if dy < PARALLEL_MIN - 1e-6 else None
    if _vertical(s) and _vertical(t):
        lo = max(min(s.y0, s.y1), min(t.y0, t.y1))
        hi = min(max(s.y0, s.y1), max(t.y0, t.y1))
        if hi - lo <= 1:
            return None
        dx = abs(s.x0 - t.x0)
        return "overlap" if dx < 0.5 else "parallel" if dx < PARALLEL_MIN - 1e-6 else None
    h, v = (s, t) if _horizontal(s) else (t, s)
    if not (_horizontal(h) and _vertical(v)):
        return None
    x, y = v.x0, h.y0
    if min(h.x0, h.x1) + 0.5 < x < max(h.x0, h.x1) - 0.5 and min(v.y0, v.y1) + 0.5 < y < max(v.y0, v.y1) - 0.5:
        return "cross"
    return None


# ---------------------------------------------------------------------------
# 検査: 寸法・配置・文字
# ---------------------------------------------------------------------------


def _content_bbox(model: Model) -> tuple[float, float, float, float] | None:
    boxes = []
    for e in _shape_elems(model):
        if e in model.geometric:
            g = _shape_geometry(e, _local(e.tag))
            if g:
                boxes.append(_bbox(g[1]))
    for e in model.root.iter():
        if _local(e.tag) == "line" and e in model.geometric:
            xs = [_num(e.get("x1")), _num(e.get("x2"))]
            ys = [_num(e.get("y1")), _num(e.get("y2"))]
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
    boxes += [t.box for t in model.texts if t.elem in model.geometric]
    if not boxes:
        return None
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def check_layout(model: Model, union_with: Model | None = None, skip_margin: bool = False) -> list[Finding]:
    out: list[Finding] = []
    if model.viewbox is None:
        return out
    vx, vy, vw, vh = model.viewbox
    # viewBox の外の図形(止める)と文字(注意)
    outside = []
    for e in _shape_elems(model):
        if e not in model.geometric:
            continue
        g = _shape_geometry(e, _local(e.tag))
        if not g:
            continue
        x0, y0, x1, y1 = _bbox(g[1])
        if x0 < vx - 0.5 or y0 < vy - 0.5 or x1 > vx + vw + 0.5 or y1 > vy + vh + 0.5:
            outside.append(e.get("data-id") or e.get("data-edge") or f"<{_local(e.tag)}>")
    for e in model.edges:
        pts = [(s.x0, s.y0) for s in e.segs] + [e.end]
        if any(x < vx - 0.5 or y < vy - 0.5 or x > vx + vw + 0.5 or y > vy + vh + 0.5 for x, y in pts):
            if e.name not in outside:
                outside.append(e.name)
    if outside:
        out.append(_stop(f"viewBox の外にはみ出す図形がある: {', '.join(outside[:5])}{' ほか' if len(outside) > 5 else ''}。viewBox を広げるか図形を内側に移す(svg.md 1.)"))
    texts_out = [t for t in model.texts if t.elem in model.geometric and (
        t.box[0] < vx - 0.5 or t.box[1] < vy - 0.5 or t.box[2] > vx + vw + 0.5 or t.box[3] > vy + vh + 0.5)]
    if texts_out:
        out.append(_note(f"見積もりで viewBox の外にはみ出す文字がある({len(texts_out)} 件: 「{texts_out[0].content[:12]}」など)。PNG で目視する(svg.md 2.)"))

    # 余白(svg.md 1.)
    if not skip_margin:
        box = _content_bbox(model)
        if box and union_with is not None:
            other = _content_bbox(union_with)
            if other:
                box = (min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3]))
        if box:
            left, right = box[0] - vx, vx + vw - box[2]
            top, bottom = box[1] - vy, vy + vh - box[3]
            if abs(left - right) > 4 or abs(top - bottom) > 4:
                out.append(_note(f"図の要素の外接の余白が上 {_f(top)}・下 {_f(bottom)}・左 {_f(left)}・右 {_f(right)}px でそろわない(文字は見積もり)。要素の範囲を viewBox の中央に置く(svg.md 1.)"))

    # 20px のグリッド(svg.md 1.)
    off = []
    for shp in model.all_shapes():
        if shp.rect:
            vals = list(shp.rect)
            alts = [vals]
        elif shp.cylinder:
            x, y, w, h = shp.cylinder
            # 円筒は箱の上端(楕円の上端)か側面の上端のどちらかがグリッドにのればよい
            alts = [[x, y, w, h], [x, y + CYLINDER_RY, w, h - 2 * CYLINDER_RY]]
        elif shp.kind == "polygon" and len(shp.outline) == 4:
            x0, y0, x1, y1 = shp.bbox
            alts = [[x0, y0, x1 - x0, y1 - y0]]
        else:
            continue
        if not any(all(abs(v / GRID - round(v / GRID)) < 1e-6 for v in a) for a in alts):
            off.append(shp.id)
    if off:
        out.append(_note(f"箱の左上・幅・高さが20pxのグリッドにのらない: {', '.join(sorted(set(off)))}(svg.md 1.)"))

    # 文字の基準線と幅(svg.md 1.・2.)
    base_off, wide = [], []
    for shp in model.all_shapes():
        if not shp.rect:
            continue
        rx, ry, rw, rh = shp.rect
        inside = [t for t in model.texts if t.elem in model.geometric and rx < t.x < rx + rw and ry < t.y < ry + rh]
        if not inside:
            continue
        for t in inside:
            if t.width > rw + 1e-6:
                wide.append(f"{shp.id}「{t.content[:12]}」({t.width:.0f}px > {_f(rw)}px)")
        others = [s for s in _shape_elems(model) if s is not shp.elem and s in model.geometric and _inside_rect(s, shp.rect)]
        if len(inside) == 1 and not others:
            t = inside[0]
            expect = ry + rh / 2 + t.size / 3
            if abs(t.y - expect) > 2:
                base_off.append(shp.id)
    if wide:
        out.append(_note("見積もった文字の幅が箱の幅を超える: " + "、".join(wide[:3]) + (" ほか" if len(wide) > 3 else "")
                         + "。主ラベルと補足の2行に分けるか箱を広げ、PNG で目視する(svg.md 2.)"))
    if base_off:
        out.append(_note(f"1行の文字の基準線が箱の中央から文字の大きさの3分の1だけ下にない: {', '.join(base_off)}(svg.md 1.)"))
    return out


def _inside_rect(elem: ET.Element, rect) -> bool:
    g = _shape_geometry(elem, _local(elem.tag))
    if not g:
        return False
    x0, y0, x1, y1 = _bbox(g[1])
    rx, ry, rw, rh = rect
    return rx <= x0 and ry <= y0 and x1 <= rx + rw and y1 <= ry + rh and (x1 - x0) < rw


def _overlap(a, b, margin=0.0) -> bool:
    return a[0] < b[2] - margin and b[0] < a[2] - margin and a[1] < b[3] - margin and b[1] < a[3] - margin


def check_text_placement(model: Model) -> list[Finding]:
    out: list[Finding] = []
    texts = [t for t in model.texts if t.elem in model.geometric]
    pairs = []
    for i, a in enumerate(texts):
        for b in texts[i + 1 :]:
            if _overlap(a.box, b.box, 0.5):
                pairs.append(f"「{a.content[:10]}」と「{b.content[:10]}」")
    if pairs:
        out.append(_note(f"見積もりで重なる文字がある({len(pairs)} 組: {pairs[0]}など)。PNG で目視する(svg.md 2.)"))
    # ノードの箱の中に置いた .label はノードの文字であり、辺のラベルとみなさない
    labels = [t for t in texts if "label" in t.classes
              and not any(_inside_bbox(t, shp.bbox) for shp in model.all_shapes())]
    near, on_box = [], []
    lines = [(e, s) for e in model.edges for s in e.lines]
    for t in labels:
        x0, y0, x1, y1 = t.box
        dist = min((_box_seg_distance(t.box, s) for _e, s in lines), default=math.inf)
        if dist < 6 - 1e-6:
            near.append(f"「{t.content[:10]}」({dist:.1f}px)")
        for shp in model.all_shapes():
            if _overlap(t.box, shp.bbox, 0.5):
                on_box.append(f"「{t.content[:10]}」と {shp.id}")
                break
    if near:
        out.append(_note(f"辺のラベルと線の間が6px未満(見積もり): {'、'.join(near[:3])}{' ほか' if len(near) > 3 else ''}。ラベルと線のあいだを6〜10px空ける(svg.md 9.)"))
    if on_box:
        out.append(_note(f"辺のラベルが箱に重なる(見積もり): {'、'.join(on_box[:3])}{' ほか' if len(on_box) > 3 else ''}。ラベルを箱に重ねない(svg.md 9.)"))
    return out


def _inside_bbox(t: Text, bbox) -> bool:
    x0, y0, x1, y1 = bbox
    cx = (t.box[0] + t.box[2]) / 2
    return x0 < cx < x1 and y0 < t.y - t.size / 3 < y1


def _box_seg_distance(box, s: Seg) -> float:
    x0, y0, x1, y1 = box
    sx0, sx1 = sorted((s.x0, s.x1))
    sy0, sy1 = sorted((s.y0, s.y1))
    dx = max(x0 - sx1, sx0 - x1, 0.0)
    dy = max(y0 - sy1, sy0 - y1, 0.0)
    return math.hypot(dx, dy)


def check_order(model: Model) -> list[Finding]:
    out: list[Finding] = []
    ids = [s.order for s in model.all_shapes()]
    if not ids or not model.edges:
        return out
    first_id = min(ids)
    late = [e.name for e in model.edges if e.order > first_id]
    if late:
        out.append(_stop(f"辺 {', '.join(late[:3])}{' ほか' if len(late) > 3 else ''} の線が最初の箱より後に書かれている。SVG の要素は辺の線、箱とノード名、辺のラベル、凡例の順に並べる(svg.md 9.)"))
    lines = [s for e in model.edges for s in e.lines]
    early = [t for t in model.texts if "label" in t.classes and t.order < first_id
             and min((_box_seg_distance(t.box, s) for s in lines), default=math.inf) <= 12]
    if early:
        out.append(_note(f"辺のラベル「{early[0].content[:10]}」などが箱より前に書かれている。辺のラベルは箱より後に書く(svg.md 9.)"))
    return out


def check_form(model: Model, form: str | None, body_width: float | None) -> list[Finding]:
    out: list[Finding] = []
    sizes = sorted({t.size for t in model.texts})
    if form and sizes:
        if form == "doc":
            bad = [s for s in sizes if not 11 <= s <= 13]
            if bad:
                out.append(_stop(f"文書に埋め込む図の文字が11〜13pxの外にある: {', '.join(_f(s) for s in bad)}px(svg.md 10.)"))
        elif form == "slide":
            bad = [s for s in sizes if not 17 <= s <= 24]
            if bad:
                out.append(_stop(f"スライドの図の文字が17〜24pxの外にある: {', '.join(_f(s) for s in bad)}px(svg.md 10.)"))
            if model.viewbox and abs(model.viewbox[2] - 1500) > 150:
                out.append(_note(f"スライドの図の viewBox の幅が {_f(model.viewbox[2])} である。幅は1500前後にする(svg.md 10.)"))
        elif form == "single":
            heading = {t.size for t in model.texts if "heading" in t.classes}
            body = [s for s in {t.size for t in model.texts if "heading" not in t.classes} if s < 13]
            if body:
                out.append(_stop(f"1枚で読む図の文字が13px未満である: {', '.join(_f(s) for s in sorted(body))}px(svg.md 10.)"))
            if any(not 15 <= s <= 16 for s in heading):
                out.append(_stop(f"1枚で読む図の題(.heading)が15〜16pxの外にある: {', '.join(_f(s) for s in sorted(heading))}px(svg.md 10.)"))
        elif form == "html":
            bad = [s for s in sizes if not 11 <= s <= 13]
            if bad:
                out.append(_note(f"HTMLの資料の図の文字が11〜13pxの外にある: {', '.join(_f(s) for s in bad)}px。参照用の大きなレーン図・構成図なら14px程度でよい(svg.md 10.)"))
    if body_width and model.viewbox and sizes:
        need = model.viewbox[2] * 11 / sizes[0]
        if need > body_width + 1e-6:
            out.append(_stop(f"viewBox の幅 {_f(model.viewbox[2])} × (11 ÷ 最小の文字 {_f(sizes[0])}px) = {need:.0f}px が本文の幅 {_f(body_width)}px を超える。図を分けるか寸法を縮める(svg.md 1.)"))
    return out


# ---------------------------------------------------------------------------
# 検査: 中身ごとの図
# ---------------------------------------------------------------------------

LEGEND_WORDS = re.compile(r"塗り|点線|破線|実線|枠線|青|赤|緑|黄|橙|灰|紫|水色|黒|白|色")


def check_content(model: Model, mmd: MmdDetail | None) -> list[Finding]:
    out: list[Finding] = []
    used = model.used_classes
    all_text = [t.content for t in model.texts]
    examples = sum(len(re.findall(r"例[::]", s)) for s in all_text)
    if examples >= 2:
        out.append(_note(f"「例:」が {examples} か所にある。具体例を題材にした図では題材に「例:」を1か所だけ付ける(SKILL.md 1.)"))
    if "name" in used and model.edges:
        out.append(_note("分類の2×2(class name)に辺がある。象限の間に辺を引かない(svg.md 15.)"))

    # 凡例の文(推定): data-id・data-edge の無い box・edge・zone の見本の直後の文字
    legend_hits = []
    elems = list(model.root.iter())
    for i, e in enumerate(elems):
        cls = set(_classes(e))
        if e.get("data-id") or e.get("data-edge") or not cls & {"box", "edge", "zone"} or _local(e.tag) == "text":
            continue
        for nxt in elems[i + 1 : i + 4]:
            if _local(nxt.tag) == "text":
                s = "".join(nxt.itertext())
                if LEGEND_WORDS.search(s):
                    legend_hits.append(s[:16])
                break
    if legend_hits:
        out.append(_note(f"凡例の文に見本を見れば分かること(塗り・線種・色名)がある: 「{legend_hits[0]}」など。見本の要素が何であるかだけを書く(svg.md 3.)"))

    if "lane" in used:
        lane_sub = []
        for shp in model.all_shapes():
            if "ghost" in _classes(shp.elem):
                continue
            x0, y0, x1, y1 = shp.bbox
            if any("sub" in t.classes and x0 < t.x < x1 and y0 < t.y < y1 for t in model.texts):
                lane_sub.append(shp.id)
        if lane_sub:
            out.append(_stop(f"レーン図のノード {', '.join(lane_sub)} に補足の行(sub)がある。ノードには番号と名前だけを書く。範囲の外の理由は ghost の箱の補足の行に書いてよい(svg.md 13.)"))
        returns = [e for e in used.get("return", []) if e.get("data-edge")]
        samples = [e for e in used.get("return", []) if not e.get("data-edge")]
        if returns and not samples:
            out.append(_note("差し戻しの辺(return)があるのに凡例の見本が無い。凡例に差し戻しの意味を書く(svg.md 13.)"))
        heads: dict[tuple[float, float], list[tuple[float, float]]] = {}
        for e in used.get("head", []):
            if _local(e.tag) == "rect" and e in model.geometric:
                heads.setdefault((_num(e.get("x")), _num(e.get("width"))), []).append((_num(e.get("y")), _num(e.get("height"))))
        gaps = []
        for (x, w), col in heads.items():
            col.sort()
            gaps += [b[0] - (a[0] + a[1]) for a, b in zip(col, col[1:]) if b[0] - (a[0] + a[1]) > 0.5]
        if gaps:
            out.append(_note(f"レーンの名前の欄(head)の間に {_f(gaps[0])}px の隙間がある。帯・レーンは隙間なく連続させる(svg.md 1.)"))
        if mmd:
            ghost_ids = {s.id for s in model.all_shapes() if "ghost" in _classes(s.elem)}
            numbers: dict[str, list[str]] = {}
            numbered_bad = []
            for node in mmd.nodes.values():
                m = re.match(r"^(\d+)", node.label)
                if not m:
                    continue
                if node.shape == "cyl" or node.id in ghost_ids:
                    numbered_bad.append(node.id)
                else:
                    numbers.setdefault(m.group(1), []).append(node.id)
            dup = {n: ids for n, ids in numbers.items() if len(ids) > 1}
            if dup:
                out.append(_stop("レーン図のノードの番号が重なる: " + "、".join(f"{n}({', '.join(sorted(ids))})" for n, ids in sorted(dup.items())) + "。番号はレーン図の中で重ならないように振る(svg.md 13.)"))
            if numbered_bad:
                out.append(_stop(f"記録の円筒か ghost の箱 {', '.join(numbered_bad)} に番号がある。円筒と ghost には番号を振らない(svg.md 13.)"))
            same_lane = []
            for src, dst, label in mmd.edges:
                a, b = mmd.nodes.get(src), mmd.nodes.get(dst)
                if label and a and b and a.group and a.group == b.group and a.shape != "diamond":
                    same_lane.append(f"{src}->{dst}")
            if same_lane:
                out.append(_note(f"同じレーンの中の辺 {', '.join(same_lane)} にラベルがある。辺のラベルは主体をまたぐ受け渡しと分岐だけに付ける(SKILL.md 1.)"))

    if mmd:
        cyl_mmd = {n.id for n in mmd.nodes.values() if n.shape == "cyl"}
        cyl_svg = {s.id for s in model.all_shapes() if s.kind == "path" and s.arcs >= 2}
        only_mmd = sorted(cyl_mmd - cyl_svg)
        only_svg = sorted(i for i in cyl_svg - cyl_mmd if i in mmd.nodes)
        if only_mmd:
            out.append(_note(f".mmd で円筒 [(…)] のノード {', '.join(only_mmd)} が SVG で円筒でない。ファイル・DBは円筒の形で示す(svg.md 3.)"))
        if only_svg:
            out.append(_note(f"SVG で円筒のノード {', '.join(only_svg)} が .mmd で [(…)] でない。ファイル・DBは .mmd でも円筒のノードで宣言する(mermaid.md 4.)"))
    return out


# ---------------------------------------------------------------------------
# 検査: 2枚の図(コマ送りと As-Is・To-Be)
# ---------------------------------------------------------------------------


def _coords(model: Model) -> dict[str, tuple[float, ...]]:
    out = {}
    for sid, group in model.shapes.items():
        s = group[0]
        out[sid] = tuple(round(v, 3) for v in (s.rect or s.cylinder or s.bbox))
    return out


def check_frames(model: Model, prev: Model, prev_name: str) -> list[Finding]:
    out: list[Finding] = []
    if model.viewbox != prev.viewbox:
        out.append(_stop(f"コマの viewBox が前のコマ {prev_name} と違う。コマ送りでは、すべてのコマの viewBox をそろえる(svg.md 12.)"))
    a, b = _coords(model), _coords(prev)
    moved = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    if moved:
        out.append(_stop(f"前のコマ {prev_name} と共通のノード {', '.join(moved)} の座標が違う。コマに共通する要素の座標をそろえる(svg.md 12.)"))
    lost = sorted(set(b) - set(a))
    if lost:
        out.append(_stop(f"前のコマ {prev_name} のノード {', '.join(lost)} がこのコマに無い。各コマは前のコマの要素をすべて残す(svg.md 12.)"))
    return out


def check_pair(model: Model, other: Model, other_name: str) -> list[Finding]:
    out: list[Finding] = []
    if model.viewbox != other.viewbox:
        out.append(_stop(f"対の図 {other_name} と viewBox の寸法が違う。As-Is と To-Be の2枚の viewBox は同じ寸法にする(svg.md 14.)"))
    a, b = _coords(model), _coords(other)
    common = set(a) & set(b)
    moved = sorted(k for k in common if a[k] != b[k])
    if moved:
        out.append(_stop(f"対の図 {other_name} と共通のノード {', '.join(moved)} の座標が違う。共通の枠の座標をそろえる(svg.md 14.)"))
    if common:
        right = max(model.shapes[k][0].bbox[2] for k in common)
        for m, name in ((model, "この図"), (other, other_name)):
            added = [k for k in m.shapes if k not in common and m.shapes[k][0].bbox[0] < right - 1e-6]
            if added:
                out.append(_note(f"{name}で増えた部品 {', '.join(sorted(added))} が共通の要素の右端({_f(right)})より右にない。To-Be で増える部品は右側に配置する(svg.md 14.)"))
    return out


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

_FRAME_RE = re.compile(r"^(?P<name>.+)-(?P<n>\d+)$")


def inspect(
    svg_path: str | Path,
    mmd_text: str,
    form: str | None = None,
    body_width: float | None = None,
    pair: str | Path | None = None,
    dest_style: bool = False,
) -> list[Finding]:
    """SVG と .mmd に書式の検査を当てる。SVG が整形式でなければ ET.ParseError を送出する。"""
    svg_path = Path(svg_path)
    model = build_model(svg_path)
    detail = parse_mmd_detail(mmd_text)
    kind = detail.kind
    findings: list[Finding] = []
    findings += check_mmd(mmd_text)
    findings += check_root(model)
    findings += check_style(model, detail.undirected)
    findings += check_classes(model)
    findings += check_colors(model)
    findings += check_geometry(model, kind)

    other = build_model(Path(pair)) if pair else None
    skip_margin = False
    m = _FRAME_RE.match(svg_path.stem)
    if form == "slide" and m:
        n = int(m.group("n"))
        nxt = svg_path.with_name(f"{m.group('name')}-{n + 1}.svg")
        prev = svg_path.with_name(f"{m.group('name')}-{n - 1}.svg")
        # 途中のコマは、要素がまだ無い領域があるので余白を見ない(svg.md 12.)
        skip_margin = nxt.exists()
        if prev.exists():
            findings += check_frames(model, build_model(prev), prev.name)
    findings += check_layout(model, union_with=other, skip_margin=skip_margin)
    findings += check_text_placement(model)
    findings += check_order(model)
    findings += check_form(model, form, body_width)
    findings += check_content(model, detail if kind in ("flowchart", "graph") else None)
    if other is not None:
        findings += check_pair(model, other, Path(pair).name)
    if dest_style:
        findings = [Finding(False, f.message, f.group) if f.group in ("style", "class") else f for f in findings]
    return findings
