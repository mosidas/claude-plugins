# スクリプトの単体テスト

doc プラグインが同梱する lint・語のカタログ・検査 hook・図と評価のスクリプトに対する単体テスト。標準ライブラリの `unittest` で書き、追加インストールなしで実行できる(hook と lint の検出が標準ライブラリだけで動く規律と揃える)。`lint.py --fix` のテストは markdown-it-py が無ければ飛ばす。CI は markdown-it-py 4.3.0 をインストールし、環境変数 `REQUIRE_MARKDOWN_IT` で飛ばさせない。

## 1. 実行

リポジトリのルートで実行する。全ディレクトリのテストを走らせるときは、ルートの `tests/README.md` 1. のコマンドを実行する。

```sh
python3 -m unittest discover -s plugins/doc/tests -t plugins/doc/tests
```

個別のファイルだけを走らせるときは次のようにする。

```sh
python3 -m unittest discover -s plugins/doc/tests -t plugins/doc/tests -p test_phrase_catalog.py
```

## 2. 構成

| ファイル | 対象 | 主な検査 |
| :-- | :-- | :-- |
| `helpers.py` | — | 一時ディレクトリとサブプロセス実行の共通処理、テストの git に渡す環境(`git rev-parse --local-env-vars` の変数を外す) |
| `test_lint.py` | `skills/write/scripts/lint.py` | 伏せた後も長さと改行の位置が変わらないこと、front matter・フェンスと字下げのコードブロックの中の語を検出せず、箇条の続きの字下げはコードとみなさないこと、「」『』の中の語を検出しないこと、英数字と日本語の間の半角スペースをどちらの向きも検出し、英数字どうし・日本語どうし・全角の空白とタブ・記号と句読点の隣・伏せた範囲(インラインコード・URL・HTML のタグ・リンクの宛先)の隣は検出せず、「」の中は検出すること、行と列と抜粋、`--fix` がスペースだけを削除し、空白を除くと直す前と同じで、2 回目は何も変えず、インラインコードとコードブロックの中を変えないこと、`--json` がファイルごとに 1 行を書き検出があっても終了コード 0 で終わること、読めないファイルがあれば終了コード 2 で残りは検査すること、既定の出力が 1 件 1 行であること、`--fix` が BOM と改行の形を保ち、直す箇所が無ければ書き戻さないこと |
| `test_phrase_catalog.py` | `skills/write/scripts/forbidden_phrases.json`・`lint.py` | カタログの型が 3 つで loanword を含まないこと、全エントリが語・型・文字列の言い換えの例だけを持つこと、語の数が 81 で、語が重複せず、カタログから外した 24 語を含まないこと、照合する文字列(活用形と、する で終わる語から作る形を含む)が互いを包含しないこと、pattern の語が forms を持たず正規表現が読めること、読み込みで する で終わる語に語幹の活用形を加え、pattern と forms の併記・読めない正規表現・型と言い換えの例の誤りで例外を送出すること、丁寧形とサ変の活用形を辞書形で検出し、サ変でない語の否定形は検出しないこと、活用形が別の語の一部(置き換え・落ち着く・欠かせない・温度感知ほか)に当たらないこと、語の一部への一致(発熱量)を出さないこと、削除した語を検出しないこと、pattern の語 20 語の例文での検出(1 文に 1 件)と字義どおりの用法と「」の中の非検出、位置と抜粋を原文の行から取ること |
| `test_inspection_hooks.py` | `hooks/` | hooks.json が PostToolUse の `Write\|Edit\|MultiEdit` だけを登録し、hook のスクリプトが `inspect_write.py` だけであること、検出を `hookSpecificOutput.additionalContext` で返して `decision` を使わず終了コード 0 で終わること、Edit と MultiEdit でも検査すること、語の検出を 5 件で打ち切って残りの件数を書くこと、スペースを件数と `--fix` のコマンド(パスを引用する)の 1 行にまとめること、警告に規則の番号・台帳・直すか残すかの指示を書かないこと、相対パスを入力の `cwd` から解決すること、検出が無いとき・`.md` でないファイル・対象外のツール・日本語の無い文書・無いファイル・JSON として読めない入力では何も出さないこと、標準出力の符号化が日本語を表せなくても ASCII の JSON で返すこと、カタログが読めなくても書き込みを止めないこと、書き込んだファイルを変えないこと |
| `test_rule_references.py` | `skills/write/references/rules.md` | 規則の番号の重複・昇順・x00 の不使用、スキル・scripts・hooks・evals が「規則 <番号>」の形で引く番号(範囲の両端と列挙を含む)が一覧にあること |
| `test_principles.py` | `skills/write/SKILL.md`・`skills/principle-*/` | 原則の葉の `disable-model-invocation: true`・名前とディレクトリの一致・説明文の有無、入口の原則の索引と葉の過不足のない対応、入口が説明文で起動すること |
| `test_playbooks.py` | `skills/write/SKILL.md`・`skills/write/playbooks/`・`skills/write-message/`・`skills/write-page/`・`skills/draw-diagram/`・`skills/write-pr-body/` | 13 種類の playbook の有無、各 playbook の持ち主の 1 行・1 から連番の手順・返答の行、入口の「種類と playbook」の節と playbook の過不足のない対応、3 つの薄いスキルが説明文で起動し、`SKILL.md` 1 つから入口とその playbook を指すこと(draw-diagram と write-pr-body は入口を指さず playbook だけを指すこと)、write-page が説明文で起動し、本文の手順が playbook と同じ形(持ち主の 1 行・1 から連番の手順・返答の行)であること、入口の「種類と playbook」の節が `../write-page/SKILL.md` を指すこと、規則 932 が推敲と読み手の試しに渡さないとする playbook(pr-body・message・diagram)を除く 10 の playbook と write-page と入口の `SKILL.md` の計 12 か所が、推敲と読み手の試しの手順の直後に、手順の本文の位置まで字下げした規則 917・932・933 の要点の箇条を同じ文言で持ち、箇条の各文が引いた規則の原文にあること、除いた 3 つの playbook が要点を持たないこと、入口の「種類と playbook」の節が中身と形式の表を持ち、中身の 9 つの playbook と slide と write-page がその表を指し、中身と形式の表を当てない一体の種類の message・pr-body・diagram が指さないこと |
| `test_render.py` | `skills/write/scripts/render.py` | `.mmd` と SVG の id・辺の対応照合、禁止要素(`script`・`foreignObject`・`image`・外部参照)・整形式の検査、`data-edge` を持つ path・line の斜めの線分の検出、`classDiagram`/`erDiagram` の照合対象外扱い、収録例(`skills/write/references/diagram/examples/`)の `.mmd` と `.svg` がすべて同名の対になり、規範が名指す雛形の対が欠けず、全対が exit 0 になること |
| `test_diagram_contrast.py` | `skills/write/references/diagram/svg.md`・`examples/*.svg` | svg.md 2. の `:root` のライトとダークで、`--muted` の文字が主体の塗りと `--callout-bg` を除く面の上で 4.5:1 以上、`--fg` の文字がすべての面の上で 4.5:1 以上、`--muted` の線がすべての面の上で 3:1 以上であること(WCAG 2.2 の 1.4.3・1.4.11)、比の計算が黒と白で 21:1 になり、4.5:1 を下回る面だけを挙げること、雛形のライトとダークの `:root` が `--muted` を含む同じトークンを定義し、その値と svg.md 8. の閲覧ページのキャプションの色が svg.md 2. の値と一致すること |
| `test_slop_score.py` | `evals/slop/score.py` | 本文の文字数がフェンスのコードブロック(閉じないフェンス・別の記号のフェンス・箇条の下に字下げしたフェンスを含む)・インラインコード・URL・空白を数えず、URL に続く日本語と全角の記号は数えること、doc-lint と textlint の出力を検出にし、textlint の範囲を UTF-16 の位置で切り出すこと、doc-lint を本物の `lint.py` で動かせること、表に足したスタブの検出器で、側ごとの文字数・検出数・1,000 文字あたりの検出数・検出のあったファイルの割合・カテゴリごとの数(複数の clean 側の合算・除いたカテゴリ・`*.md` だけを読むことを含む)、想定外の終了コードと JSON でない出力のファイルを失敗に数えて密度の分母に入れず終了コード 1 で終わること、検出器を起動できなくても暖機で止まらず全ファイルを失敗に数えること、成功の終了コードが検出器ごとに決まること、`--repeat` で検出を重ねず全実行の時間を数えること、抜き出しが seed で決まり行の本文を持ち id が重ならないこと、ラベルからの適合率と、slop・not 以外のラベル・重複した id・JSON でない行の拒否 |

## 3. 書き方の規律

- **一時ディレクトリで自己決着させる**。リポジトリ内のファイルを書き換えるテストを書かない。
- **exit code とエラーメッセージはサブプロセスで確かめる**。hook と lint の CLI は `sys.exit` を呼ぶため、関数を直接呼ぶと処理が中断する。
- **検出できることと誤検出しないことを対で書く**。違反を入れて検出を確かめるだけでは、常に検出する実装(偽陽性)を通してしまう。
- テスト名は日本語で、何が成り立つべきかを書く(`test_状態が無ければ何もしない`)。Python の識別子に使えない記号(半角スペース・括弧)を含めない。
