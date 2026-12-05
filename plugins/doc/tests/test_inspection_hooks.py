"""日本語検査 hooks の単体テスト。

検査対象の判定・重大カテゴリの絞り込み・設定の上書き・警告文の組み立てをライブラリ関数で、
発火から警告・完了ブロックまでの一連の動作をサブプロセスで確かめる。lint.py の実行は
環境変数 `WRITING_INSPECTION_LINT_CMD` でスタブに差し替える(テストは sudachipy・uv に
依存しない)。hook は入力を解釈できない場合・検査できない環境で許可側へ倒すため、その
挙動も確かめる。Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import errno
import io
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import helpers

HOOKS = helpers.PLUGIN_ROOT / "hooks"

sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(helpers.PLUGIN_ROOT / "skills" / "write" / "scripts"))

import inspect_lib as lib  # noqa: E402
import lint  # noqa: E402

INSPECT_WRITE = HOOKS / "inspect_write.py"
INSPECT_STOP = HOOKS / "inspect_stop.py"

JAPANESE_TEXT = "この文書は検査対象の日本語で書かれている。文章の検査を確かめるための本文である。\n"

# スタブ lint: 対象ファイルの内容に含まれる目印で canned findings を返す。
STUB_LINT = '''
import json, sys
text = open(sys.argv[1], encoding="utf-8").read()
findings = []
if "NGWORD" in text:
    findings.append({"line": 1, "category": "forbidden_phrase", "severity": "warn",
                     "excerpt": "重要なのは", "detail": "NG/OK カタログの語ヒット: 「重要なのは」"})
if "INFOONLY" in text:
    findings.append({"line": 2, "category": "translationese", "severity": "info",
                     "excerpt": "することができる", "detail": "翻訳調"})
output = {"findings": findings}
if "NOTICE" in text:
    output["notice"] = "" if "EMPTYNOTICE" in text else "通知の文"
if "BADSTDERR" in text:
    sys.stderr.buffer.write(b"\\xff\\xfe")
    sys.stderr.flush()
print(json.dumps(output))
'''

# 本物の lint の main() を検出器だけ差し替えて動かすスタブ(見出しの数え方と分担の通知は本物)。
REAL_MAIN_LINT = f'''
import sys
sys.path.insert(0, {str(helpers.PLUGIN_ROOT / "skills" / "write" / "scripts")!r})
import lint
lint.run_lint = lambda text, genre=None, experimental=False: ([], {{"total_findings": 0, "by_category": {{}}}})
sys.exit(lint.main())
'''


def headings(count: int) -> str:
    return "".join(f"## {n}. 節\n\n本文。\n\n" for n in range(1, count + 1))


def bold_headings(count: int) -> str:
    return "".join(f"**{n}. 題**\n\n本文。\n\n" for n in range(1, count + 1))


class LibTestCase(helpers.TempDirTestCase):
    """ライブラリ関数のテストの基底(検査対象のファイルと設定を組み立てる)。"""

    def config(self, **overrides) -> dict:
        config = dict(lib.DEFAULT_CONFIG)
        config.update(overrides)
        return config


class ShouldInspectTest(LibTestCase):
    def test_日本語のMarkdownを検査対象にする(self) -> None:
        path = self.write("doc.md", JAPANESE_TEXT)
        inspect, doctype = lib.should_inspect(path, self.config(), self.tmp)
        self.assertTrue(inspect)
        self.assertEqual(doctype, lib.DEFAULT_CONFIG["default_doctype"])

    def test_Markdown以外は検査しない(self) -> None:
        path = self.write("doc.py", JAPANESE_TEXT)
        self.assertFalse(lib.should_inspect(path, self.config(), self.tmp)[0])

    def test_日本語がしきい値未満なら検査しない(self) -> None:
        path = self.write("doc.md", "# English only document\n\nhello world 日本\n")
        self.assertFalse(lib.should_inspect(path, self.config(), self.tmp)[0])

    def test_除外パターンに一致したら検査しない(self) -> None:
        path = self.write("drafts/doc.md", JAPANESE_TEXT)
        config = self.config(exclude=["drafts/*"])
        self.assertFalse(lib.should_inspect(path, config, self.tmp)[0])

    def test_文書種別の_inspect_false_で検査しない(self) -> None:
        path = self.write("novel/story.md", JAPANESE_TEXT)
        config = self.config(doctypes=[{"name": "fiction", "paths": ["novel/*"], "inspect": False}])
        self.assertFalse(lib.should_inspect(path, config, self.tmp)[0])

    def test_存在しないファイルは検査しない(self) -> None:
        self.assertFalse(lib.should_inspect(self.tmp / "none.md", self.config(), self.tmp)[0])


class ResolveDoctypeTest(LibTestCase):
    def test_最初に一致した種別を採る(self) -> None:
        config = self.config(
            doctypes=[
                {"name": "a", "paths": ["docs/*"], "genre": "tech"},
                {"name": "b", "paths": ["docs/deep/*"], "genre": "business"},
            ]
        )
        self.assertEqual(lib.resolve_doctype("docs/deep/x.md", config)["name"], "a")

    def test_一致しなければ既定を採る(self) -> None:
        config = self.config(default_doctype={"genre": "essay", "disabled_categories": []})
        self.assertEqual(lib.resolve_doctype("other.md", config)["genre"], "essay")


class FindingFilterTest(LibTestCase):
    FINDINGS = [
        {"line": 1, "category": "forbidden_phrase", "severity": "warn"},
        {"line": 2, "category": "forbidden_phrase", "severity": "info"},
        {"line": 3, "category": "antithesis_repetition", "severity": "warn"},
        {"line": 4, "category": "antithesis_repetition", "severity": "critical"},
        {"line": 5, "category": "translationese", "severity": "info"},
    ]

    def test_文書種別で無効化したカテゴリを除く(self) -> None:
        doctype = {"disabled_categories": ["translationese"]}
        remaining = lib.filter_findings(self.FINDINGS, doctype)
        self.assertNotIn("translationese", [f["category"] for f in remaining])
        self.assertEqual(len(remaining), 4)

    def test_重大カテゴリは宣言と_min_severity_で絞る(self) -> None:
        config = self.config(
            blocking=[
                {"category": "forbidden_phrase", "min_severity": "warn"},
                {"category": "antithesis_repetition", "min_severity": "critical"},
            ]
        )
        blocked = lib.blocking_findings(self.FINDINGS, config)
        self.assertEqual([f["line"] for f in blocked], [1, 4])

    def test_宣言が空ならブロックしない(self) -> None:
        self.assertEqual(lib.blocking_findings(self.FINDINGS, self.config(blocking=[])), [])


class ConfigTest(LibTestCase):
    def test_利用側の設定がバンドルの設定を浅く上書きする(self) -> None:
        hook_dir = self.tmp / "hooks"
        hook_dir.mkdir()
        (hook_dir / "inspection.config.json").write_text(
            json.dumps({"min_japanese_chars": 10, "stop_max_blocks": 5}), encoding="utf-8"
        )
        self.write(lib.OVERRIDE_REL, json.dumps({"stop_max_blocks": 1}))
        config = lib.load_config(hook_dir, self.tmp)
        self.assertEqual(config["min_japanese_chars"], 10)
        self.assertEqual(config["stop_max_blocks"], 1)

    def test_新しい名前の上書き設定が無ければ旧名の上書き設定を読む(self) -> None:
        self.write(".claude/write-doc-inspection.json", json.dumps({"stop_max_blocks": 1}))
        self.assertEqual(lib.load_config(self.tmp / "no-hooks", self.tmp)["stop_max_blocks"], 1)

    def test_新しい名前の上書き設定があれば中身に依らずそれだけを読み旧名の値を混ぜない(self) -> None:
        self.write(
            ".claude/write-doc-inspection.json",
            json.dumps({"stop_max_blocks": 1, "min_japanese_chars": 99}),
        )
        for content, stop_max_blocks in [('{"stop_max_blocks": 5}', 5), ("{}", 3), ("{broken", 3)]:
            with self.subTest(content=content):
                self.write(".claude/doc-inspection.json", content)
                config = lib.load_config(self.tmp / "no-hooks", self.tmp)
                self.assertEqual(config["stop_max_blocks"], stop_max_blocks)
                self.assertEqual(config["min_japanese_chars"], 30, "旧名だけにあるキーも読まない")

    def test_設定が壊れていても既定で動く(self) -> None:
        hook_dir = self.tmp / "hooks"
        hook_dir.mkdir()
        (hook_dir / "inspection.config.json").write_text("{broken", encoding="utf-8")
        config = lib.load_config(hook_dir, self.tmp)
        self.assertEqual(config["min_japanese_chars"], lib.DEFAULT_CONFIG["min_japanese_chars"])

    def test_同梱の設定ファイルが重大カテゴリを宣言している(self) -> None:
        config = lib.load_config(HOOKS, None)
        categories = [rule["category"] for rule in config["blocking"]]
        self.assertIn("forbidden_phrase", categories)

    def test_文書自身の範囲を述べる文は完了をブロックしない(self) -> None:
        config = lib.load_config(HOOKS, None)
        categories = [rule["category"] for rule in config["blocking"]]
        self.assertNotIn("self_scope_note", categories)

    def test_空行が無くて表示が崩れる行は完了をブロックしない(self) -> None:
        config = lib.load_config(HOOKS, None)
        categories = [rule["category"] for rule in config["blocking"]]
        self.assertNotIn("missing_blank_line", categories)

    def test_見出しの読点は完了をブロックしない(self) -> None:
        findings = [f.to_dict() for f in lint.detect_heading_comma("## 設定、検査\n")]
        self.assertEqual(len(findings), 1)
        self.assertEqual(lib.blocking_findings(findings, lib.load_config(HOOKS, None)), [])


class LintCommandTest(LibTestCase):
    def test_プラグイン同梱の_lint_py_を_uv_run_で叩く(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(lib.LINT_CMD_ENV, None)
            os.environ.pop(lib.PLUGIN_ROOT_ENV, None)
            cmd = lib.lint_command()
        self.assertEqual(cmd[:2], ["uv", "run"])
        self.assertEqual(Path(cmd[2]), helpers.PLUGIN_ROOT / lib.LINT_REL)

    def test_lint_py_が無いプラグインでは諦める(self) -> None:
        with mock.patch.dict(os.environ, {lib.PLUGIN_ROOT_ENV: str(self.tmp)}):
            os.environ.pop(lib.LINT_CMD_ENV, None)
            self.assertIsNone(lib.lint_command())

    def test_環境変数で差し替えたコマンドを優先する(self) -> None:
        with mock.patch.dict(os.environ, {lib.LINT_CMD_ENV: '"/bin/echo" stub'}):
            self.assertEqual(lib.lint_command(), ["/bin/echo", "stub"])


class FormatWarningTest(LibTestCase):
    def test_警告は書き直し指示と指針と検出を含む(self) -> None:
        findings = [
            {"line": 3, "category": "forbidden_phrase", "severity": "warn", "excerpt": "重要なのは"}
        ]
        guides = lib.load_guides(HOOKS)
        reason = lib.format_warning(Path("doc.md"), findings, self.config(), guides, findings)
        self.assertIn("直さない理由を台帳に残す", reason, "理由を記録すれば検出を残せる")
        self.assertIn("forbidden_phrase", reason)
        self.assertIn("L3", reason)
        self.assertIn("例:", reason)  # rewrite_guides.json の言い換え例
        self.assertIn("完了を差し戻す(最大 3 回)", reason, "既定の stop_max_blocks = 3")

    def test_警告に示す差し戻しの上限は設定の_stop_max_blocks_に従う(self) -> None:
        findings = [
            {"line": 3, "category": "forbidden_phrase", "severity": "warn", "excerpt": "重要なのは"}
        ]
        reason = lib.format_warning(
            Path("doc.md"), findings, self.config(stop_max_blocks=5), {}, findings
        )
        self.assertIn("完了を差し戻す(最大 5 回)", reason)

    def test_文書自身の範囲を述べる文の指針は判断できなければ残すと指示する(self) -> None:
        findings = [
            {"line": 2, "category": "self_scope_note", "severity": "warn", "excerpt": "本書のコード例では import 文を省略しました。"}
        ]
        guides = lib.load_guides(HOOKS)
        reason = lib.format_warning(Path("doc.md"), findings, self.config(), guides, [])
        self.assertIn("判断できなければ残す", reason)

    def test_共通の指示は指針が残すとする文を残すと指示する(self) -> None:
        findings = [
            {"line": 2, "category": "self_scope_note", "severity": "warn", "excerpt": "本書のコード例では import 文を省略しました。"}
        ]
        guides = lib.load_guides(HOOKS)
        reason = lib.format_warning(Path("doc.md"), findings, self.config(), guides, [])
        common = reason.split("検出:")[0]
        self.assertIn("カテゴリ別の指針に従って直す", common)
        self.assertIn("指針が残すとする文は残す", common)

    def test_空行の指針は下線の直前と太字の行の直後に空行を入れると指示する(self) -> None:
        findings = [
            {"line": 2, "category": "missing_blank_line", "severity": "warn", "excerpt": "**1. 題**"}
        ]
        guides = lib.load_guides(HOOKS)
        reason = lib.format_warning(Path("doc.md"), findings, self.config(), guides, [])
        self.assertIn("下線の行は直前に", reason)
        self.assertIn("太字だけの行は直後に", reason)
        self.assertNotIn("直前か直後", reason)

    def test_警告の件数は上限で打ち切る(self) -> None:
        findings = [
            {"line": i, "category": "translationese", "severity": "info", "excerpt": "x"}
            for i in range(1, 21)
        ]
        reason = lib.format_warning(
            Path("doc.md"), findings, self.config(max_findings_in_warning=5), {}, []
        )
        self.assertIn("ほか 15 件", reason)

    def test_分担の通知を検出と並べて含める(self) -> None:
        findings = [
            {"line": 3, "category": "forbidden_phrase", "severity": "warn", "excerpt": "重要なのは"}
        ]
        reason = lib.format_warning(
            Path("doc.md"), findings, self.config(), {}, [], notice="通知の文"
        )
        self.assertIn("- L3 [warn] forbidden_phrase", reason)
        self.assertIn("分担: 通知の文", reason)

    def test_検出が無く通知だけなら書き直しを指示しない(self) -> None:
        reason = lib.format_warning(
            Path("doc.md"), [], self.config(), {}, [], notice="通知の文"
        )
        self.assertIn("分担: 通知の文", reason)
        self.assertNotIn("直さない理由を台帳に残す", reason)
        self.assertIn(lib.rules_hint(), reason, "通知が引く規則の番号の一覧の場所を添える")

    def test_同梱の指針が全カテゴリを持つ(self) -> None:
        """lint.py の検出カテゴリすべてに書き直しの指針が対応づく。"""
        lint_src = (
            helpers.PLUGIN_ROOT / lib.LINT_REL
        ).read_text(encoding="utf-8")
        import re

        categories = set(re.findall(r'category="([a-z_]+)"', lint_src))
        guides = lib.load_guides(HOOKS)
        missing = sorted(c for c in categories if c not in guides)
        self.assertEqual(missing, [], f"指針が無いカテゴリ: {missing}")


# 実物のカタログの warn の語と、検出の行に添える例外(note)。
WARN_EXCEPTIONS = [
    ("設定ファイルが壊れる。", "例外: 機器・物理の故障を述べる用法は目視で残す判断をしてよい"),
    ("プロセスが沈黙する。", "例外: 議事録など人の沈黙を述べる用法は目視で残す判断をしてよい"),
    ("例外を呼び出し元へ逃がす。", "例外: 熱を逃がすなど物理の用法は目視で残す判断をしてよい"),
]


class PhraseHintTest(LibTestCase):
    FINDING = {
        "line": 1,
        "category": "forbidden_phrase",
        "severity": "warn",
        "excerpt": "重要なのは",
        "detail": "NG/OK カタログの語ヒット: 「重要なのは」",
    }

    def plugin_root(self, root: Path | None = None):
        return mock.patch.dict(os.environ, {lib.PLUGIN_ROOT_ENV: str(root or self.tmp)})

    def real_hints(self) -> dict:
        with self.plugin_root(helpers.PLUGIN_ROOT):
            return lib.load_phrase_hints()

    def test_カタログから語ごとの_OK_例と例外を読み出どころは読まない(self) -> None:
        catalog = self.tmp / Path(lib.PHRASE_CATALOG_REL)
        catalog.parent.mkdir(parents=True)
        catalog.write_text(
            json.dumps(
                {
                    "phrases": [
                        {"ng": "重要なのは", "ok": ["a", "b"], "note": "例外の文", "source": "出どころ"},
                        {"ng": "別の語", "ok": ["c"], "source": "出どころ"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        with self.plugin_root():
            self.assertEqual(
                lib.load_phrase_hints(),
                {"重要なのは": lib.PhraseHint(["a", "b"], "例外の文"), "別の語": lib.PhraseHint(["c"], None)},
            )

    def test_カタログが無ければ空を返す(self) -> None:
        with self.plugin_root():
            self.assertEqual(lib.load_phrase_hints(), {})

    def test_検出行に_OK_例と例外を添える(self) -> None:
        for hint, tail in (
            (lib.PhraseHint(["a", "b"], None), "- L1 [warn] forbidden_phrase: 重要なのは → OK: a / b"),
            (lib.PhraseHint(["a", "b"], "例外の文"), "- L1 [warn] forbidden_phrase: 重要なのは → OK: a / b。例外: 例外の文"),
            (lib.PhraseHint([], "例外の文"), "- L1 [warn] forbidden_phrase: 重要なのは → 例外: 例外の文"),
        ):
            with self.subTest(hint=hint):
                self.assertEqual(lib._finding_line(self.FINDING, {"重要なのは": hint}), tail)

    def test_pattern_の語の検出に実物のカタログの_OK_例を添える(self) -> None:
        hints = self.real_hints()
        for sentence, okay in (
            ("今回の版では不具合を直した。", "→ OK: バージョン("),
            ("一覧の頭を見る。", "→ OK: 先頭・冒頭"),
            ("油断が招く失敗がある。", "→ OK: どの事象が生じて誰が困るかを書く"),
        ):
            with self.subTest(sentence=sentence):
                (finding,) = lint.detect_forbidden_phrases([(1, sentence)])
                self.assertIn(okay, lib._finding_line(finding.to_dict(), hints))

    def test_活用形で当たった検出に辞書形の_OK_例を添える(self) -> None:
        (finding,) = lint.detect_forbidden_phrases([(1, "仕様を掘り下げた。")])
        line = lib._finding_line(finding.to_dict(), self.real_hints())
        self.assertIn("→ OK: 作業の宣言を消して、分析した結果を書く", line)

    def test_warn_の語の検出の行と警告と差し戻しの文に実物のカタログの例外を添える(self) -> None:
        hints = self.real_hints()
        guides = lib.load_guides(HOOKS)
        for sentence, exception in WARN_EXCEPTIONS:
            with self.subTest(sentence=sentence):
                (finding,) = lint.detect_forbidden_phrases([(1, sentence)])
                findings = [finding.to_dict()]
                line = lib._finding_line(findings[0], hints)
                warning = lib.format_warning(Path("doc.md"), findings, self.config(), guides, findings, hints)
                reason = lib.format_stop_reason({"doc.md": findings}, 3, guides, hints)
                for text in (line, warning, reason):
                    self.assertIn(f"。{exception}", text)

    def test_出どころと経緯は検出の行と警告と差し戻しの文に出さない(self) -> None:
        hints = self.real_hints()
        sources = {p["ng"]: p["source"] for p in lint.PHRASE_CATALOG["phrases"]}
        for sentence, _ in WARN_EXCEPTIONS:
            with self.subTest(sentence=sentence):
                (finding,) = lint.detect_forbidden_phrases([(1, sentence)])
                findings = [finding.to_dict()]
                texts = (
                    lib._finding_line(findings[0], hints),
                    lib.format_warning(Path("doc.md"), findings, self.config(), {}, findings, hints),
                    lib.format_stop_reason({"doc.md": findings}, 3, {}, hints),
                )
                pieces = sources[re.search(r"「(.+?)」", finding.detail).group(1)].split("。")
                for text in texts:
                    for piece in pieces:
                        self.assertNotIn(piece, text)

    def test_語を特定できない検出には添えない(self) -> None:
        finding = dict(self.FINDING, detail="集計検出")
        line = lib._finding_line(finding, {"重要なのは": lib.PhraseHint(["a"], "例外の文")})
        self.assertNotIn("→", line)


class StateTest(LibTestCase):
    def test_検査したファイルを重複なく記録する(self) -> None:
        with mock.patch.object(lib.tempfile, "gettempdir", return_value=str(self.tmp)):
            path = self.write("doc.md", JAPANESE_TEXT)
            lib.record_inspected(path, self.tmp, "s1", notify=False)
            lib.record_inspected(path, self.tmp, "s1", notify=False)
            state = lib.load_state(lib.state_path(self.tmp, "s1"))
        self.assertEqual(state["files"], [str(path.resolve())])
        self.assertEqual(state["stop_blocks"], 0)

    def test_セッションとプロジェクトで状態を分ける(self) -> None:
        self.assertNotEqual(lib.state_path(self.tmp, "s1"), lib.state_path(self.tmp, "s2"))
        self.assertNotEqual(
            lib.state_path(self.tmp / "a", "s1"), lib.state_path(self.tmp / "b", "s1")
        )

    def test_状態のディレクトリは一時ディレクトリの中の利用者ごとの_claude_doc_inspection(self) -> None:
        with mock.patch.object(lib.tempfile, "gettempdir", return_value=str(self.tmp)):
            state_dir = lib.state_path(self.tmp, "s1").parent
        self.assertEqual(state_dir, self.tmp / f"claude-doc-inspection-{os.getuid()}")

    def test_他人の所有の状態のディレクトリには書かない(self) -> None:
        path = self.write("doc.md", JAPANESE_TEXT)
        other_uid = os.getuid() + 1
        with mock.patch.object(lib.tempfile, "gettempdir", return_value=str(self.tmp)):
            with mock.patch.object(lib.os, "getuid", return_value=other_uid):
                state_dir = lib.state_path(self.tmp, "s1").parent
                state_dir.mkdir(mode=0o700)
                stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                with mock.patch.object(lib.sys, "stderr", stderr):
                    lib.record_inspected(path, self.tmp, "s1", notify=False)
                    self.assertTrue(lib.record_inspected(path, self.tmp, "s1", notify=True))
                    self.assertTrue(lib.record_inspected(path, self.tmp, "s1", notify=True), "通知は書き込みのたびに出る")
                self.assertEqual(list(state_dir.iterdir()), [])
                state_file = lib.state_path(self.tmp, "s1")
                state_file.write_text(json.dumps({"files": [str(path.resolve())]}), encoding="utf-8")
                self.assertEqual(lib.load_state(state_file)["files"], [], "他人の所有のディレクトリの状態を読まない")
        self.assertIn("error.type=state_dir_not_owned", stderr.buffer.getvalue().decode("utf-8"))

    def test_os_getuid_の無い環境では状態を使わず警告する(self) -> None:
        path = self.write("doc.md", JAPANESE_TEXT)
        stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(lib.tempfile, "gettempdir", return_value=str(self.tmp)):
            with mock.patch.object(lib.os, "getuid", side_effect=AttributeError), mock.patch.object(lib.sys, "stderr", stderr):
                self.assertTrue(lib.record_inspected(path, self.tmp, "s1", notify=True))
                self.assertTrue(lib.record_inspected(path, self.tmp, "s1", notify=True), "通知は書き込みのたびに出る")
        self.assertIn("error.type=AttributeError", stderr.buffer.getvalue().decode("utf-8"))

    def test_状態を保存できなければ_errno_名の警告を出し一時ファイルを残さない(self) -> None:
        path = self.write("doc.md", JAPANESE_TEXT)
        stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(lib.tempfile, "gettempdir", return_value=str(self.tmp)):
            state_file = lib.state_path(self.tmp, "s1")
            state_file.mkdir(mode=0o700, parents=True)
            with mock.patch.object(lib.sys, "stderr", stderr):
                lib.record_inspected(path, self.tmp, "s1", notify=False)
        lines = stderr.buffer.getvalue().decode("utf-8").splitlines()
        self.assertEqual(len(lines), 1, lines)
        error_type = re.search(r"error\.type=(\w+)", lines[0])
        self.assertIsNotNone(error_type, lines[0])
        self.assertIn(error_type.group(1), errno.errorcode.values(), "error.type は errno の名前")
        self.assertEqual(list(state_file.parent.glob(".*.tmp")), [], "書きかけの一時ファイルを残さない")


class HookProcessTestCase(helpers.TempDirTestCase):
    """サブプロセスで hook を実行するテストの基底(スタブ lint と環境を組み立てる)。"""

    def setUp(self) -> None:
        super().setUp()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.state_dir = self.tmp / "state"
        self.state_dir.mkdir()
        stub = self.tmp / "stub_lint.py"
        stub.write_text(STUB_LINT, encoding="utf-8")
        self.plugin = self.tmp / "plugin"
        self.plugin.mkdir()
        rules = self.plugin / Path(lib.RULES_REL)
        rules.parent.mkdir(parents=True)
        rules.write_bytes((helpers.PLUGIN_ROOT / lib.RULES_REL).read_bytes())
        catalog = self.plugin / Path(lib.PHRASE_CATALOG_REL)
        catalog.parent.mkdir(parents=True, exist_ok=True)
        catalog.write_text(
            json.dumps(
                {
                    "phrases": [
                        {
                            "ng": "重要なのは",
                            "type": "conclusion",
                            "severity": "warn",
                            "ok": ["前置きを消して主張をそのまま書く"],
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.env = {
            **os.environ,
            "CLAUDE_PROJECT_DIR": str(self.project),
            lib.PLUGIN_ROOT_ENV: str(self.plugin),
            "TMPDIR": str(self.state_dir),
            lib.LINT_CMD_ENV: f'"{sys.executable}" "{stub}"',
        }

    def run_hook(self, script: Path, payload: object, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(script)],
            input=json.dumps(payload) if isinstance(payload, (dict, list)) else str(payload),
            capture_output=True,
            encoding="utf-8",
            env=env or self.env,
        )

    def write_reason(self, path: Path) -> str:
        """write hook を起動し、警告の文を返す(何も出力しなければ空文字)。"""
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["reason"] if proc.stdout.strip() else ""

    def write_payload(self, path: Path, tool: str = "Write") -> dict:
        return {
            "session_id": "sess-1",
            "cwd": str(self.project),
            "hook_event_name": "PostToolUse",
            "tool_name": tool,
            "tool_input": {"file_path": str(path)},
        }

    def stop_payload(self) -> dict:
        return {
            "session_id": "sess-1",
            "cwd": str(self.project),
            "hook_event_name": "Stop",
            "stop_hook_active": False,
        }

    def write_doc(self, rel: str, marker: str = "") -> Path:
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(JAPANESE_TEXT + marker + "\n", encoding="utf-8")
        return path

    def use_real_main_lint(self) -> None:
        stub = self.tmp / "real_main_lint.py"
        stub.write_text(REAL_MAIN_LINT, encoding="utf-8")
        self.env[lib.LINT_CMD_ENV] = f'"{sys.executable}" "{stub}"'

    def write_body(self, rel: str, body: str) -> Path:
        path = self.project / rel
        path.write_text(JAPANESE_TEXT + body, encoding="utf-8")
        return path

    def override(self, **config) -> None:
        """利用側の上書き設定(`.claude/doc-inspection.json`)を書く。"""
        path = self.project / lib.OVERRIDE_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config), encoding="utf-8")

    def decision(self, proc: subprocess.CompletedProcess) -> dict:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip(), "JSON 出力が無い")
        return json.loads(proc.stdout)

    def state_file(self) -> Path:
        """hook が使う状態ファイルのパス(hook と同じく一時ディレクトリを self.state_dir として求める)。"""
        with mock.patch.object(lib.tempfile, "gettempdir", return_value=str(self.state_dir)):
            return lib.state_path(self.project, "sess-1")


class StateFileTest(HookProcessTestCase):
    def test_状態ファイルがリンクでもリンク先を書き換えない(self) -> None:
        victim = self.tmp / "victim.txt"
        victim.write_text("original", encoding="utf-8")
        state = self.state_file()
        state.parent.mkdir(mode=0o700)
        state.symlink_to(victim)
        path = self.write_doc("doc.md", "NGWORD")
        self.assertIn("forbidden_phrase", self.write_reason(path))
        self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(victim.read_text(encoding="utf-8"), "original")

    def test_状態のディレクトリがリンクなら状態を書かず警告は返す(self) -> None:
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        self.state_file().parent.symlink_to(elsewhere)
        path = self.write_doc("doc.md", "NGWORD")
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        self.assertIn("forbidden_phrase", self.decision(proc)["reason"])
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertIn("error.type=state_dir_not_owned", proc.stderr)
        self.assertEqual(len(proc.stderr.splitlines()), 1, proc.stderr)
        planted = {"files": [str(path.resolve())], "notified": [], "stop_blocks": 0}
        (elsewhere / self.state_file().name).write_text(json.dumps(planted), encoding="utf-8")
        self.assertEqual(self.run_hook(INSPECT_STOP, self.stop_payload()).stdout, "", "リンク先の状態を読まない")

    def test_リンクの先の状態を読んで完了をブロックしない(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        planted = self.tmp / "planted.json"
        planted.write_text(json.dumps({"files": [str(path.resolve())], "notified": [], "stop_blocks": 0}), encoding="utf-8")
        state = self.state_file()
        state.parent.mkdir(mode=0o700)
        state.symlink_to(planted)
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_状態のディレクトリとファイルは所有者だけが読み書きできる(self) -> None:
        self.write_reason(self.write_doc("doc.md"))
        state = self.state_file()
        self.assertEqual(state.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(state.stat().st_mode & 0o777, 0o600)

    def test_対になっていないサロゲートを含むパスの状態を保存しても完了をブロックする(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        state = self.state_file()
        state.parent.mkdir(mode=0o700)
        files = [str(self.tmp / "missing" / "\udce9.md"), str(path.resolve())]
        state.write_text(json.dumps({"files": files, "notified": [], "stop_blocks": 0}), encoding="ascii")
        self.assertEqual(self.decision(self.run_hook(INSPECT_STOP, self.stop_payload()))["decision"], "block")
        self.assertEqual(json.loads(state.read_text(encoding="ascii"))["stop_blocks"], 1, "ブロックの回数を状態に保存した")


class InspectWriteTest(HookProcessTestCase):
    def test_検出があれば警告を返し処理は止めない(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        decision = self.decision(proc)
        self.assertEqual(decision["decision"], "block")
        self.assertIn("forbidden_phrase", decision["reason"])
        self.assertIn("直さない理由を台帳に残す", decision["reason"], "理由を記録すれば検出を残せる")
        self.assertIn("完了を差し戻す(最大 3 回)", decision["reason"], "既定の stop_max_blocks = 3")
        self.assertIn("→ OK: 前置きを消して主張をそのまま書く", decision["reason"])
        self.override(stop_max_blocks=2)
        self.assertIn("完了を差し戻す(最大 2 回)", self.write_reason(path), "利用側の設定の上限を示す")

    def test_lintの標準エラーがUTF8でなくても警告を返す(self) -> None:
        path = self.write_doc("doc.md", "NGWORD BADSTDERR")
        decision = self.decision(self.run_hook(INSPECT_WRITE, self.write_payload(path)))
        self.assertEqual(decision["decision"], "block")
        self.assertIn("forbidden_phrase", decision["reason"])

    def test_カタログが無くても警告は成立する(self) -> None:
        (self.plugin / Path(lib.PHRASE_CATALOG_REL)).unlink()
        path = self.write_doc("doc.md", "NGWORD")
        decision = self.decision(self.run_hook(INSPECT_WRITE, self.write_payload(path)))
        self.assertIn("forbidden_phrase", decision["reason"])
        self.assertNotIn("→ OK:", decision["reason"])

    def test_検出がなければ何も出力しない(self) -> None:
        path = self.write_doc("doc.md")
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_検査対象外のツールでは発火しない(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path, tool="Bash"))
        self.assertEqual(proc.stdout, "")

    def test_lintが実行できない環境では素通しになる(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        env = dict(self.env)
        env[lib.LINT_CMD_ENV] = f"{sys.executable} -c 'import sys; sys.exit(1)'"
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_規則の一覧が読めない環境では書き込みも完了も止めずに素通しになる(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        self.assertIn("forbidden_phrase", self.write_reason(path), "一覧があるうちは警告を返し、検査したファイルを記録する")
        (self.plugin / Path(lib.RULES_REL)).unlink()
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "", "重大カテゴリの検出があっても警告を返さない")
        stop = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(stop.returncode, 0, stop.stderr)
        self.assertEqual(stop.stdout, "", "完了を差し戻さない")

    def test_警告に規則の一覧の絶対パスが入る(self) -> None:
        path = self.write_doc("doc.md", "NGWORD")
        self.assertIn(f"規則は {self.plugin / lib.RULES_REL} にある", self.write_reason(path))

    def test_壊れた入力では何もしない(self) -> None:
        proc = self.run_hook(INSPECT_WRITE, "not json")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_検査したファイルを状態に記録する(self) -> None:
        path = self.write_doc("doc.md")
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        self.assertEqual(proc.stderr, "")
        states = list(self.state_dir.rglob("*.json"))
        self.assertEqual(len(states), 1)
        state = json.loads(states[0].read_text(encoding="utf-8"))
        self.assertEqual(state["files"], [str(path.resolve())])

    def test_見出しが10を超える文書では検出が0件でも分担の通知を返す(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", headings(11))
        decision = self.decision(self.run_hook(INSPECT_WRITE, self.write_payload(path)))
        self.assertIn("別のエージェント", decision["reason"])
        self.assertIn("規則 913・920", decision["reason"])
        self.assertNotIn("直さない理由を台帳に残す", decision["reason"])

    def test_太字だけの見出しが10を超える文書でも分担の通知を返す(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", bold_headings(11))
        decision = self.decision(self.run_hook(INSPECT_WRITE, self.write_payload(path)))
        self.assertIn("別のエージェント", decision["reason"])

    def test_見出しが10の文書では通知を出さない(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", headings(10))
        proc = self.run_hook(INSPECT_WRITE, self.write_payload(path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        states = list(self.state_dir.rglob("*.json"))
        self.assertEqual(len(states), 1, "検査が走って状態に記録された")
        state = json.loads(states[0].read_text(encoding="utf-8"))
        self.assertEqual(state["files"], [str(path.resolve())])

    def test_空の通知では何も出力しない(self) -> None:
        path = self.write_doc("doc.md", "EMPTYNOTICE")
        self.assertEqual(self.write_reason(path), "")

    def ascii_write(self, path: Path) -> subprocess.CompletedProcess:
        """標準入出力の符号化が ASCII の環境で、日本語を含む PostToolUse の入力を送る。"""
        payload = dict(self.write_payload(path), tool_input={"file_path": str(path), "content": "日本語の本文"})
        return self.run_hook(
            INSPECT_WRITE,
            json.dumps(payload, ensure_ascii=False),
            env={**self.env, "PYTHONIOENCODING": "ascii"},
        )

    def test_標準入出力の符号化が日本語を表せなくても日本語の入力を検査して警告する(self) -> None:
        path = self.write_doc("文書/doc.md", "NGWORD")
        proc = self.ascii_write(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc.stdout.encode("ascii")
        decision = json.loads(proc.stdout)
        self.assertEqual(decision["decision"], "block")
        self.assertIn("forbidden_phrase", decision["reason"])
        self.assertIn("文書/doc.md", decision["reason"])

    def test_標準入出力の符号化が日本語を表せなくても検出が無ければ何も出さない(self) -> None:
        path = self.write_doc("文書/doc.md")
        proc = self.ascii_write(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(len(list(self.state_dir.rglob("*.json"))), 1, "検査が走って状態に記録された")

    def test_符号化が日本語を表せなくても本物のlintの分担の通知を返す(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", headings(11))
        decision = self.decision(self.ascii_write(path))
        self.assertIn("分担:", decision["reason"])


class NoticeOnceTest(HookProcessTestCase):
    def test_同じファイルへの通知は初回だけ出す(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", headings(11))
        self.assertIn("別のエージェント", self.write_reason(path), "1 回目は通知を出す")
        self.assertEqual(self.write_reason(path), "", "2 回目は何も出さない")

    def test_別のファイルには通知を出す(self) -> None:
        self.use_real_main_lint()
        self.write_reason(self.write_body("a.md", headings(11)))
        self.assertIn("別のエージェント", self.write_reason(self.write_body("b.md", headings(11))))

    def test_Stop_が状態を消した後は再び通知を出す(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", headings(11))
        self.write_reason(path)
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.stdout, "")
        self.assertIn("別のエージェント", self.write_reason(path))

    def test_Stop_がブロックを数えても通知済みの記録は残る(self) -> None:
        path = self.write_doc("doc.md", "NGWORD NOTICE")
        self.assertIn("分担: 通知の文", self.write_reason(path))
        self.assertEqual(self.decision(self.run_hook(INSPECT_STOP, self.stop_payload()))["decision"], "block")
        self.assertNotIn("分担:", self.write_reason(path))

    def test_ブロックの上限に達した後は検出が解消された_Stop_まで再び通知を出さない(self) -> None:
        path = self.write_doc("doc.md", "NGWORD NOTICE")
        self.assertIn("分担: 通知の文", self.write_reason(path))
        for _ in range(3):  # 既定の stop_max_blocks = 3
            self.assertEqual(self.decision(self.run_hook(INSPECT_STOP, self.stop_payload()))["decision"], "block")
        self.assertEqual(self.run_hook(INSPECT_STOP, self.stop_payload()).stdout, "", "上限に達して完了を許可する")
        reason = self.write_reason(path)
        self.assertIn("forbidden_phrase", reason)
        self.assertNotIn("分担:", reason, "検出が残るあいだは上限の後も通知を出さない")
        path = self.write_doc("doc.md", "NOTICE")
        self.assertEqual(self.write_reason(path), "", "検出を解消しても Stop の前は通知を出さない")
        self.assertEqual(self.run_hook(INSPECT_STOP, self.stop_payload()).stdout, "")
        self.assertEqual(list(self.state_dir.rglob("*.json")), [], "解消された完了で状態ファイルが削除される")
        self.assertIn("分担: 通知の文", self.write_reason(path), "状態ファイルの削除の後は再び通知を出す")

    def test_2回目は検出だけを警告する(self) -> None:
        path = self.write_doc("doc.md", "NGWORD NOTICE")
        self.write_reason(path)
        reason = self.write_reason(path)
        self.assertIn("forbidden_phrase", reason)
        self.assertNotIn("分担:", reason)


class InspectStopTest(HookProcessTestCase):
    def record(self, rel: str, marker: str = "", env: dict | None = None) -> Path:
        """inspect_write を通してファイルを状態へ記録する。"""
        path = self.write_doc(rel, marker)
        self.run_hook(INSPECT_WRITE, self.write_payload(path), env=env)
        return path

    def ascii_stop(self) -> subprocess.CompletedProcess:
        """標準入出力の符号化が ASCII の環境で、日本語を含む Stop の入力を送る。"""
        payload = dict(self.stop_payload(), last_assistant_message="文書を書き直した。")
        return self.run_hook(INSPECT_STOP, json.dumps(payload, ensure_ascii=False), env=self.ascii_env)

    @property
    def ascii_env(self) -> dict:
        return {**self.env, "PYTHONIOENCODING": "ascii"}

    def test_符号化が日本語を表せなくても重大カテゴリの残る完了をブロックする(self) -> None:
        self.record("doc.md", "NGWORD", env=self.ascii_env)
        proc = self.ascii_stop()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        proc.stdout.encode("ascii")
        decision = json.loads(proc.stdout)
        self.assertEqual(decision["decision"], "block")
        self.assertIn("forbidden_phrase", decision["reason"])
        self.assertIn("doc.md", decision["reason"])

    def test_符号化が日本語を表せなくてもブロックの上限の文をUTF8で書く(self) -> None:
        self.record("doc.md", "NGWORD", env=self.ascii_env)
        for _ in range(3):  # 既定の stop_max_blocks = 3
            self.assertEqual(self.decision(self.ascii_stop())["decision"], "block")
        proc = self.ascii_stop()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertIn("上限", proc.stderr)

    def test_重大カテゴリが残るあいだ完了をブロックする(self) -> None:
        self.record("doc.md", "NGWORD")
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        decision = self.decision(proc)
        self.assertEqual(decision["decision"], "block")
        self.assertIn("forbidden_phrase", decision["reason"])
        self.assertIn("doc.md", decision["reason"])
        self.assertIn("→ OK: 前置きを消して主張をそのまま書く", decision["reason"])

    def test_重大でない検出はブロックしない(self) -> None:
        self.record("doc.md", "INFOONLY")  # translationese info は blocking 宣言に無い
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_解消済みなら状態を消して完了を許可する(self) -> None:
        path = self.record("doc.md", "NGWORD")
        path.write_text(JAPANESE_TEXT, encoding="utf-8")  # 書き直して解消
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.stdout, "")
        self.assertEqual(list(self.state_dir.rglob("*.json")), [])

    def test_差し戻しの文は理由を記録すれば残せることと上限を示し示した回数だけ差し戻す(self) -> None:
        self.override(stop_max_blocks=2)
        path = self.write_doc("doc.md", "NGWORD")
        self.assertIn("完了を差し戻す(最大 2 回)", self.write_reason(path))
        for _ in range(2):
            reason = self.decision(self.run_hook(INSPECT_STOP, self.stop_payload()))["reason"]
            self.assertIn("理由を台帳に「残す(理由)」で記録する", reason)
            self.assertIn("この差し戻しは最大 2 回まで繰り返される", reason)
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.stdout, "", "示した回数だけ差し戻した後は完了を許可する")
        self.assertIn("上限(2 回)", proc.stderr)

    def test_ブロック回数の上限を超えたら完了を許可する(self) -> None:
        self.record("doc.md", "NGWORD")
        for _ in range(3):  # 既定の stop_max_blocks = 3
            decision = self.decision(self.run_hook(INSPECT_STOP, self.stop_payload()))
            self.assertEqual(decision["decision"], "block")
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.stdout, "")
        self.assertIn("上限", proc.stderr)

    def test_分担の通知だけでは完了をブロックしない(self) -> None:
        self.use_real_main_lint()
        path = self.write_body("doc.md", headings(11))
        self.decision(self.run_hook(INSPECT_WRITE, self.write_payload(path)))
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_状態が無ければ何もしない(self) -> None:
        proc = self.run_hook(INSPECT_STOP, self.stop_payload())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main()
