"""語のカタログ(forbidden_phrases.json)の整合と、lint.py の語の照合のテスト。

カタログはデータであり、破損・重複・包含(同じ箇所の二重検出の原因)を機械の検査で塞ぐ。
Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import helpers

SCRIPTS = helpers.PLUGIN_ROOT / "skills" / "write" / "scripts"
CATALOG_PATH = SCRIPTS / "forbidden_phrases.json"

sys.path.insert(0, str(SCRIPTS))

import lint  # noqa: E402

# カタログから外した語。誤って戻さないために検査する
REMOVED = {
    "アップデートする", "フィックスする", "チェックする", "デリートする", "アサインする",
    "血の通った", "泥臭い", "静かに", "黙って",
    "大幅に", "劇的に", "飛躍的に", "格段に", "著しく", "圧倒的に", "桁違い", "段違い",
    "にある。", "にあります。", "見立てです", "レベルの",
    "必要に応じて", "適切な", "適切に",
}


def hits(text: str) -> list[tuple[str, str]]:
    return [(f.category, f.ng) for f in lint.find_phrases(text)]


class CatalogShapeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        cls.phrases = cls.catalog["phrases"]

    def test_型は3つでloanwordを含まない(self) -> None:
        self.assertEqual(set(self.catalog["types"]), {"imprecise", "colloquial", "pseudo_concrete"})

    def test_全エントリが語と型と文字列の言い換えの例だけを持つ(self) -> None:
        allowed = {"ng", "forms", "pattern", "context", "exclude", "exclude_before", "type", "ok"}
        for entry in self.phrases:
            with self.subTest(ng=entry.get("ng")):
                self.assertLessEqual(set(entry), allowed)
                self.assertIsInstance(entry["ng"], str)
                self.assertTrue(entry["ng"])
                self.assertIn(entry["type"], self.catalog["types"])
                self.assertIsInstance(entry["ok"], str)
                self.assertTrue(entry["ok"])

    def test_語が重複せず削除した語が無い(self) -> None:
        ngs = [p["ng"] for p in self.phrases]
        self.assertEqual(len(ngs), len(set(ngs)))
        self.assertEqual(set(ngs) & REMOVED, set())
        self.assertEqual(len(ngs), 81)

    def test_照合する文字列が他の照合する文字列を包含しない(self) -> None:
        """活用形と、する で終わる語から作る形も含める。包含は同じ箇所の二重検出を生む。"""
        variants = [v for p in lint.CATALOG for v in p.variants]
        self.assertEqual(len(variants), len(set(variants)))
        self.assertEqual([(a, b) for a in variants for b in variants if a != b and a in b], [])

    def test_patternの語はformsを持たず正規表現が読める(self) -> None:
        for p in self.phrases:
            if "pattern" not in p:
                continue
            with self.subTest(ng=p["ng"]):
                self.assertNotIn("forms", p)
                for key in ("pattern", "context", "exclude", "exclude_before"):
                    if key in p:
                        re.compile(p[key])


class CatalogLoadTest(unittest.TestCase):
    def load(self, phrases: list[dict]) -> list:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            path.write_text(json.dumps({"types": {"imprecise": ""}, "phrases": phrases}), encoding="utf-8")
            return lint.load_catalog(path)

    def test_するで終わる語は語幹の活用形も照合する(self) -> None:
        (phrase,) = self.load([{"ng": "仮掘りする", "forms": ["仮掘りの"], "type": "imprecise", "ok": "例"}])
        self.assertEqual(set(phrase.variants), {"仮掘りする", "仮掘りの", "仮掘りし", "仮掘りさ", "仮掘りすれ", "仮掘りせ"})

    def test_patternとformsの併記と読めない正規表現と型の誤りは読み込みで落ちる(self) -> None:
        for entry in (
            {"ng": "仮", "pattern": "仮", "forms": ["仮に"], "type": "imprecise", "ok": "例"},
            {"ng": "仮", "pattern": "(", "type": "imprecise", "ok": "例"},
            {"ng": "仮", "type": "loanword", "ok": "例"},
            {"ng": "仮", "type": "imprecise", "ok": ["例"]},
        ):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.load([entry])


class PhraseMatchTest(unittest.TestCase):
    def test_活用形で検出し辞書形と言い換えの例を出す(self) -> None:
        for text, ng in (
            ("原因を深掘りします。", "深掘りする"),
            ("原因を深掘りした。", "深掘りする"),
            ("暗黙の前提を言語化しない。", "言語化する"),
            ("限界を探求せずに終える。", "を探求する"),
            ("可能性を探求します。", "を探求する"),
            ("原因を掘り下げます。", "掘り下げる"),
            ("仕様に落とし込みます。", "落とし込む"),
            ("末尾に動詞を置きます。", "置く"),
            ("設定から落ちます。", "落ちる"),
            ("形を整えます。", "整える"),
            ("行が消えます。", "消える"),
            ("条件を落とします。", "落とす"),
            ("値を採ります。", "採る"),
            ("鍵を解きます。", "を解く"),
            ("サーバーが死にます。", "が死ぬ"),
        ):
            with self.subTest(text=text):
                self.assertEqual(hits(text), [] if ng is None else [("phrase", ng)])

    def test_出力の言い換えの例はカタログのok(self) -> None:
        (finding,) = lint.find_phrases("原因を深掘りします。")
        entry = next(p for p in json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["phrases"] if p["ng"] == "深掘りする")
        self.assertEqual(finding.ok, entry["ok"])

    def test_サ変でない語の否定形は足さない(self) -> None:
        """否定形は利用者の文書の規則の文(「ファイルを置かない」)に多く、clean 側の密度を上げるため。"""
        for text in ("ファイルを置かない。", "層を足さない。", "条件を落とさない。"):
            with self.subTest(text=text):
                self.assertEqual(hits(text), [])

    def test_活用形が別の語の一部に当たらない(self) -> None:
        for text in (
            "設定を置き換える。",
            "気持ちが落ち着く。",
            "開発に欠かせない。",
            "温度感知センサーで計測する。",
            "死活監視を設定する。",
            "チームが育成計画を立てる。",
            "ノズルが液体を吐出する。",
        ):
            with self.subTest(text=text):
                self.assertEqual(hits(text), [])

    def test_語の一部への一致を出さない(self) -> None:
        self.assertEqual(hits("発熱量を測る。"), [])
        self.assertEqual(hits("チームの熱量が高い。"), [("phrase", "熱量")])

    def test_削除した語を検出しない(self) -> None:
        for text in ("設定をチェックする。", "処理が大幅に速くなった。", "手順は docs/a.md にある。", "検証に失敗した行を静かに捨てる。", "必要に応じて設定を変える。"):
            with self.subTest(text=text):
                self.assertEqual(hits(text), [])

    def test_1行の同じ語をすべて数える(self) -> None:
        self.assertEqual(len(lint.find_phrases("項目を足し、さらに項目を足した。")), 2)


# yomiyasu 由来の pattern の語の例文。上流 yomiyasu c49d5f1 の tests/ の同じ規則の例文を含む。
YOMIYASU_PATTERN_DETECTS = [
    ("背景実行", "ジョブを背景で実行する。"),
    ("背景実行", "テストは背景実行にして、終わったらログを確かめます。"),
    ("背景実行", "ビルドを背景で走らせて、そのあいだに設定を見直します。"),
    ("背景実行", "背景ジョブの数を、夜だけ減らします。"),
    ("背景実行", "背景タスクが終わるまで、画面を閉じないでください。"),
    ("基準線", "性能の基準線を取る。"),
    ("基準線", "前回の計測を基準線にして、処理時間の増減を比べます。"),
    ("基準線", "前回のベンチマークを基準線にします。"),
    ("時間窓", "直近 5 分の時間窓で集計する。"),
    ("時間窓", "直近10分の時間窓で、エラーの件数を数えます。"),
    ("根因", "障害の根因を調べる。"),
    ("根因", "障害の根因は、設定ファイルを読む順番でした。"),
    ("生成器", "乱数の生成器を差し替える。"),
    ("生成器", "設定の生成器を直したので、出力の YAML も作り直します。"),
    ("見張り", "CI の見張りが失敗を知らせる。"),
    ("見張り", "CI の見張りが、失敗したジョブを Slack に知らせます。"),
    ("見張り", "見張りのプロセスは、5分ごとに起きます。"),
    ("台本", "移行の台本を実行する。"),
    ("台本", "移行の台本を実行する前に、手元の環境で一度流します。"),
    ("台本", "台本を実行すると、古い表が消えます。"),
    ("版", "今回の版では不具合を直した。"),
    ("版", "直した版を、明日の朝に配ります。"),
    ("版", "同じ版のスクリプトを同じフォルダに置いてください。"),
    ("版", "版ごとに、変更点を一覧にまとめています。"),
    ("版", "版の文字列は、package.json から読みます。"),
    ("版", "次の版（3.1）で、古い設定を外します。"),
    ("版", "Python の版によって、結果が変わります。"),
    ("版", "この版のスクリプトは 3 本ある。"),
    ("頭", "一覧の頭を見る。"),
    ("頭", "頭の 3 行を読む。"),
    ("頭", "頭の3行を読む。"),
    ("頭", "出力の頭の2行だけを見ます。"),
    ("頭", "PR の頭から ZIP を作って確かめます。"),
    ("頭", "ログの頭に、日付を付けます。"),
    ("印", "lint の印を見る。"),
    ("印", "lint は、この文に印をつけます。"),
    ("印", "検証に通らなかった行には印をつけて、ログに残します。"),
    ("印", "diff の印が消えた文を見直します。"),
    ("題", "PR の題を短くする。"),
    ("題", "PR の題には、変更した画面の名前を書いてください。"),
    ("題", "コミットの題は、50字以内にしてください。"),
    ("潜む", "設定に潜むリスクを洗い出す。"),
    ("潜む", "この設計は、運用時にリスクが潜む構造です。"),
    ("潜む", "この手順には、更新のたびに問題が潜んでいます。"),
    ("潜む", "Facebookに潜む各種のリスクをまとめた。"),
    ("が招く", "油断が招く失敗がある。"),
    ("が招く", "放置すると、深刻な事態が招く危機に直面します。"),
    ("が招く", "社会が招く結果を考えます。"),
    ("欠かせない存在", "今や開発に欠かせない存在だ。"),
    ("欠かせない存在", "クラウドは欠かせない存在となっています。"),
    ("という挙動を排除", "二重送信という挙動を防止する。"),
    ("という挙動を排除", "過去の記憶の改ざんという挙動を排除する。"),
    ("多岐にわたる", "対象は多岐にわたる。"),
    ("多岐にわたる", "確かめる項目は多岐に渡り、一日では終わりません。"),
    ("多岐にわたる", "相談の内容は多岐にわたっていました。"),
    ("多岐にわたる", "- 取り組むべき課題は多岐にわたります。"),
    ("が求められている", "迅速な対応が求められている。"),
    ("が求められている", "窓口には、早い返事が求められており、人を増やします。"),
    ("が求められている", "新しい窓口には、短い待ち時間が求められていた。"),
    ("前提が崩れる", "前提が崩れる。"),
    ("前提が崩れる", "移行で基盤も崩れた。"),
    ("前提が崩れる", "新しい料金表では、この前提が崩れています。"),
    ("前提が崩れる", "古い基盤が崩れつつあります。"),
    # yomiyasu 3979c75 の tests/test_calque_stage_gate.py の型4の段と門
    ("段", "段B の学習が終わったら、段C に進みます。"),
    ("段", "段1 の終わりの条件を、測る前に書きます。"),
    ("段", "パイプラインの第2段で、前処理の結果を確かめます。"),
    ("段", "パイプラインの第 2 段で、前処理の結果を確かめる。"),
    ("段", "refine 段の出力を、次のジョブに渡します。"),
    ("段", "各段の前処理は、別のスクリプトで動かします。"),
    ("段", "次の段で、学習済みのモデルを読み込みます。"),
    ("門", "レビューの門を通らないと、PR はマージできません。"),
    ("門", "CI の門で、lint の結果を確かめます。"),
    ("門", "PR門を通った変更だけ、マージします。"),
]
YOMIYASU_PATTERN_KEEPS = [
    "背景と目的を書く。",
    "写真の背景で、子どもたちが遊んでいます。",
    "背景で回る観覧車がきれいでした。",
    "背景処理の画像を、ファイルに保存します。",
    "地図の基準線を引く。",
    "前回の計測を基準線にします。",
    "グラフの基準線を、データに合わせて引き直しました。",
    "打ち上げの時間窓が開く。",
    "この10分の時間窓を使います。",
    "発症から4.5時間という時間窓があります。",
    "障害の真根因を調べる。",
    "コード生成器を使う。",
    "オゾン生成器を部屋に置きました。",
    "見張りに立つ。",
    "門の見張りが知らせます。",
    "警備会社の見張りが、防犯カメラの画面を確かめます。",
    "舞台の台本を読む。",
    "撮影は台本に沿って、カメラを回します。",
    "台本を実行委員会へ渡します。",
    "第 2 版で直した。",
    "第 2 版で直した問題は、次の版で再発した。",
    "書籍の版を重ねた。",
    "日本語吹き替え版を、来月から配信します。",
    "同じ版の写真集を、二冊持っている。",
    "Mac 版と Windows 版の違いを書きます。",
    "頭が痛い。",
    "曲の頭から、もう一度弾いてください。",
    "列の頭に並んでいた人が、最初に入場した。",
    "目印を付ける。",
    "地図の印を見る。",
    "右上の×印をクリックすると閉じます。",
    "書類の右下に印を押してから、出力した控えを渡す。",
    "PR の題名を決める。",
    "作文の題を考える。",
    "自己PRの題は、学生時代に力を入れたことにしました。",
    "草むらに潜む動物を調べる。",
    "物陰に潜む危険な動物に気をつけてください。",
    "社長が招く客を出迎える。",
    "誤解を招く表現を避ける。",
    "県が招く講師による研修会を開きます。",
    "開発に欠かせない存在だ。",
    "今や誰もがスマホを持っています。",
    "二重送信を防止する。",
    "外れた値を渡すと、エラーという挙動になります。",
    "分岐が多岐になる。",
    "課題は多岐です。",
    "対応が求められる。",
    "対応を求められている。",
    "担当者は、上司から早い返事を求められています。",
    "地盤が崩れる。",
    "午後から天気が崩れます。",
    "前提の理解がずれていると、全体の設計が崩れやすくなります。",
    "「今回の版では」と書く。",
    "「油断が招く失敗」と書く。",
    "『前提が崩れる』と書く。",
    "この段落では、学習の手順を説明します。",
    "前処理の手段を、二つ比べます。",
    "2 段の LSTM で学習します。",
    "棚の 2 段目に、ビルドの手順書を置いた。",
    "ロケットの第2段が切り離されました。",
    "後段の処理で、ビルドの結果を使います。",
    "その段はレビューのあとでご相談します。",
    "囲碁の段3から、学習を始めました。",
    "学習塾の段の上に本を置き、次の段に辞書を並べた。",
    "段 1 のビルドが終わってから、段 2 に進む。",
    "お寺の門をくぐりました。",
    "関門海峡を渡る前に、マージを済ませた。",
    "コミットメントを示すため、彼は寺の門を叩いた。",
    "東京ドームのA門から入り、テストの会場へ向かった。",
    "「レビューの門」と書く。",
    # 検査・処理の流れの語が同じ文にあっても、字義どおりの門と段は出さない
    "お寺の門の前で、テストの集合写真を撮った。",
    "城の門を出てから、レビューの資料を読んだ。",
    "お寺の門をくぐってから、テスト会場へ向かいます。",
    "棚の第2段に、ビルドの手順書を置いた。",
    "階段の段で、検査の結果を待った。",
]




class PatternPhraseTest(unittest.TestCase):
    """pattern の語は、上流と同じ条件で 1 文に 1 件だけ検出し、字義どおりの用法と「」の中は検出しない。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.pattern_ngs = {p.ng for p in lint.CATALOG if p.pattern is not None}

    def pattern_hits(self, text: str) -> list[str]:
        return [ng for _, ng in hits(text) if ng in self.pattern_ngs]

    def test_例文で語ごとに1件を検出する(self) -> None:
        for ng, sentence in YOMIYASU_PATTERN_DETECTS:
            with self.subTest(sentence=sentence):
                self.assertEqual(self.pattern_hits(sentence), [ng])

    def test_字義どおりの用法とカギ括弧の中は検出しない(self) -> None:
        for sentence in YOMIYASU_PATTERN_KEEPS:
            with self.subTest(sentence=sentence):
                self.assertEqual(self.pattern_hits(sentence), [])

    def test_patternの語はどれも検出の例文を持つ(self) -> None:
        self.assertEqual(self.pattern_ngs, {ng for ng, _ in YOMIYASU_PATTERN_DETECTS})
        self.assertEqual(len(self.pattern_ngs), 20)

    def test_1文に1件で1行の2文は2件(self) -> None:
        self.assertEqual(self.pattern_hits("障害の根因と根因を特定する。"), ["根因"])
        self.assertEqual(self.pattern_hits("障害の根因を特定する。原因の根因も特定する。"), ["根因", "根因"])

    def test_位置と抜粋は原文の行から取る(self) -> None:
        (finding,) = lint.find_phrases("前置きの文を長めに書く。次の `x` で障害の根因を見る。")
        self.assertEqual((finding.line, finding.column), (1, 24))
        self.assertEqual(finding.excerpt, "の `x` で障害の根因を見る。")


if __name__ == "__main__":
    unittest.main()
