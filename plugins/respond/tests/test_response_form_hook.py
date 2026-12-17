"""Stop hook(`guard_response_form.py`)の単体テスト。

hookは `sys.exit` を呼ぶため、すべてサブプロセスで起動し、標準入力にUTF-8のバイト列を渡す。
検出する応答と検出しない応答を対で書く。
Python 3標準ライブラリのみを使用する。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import unittest

import helpers

GUARD = helpers.PLUGIN_ROOT / "hooks" / "guard_response_form.py"
RESPOND = helpers.PLUGIN_ROOT / "skills" / "respond" / "SKILL.md"
HEAD = "respond 3.1・3.2・3.5・3.6・3.8・3.9の検査:"
CLOSING = "追加の申し出"
ESTIMATE = "根拠の無い推定"
URL_SPACING = "空白か改行で区切られていない"
PREAMBLE = "前置き("
GREETING = "挨拶か感情の語"
PLAIN = "常体の文末"
HONORIFIC = "尊敬語と謙譲語を重ねた語"
KINDS = (CLOSING, ESTIMATE, URL_SPACING, PREAMBLE, GREETING, PLAIN, HONORIFIC)
FIX_TAIL = "直した文だけを返す"
NEXT_TAIL = "この応答を書き直さず、次の応答から従う"
BUILD_ITERATION = "DEV_SKILLS_BUILD_ITERATION"
# 出力の書き出しを失敗させ、hookの想定外の例外を起こす
BROKEN_DUMP = (
    "import json, runpy, sys\n"
    "def broken(*args, **kwargs):\n"
    "    raise RuntimeError('dump failed')\n"
    "json.dump = broken\n"
    "runpy.run_path(sys.argv[1], run_name='__main__')\n"
)
DETECTED = "テストを直しました。\n\nご不明な点があればお気軽にどうぞ。"


def stop_payload(message: object, active: bool = False) -> bytes:
    payload = {
        "session_id": "s1",
        "hook_event_name": "Stop",
        "stop_hook_active": active,
        "last_assistant_message": message,
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class GuardResponseFormTest(unittest.TestCase):
    def run_raw(
        self, stdin: bytes, env: dict[str, str] | None = None, launcher: tuple[str, ...] = ()
    ) -> subprocess.CompletedProcess:
        base = {k: v for k, v in os.environ.items() if k != BUILD_ITERATION}
        return subprocess.run(
            [sys.executable, *launcher, str(GUARD)],
            input=stdin,
            capture_output=True,
            env={**base, **(env or {})},
            timeout=30,
        )

    def run_message(
        self, message: object, active: bool = False, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        return self.run_raw(stop_payload(message, active), env)

    def context_of(self, proc: subprocess.CompletedProcess, message: object) -> str:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b"")
        self.assertTrue(proc.stdout.strip(), f"検出すべき応答を通した: {message!r}")
        proc.stdout.decode("ascii")
        out = json.loads(proc.stdout)
        self.assertEqual(set(out), {"hookSpecificOutput"}, "decision を含めない")
        self.assertEqual(set(out["hookSpecificOutput"]), {"hookEventName", "additionalContext"})
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "Stop")
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(context.startswith(HEAD), context)
        self.assertNotIn("\n", context)
        return context

    def assertDetected(self, message: str, kind: str, *words: str) -> str:
        """型kindだけを検出し、当たった語wordsを「」で書く。"""
        context = self.context_of(self.run_message(message), message)
        for k in KINDS:
            if k == kind:
                self.assertIn(k, context)
            else:
                self.assertNotIn(k, context, f"当たっていない型を書いた: {message!r}")
        for word in words:
            self.assertIn(f"「{word}」", context)
        return context

    def assertPassed(self, message: object, active: bool = False, env: dict[str, str] | None = None) -> None:
        self.assertPassedProc(self.run_message(message, active, env), message)

    def assertPassedProc(self, proc: subprocess.CompletedProcess, message: object = None) -> None:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, b"", f"検出しない応答で書いた: {message!r}")
        self.assertEqual(proc.stderr, b"")

    # 締めの申し出(続きで直せる)

    def test_最後の行の追加の申し出を検出する(self) -> None:
        for message, word in (
            ("テストを直しました。\n\n以上です。ほかに知りたいことがあれば、お気軽にお聞きください。", "以上です。ほかに知りたいことがあれば、お気軽にお聞きください。"),
            ("テストを直しました。ご不明点があれば聞いてください。", "テストを直しました。ご不明点があれば聞いてください。"),
            ("テストを直しました。\n何かあればいつでもお声がけください。", "何かあればいつでもお声がけください。"),
            ("テストを直しました。\n他に直したい箇所があれば教えてください。", "他に直したい箇所があれば教えてください。"),
            ("テストを直しました。\n何かあればどうぞ。\n```\nnpm test\n```", "何かあればどうぞ。"),
        ):
            with self.subTest(message=message):
                context = self.assertDetected(message, CLOSING, word)
                self.assertIn(FIX_TAIL, context)
                self.assertNotIn(NEXT_TAIL, context)

    def test_最後の行でない申し出と引用と問いの申し出を検出しない(self) -> None:
        for message in (
            "ご不明な点があればと書いた下書きを直しました。\n\nテストは通りました。",
            "返信の文面は「ご不明な点があればお気軽にどうぞ」で終えました。",
            "> ご不明な点があればお気軽にどうぞ。",
            "この内容でいかがでしょうか。",
            "例を示します。\n```\nご不明な点があればお気軽にどうぞ。\n```",
            "次: 他の案があれば教える、の代わりに CSV の文字コードを選んでください。",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    # 根拠の無い推定(続きで直せる)

    def test_根拠の無い推定を検出する(self) -> None:
        for message, word in (
            ("原因はキャッシュの期限切れと推定します。", "原因はキャッシュの期限切れと推定します。"),
            ("原因はキャッシュと推定します。\n\nログを確認しました。", "原因はキャッシュと推定します。"),
        ):
            with self.subTest(message=message):
                self.assertDetected(message, ESTIMATE, word)

    def test_根拠のある推定と推測を検出しない(self) -> None:
        for message in (
            "原因はキャッシュの期限切れと推定します(根拠: `app.log` の14:02に期限切れの警告が3件)。",
            "原因はキャッシュの期限切れと推定します。根拠は `app.log` の警告です。",
            "原因はキャッシュの期限切れと推定します。\n根拠: `app.log` の警告が3件です。",
            "原因はキャッシュの期限切れと推測します。",
            "書き方は「〜と推定します」です。",
            "`推定します` の語を探します。",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    # URLの区切り(続きで直せる)

    def test_日本語に付いたURLを検出する(self) -> None:
        for message, word in (
            ("PRはhttps://example.com/pull/40です。", "はhttps://example.com/pull/40です。"),
            ("PRはhttps://example.com/pull/40 です。", "はhttps://example.com/pull/40"),
            ("PR を作りました: https://example.com/pull/40を開いてください。", "https://example.com/pull/40を開いてください。"),
            ("PR を作りました(https://example.com/pull/40)。", "(https://example.com/pull/40)。"),
            ("資料は https://example.com/a。", "https://example.com/a。"),
        ):
            with self.subTest(message=message):
                self.assertDetected(message, URL_SPACING, word)

    def test_空白と改行で区切ったURLとリンクの記法を検出しない(self) -> None:
        for message in (
            "PR を作りました。\nhttps://github.com/mosidas/claude-plugins/pull/40",
            "PR を作りました: https://github.com/mosidas/claude-plugins/pull/40 を開いてください。",
            "[PR #40](https://github.com/mosidas/claude-plugins/pull/40)を開いてください。",
            "<https://github.com/mosidas/claude-plugins/pull/40>を開いてください。",
            "設定の例は `url=https://example.com/a。` です。",
            "PR を作りました(https://github.com/mosidas/claude-plugins/pull/40 )。",
            "返信は「https://example.com/aを見て」です。",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    # 前置き(次の応答から)

    def test_最初の行の前置きを検出する(self) -> None:
        for message, word in (
            ("まず考えてみましょう。認証まわりにはいくつかの要素が絡んでいます。", "まず考え"),
            ("了解しました。テストを直しました。", "了解"),
            ("\n承知しました。\nテストを直しました。", "承知"),
            ("わかりました。テストを直しました。", "わかりました"),
            ("かしこまりました。テストを直しました。", "かしこまりました"),
        ):
            with self.subTest(message=message):
                context = self.assertDetected(message, PREAMBLE, word)
                self.assertIn(NEXT_TAIL, context)
                self.assertNotIn(FIX_TAIL, context)

    def test_最初の行でない語と答えの書き出しを検出しない(self) -> None:
        for message in (
            "テストを直しました。\n了解した点は表に書きました。",
            "はい。CSV の文字コードは UTF-8 です。",
            "確認しました。テストは通りました。",
            "`了解` の語を探します。",
            "「承知しました」と返信しました。",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    # 挨拶と感情の語(次の応答から)

    def test_挨拶と感情の語を検出する(self) -> None:
        for message, word in (
            ("こんにちは。テストを直しました。", "こんにちは"),
            ("お疲れさまです。テストを直しました。", "お疲れさまです"),
            ("おっと、テストが失敗しています。", "おっと"),
            ("テストを直しました。\n途中でおっと思う箇所がありました。", "おっと"),
        ):
            with self.subTest(message=message):
                self.assertDetected(message, GREETING, word)

    def test_下書きと引用の挨拶を検出しない(self) -> None:
        for message in (
            "返信の下書きを書きました。\n\n> お疲れさまです。資料を送ります。",
            "返信の下書きは次のとおりです。\n```\nお疲れさまです。資料を送ります。\n```",
            "返信の書き出しは「お疲れさまです」にしました。",
            "テストを直しました。お疲れさまですの語は消しました。",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    # 常体の文末(次の応答から)

    def test_地の文の常体の文末を検出する(self) -> None:
        for message, word in (
            ("テストを直した。原因はヘッダーの欠落だった。", "テストを直した。"),
            ("テストを直しました。原因はヘッダーの欠落である。", "原因はヘッダーの欠落である。"),
            ("手順は 3 つある。", "手順は 3 つある。"),
            ("差は無い。", "差は無い。"),
            ("返信は「了解」と書いた。", "返信は「了解」と書いた。"),
        ):
            with self.subTest(message=message):
                self.assertDetected(message, PLAIN, word)

    def test_敬体と箇条と表と引用と応答詞を検出しない(self) -> None:
        for message in (
            "テストを直しました。原因はヘッダーの欠落でした。",
            "テストを直しましたか。次に README を読みましょう。",
            "推奨: はい。Excel で開いたときに文字化けしないためです。",
            "はい。",
            "- テストを直した。\n- 原因はヘッダーの欠落。",
            "1. src/auth.ts を開く。\n2. 置き換える。",
            "| 項目 | 結果 |\n| :-- | :-- |\n| テスト | 直した。 |",
            "> テストを直した。",
            "コミットメッセージは次のとおりです。\n```\nテストを直した。\n```",
            "テストを直しました(原因はヘッダーの欠落だった。)。",
            "返信は「テストを直した。」です。",
            "原因: ヘッダーの欠落",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    def test_コードの後の常体の文末を検出する(self) -> None:
        self.assertDetected("テストを直しました。`npm test` を実行する。", PLAIN, "`npm test` を実行する。")

    # 二重敬語(次の応答から)

    def test_二重敬語を検出する(self) -> None:
        for message, word in (
            ("テストを直させていただきました。", "させていただ"),
            ("おっしゃられた点を直しました。", "おっしゃられ"),
        ):
            with self.subTest(message=message):
                self.assertDetected(message, HONORIFIC, word)

    def test_引用とコードの二重敬語を検出しない(self) -> None:
        for message in (
            "メールの下書きの「確認させていただきます」を「確認します」に直しました。",
            "`させていただ` の語を探します。",
            "おっしゃった点を直しました。",
        ):
            with self.subTest(message=message):
                self.assertPassed(message)

    # 型の組み合わせ

    def test_直せる型と次の応答からの型を両方書く(self) -> None:
        message = "了解しました。原因はキャッシュと推定します。"
        context = self.context_of(self.run_message(message), message)
        for kind in (PREAMBLE, ESTIMATE):
            self.assertIn(kind, context)
        self.assertIn(FIX_TAIL, context)
        self.assertIn(NEXT_TAIL, context)

    # 実物のrespondの例

    def test_respondの良い例を検出しない(self) -> None:
        text = RESPOND.read_text(encoding="utf-8")
        examples = re.findall(r"^良い例: 「(.*)」$", text, re.M)
        blocks = re.findall(r"良い例:\n```\n(.*?)\n```", text, re.S)
        self.assertGreaterEqual(len(examples), 4, "地の文の良い例を読んだ")
        self.assertGreaterEqual(len(blocks), 5, "フェンスの良い例を読んだ")
        for example in examples + blocks:
            with self.subTest(example=example[:20]):
                self.assertPassed(example)

    def test_respondの悪い例のうち形で決まるものを検出する(self) -> None:
        text = RESPOND.read_text(encoding="utf-8")
        bad = dict((e[:6], e) for e in re.findall(r"^悪い例: 「(.*)」$", text, re.M))
        for head, kind in (("まず考えてみ", PREAMBLE), ("おっと、テス", GREETING), ("以上です。ほ", CLOSING), ("テストを直し", PLAIN)):
            with self.subTest(head=head):
                self.assertIn(head, bad, "悪い例を読んだ")
                self.assertDetected(bad[head], kind)

    # 回数と環境

    def test_stop_hook_activeなら書かない(self) -> None:
        self.assertDetected(DETECTED, CLOSING)
        self.assertPassed(DETECTED, active=True)

    def test_反復の環境変数が1なら書かない(self) -> None:
        self.assertPassed(DETECTED, env={BUILD_ITERATION: "1"})
        for value in ("0", "", "true"):
            with self.subTest(value=value):
                self.context_of(self.run_message(DETECTED, env={BUILD_ITERATION: value}), DETECTED)

    # 出力の契約

    def test_符号化が日本語を表せなくてもASCIIのJSONを書く(self) -> None:
        proc = self.run_raw(stop_payload(DETECTED), env={"PYTHONIOENCODING": "ascii"})
        self.assertIn("「ご不明な点があればお気軽にどうぞ。」", self.context_of(proc, DETECTED))

    def test_当たった語は型ごとに3件まで(self) -> None:
        message = "".join(f"手順{n}を直した。" for n in range(1, 201))
        context = self.context_of(self.run_message(message), message)
        self.assertIn("「手順1を直した。」", context)
        self.assertIn("「手順3を直した。」", context)
        self.assertNotIn("手順4を", context)
        self.assertLess(len(context), 2000)

    def test_当たった語は40字で切る(self) -> None:
        context = self.assertDetected("あ" * 10000 + "を直した。", PLAIN, "…" + "あ" * 35 + "を直した。")
        self.assertLess(len(context), 2000)
        context = self.assertDetected("テストを直しました。\nご不明な点があれば" + "あ" * 10000, CLOSING, "ご不明な点があれば" + "あ" * 31 + "…")
        self.assertLess(len(context), 2000)

    # 境界

    def test_読めない入力は書かない(self) -> None:
        for stdin in (b"{not json", b"\xff\xfe{}", b"[]", b'"text"'):
            with self.subTest(stdin=stdin):
                self.assertPassedProc(self.run_raw(stdin))

    def test_応答が文字列でなければ書かない(self) -> None:
        for message in (None, 3, ""):
            with self.subTest(message=message):
                self.assertPassed(message)
        payload = json.dumps({"hook_event_name": "Stop", "stop_hook_active": False}).encode("utf-8")
        self.assertPassedProc(self.run_raw(payload))

    def test_1MBの応答を5秒以内に通す(self) -> None:
        paragraph = ("本文に `code` と https://example.com/a と「引用」を書きます。推定します。" * 4 + "\n") * 10
        for message in (
            paragraph * 600,
            "あ" * 400_000,
            "。" * 1_100_000,
            "「" * 400_000,
            "(" * 1_100_000,
            "https://" + "a" * 1_100_000,
            "あhttps://a " * 100_000,
            "推定します" * 80_000,
            "させていただ" * 70_000,
            "](" * 600_000,
            "<https://" * 150_000,
            "| a " * 300_000,
        ):
            with self.subTest(head=message[:20]):
                self.assertGreater(len(message.encode("utf-8")), 1_000_000)
                start = time.monotonic()
                proc = self.run_message(message)
                self.assertLess(time.monotonic() - start, 5.0)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stderr, b"")

    # 内部エラー

    def test_内部エラーは型名だけを1行書いてexit1(self) -> None:
        proc = self.run_raw(stop_payload(DETECTED), launcher=("-c", BROKEN_DUMP))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, b"")
        err = proc.stderr.decode("utf-8")
        self.assertEqual(err.splitlines(), ["guard_response_form: 内部エラー RuntimeError"])


if __name__ == "__main__":
    unittest.main()
