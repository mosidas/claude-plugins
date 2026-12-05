---
name: write
description: 日本語の開発ドキュメント・技術文書(README、仕様書・規約、手順書・マニュアル、調査・分析・評価レポート、議事録、リサーチメモ・企画書、スライド構成、技術書の章・記事・解説文)の作成規範の入口。これらの文書を書く・推敲・リライトするとき、文書の brief・骨組みの合意をするとき、アウトラインの設計や構成の点検・再編をするとき、「AIっぽい」「機械翻訳っぽい」「不自然」といった指摘への修正、「読みにくい」「一文が長い」「何が言いたいか分からない」といった読みやすさの改善に使う。場面ごとに読む資料・文書の原則の索引・種類ごとの手順の名前を持つ。
---

# 日本語の文書を書く

本スキルは、日本語の文書の依頼を受ける入口である。場面に合う資料と、判断に使う原則の葉だけを読んでから書く。パスは本ファイルのディレクトリからの相対パスである。

## 1. 守ること

- 返答では、判断を左右した原則を名指し、その原則で変えた選択を書く。名指すのは、このセッションで葉の SKILL.md を読んだ原則だけである。
- 規則は `references/rules.md` の番号で引く(「規則 702」)。番号は固定の ID である。
- 新しく文書を書くときは、次の順に進める。本文から書き始めると、同じ欠陥がすべての節に複製され、依頼者は節の数だけ同じ指摘を繰り返す。
  1. brief を既定値で埋めて依頼者に見せる(`references/process.md` 2.)。
  2. 骨組みを依頼者と合意し、疑問の一覧を同じ往復で出す(`references/process.md` 3.・4.)。同じ型の節を 5 つ以上書く文書では、代表の 1 節を先に仕上げて依頼者に見せ、確認を取ってから残りの節を書く。
  3. 本文を書いて検査する(`references/process.md` 5. と `references/checks.md`)。
  4. 他者向けの文書は、依頼者に見せる前に、別のエージェントによる推敲を通す(規則 917〜926)。
  5. 推敲を反映した他者向けの文書は、依頼者に見せる前に読み手で試す(規則 932〜934)。
- 既存の文書の推敲とリライトでは、対象の粒度に合う規則だけを当てる。一文の修正に構成の規則までは当てない。

## 2. 場面ごとに読むもの

| 場面 | 読むもの |
| :-- | :-- |
| 書き始める前に、読み手と brief を決める | `references/readers.md`、`references/process.md` 1.・2. |
| brief で種類を決めた | `references/types/README.md` の表で種類のファイルを引く。README の雛形は `references/templates/readme.md` |
| 骨組みを作る | `references/process.md` 3.・4.、規則 701〜722 |
| 本文を書く・直す | `references/rules.md` の規則 101〜813、`references/process.md` 5. |
| Markdown・HTML・スライドの形式を決める | `references/format/markdown.md`・`references/format/html.md`・`references/format/slide.md` |
| 書いた後に点検する | `references/checks.md`、規則 901〜916 |
| 推敲役に渡す・修正案を仕分ける | 規則 917〜931、`references/process.md` 6. |
| 指摘を受けた後 | `references/process.md` 7. |

## 3. 原則

原則を当てるときは、葉の SKILL.md を読む。葉は `../principle-<名前>/SKILL.md` にあり、説明文では起動しない。各項目は、いつ当てるかを書く。

- **読み手を先に決める**(`principle-decide-the-reader`): 書き始める前と、依頼の読み手が分からないとき。
- **1 文書 1 種類**(`principle-one-type-per-document`): 種類を決めるときと、別の種類の内容を同じ文書に加えようとするとき。
- **骨組みを先に合意する**(`principle-agree-on-the-outline`): 本文を書く前、表の中身を埋める前、同じ型を展開する前。
- **結論から書く**(`principle-lead-with-the-conclusion`): 冒頭と各節の書き出しを書くとき。
- **根拠の範囲で書く**(`principle-stay-within-the-evidence`): 事実・数字・固有名詞を書くときと、リライトで原文に無い情報を加えようとするとき。
- **1 つの事実に 1 つの置き場**(`principle-one-place-per-fact`): 同じ内容を 2 か所に書きそうなとき。
- **意味を保って直す**(`principle-preserve-meaning-when-revising`): 推敲・リライトで文を書き換えるとき。
- **書き手と別の目で読む**(`principle-review-with-fresh-eyes`): 他者向けの文書を依頼者に見せる前と、指摘を反映した後。
- **読み手で試す**(`principle-test-with-the-reader`): 他者向けの文書の推敲を反映した後、依頼者に見せる前。

## 4. playbook の名前

文書の種類ごとの手順(playbook)は次の名前で引く。いまは種類のファイルと形式ごとのスキルが中身を持つ。

- 手順書: `references/types/procedure.md`
- 仕様書と規約: `references/types/spec.md`
- 議事録: `references/types/minutes.md`
- 調査レポート: `references/types/report.md`
- 技術記事: `references/types/article.md`
- 企画書と PRD: `references/types/proposal.md`
- README: `references/types/repo-readme.md`
- スライド: `../write-slide/SKILL.md`
- 短いメッセージ: `../write-message/SKILL.md`
- HTML の説明資料: `../write-page/SKILL.md`
- 図: `../draw-diagram/SKILL.md`
