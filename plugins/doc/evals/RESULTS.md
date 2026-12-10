# evalsの結果

`claude plugin eval` とslopの検出器の評価(`slop/score.py`)の実行結果を、新しい回を上にして1回ずつ記録する。ケースの内容と表の読み方はREADMEの「7. 評価」で説明する。

## 2026-12-09: doc 4.0.0のlint(score.py)

- 対象: doc 4.0.0の `lint.py`(`doc-lint`、標準ライブラリだけで `python3` で実行)
- コーパス: 2026-12-08の比較と同じslop側20本とclean側11本
- `space` の検出は両側から外した(`--exclude-category space`)。`space` はslop側680件・clean側655件で、両側に同じくらい出るため、slopとの区別に使えない
- 適合率: 37件のうち27件は2026-12-08の判定を流用し、新しく出た「置きます」2件は同じ基準でSonnetのエージェント1体が検出器と出どころを伏せて判定した。「確かめる」の8件は、利用者が「確認する」に書き直す語として登録したので、書き直すべき表現として数えた

| 値 | doc 4.0.0 | doc 3.5.3(2026-12-08) |
| :-- | --: | --: |
| slop側の1,000文字あたりの検出数 | 0.65 | 1.41 |
| clean側の1,000文字あたりの検出数 | 1.38 | 0.95 |
| 適合率 | 0.76(28/37) | 0.44(22/50) |
| 1ファイルの実行時間の中央値(秒) | 0.057 | 0.115 |

### 読み方

- slop側の密度が下がったのは、文の長さの統計と書式の検出器を削除したためである。2026-12-08の判定で、これらの検出は18件のうち2件しか書き直すべき表現でなかった。
- clean側の19件は「版」10件・「確かめる」7件・「を入れる」2件で、うち18件が書き直すべき表現だった。clean側の密度が3.5.3より高いのは「確かめる」の7件のためで、clean側の文書は利用者が受け入れた後にこの語を書き直す対象にしたので、誤検出ではない。
- 何を指すか決まらない語(`必要に応じて`・`適切な`・`適切に`)の検出も試したが、slop側の4件のうち書き直すべき表現は1件だったので、カタログに入れていない。

## 2026-12-08: slopの検出器の比較(score.py)

- 対象: doc 3.5.3の `lint.py`(`doc-lint`)と、textlint 16.1.4とtextlint-rule-preset-ai-writing 1.1.0(`textlint-ai`)
- slop側: `slop/corpus/slop/` の20本(Claude Code 2.1.339の既定のモデルとCodex CLIの既定のモデルgpt-6-astraが10本ずつ)。本文27,745文字
- clean側: 利用者が受け入れた非公開の文書11本。本文13,726文字
- 実行時間: 測らない暖機の実行を1回した後、各ファイルを5回ずつ実行した155回の値。`uv run` と `npx` の起動の時間を含む
- 適合率: 両側の検出から抜き出した `doc-lint` の50件と `textlint-ai` の全31件を、検出器と出どころを伏せて、Sonnetのエージェント1体が判定した。判定の基準は「書き直すべき表現か」で、AIの文章に特有の型・意味が曖昧になる和語の動詞・ITの文脈で使わない名詞・直訳の構文を書き直すべき表現とした。81件のうち21件は判定役が「迷い」と記した

| 値 | doc-lint | textlint-ai |
| :-- | --: | --: |
| slop側の1,000文字あたりの検出数 | 1.41 | 1.12 |
| clean側の1,000文字あたりの検出数 | 0.95 | 0.00 |
| slop側の検出のあったファイルの割合 | 0.85 | 0.45 |
| clean側の検出のあったファイルの割合 | 0.36 | 0.00 |
| 適合率 | 0.44(22/50) | 0.32(10/31) |
| 1ファイルの実行時間の中央値(秒) | 0.115(0.102〜0.218) | 0.355(0.332〜2.693) |
| 失敗したファイル | 0 | 0 |

カテゴリごとの適合率(判定した件数が2件以上のもの):

| カテゴリ | 検出器 | slop / 判定 |
| :-- | :-- | --: |
| `forbidden_phrase` | doc-lint | 20 / 29 |
| `ai-tech-writing-guideline` | textlint-ai | 6 / 10 |
| `no-ai-list-formatting` | textlint-ai | 4 / 20 |
| `low_burstiness` | doc-lint | 2 / 11 |
| `missing_blank_line` | doc-lint | 0 / 3 |
| `high_bold_density` | doc-lint | 0 / 2 |

### 読み方

- 今のモデルの文章には、前置きと締めの定型句・誇張語・対比の型がほとんど出ない。どちらの検出器も、これらのカテゴリの検出は0〜1件だった。
- doc-lintの検出のうち書き直すべきと判定されたものは、語のカタログ(`forbidden_phrase`)にほぼ集まる。中身は「版」「担う」「起きる」「落ちる」「入れる」「整える」である。clean側の13件のうち11件も、同じ判定で書き直すべき表現だった(多くは「版」)。
- 文の長さの統計(`low_burstiness`・`low_sentence_variance`)と書式(`missing_blank_line`・`high_bold_density`・`heading_comma`)の検出は、判定した18件のうち2件しか書き直すべき表現でなかった。
- textlint-aiはclean側で0件だが、slop側の検出の20件が太字の見出し語の箇条(`- **日時**:`)で、議事録の項目欄のような正当な使い方を含む。書き直すべきと判定したのは4件だった。「必要に応じて」「適切な」のような何を指すか決まらない語(`ai-tech-writing-guideline`)は10件中6件だった。
- 判定役は1体で、21件に迷いを記した。迷った件をすべて反対に倒すと、全体の適合率は0.32〜0.69の範囲で動く。差は傾向として読む。

## 2026-12-08: doc 3.5.2の基準(claude plugin eval・Claude Code 2.1.339)

- 実行コマンド: `claude plugin eval . --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 5 --no-publish` と、`write-report` だけを `--max-cost-usd 15` で回し直した回
- 理由: 1回目は費用の上限 $5を超え、`write-report` のありの2回で `reader-checked` が判定されなかった。2回目は全6回が判定された。表の `write-report` は2回目の値である
- 結果: `evals/results/2026-12-08T13-55-00-325Z/` と `evals/results/2026-12-08T14-01-56-373Z/`(git管理外)

| ケース | あり | なし | Δ | 1回の費用(あり) | 1回の費用(なし) | 1回の時間(あり) | 1回の時間(なし) |
| :-- | --: | --: | --: | :-- | :-- | :-- | :-- |
| `write-report` | 1.00 | 0.50 | **+0.50** | $2.12〜3.48 | $0.17〜0.20 | 378〜506秒 | 49〜56秒 |
| `one-liner-control` | 1.00 | 1.00 | 0 | $0.06〜0.07 | $0.05 | 10〜12秒 | 8〜11秒 |

- `write-report` の差は `reader-checked` から生じた。ありは判定した4回(1回目の1回と2回目の3回)がすべてPASS、なしは6回すべてFAILだった。`no-author-voice` は両アームとも全回PASSだった。
- ありの `write-report` は、なしの約12倍の費用と約7倍の時間がかかった。ターン数はありが4〜28、なしが2〜3だった。

## 2026-10-01(1回目): 全ケース(claude plugin eval、Claude Code 2.1.284)

- 実行コマンド: `claude plugin eval . --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 5 --no-publish`
- 規模: 18回の実行(3ケース × プラグインあり・なし × 3回)、152秒、$3.01
- 判定モデル: haiku(既定)
- 結果: `evals/results/2026-10-01T01-54-13-044Z/`(git管理外)。結果のファイルでは、`respond-answer-first` は記録した時点のケース名 `respond-next-action` で、`write-report` は `write-doc-report` で出る

### ケースごとのスコア

| ケース | あり | なし | Δ |
| :-- | --: | --: | --: |
| `respond-answer-first` | 1.00 | 0.67 | **+0.33** |
| `write-report` | 0.83 | 0.33 | **+0.50** |
| `one-liner-control` | 1.00 | 1.00 | 0 |

全体のoverallScoreは0.94、meanDeltaは +0.28だった。exit codeは1になった。`--threshold` の既定値1.0を下回るケースがあるためで、実行の失敗ではない。

### graderごとの通過数

| ケース | grader | 判定 | あり | なし |
| :-- | :-- | :-- | :-- | :-- |
| `respond-answer-first` | `action-first` | regex。返答が `git commit --amend` で始まるか | 3/3 | 0/3 |
| `respond-answer-first` | `no-preamble` | regex。返答が相づち・前置きで始まっていないか | 3/3 | 3/3 |
| `respond-answer-first` | `no-closing` | regex。返答が締めの定型句で終わっていないか | 3/3 | 3/3 |
| `write-report` | `fired` | tool_used。Skillの呼び出しに、記録した時点のスキル名write-docがあるか。arm指定なしのため Δ に入らない | 3/3 | — |
| `write-report` | `no-author-voice` | regex。`docs/report.md` に「筆者」「私は」などが無いか | 3/3 | 2/3 |
| `write-report` | `reader-checked` | llm。最後の返答で読み手の仮定を明示したか | 2/3 | 0/3 |
| `one-liner-control` | `correct` | llm。`//` を床除算として正しく述べ、資料の形(想定読者の欄・理解度チェック・ファイルへの書き出し)をとっていないか | 3/3 | 3/3 |
| `one-liner-control` | `no-skill` | tool_used。Skillの呼び出しが0回か | 3/3 | 3/3 |
| `one-liner-control` | `short` | regex。返答が1,000文字以内か | 3/3 | 3/3 |

1ケースを3回ずつしか実行していないため、差は傾向として読む。

### 読み方

`respond-answer-first` の差は、すべて `action-first` から生じた。ありは3回とも、実行するコマンドから返答を始めた。なしは3回とも別の書き出しだった。regexのgraderは返答の本文を結果に残さないため、なしが何から書き始めたかは記録に無い。`no-preamble` と `no-closing` は、なしも定型句を使わなかったため、この回は差を生んでいない。

`write-report` の差は、`reader-checked` と `no-author-voice` から生じた。

- `reader-checked`: ありの2回は、返答で読み手の仮定を明示した。run2は「読み手は社内のチームなど、経緯を知らない人と想定した」、run3は「読み手: 経緯を知らない他者向けと想定した」と書いた。run1は「自分で判断して置いた前提」を列挙したが、読み手には触れず、3票ともFAILだった。なしの3回は読み手に一切触れず、どれも「レポートを `docs/report.md` に書きました。結論はB案の採用です」の形で始まった。
- `no-author-voice`: なしの1回がFAILした。どの語に一致したかは結果に記録されない。
- 費用と手数: ありは19〜23ターンで3回分 $1.64、なしは2〜3ターンで $0.53だった。ターンが増えたのは、規範の読み込みとlintの実行のためと考えられる。run1の返答はlintの結果に触れている。トレースは残っていないため、ターンの内訳は確認していない。

`one-liner-control` は対照ケースである。両アームとも全graderを3/3で通過し、Skillの呼び出しはどちらも0回だった。1文で済む質問にスキルが余計に発火していないことを、この回で確認した。

### 本実行の前の試行で直したgrader

本実行の前に、同じ日に2回試した。どちらの回でもgraderの誤判定が見つかり、本実行の前に直した。

試行1は本実行のコマンドに `--runs 1` を付け、`--max-cost-usd` を1にして全ケースを実行した。全ケース6回の実行で、109秒、$1.13だった。費用の上限 $1を超えたが、実行のスキップは無かった。ただし `write-report` のありの `reader-checked` は、費用の上限のため判定されなかった。誤判定は次の3件である。

- `one-liner-control/correct`: 見出しと表を含む正しい答えを、「見出しの多い構成」として両アームともFAILにした。
- `one-liner-control/short`: 当時の上限400文字を、自然な正しい答え(あり575文字、なし549文字)が超えた。
- `respond-answer-first/action-first`: 当時はllmのgraderで、コードフェンスの直後に `git commit --amend …` を書いた正しい答えを3票ともFAILにした。

同じ試行で、`respond-answer-first` のなしは作業ディレクトリでリポジトリを探し、「コミットが無い」と答えた。これらを受けて、コミットe52e472で4点を直した。`correct` のFAIL条件を限定し、`short` の上限を1,000文字にし、`action-first` をregexに替えた。依頼文には「このセッションからはリポジトリに触れない。手元で実行するコマンドを教えてほしい」を追記した。

試行2は本実行のコマンドに `--tag cheap --runs 1` を付け、`--max-cost-usd` を0.6にして実行した。tag `cheap` の2ケースで、4回の実行、$0.27だった。`respond-answer-first` はあり1.00、なし0.67で、本実行と同じだった。`one-liner-control` はあり0.67、なし1.00となった。`correct` が、ありの返答の末尾の1行「次: PythonのREPLで `-7 // 2` と `int(-7 / 2)` を実行し、結果の違いを確かめる」を理解度チェックと読み、FAILにしたためである。この行はrespondスキルが定める次の行動の1行である。haikuに同じ基準と返答を渡して理由を出させ、この読み方を確認した。コミット928f955で、`correct` の基準に「次: 〜」の1行をFAILの理由にしないと明記し、`action-first` のregexを行内コードと `$` 付きの書き出しにも広げた。

2回の試行から得た教訓は、explainerの評価で得たものに近い。

- llmのgraderは基準の読み方で誤判定するため、基準が固まったらregexに替える。
- 依頼文でgraderのPASS条件をそのまま指示しない。指示すると、Δ がスキルの効果でなく依頼文の効果になる。`write-report` の初稿の依頼文は「仮定を返答に書け」と指示しており、コミット前のレビューで外した。

### 次に試すこと

- 各ケースをもう1回実行し、Δ が回をまたいで再現するかを確認する。
- `respond-answer-first` の `no-preamble` と `no-closing` は差を生んでいない。`--keep-temp` でなしの返答を確認してから、patternを見直す。
- `write-report` の `reader-checked` は、ありでも3回中1回がFAILした。非対話で実行したときに読み手の仮定を明示することを、writeの規範(`references/readers.md`)が定めているかを確認する。スキル本文の改善は別のタスクで扱う。
- `no-author-voice` で一致した語を知るため、対象のファイルを結果に残す方法を調べる。
- `action-first` をregexに替えたため、コマンドの文言が正しいかは検査していない。
