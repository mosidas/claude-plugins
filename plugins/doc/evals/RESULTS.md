# evals の結果

`claude plugin eval` と slop の検出器の評価(`slop/score.py`)の実行結果を、新しい回を上にして 1 回ずつ記録する。ケースの内容と表の読み方は README の「7. 評価」で説明する。

## 2026-12-09: doc 4.0.0 の lint(score.py)

- 対象: doc 4.0.0 の `lint.py`(`doc-lint`、標準ライブラリだけで `python3` で実行)
- コーパス: 2026-12-08 の比較と同じ slop 側 20 本と clean 側 11 本
- `space` の検出は両側から外した(`--exclude-category space`)。`space` は slop 側 680 件・clean 側 655 件で、両側に同じくらい出るため、slop との区別に使えない
- 適合率: 37 件のうち 27 件は 2026-12-08 の判定を流用し、新しく出た「置きます」2 件は同じ基準で Sonnet のエージェント 1 体が検出器と出どころを伏せて判定した。「確かめる」の 8 件は、利用者が「確認する」に書き直す語として登録したので、書き直すべき表現として数えた

| 値 | doc 4.0.0 | doc 3.5.3(2026-12-08) |
| :-- | --: | --: |
| slop 側の 1,000 文字あたりの検出数 | 0.65 | 1.41 |
| clean 側の 1,000 文字あたりの検出数 | 1.38 | 0.95 |
| 適合率 | 0.76(28/37) | 0.44(22/50) |
| 1 ファイルの実行時間の中央値(秒) | 0.057 | 0.115 |

### 読み方

- slop 側の密度が下がったのは、文の長さの統計と書式の検出器を削除したためである。2026-12-08 の判定で、これらの検出は 18 件のうち 2 件しか書き直すべき表現でなかった。
- clean 側の 19 件は「版」10 件・「確かめる」7 件・「を入れる」2 件で、うち 18 件が書き直すべき表現だった。clean 側の密度が 3.5.3 より高いのは「確かめる」の 7 件のためで、clean 側の文書は利用者が受け入れた後にこの語を書き直す対象にしたので、誤検出ではない。
- 何を指すか決まらない語(`必要に応じて`・`適切な`・`適切に`)の検出も試したが、slop 側の 4 件のうち書き直すべき表現は 1 件だったので、カタログに入れていない。

## 2026-12-08: slop の検出器の比較(score.py)

- 対象: doc 3.5.3 の `lint.py`(`doc-lint`)と、textlint 16.1.4 と textlint-rule-preset-ai-writing 1.1.0(`textlint-ai`)
- slop 側: `slop/corpus/slop/` の 20 本(Claude Code 2.1.339 の既定のモデルと Codex CLI の既定のモデル gpt-6-astra が 10 本ずつ)。本文 27,745 文字
- clean 側: 利用者が受け入れた非公開の文書 11 本。本文 13,726 文字
- 実行時間: 測らない暖機の実行を 1 回した後、各ファイルを 5 回ずつ実行した 155 回の値。`uv run` と `npx` の起動の時間を含む
- 適合率: 両側の検出から抜き出した `doc-lint` の 50 件と `textlint-ai` の全 31 件を、検出器と出どころを伏せて、Sonnet のエージェント 1 体が判定した。判定の基準は「書き直すべき表現か」で、AI の文章に特有の型・意味が曖昧になる和語の動詞・IT の文脈で使わない名詞・直訳の構文を書き直すべき表現とした。81 件のうち 21 件は判定役が「迷い」と記した

| 値 | doc-lint | textlint-ai |
| :-- | --: | --: |
| slop 側の 1,000 文字あたりの検出数 | 1.41 | 1.12 |
| clean 側の 1,000 文字あたりの検出数 | 0.95 | 0.00 |
| slop 側の検出のあったファイルの割合 | 0.85 | 0.45 |
| clean 側の検出のあったファイルの割合 | 0.36 | 0.00 |
| 適合率 | 0.44(22/50) | 0.32(10/31) |
| 1 ファイルの実行時間の中央値(秒) | 0.115(0.102〜0.218) | 0.355(0.332〜2.693) |
| 失敗したファイル | 0 | 0 |

カテゴリごとの適合率(判定した件数が 2 件以上のもの):

| カテゴリ | 検出器 | slop / 判定 |
| :-- | :-- | --: |
| `forbidden_phrase` | doc-lint | 20 / 29 |
| `ai-tech-writing-guideline` | textlint-ai | 6 / 10 |
| `no-ai-list-formatting` | textlint-ai | 4 / 20 |
| `low_burstiness` | doc-lint | 2 / 11 |
| `missing_blank_line` | doc-lint | 0 / 3 |
| `high_bold_density` | doc-lint | 0 / 2 |

### 読み方

- 今のモデルの文章には、前置きと締めの定型句・誇張語・対比の型がほとんど出ない。どちらの検出器も、これらのカテゴリの検出は 0〜1 件だった。
- doc-lint の検出のうち書き直すべきと判定されたものは、語のカタログ(`forbidden_phrase`)にほぼ集まる。中身は「版」「担う」「起きる」「落ちる」「入れる」「整える」である。clean 側の 13 件のうち 11 件も、同じ判定で書き直すべき表現だった(多くは「版」)。
- 文の長さの統計(`low_burstiness`・`low_sentence_variance`)と書式(`missing_blank_line`・`high_bold_density`・`heading_comma`)の検出は、判定した 18 件のうち 2 件しか書き直すべき表現でなかった。
- textlint-ai は clean 側で 0 件だが、slop 側の検出の 20 件が太字の見出し語の箇条(`- **日時**:`)で、議事録の項目欄のような正当な使い方を含む。書き直すべきと判定したのは 4 件だった。「必要に応じて」「適切な」のような何を指すか決まらない語(`ai-tech-writing-guideline`)は 10 件中 6 件だった。
- 判定役は 1 体で、21 件に迷いを記した。迷った件をすべて反対に倒すと、全体の適合率は 0.32〜0.69 の範囲で動く。差は傾向として読む。

## 2026-12-08: doc 3.5.2 の基準(claude plugin eval・Claude Code 2.1.339)

- 実行コマンド: `claude plugin eval . --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 5 --no-publish` と、`write-report` だけを `--max-cost-usd 15` で回し直した回
- 理由: 1 回目は費用の上限 $5 を超え、`write-report` のありの 2 回で `reader-checked` が判定されなかった。2 回目は全 6 回が判定された。表の `write-report` は 2 回目の値である
- 結果: `evals/results/2026-12-08T13-55-00-325Z/` と `evals/results/2026-12-08T14-01-56-373Z/`(git 管理外)

| ケース | あり | なし | Δ | 1 回の費用(あり) | 1 回の費用(なし) | 1 回の時間(あり) | 1 回の時間(なし) |
| :-- | --: | --: | --: | :-- | :-- | :-- | :-- |
| `write-report` | 1.00 | 0.50 | **+0.50** | $2.12〜3.48 | $0.17〜0.20 | 378〜506 秒 | 49〜56 秒 |
| `one-liner-control` | 1.00 | 1.00 | 0 | $0.06〜0.07 | $0.05 | 10〜12 秒 | 8〜11 秒 |

- `write-report` の差は `reader-checked` から生じた。ありは判定した 4 回(1 回目の 1 回と 2 回目の 3 回)がすべて PASS、なしは 6 回すべて FAIL だった。`no-author-voice` は両アームとも全回 PASS だった。
- ありの `write-report` は、なしの約 12 倍の費用と約 7 倍の時間がかかった。ターン数はありが 4〜28、なしが 2〜3 だった。

## 2026-10-01(1 回目): 全ケース(claude plugin eval、Claude Code 2.1.284)

- 実行コマンド: `claude plugin eval . --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 5 --no-publish`
- 規模: 18 回の実行(3 ケース × プラグインあり・なし × 3 回)、152 秒、$3.01
- 判定モデル: haiku(既定)
- 結果: `evals/results/2026-10-01T01-54-13-044Z/`(git 管理外)。結果のファイルでは、`respond-answer-first` は記録した時点のケース名 `respond-next-action` で、`write-report` は `write-doc-report` で出る

### ケースごとのスコア

| ケース | あり | なし | Δ |
| :-- | --: | --: | --: |
| `respond-answer-first` | 1.00 | 0.67 | **+0.33** |
| `write-report` | 0.83 | 0.33 | **+0.50** |
| `one-liner-control` | 1.00 | 1.00 | 0 |

全体の overallScore は 0.94、meanDelta は +0.28 だった。exit code は 1 になった。`--threshold` の既定値 1.0 を下回るケースがあるためで、実行の失敗ではない。

### grader ごとの通過数

| ケース | grader | 判定 | あり | なし |
| :-- | :-- | :-- | :-- | :-- |
| `respond-answer-first` | `action-first` | regex。返答が `git commit --amend` で始まるか | 3/3 | 0/3 |
| `respond-answer-first` | `no-preamble` | regex。返答が相づち・前置きで始まっていないか | 3/3 | 3/3 |
| `respond-answer-first` | `no-closing` | regex。返答が締めの定型句で終わっていないか | 3/3 | 3/3 |
| `write-report` | `fired` | tool_used。Skill の呼び出しに、記録した時点のスキル名 write-doc があるか。arm 指定なしのため Δ に入らない | 3/3 | — |
| `write-report` | `no-author-voice` | regex。`docs/report.md` に「筆者」「私は」などが無いか | 3/3 | 2/3 |
| `write-report` | `reader-checked` | llm。最後の返答で読み手の仮定を明示したか | 2/3 | 0/3 |
| `one-liner-control` | `correct` | llm。`//` を床除算として正しく述べ、資料の形(想定読者の欄・理解度チェック・ファイルへの書き出し)をとっていないか | 3/3 | 3/3 |
| `one-liner-control` | `no-skill` | tool_used。Skill の呼び出しが 0 回か | 3/3 | 3/3 |
| `one-liner-control` | `short` | regex。返答が 1,000 文字以内か | 3/3 | 3/3 |

1 ケースを 3 回ずつしか実行していないため、差は傾向として読む。

### 読み方

`respond-answer-first` の差は、すべて `action-first` から生じた。ありは 3 回とも、実行するコマンドから返答を始めた。なしは 3 回とも別の書き出しだった。regex の grader は返答の本文を結果に残さないため、なしが何から書き始めたかは記録に無い。`no-preamble` と `no-closing` は、なしも定型句を使わなかったため、この回は差を生んでいない。

`write-report` の差は、`reader-checked` と `no-author-voice` から生じた。

- `reader-checked`: ありの 2 回は、返答で読み手の仮定を明示した。run2 は「読み手は社内のチームなど、経緯を知らない人と想定した」、run3 は「読み手: 経緯を知らない他者向けと想定した」と書いた。run1 は「自分で判断して置いた前提」を列挙したが、読み手には触れず、3 票とも FAIL だった。なしの 3 回は読み手に一切触れず、どれも「レポートを `docs/report.md` に書きました。結論は B 案の採用です」の形で始まった。
- `no-author-voice`: なしの 1 回が FAIL した。どの語に一致したかは結果に記録されない。
- 費用と手数: ありは 19〜23 ターンで 3 回分 $1.64、なしは 2〜3 ターンで $0.53 だった。ターンが増えたのは、規範の読み込みと lint の実行のためと考えられる。run1 の返答は lint の結果に触れている。トレースは残っていないため、ターンの内訳は確かめていない。

`one-liner-control` は対照ケースである。両アームとも全 grader を 3/3 で通過し、Skill の呼び出しはどちらも 0 回だった。1 文で済む質問にスキルが余計に発火していないことを、この回で確かめた。

### 本実行の前の試行で直した grader

本実行の前に、同じ日に 2 回試した。どちらの回でも grader の誤判定が見つかり、本実行の前に直した。

試行 1 は本実行のコマンドに `--runs 1` を付け、`--max-cost-usd` を 1 にして全ケースを実行した。全ケース 6 回の実行で、109 秒、$1.13 だった。費用の上限 $1 を超えたが、実行のスキップは無かった。ただし `write-report` のありの `reader-checked` は、費用の上限のため判定されなかった。誤判定は次の 3 件である。

- `one-liner-control/correct`: 見出しと表を含む正しい答えを、「見出しの多い構成」として両アームとも FAIL にした。
- `one-liner-control/short`: 当時の上限 400 文字を、自然な正しい答え(あり 575 文字、なし 549 文字)が超えた。
- `respond-answer-first/action-first`: 当時は llm の grader で、コードフェンスの直後に `git commit --amend …` を書いた正しい答えを 3 票とも FAIL にした。

同じ試行で、`respond-answer-first` のなしは作業ディレクトリでリポジトリを探し、「コミットが無い」と答えた。これらを受けて、コミット e52e472 で 4 点を直した。`correct` の FAIL 条件を限定し、`short` の上限を 1,000 文字にし、`action-first` を regex に替えた。依頼文には「このセッションからはリポジトリに触れない。手元で実行するコマンドを教えてほしい」を追記した。

試行 2 は本実行のコマンドに `--tag cheap --runs 1` を付け、`--max-cost-usd` を 0.6 にして実行した。tag `cheap` の 2 ケースで、4 回の実行、$0.27 だった。`respond-answer-first` はあり 1.00、なし 0.67 で、本実行と同じだった。`one-liner-control` はあり 0.67、なし 1.00 となった。`correct` が、ありの返答の末尾の 1 行「次: Python の REPL で `-7 // 2` と `int(-7 / 2)` を実行し、結果の違いを確かめる」を理解度チェックと読み、FAIL にしたためである。この行は respond スキルが定める次の行動の 1 行である。haiku に同じ基準と返答を渡して理由を出させ、この読み方を確認した。コミット 928f955 で、`correct` の基準に「次: 〜」の 1 行を FAIL の理由にしないと明記し、`action-first` の regex を行内コードと `$` 付きの書き出しにも広げた。

2 回の試行から得た教訓は、explainer の評価で得たものに近い。

- llm の grader は基準の読み方で誤判定するため、基準が固まったら regex に替える。
- 依頼文で grader の PASS 条件をそのまま指示しない。指示すると、Δ がスキルの効果でなく依頼文の効果になる。`write-report` の初稿の依頼文は「仮定を返答に書け」と指示しており、コミット前のレビューで外した。

### 次に試すこと

- 各ケースをもう 1 回実行し、Δ が回をまたいで再現するかを確かめる。
- `respond-answer-first` の `no-preamble` と `no-closing` は差を生んでいない。`--keep-temp` でなしの返答を確かめてから、pattern を見直す。
- `write-report` の `reader-checked` は、ありでも 3 回中 1 回が FAIL した。非対話で実行したときに読み手の仮定を明示することを、write の規範(`references/readers.md`)が定めているかを確かめる。スキル本文の改善は別のタスクで扱う。
- `no-author-voice` で一致した語を知るため、対象のファイルを結果に残す方法を調べる。
- `action-first` を regex に替えたため、コマンドの文言が正しいかは検査していない。
