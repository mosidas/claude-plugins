"""lint.py の検出(伏せる範囲・space)と --fix と CLI のテスト。語のカタログの照合は test_phrase_catalog.py で確かめる。

Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unittest

import helpers

SCRIPTS = helpers.PLUGIN_ROOT / "skills" / "write" / "scripts"
LINT = SCRIPTS / "lint.py"

sys.path.insert(0, str(SCRIPTS))

import lint  # noqa: E402

try:
    import markdown_it  # noqa: F401

    HAS_MARKDOWN_IT = True
except ModuleNotFoundError:
    HAS_MARKDOWN_IT = False
    if os.environ.get("REQUIRE_MARKDOWN_IT"):  # CI は --fix のテストを飛ばさない
        raise
needs_markdown_it = unittest.skipUnless(HAS_MARKDOWN_IT, "--fix には markdown-it-py が要る")

SAMPLE = """---
title: front matter を深掘りする
---

# API の設計

Claude Code の hook を 3 件使う。`code` の前後 と https://example.com/a を見る。

```sh
echo 深掘りする abc
```

    字下げのコード 深掘りする abc

- 項目 A を足す

    箇条の続きで v2 を足す。

[資料 A](https://example.com/b c) と <span>B の</span> を読む。<!-- C の
注 D の --> E の値。
"""


def categories(text: str) -> list[tuple[int, str, str]]:
    return [(f.line, f.category, f.ng) for f in lint.lint_text(text)]


def inline_and_fenced(text: str) -> list[str]:
    """インラインコードとフェンスのコードブロックの中身を出現の順に返す。"""
    return re.findall(r"`[^`\n]+`|```[\s\S]*?```", text)


class MaskTest(unittest.TestCase):
    def test_伏せても長さと改行の位置が変わらない(self) -> None:
        for fill, quotes in ((" ", True), ("\x00", False)):
            masked = lint.mask(SAMPLE, fill, quotes)
            self.assertEqual(len(masked), len(SAMPLE))
            self.assertEqual([i for i, c in enumerate(masked) if c == "\n"], [i for i, c in enumerate(SAMPLE) if c == "\n"])

    def test_コードとfront_matterの中の語を検出しない(self) -> None:
        found = categories(SAMPLE)
        self.assertNotIn("深掘りする", [ng for _, _, ng in found])

    def test_箇条の続きの字下げはコードとみなさない(self) -> None:
        self.assertIn((17, "phrase", "を足す"), categories(SAMPLE))
        self.assertIn((15, "phrase", "を足す"), categories(SAMPLE))

    def test_カギ括弧の中の語を検出しない(self) -> None:
        self.assertEqual(categories("「深掘りする」と書く。"), [])
        self.assertEqual(categories("『掘り下げる』と書く。"), [])
        self.assertEqual(categories("原因を深掘りする。"), [(1, "phrase", "深掘りする")])


class SpaceTest(unittest.TestCase):
    def spaces(self, text: str) -> list[str]:
        return [f.ng for f in lint.find_spaces(text)]

    def test_英数字と日本語の間の半角スペースをどちらの向きも検出する(self) -> None:
        self.assertEqual(self.spaces("Claude Code の hook を 3 件使う。"), ["e の", "の h", "k を", "を 3", "3 件"])
        self.assertEqual(self.spaces("API  の"), ["I  の"])

    def test_英数字どうしと日本語どうしと全角の空白は検出しない(self) -> None:
        self.assertEqual(self.spaces("Claude Code、前後 と、Ａ の、の　A、の\tB"), [])

    def test_記号と句読点に隣り合うスペースは検出しない(self) -> None:
        self.assertEqual(self.spaces("# 見出し\n- 項目\n1. 手順\n| 列 | A |\n、 A。 B"), [])

    def test_伏せた範囲に隣り合うスペースは検出しない(self) -> None:
        self.assertEqual(
            self.spaces("値は `x` の後 https://example.com/a を見る。<b>B</b> の [A](https://x.test) の"), []
        )

    def test_カギ括弧の中は検出する(self) -> None:
        self.assertEqual(self.spaces("「API の」と書く。"), ["I の"])

    def test_コードブロックとfront_matterの中は検出しない(self) -> None:
        self.assertEqual(
            [(f.line, f.ng) for f in lint.find_spaces(SAMPLE)],
            [
                (5, "I の"), (7, "e の"), (7, "の h"), (7, "k を"), (7, "を 3"), (7, "3 件"),
                (15, "目 A"), (15, "A を"), (17, "で v"), (17, "2 を"), (19, "料 A"), (19, "B の"), (20, "E の"),
            ],
        )

    def test_行と列と抜粋を返す(self) -> None:
        (finding,) = lint.find_spaces("一行目\n二行目の API を")[:1]
        self.assertEqual((finding.line, finding.column, finding.category), (2, 5, "space"))
        self.assertEqual((finding.ng, finding.ok, finding.excerpt), ("の A", "のA", "二行目の API を"))


@needs_markdown_it
class FixTest(unittest.TestCase):
    def fix(self, text: str) -> str:
        return lint.fix_spaces(text)[0]

    def test_スペースだけを削除する(self) -> None:
        self.assertEqual(
            lint.fix_spaces("Claude Code の hook を 3 件、`x` の前後 と。"), ("Claude Codeのhookを3件、`x` の前後 と。", 5, [])
        )

    def test_空白を除くと直す前と同じ(self) -> None:
        fixed = self.fix(SAMPLE)
        self.assertNotEqual(fixed, SAMPLE)
        self.assertEqual(re.sub(r"\s", "", fixed), re.sub(r"\s", "", SAMPLE))

    def test_2回目は何も変えない(self) -> None:
        once = self.fix(SAMPLE)
        again, count, kept = lint.fix_spaces(once)
        self.assertEqual((again, count), (once, 0))
        self.assertEqual({f.line for f in lint.find_spaces(once)}, set(kept))  # 残る検出は、直さずに残した行のものだけ
        self.assertEqual(lint.fix_spaces("あ A い 1 う"), ("あAい1う", 4, []))

    def test_インラインコードとコードブロックの中を変えない(self) -> None:
        text = SAMPLE + "\n`a の b` と ``x `y` z`` の後。\n~~~\nA の B\n~~~\n"
        fixed = self.fix(text)
        self.assertEqual(inline_and_fenced(fixed), inline_and_fenced(text))
        self.assertIn("    字下げのコード 深掘りする abc\n", fixed)
        self.assertIn("A の B", fixed)

    def test_コードとHTMLとリンクの宛先と強調を変えない(self) -> None:
        for text in (
            "> ```text\n> API の値を使う\n> ```\n",
            ">     字下げ A のコード\n",
            "- 手順\n\n        API の値を使う\n",
            "参照先は HTTPS://example.com の説明です。\n",
            "参照: https://ja.wikipedia.org/wiki/ゲームボーイアドバンスSP を読む。\n",
            "## 例\n    git commit -m \"修正 v2\"\n",
            "```text\n    ```\nAPI の設計。\n```\n",
            "```markdown\n\n    ```\n    echo 完了 OK\n    ```\n```\n",
            "    ```\n    字下げ A のコード\n本文\n",
            "```\n> ```\n本文 A の行\n",
            "- 項目\n    ```\n    API の値\n本文\n```\nB の行\n",
            "- 項目\n<div>\n本文\n\n    コード A の中\n",
            "本文\n    ```\n| 表 K | L 列 |\n```\n",
            "- ~~~\n  code テスト x\n  ~~~\n",
            "> - ~~~\n>   code テスト x\n>   ~~~\n",
            "1.     code テスト x\n",
            "``` `bad`\n本文\n```\ncode テスト x\n```\n",
            "<pre>\ncode テスト x\n</pre>\n",
            "[リンク](https://x.test/a \"題 A の\")\n",
            "詳細は www.example.com を見る。\n",
            "参照: www.example.com/日本 A。\n",
            "[unused]: /relative \"題 A の\"\n",
            "実行するコマンドは <code>git commit -m 日本 abc</code> である。\n",
            "<kbd>Ctrl 押下</kbd>\n",
            "```説明 A の\nx\n```\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.fix(text), text)

    def test_コードを変える行は直さず行番号を返し残りの行は直す(self) -> None:
        text = "本文 A の行。\n1. ~~~sh\n   echo \"完了 OK\"\n   ~~~\n本文 B の行。\n"
        self.assertEqual(
            lint.fix_spaces(text), ("本文Aの行。\n1. ~~~sh\n   echo \"完了 OK\"\n   ~~~\n本文Bの行。\n", 4, [3])
        )

    def test_引用と箇条の続きの本文は直す(self) -> None:
        self.assertEqual(lint.fix_spaces("> 引用 A の文。\n"), ("> 引用Aの文。\n", 2, []))
        self.assertEqual(lint.fix_spaces("**強調** の A。\n"), ("**強調** のA。\n", 1, []))
        self.assertEqual(lint.fix_spaces("- 項目\n\n  続きの A の段落\n"), ("- 項目\n\n  続きのAの段落\n", 2, []))


class CliTest(helpers.TempDirTestCase):
    def run_without_markdown_it(self, *args: object):
        code = (
            "import runpy, sys; sys.modules['markdown_it'] = None; sys.argv = sys.argv[1:]; "
            "runpy.run_path(sys.argv[0], run_name='__main__')"
        )
        return subprocess.run(
            [sys.executable, "-c", code, str(LINT), *map(str, args)], capture_output=True, text=True
        )

    def test_markdown_it_pyが無くても検出しfixは何も書き換えず終了コード2(self) -> None:
        a = self.write("a.md", "API の設計。\n")
        b = self.write("b.md", "B の行。\n")
        proc = self.run_without_markdown_it("--json", a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual([f["category"] for f in json.loads(proc.stdout)["findings"]], ["space"])
        proc = self.run_without_markdown_it("--fix", a, b)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("markdown-it-py", proc.stderr)
        self.assertEqual((a.read_text(encoding="utf-8"), b.read_text(encoding="utf-8")), ("API の設計。\n", "B の行。\n"))

    def test_jsonはファイルごとに1行で検出があっても終了コードは0(self) -> None:
        a = self.write("a.md", "原因を深掘りします。API の設計。\n")
        b = self.write("b.md", "検出の無い本文。\n")
        proc = helpers.run_script(LINT, "--json", a, b)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["file"] for r in rows], [str(a), str(b)])
        self.assertEqual(rows[1]["findings"], [])
        self.assertEqual(
            rows[0]["findings"],
            [
                {"line": 1, "column": 4, "category": "phrase", "excerpt": "原因を深掘りします。API の設計",
                 "ng": "深掘りする", "ok": lint.find_phrases("深掘りする")[0].ok},
                {"line": 1, "column": 14, "category": "space", "excerpt": "深掘りします。API の設計。", "ng": "I の", "ok": "Iの"},
            ],
        )

    def test_読めないファイルがあれば終了コードは2で残りは検査する(self) -> None:
        a = self.write("a.md", "API の設計。\n")
        bad = self.tmp / "bad.md"
        bad.write_bytes(b"\xff\xfe")
        proc = helpers.run_script(LINT, "--json", self.tmp / "none.md", bad, a)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual([json.loads(line)["file"] for line in proc.stdout.splitlines()], [str(a)])
        self.assertIn("none.md", proc.stderr)

    def test_既定の出力は1件1行(self) -> None:
        a = self.write("a.md", "原因を深掘りします。\n")
        proc = helpers.run_script(LINT, a)
        self.assertEqual(proc.stdout.splitlines(), [f"{a}:1:4: phrase: 「深掘りする」→ {lint.find_phrases('深掘りする')[0].ok}"])

    @needs_markdown_it
    def test_fixはスペースだけを直しBOMと改行の形を保つ(self) -> None:
        path = self.tmp / "a.md"
        path.write_bytes("﻿API の設計。\r\n原因を深掘りします。\r\n`x` の値".encode("utf-8"))
        proc = helpers.run_script(LINT, "--fix", "--json", path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(path.read_bytes(), "﻿APIの設計。\r\n原因を深掘りします。\r\n`x` の値".encode("utf-8"))
        self.assertEqual([f["category"] for f in json.loads(proc.stdout)["findings"]], ["phrase"])

    @needs_markdown_it
    def test_直す箇所が無ければ書き戻さない(self) -> None:
        path = self.write("a.md", "APIの設計。\n")
        before = path.stat().st_mtime_ns
        proc = helpers.run_script(LINT, "--fix", path)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        self.assertEqual(path.stat().st_mtime_ns, before)


if __name__ == "__main__":
    unittest.main()
