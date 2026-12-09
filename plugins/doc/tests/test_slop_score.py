"""evals/slop/score.py の単体テスト。

検出器の表に、本文の `★<カテゴリ>` を 1 件ずつ検出するスタブの検出器を足し、外部の道具なしで動かす。
期待する値は、テストのコーパスを手で数えたものである。
"""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import helpers

sys.path.insert(0, str(helpers.PLUGIN_ROOT / "evals" / "slop"))

import score  # noqa: E402

# 本文の `★<1 文字>` を検出する。`CRASH` を含めば終了コード 3、`GARBAGE` を含めば JSON でない出力、
# `EXIT1` を含めば検出を出して終了コード 1 で終わる。
STUB = r'''
import json, re, sys
text = open(sys.argv[1], encoding="utf-8").read()
if "CRASH" in text:
    sys.exit(3)
if "GARBAGE" in text:
    print("not json")
    sys.exit(0)
findings = [
    {"line": no, "category": m.group(1), "excerpt": m.group(0)}
    for no, line in enumerate(text.splitlines(), start=1)
    for m in re.finditer(r"★(.)", line)
]
print(json.dumps({"findings": findings}))
sys.exit(1 if "EXIT1" in text else 0)
'''


class BodyCharsTest(unittest.TestCase):
    def test_空白と改行を数えない(self) -> None:
        self.assertEqual(score.body_chars("日本語 の\n 文\n\n"), 5)

    def test_フェンスのコードブロックを数えない(self) -> None:
        self.assertEqual(score.body_chars("前\n```python\nprint('x')\n```\n後"), 2)

    def test_閉じないフェンスの後ろを数えない(self) -> None:
        self.assertEqual(score.body_chars("前\n```\n中\n"), 1)

    def test_別の記号のフェンスでは閉じない(self) -> None:
        self.assertEqual(score.body_chars("~~~\n```\n中\n~~~\n後"), 1)

    def test_インラインコードを数えない(self) -> None:
        self.assertEqual(score.body_chars("値は`x = 1`と``a`b``で"), 4)

    def test_URL_を数えない(self) -> None:
        self.assertEqual(score.body_chars("参照 https://example.com/a?b=1 先"), 3)

    def test_URL_に続く日本語と全角の記号は数える(self) -> None:
        self.assertEqual(score.body_chars("詳細は（https://example.com/a）を参照する。"), 11)
        self.assertEqual(score.body_chars("[資料](https://example.com/a)を読む"), 9)  # 記号の [ ] ( ) は数える

    def test_箇条の下に字下げしたフェンスを数えない(self) -> None:
        self.assertEqual(score.body_chars("1. 手順\n\n    ```sh\n    ls\n    ```\n"), 4)

    def test_コードでも_URL_でもない英数字は数える(self) -> None:
        self.assertEqual(score.body_chars("API を使う"), 6)


class ParserTest(unittest.TestCase):
    def test_doc_lint_の出力を検出にする(self) -> None:
        stdout = json.dumps({
            "file": "a.md",
            "findings": [{"line": 3, "column": 5, "category": "phrase", "excerpt": "原因を深掘りする", "ng": "深掘りする", "ok": "例"}],
        }, ensure_ascii=False) + "\n"
        self.assertEqual(
            score.parse_doc_lint(stdout, Path("a.md"), ""),
            [score.Finding("a.md", 3, "phrase", "原因を深掘りする")],
        )

    def test_doc_lint_を本物の_lint_py_で動かす(self) -> None:
        path = helpers.PLUGIN_ROOT / "evals" / "slop" / "corpus" / "slop" / "claude-spec.md"
        detector = score.REGISTRY["doc-lint"]
        proc = subprocess.run(detector.command(path), capture_output=True, encoding="utf-8")
        self.assertIn(proc.returncode, detector.ok_exit, proc.stderr)
        findings = detector.parse(proc.stdout, path, path.read_text(encoding="utf-8"))
        self.assertTrue(findings)
        self.assertLessEqual({f.category for f in findings}, {"phrase", "space"})

    def test_doc_lint_の出力に_findings_が無ければ例外(self) -> None:
        with self.assertRaises(KeyError):
            score.parse_doc_lint("{}", Path("a.md"), "")

    def test_textlint_の範囲を_UTF16_の位置で切り出す(self) -> None:
        # 実物の textlint 16.1.4 と textlint-rule-preset-ai-writing 1.1.0 の出力。絵文字 2 つが前にある。
        text = "# 見出し\n\n🚀🚀 これはゲームチェンジャーです。\n"
        stdout = json.dumps([{
            "messages": [{
                "type": "lint", "ruleId": "ai-writing/no-ai-hype-expressions", "message": "…",
                "index": 15, "line": 3, "column": 9, "range": [15, 24], "severity": 2,
            }],
            "filePath": "/x/e.md",
        }])
        self.assertEqual(
            score.parse_textlint(stdout, Path("e.md"), text),
            [score.Finding("e.md", 3, "ai-writing/no-ai-hype-expressions", "ゲームチェンジャー")],
        )

    def test_textlint_の検出が無ければ空(self) -> None:
        self.assertEqual(score.parse_textlint('[{"messages":[],"filePath":"/x/p.md"}]', Path("p.md"), "本文"), [])


class ScoreTest(helpers.TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("stub.py", STUB)
        self.register("stub", frozenset({0}))
        # slop 側: 30 文字・3 件(a が 2 件・b が 1 件)・3 ファイル中 2 ファイルで検出
        self.write("slop/a.md", "あいうえおかきく★a\n")
        self.write("slop/sub/b.md", "あいうえおか★a★b\n")
        self.write("slop/c.md", "あいうえおかきくけこ\n")
        # clean 側: 20 文字・0 件
        self.write("clean/d.md", "あいうえおかきくけこ\nあいうえおかきくけこ\n")
        self.write("clean/note.txt", "★a★a★a")  # *.md でないので読まない

    def register(self, name: str, ok_exit: frozenset[int]) -> None:
        detector = score.Detector(
            command=lambda path: [sys.executable, str(self.tmp / "stub.py"), str(path)],
            parse=score.parse_doc_lint,
            ok_exit=ok_exit,
        )
        patcher = mock.patch.dict(score.REGISTRY, {name: detector})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_main(self, *args: object) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = score.main([str(a) for a in args])
        return code, out.getvalue()

    def run_json(self, *args: object) -> tuple[int, dict]:
        code, out = self.run_main("--detector", "stub", "--slop", self.tmp / "slop", "--clean", self.tmp / "clean", "--json", *args)
        return code, json.loads(out)

    def test_側ごとの密度と割合とカテゴリを出す(self) -> None:
        code, report = self.run_json()
        self.assertEqual(code, 0)
        self.assertEqual(report["sides"]["slop"], {
            "files": 3, "failed": 0, "chars": 30, "findings": 3, "per_1000_chars": 100.0,
            "files_with_findings_ratio": 2 / 3, "categories": {"a": 2, "b": 1},
        })
        self.assertEqual(report["sides"]["clean"], {
            "files": 1, "failed": 0, "chars": 20, "findings": 0, "per_1000_chars": 0.0,
            "files_with_findings_ratio": 0.0, "categories": {},
        })
        self.assertEqual(report["failures"], [])

    def test_clean_側の複数のディレクトリを合わせて数える(self) -> None:
        self.write("clean2/e.md", "あいうえおかきく★b\n")
        _, report = self.run_json("--clean", self.tmp / "clean2")
        clean = report["sides"]["clean"]
        self.assertEqual((clean["files"], clean["chars"], clean["findings"]), (2, 30, 1))
        self.assertAlmostEqual(clean["per_1000_chars"], 1000 / 30)

    def test_除いたカテゴリを数えない(self) -> None:
        _, report = self.run_json("--exclude-category", "a")
        slop = report["sides"]["slop"]
        self.assertEqual((slop["findings"], slop["categories"], slop["files_with_findings_ratio"]), (1, {"b": 1}, 1 / 3))

    def test_想定外の終了コードと読めない出力のファイルを失敗に数え密度に入れない(self) -> None:
        self.write("slop/x.md", "CRASH" + "あ" * 100)
        self.write("slop/y.md", "GARBAGE" + "あ" * 100)
        code, report = self.run_json()
        self.assertEqual(code, 1)
        slop = report["sides"]["slop"]
        self.assertEqual((slop["files"], slop["failed"], slop["chars"], slop["per_1000_chars"]), (5, 2, 30, 100.0))
        self.assertEqual(slop["files_with_findings_ratio"], 2 / 3)
        self.assertEqual(
            sorted((Path(f["file"]).name, f["reason"].split(":")[0]) for f in report["failures"]),
            [("x.md", "終了コード 3"), ("y.md", "出力を読めない")],
        )

    def test_成功とする終了コードは検出器ごとに決める(self) -> None:
        self.write("slop/z.md", "EXIT1★a")
        code, report = self.run_json()
        self.assertEqual((code, report["sides"]["slop"]["failed"]), (1, 1))
        self.register("stub", frozenset({0, 1}))
        code, report = self.run_json()
        self.assertEqual((code, report["sides"]["slop"]["failed"], report["sides"]["slop"]["findings"]), (0, 0, 4))

    def test_繰り返しても検出を重ねず時間をすべての実行で数える(self) -> None:
        _, report = self.run_json("--repeat", "3")
        self.assertEqual(report["sides"]["slop"]["findings"], 3)
        timing = report["timing"]
        self.assertEqual(timing["runs"], 12)
        self.assertLessEqual(timing["min_s"], timing["median_s"])
        self.assertLessEqual(timing["median_s"], timing["max_s"])

    def test_抜き出しは_seed_が同じなら同じで行の本文を持つ(self) -> None:
        out1, out2 = self.tmp / "s1.jsonl", self.tmp / "s2.jsonl"
        self.run_json("--sample", "2", "--seed", "7", "--sample-out", out1)
        self.run_json("--sample", "2", "--seed", "7", "--sample-out", out2)
        self.assertEqual(out1.read_text(encoding="utf-8"), out2.read_text(encoding="utf-8"))
        rows = [json.loads(line) for line in out1.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(set(row), {"id", "detector", "side", "file", "line", "category", "excerpt", "line_text"})
            self.assertEqual((row["detector"], row["side"]), ("stub", "slop"))
            self.assertIn(row["excerpt"], row["line_text"])
            self.assertEqual(Path(row["file"]).read_text(encoding="utf-8").splitlines()[row["line"] - 1], row["line_text"])

    def test_件数が検出より多ければ全件を抜き_id_は重ならない(self) -> None:
        out = self.tmp / "s.jsonl"
        _, report = self.run_json("--sample", "100", "--seed", "1", "--sample-out", out)
        rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        self.assertEqual((len(rows), report["sample"]["count"]), (3, 3))
        self.assertEqual(len({r["id"] for r in rows}), 3)
        self.assertTrue(all(r["id"].startswith("stub-") for r in rows))

    def test_ラベルから適合率を出す(self) -> None:
        labels = self.write("labels.jsonl", "\n".join(
            json.dumps({"id": i, "label": label}) for i, label in [("s-1", "slop"), ("s-2", "slop"), ("s-3", "not"), ("s-4", "slop")]
        ) + "\n")
        _, report = self.run_json("--labels", labels)
        self.assertEqual(report["precision"], {"labels": 4, "slop": 3, "precision": 0.75})

    def test_slop_と_not_以外のラベルと重複した_id_を拒む(self) -> None:
        for body in ['{"id": "a", "label": "maybe"}\n', '{"id": "a", "label": "slop"}\n{"id": "a", "label": "not"}\n', "not json\n"]:
            labels = self.write("bad.jsonl", body)
            with self.subTest(body=body), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                self.run_json("--labels", labels)
            self.assertEqual(cm.exception.code, 2)

    def test_抜き出しに_seed_と出力先が無ければ拒む(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_json("--sample", "2")

    def test_検出器を起動できなくても暖機で止まらず失敗に数える(self) -> None:
        detector = score.Detector(command=lambda path: [str(self.tmp / "no-such-command")], parse=score.parse_doc_lint, ok_exit=frozenset({0}))
        with mock.patch.dict(score.REGISTRY, {"stub": detector}):
            code, report = self.run_json()
        self.assertEqual(code, 1)
        self.assertEqual(len(report["failures"]), 4)
        self.assertTrue(all(f["reason"] == "実行できない: FileNotFoundError" for f in report["failures"]))

    def test_既定の出力は表(self) -> None:
        code, out = self.run_main("--detector", "stub", "--slop", self.tmp / "slop", "--clean", self.tmp / "clean")
        self.assertEqual(code, 0)
        self.assertIn("| 1,000 文字あたりの検出数 | 100.00 | 0.00 |", out)
        self.assertIn("| `a` | 2 | 0 |", out)


if __name__ == "__main__":
    unittest.main()
