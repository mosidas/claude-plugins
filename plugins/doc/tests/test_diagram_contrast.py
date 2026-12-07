"""図の色トークン(svg.md 2. の :root)のコントラスト比と、雛形の写しの一致を確かめる。

文字は WCAG 2.2 の 1.4.3(4.5:1)、線は 1.4.11(3:1)で判定する。比は 1.4.3 の定義の相対輝度から計算する。
"""

from __future__ import annotations

import re
import unittest

import helpers

DIAGRAM = helpers.PLUGIN_ROOT / "skills" / "write" / "references" / "diagram"
SVG_MD_TEXT = (DIAGRAM / "svg.md").read_text(encoding="utf-8")

# svg.md 3. は、主体の塗り(--actor-*-bg)と --callout-bg の上の文字を --fg にすると決めている。
# --muted の文字を置いてよい面は、それ以外の面である。
FG_ONLY_SURFACES = {f"--actor-{n}-bg" for n in range(1, 6)} | {"--callout-bg"}
TEXT_MIN = 4.5
LINE_MIN = 3.0

ROOT_RE = re.compile(r":root\s*\{([^}]*)\}")
TOKEN_RE = re.compile(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})")


def parse_themes(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """最初の :root をライト、2 つ目(prefers-color-scheme: dark の内側)をダークの上書きとして読む。"""
    blocks = ROOT_RE.findall(text)
    light = dict(TOKEN_RE.findall(blocks[0]))
    dark = {**light, **dict(TOKEN_RE.findall(blocks[1]))}
    return light, dark


def luminance(hex_color: str) -> float:
    channels = []
    for i in (1, 3, 5):
        c = int(hex_color[i : i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def surfaces(tokens: dict[str, str]) -> list[str]:
    return [name for name in tokens if name.endswith("-bg") or name in ("--bg", "--panel")]


def shortfalls(tokens: dict[str, str], ink: str, on: list[str], minimum: float) -> list[str]:
    """ink の色が minimum を下回る面を、`面 比` の形で返す。"""
    ratios = {name: contrast(tokens[ink], tokens[name]) for name in on}
    return [f"{name} {ratio:.2f}" for name, ratio in ratios.items() if ratio < minimum]


class ContrastFormulaTest(unittest.TestCase):
    def test_黒と白の比は21になり同じ色の比は1になる(self) -> None:
        self.assertAlmostEqual(contrast("#000000", "#ffffff"), 21.0, places=2)
        self.assertAlmostEqual(contrast("#6e7781", "#6e7781"), 1.0, places=6)

    def test_4_5を下回る面を挙げ上回る面を挙げない(self) -> None:
        tokens = {"--muted": "#6e7781", "--bg": "#ffffff", "--old-bg": "#e7ebef"}
        self.assertEqual(shortfalls(tokens, "--muted", ["--bg", "--old-bg"], TEXT_MIN), ["--old-bg 3.79"])


class TokenContrastTest(unittest.TestCase):
    themes = dict(zip(("ライト", "ダーク"), parse_themes(SVG_MD_TEXT)))

    def test_mutedの文字は置いてよい面の上で4_5以上(self) -> None:
        for theme, tokens in self.themes.items():
            on = [s for s in surfaces(tokens) if s not in FG_ONLY_SURFACES]
            self.assertIn("--old-bg", on)
            self.assertEqual(shortfalls(tokens, "--muted", on, TEXT_MIN), [], theme)

    def test_fgの文字はすべての面の上で4_5以上(self) -> None:
        for theme, tokens in self.themes.items():
            self.assertEqual(shortfalls(tokens, "--fg", surfaces(tokens), TEXT_MIN), [], theme)

    def test_mutedの線はすべての面の上で3以上(self) -> None:
        for theme, tokens in self.themes.items():
            self.assertEqual(shortfalls(tokens, "--muted", surfaces(tokens), LINE_MIN), [], theme)


class TokenCopyTest(unittest.TestCase):
    def test_雛形のrootの値がsvg_mdの値と一致する(self) -> None:
        light, dark = parse_themes(SVG_MD_TEXT)
        examples = sorted(DIAGRAM.glob("examples/*.svg"))
        self.assertTrue(examples)
        for path in examples:
            text = path.read_text(encoding="utf-8")
            ex_light, ex_dark = parse_themes(text)
            dark_overrides = dict(TOKEN_RE.findall(ROOT_RE.findall(text)[1]))
            with self.subTest(path.name):
                self.assertIn("--muted", ex_light)
                self.assertEqual(set(dark_overrides), set(ex_light))
                self.assertEqual({k: light[k] for k in ex_light}, ex_light)
                self.assertEqual({k: dark[k] for k in ex_dark}, ex_dark)

    def test_閲覧ページのキャプションの色はライトのmutedと一致する(self) -> None:
        light, _ = parse_themes(SVG_MD_TEXT)
        caption = re.search(r"figcaption \{[^}]*color: (#[0-9a-fA-F]{6})", SVG_MD_TEXT)
        self.assertIsNotNone(caption)
        self.assertEqual(caption.group(1), light["--muted"])


if __name__ == "__main__":
    unittest.main()
