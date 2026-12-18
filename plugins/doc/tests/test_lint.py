"""lint.py の検出(伏せる範囲・space)と CLI のテスト。語のカタログの照合は test_phrase_catalog.py で確かめる。

Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import json
import sys
import unittest

import helpers

SCRIPTS = helpers.PLUGIN_ROOT / "skills" / "write" / "scripts"
LINT = SCRIPTS / "lint.py"

sys.path.insert(0, str(SCRIPTS))

import lint  # noqa: E402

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

    def test_コードとURLの中と隣は検出しない(self) -> None:
        for text in (
            "> ```text\n> API の値を使う\n> ```\n",
            ">     字下げ A のコード\n",
            "- 手順\n\n        API の値を使う\n",
            "## 例\n    git commit -m \"修正 v2\"\n",
            "```text\n    ```\nAPI の設計。\n```\n",
            "```markdown\n\n    ```\n    echo 完了 OK\n    ```\n```\n",
            "    ```\n    字下げ A のコード\n本文\n",
            "```\n> ```\n本文 A の行\n",
            "- 項目\n    ```\n    API の値\n本文\n```\nB の行\n",
            "- 項目\n<div>\n本文\n\n    コード A の中\n",
            "- 親の項目\n  - 子の項目\n  ```sh\n  # 依存を入れる\n  npm install 依存\n\n  npm run dev で起動\n  ```\n",
            "1. 準備する\n   - 注意: 先に読む\n\n   ```powershell\n   Set-Location C:\\work\n\n   Write-Host OK 完了\n   ```\n",
            "参照先は HTTPS://example.com の説明です。\n",
            "参照: https://ja.wikipedia.org/wiki/ゲームボーイアドバンスSP を読む。\n",
            "詳細は www.example.com を見る。\n",
            "参照: www.example.com/日本 A。\n",
            "- 親\n  - 子\n\n  親の段落。\n\n      echo abc 日本語\n",
            "1. コマンドを実行する。\n   - 管理者で実行する。\n\n   ```sh\n   make build\n   ```\n   出力は次のとおり。\n\n       Build OK 日本\n",
            "- 親\n  - 子\n\n  ```sh\n  echo a\n  ```\n\n      code 日本 abc\n",
            "1. ```console\n   $ npm test\n\n   > app@1.0.0 test\n   ok 1 テスト A が通る\n   ```\n",
            "1. 試す。\n\n   ```python\n   x = 1\n\n   >>> print(\"abc 日本語\")\n   abc 日本語\n   ```\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.spaces(text), [])

    def test_フェンスの中の行頭の不等号は引用とみなさない(self) -> None:
        text = "- 手順\n\n  ```\n  $ npm test\n\n  > app@1.0.0 test\n  結果 abc 日本語\n  ```\n\n次の本文 abc です\n\n```\necho abc 日本語\n```\n"
        self.assertEqual([(f.line, f.ng) for f in lint.find_spaces(text)], [(10, "文 a"), (10, "c で")])
        self.assertEqual(categories("1. 試す。\n\n   ```\n   x = 1\n\n   > 出力\n   設定を置く\n   ```\n"), [])
        self.assertEqual(categories("- ```text\n  API の値を表示\n\n  原因を深掘りする\n  ```\n- 次の項目 A の行\n"), [(6, "space", "目 A"), (6, "space", "A の")])

    def test_URLはASCIIの空白で終わる(self) -> None:
        self.assertEqual(self.spaces("詳細は https://example.com/a\u3000日本 abc を見る。"), ["c を"])

    def test_引用と箇条の続きの本文は検出する(self) -> None:
        self.assertEqual(self.spaces("> 引用 A の文。\n- 項目\n\n  続きの B の段落\n"), ["用 A", "A の", "の B", "B の"])

    def test_行と列と抜粋を返す(self) -> None:
        (finding,) = lint.find_spaces("一行目\n二行目の API を")[:1]
        self.assertEqual((finding.line, finding.column, finding.category), (2, 5, "space"))
        self.assertEqual((finding.ng, finding.ok, finding.excerpt), ("の A", "のA", "二行目の API を"))


class StyleTest(unittest.TestCase):
    def endings(self, text: str, style: str) -> list[tuple[int, str]]:
        return [(f.line, f.ng) for f in lint.find_style(text, style)]

    def test_常体の指定で敬体の文末を検出する(self) -> None:
        text = "設計を変える。\n変更しました。理由です。\n- 手順を書きます。\n"
        self.assertEqual(self.endings(text, "plain"), [(2, "ました。"), (2, "です。"), (3, "ます。")])

    def test_敬体の指定で常体の文末を検出する(self) -> None:
        self.assertEqual(self.endings("設計を変えます。\n理由は費用である。原因だ。\n", "polite"), [(2, "である。"), (2, "だ。")])

    def test_カギ括弧とコードの中の文末は検出しない(self) -> None:
        text = "「承知しました。」と返す。\n\n```text\n完了しました。\n```\n\n`です。` を使わない。\n"
        self.assertEqual(self.endings(text, "plain"), [])
        self.assertEqual(self.endings("「設計である。」と書きます。\n", "polite"), [])

    def test_指定が無ければ文体を見ない(self) -> None:
        self.assertNotIn("style", [f.category for f in lint.lint_text("変更しました。\n")])
        self.assertIn("style", [f.category for f in lint.lint_text("変更しました。\n", style="plain")])


class PageTableTest(unittest.TestCase):
    def tables(self, text: str) -> list[int]:
        return [f.line for f in lint.find_tables(text)]

    def test_コードの外のHTMLの表を検出する(self) -> None:
        self.assertEqual(self.tables("# 節\n\n<table>\n<tr><td>a</td></tr>\n</table>\n\n本文の <TABLE class=x> も。\n"), [3, 7])

    def test_コードとコメントの中の表は検出しない(self) -> None:
        self.assertEqual(self.tables("```html\n<table>\n```\n\n`<table>` を使わない。\n\n<!-- <table> -->\n\n| a | b |\n| - | - |\n"), [])

    def test_pageの指定が無ければ表を見ない(self) -> None:
        self.assertEqual([f for f in lint.lint_text("<table>\n") if f.category == "table"], [])


class CliTest(helpers.TempDirTestCase):
    def test_pageの指定でHTMLの表があれば終了コードは1(self) -> None:
        a = self.write("a.md", "<table><tr><td>a</td></tr></table>\n")
        b = self.write("b.md", "| a | b |\n| - | - |\n")
        proc = helpers.run_script(LINT, "--page", a, b)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [f"{a}:1:1: table: 「<table>」→ 表はMarkdownの表(| の行)で書く"])
        self.assertEqual(helpers.run_script(LINT, "--page", b).returncode, 0)
        self.assertEqual(helpers.run_script(LINT, a).returncode, 0)

    def test_文体の検出があっても終了コードは0(self) -> None:
        a = self.write("a.md", "変更しました。\n")
        proc = helpers.run_script(LINT, "--style", "plain", a)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines(), [f"{a}:1:4: style: 「ました。」→ 常体の文末(である・する)にする"])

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

    def test_BOMとCRLFの文書も行と列を返す(self) -> None:
        path = self.tmp / "a.md"
        path.write_bytes("\ufeffAPI の設計。\r\n原因を深掘りします。\r\n".encode("utf-8"))
        proc = helpers.run_script(LINT, "--json", path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        found = [(f["line"], f["column"], f["category"]) for f in json.loads(proc.stdout)["findings"]]
        self.assertEqual(found, [(1, 4, "space"), (2, 4, "phrase")])  # BOM は列に数えない


if __name__ == "__main__":
    unittest.main()
