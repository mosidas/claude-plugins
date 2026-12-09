# スクリプトの単体テスト

doc プラグインが同梱する動詞・名詞のカタログ(NG/OK 対)と検査 hooks に対する単体テスト。標準ライブラリの `unittest` だけを使い、追加インストールなしで実行できる(hooks が標準ライブラリのみで動く規律と揃える)。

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
| `test_phrase_catalog.py` | `skills/write/scripts/forbidden_phrases.json` | 動詞・名詞のカタログの整合(型が 4 つ・重複・包含・OK 例の必須・severity 方針・pattern の語の正規表現・全語の `source`・`note` に日付とタスク id と上流の名前と版とコミットと「追加」が無いこと)と lint.py の検出語・severity の導出、`note` のある語の detail に severity に依らず例外を書くこと(warn の語の `壊れ`・`沈黙`・`逃が` を含む)と detail に `source` を出さないこと、pattern の語の読み込み(forms との併記と読めない正規表現での失敗)と文ごとの照合(同じ文の条件・当たった位置より前の条件・「」の中の非検出・1 文に 1 件・excerpt・detail の表示名)、natural-japanese 由来の動きの動詞 3 語の検出(info)と、語幹を含む別の語(死活・育成・吐出)の非検出、yomiyasu 由来の pattern の語 22 語の例文での検出(info・1 文に 1 件)と、字義どおりの用法(第 2 版・題名・目印・段落・お寺の門ほか)と「」の中の非検出、22 語の OK 例が文字列の語に当たらないこと |
| `test_lint_detectors.py` | `skills/write/scripts/lint.py`・`textcore.py` | 前処理(画像・地の文の URL・HTML タグの空白化、かな・漢字を含まない行の除外と行数の保持)、BOM 付きファイルの読み込み・不正な UTF-8 のエラー、禁止語の語の境目の判定と 1 行内の全出現の計数、翻訳調(`という点で` を検出し `することができる` を正規表現では検出しない、`と言えるでしょう` を検出し `と言える` は検出しない)、中身の薄い評価の文(評価を言い直す文の検出、読点の前置き・変化の形・カギ括弧の中・製品レビュー向けの組の非検出、前置き 20 字の境界、元の行を渡したときの excerpt、重大カテゴリに入らないこと)、文書自身の範囲を述べる過去形の文(「本メモでは省略した」「本メモでは資料の説明を省いた」と「本書には決定事項だけを記録した」を検出し、detail が「判断できなければ残す」を含むこと、範囲の導入・連体修飾・語の途中・インラインコード・限定の語の無い内容や場所の案内は検出しない、重大カテゴリに入らないこと)、和語の名詞化(名詞の「確かめ」「知らせ」が助詞の前と文末にあれば検出し、excerpt が前の 3 語から助詞まで・detail が漢語を含み、動詞の「確かめ」・「に」の前の「調べ」・「確かめ方」・表に無い「下調べ」は検出しない、重大カテゴリに入らないこと)、文頭の反復の 1 件への集約と数詞始まりの除外、英字の識別子の抽出、文末の打ち消しの反復(4 文で検出・3 文と問いかけ・推量は数えない)、文中の太字の密度(行頭のラベルを数えない・既定で有効)、見出し・箇条書き・表・段落の単位分割(コード・フロントマター・英字だけの段落を出さない)、見出しの数え方(太字だけの行を含む、ラベル・文中の太字・コードを数えない)と分担の通知のしきい値、空行が無くて表示が崩れる行(空行の無い雛形で setext の見出しになる下線の `---` と `===`(excerpt に見出しになる前の行を含む)と次の行に連結される太字だけの行を検出し、太字の行の直後の `===` は下線の行だけを検出し、フロントマター・空行を挟んだ区切り線と太字・コードの中・見出し・箇条・表の行の後の `---`・行末が空白 2 つの太字・直後が見出し・箇条・引用・コードの囲み・表・HTML・区切り線の太字は検出しない)、見出しの読点(H1〜H6 の見出しと丸括弧の中の読点を見出し 1 行に 1 件検出し、excerpt が原文の見出しで detail が規則 507 を引き、読点の無い見出し・本文・箇条・引用とコード・フロントマター・字下げのコード・インラインコード・「」『』の中・setext の見出し・太字だけの行は検出しない、run_lint の結果に含まれること) |
| `test_inspection_hooks.py` | `hooks/` | 検査対象の判定・重大カテゴリの絞り込み(見出しの読点の検出で完了をブロックしないことを含む)・設定の上書き(`.claude/doc-inspection.json` があれば中身が空でも JSON として読めなくてもそれだけを読み、無ければ旧名の `.claude/write-doc-inspection.json` を読み、2 つの値を混ぜないこと)・警告文(共通の指示が「指針が残すとする文は残す」を含むこと、文書自身の範囲を述べる文の指針が「判断できなければ残す」を含むこと、空行の指針が下線の行は直前に・太字だけの行は直後に空行を入れると書き分けること)・完了ブロックと上限(警告と差し戻しの文が、理由を台帳に記録すれば検出を残せることと、設定の stop_max_blocks に従う上限の回数を示し、Stop が示した回数だけ差し戻すこと)、検査できない環境での素通し(規則の一覧が読めないときに書き込みも完了も止めないことを含む)、警告に規則の一覧の絶対パスが入ること、分担の通知(見出し 11 個・太字だけの見出し 11 個で警告に含まれ、10 個と空の通知では出ず、Stop はブロックしない。同じファイルへは初回だけ出す。別のファイルと、Stop が状態を削除した後のファイルには再び出す。Stop がブロックを数えても通知済みの記録は残り、重大カテゴリの検出が残ったままブロックの上限に達した後も再び出ず、検出がすべて解消された Stop が状態を削除した後は再び出る)、pattern の語の検出の警告に実物のカタログの OK 例が添えられること、活用形で当たった検出に辞書形の OK 例が添えられること、検出の行が OK 例に続けて例外(`note`)を書き、OK 例が無ければ例外だけを書くこと、warn の語(`壊れ`・`沈黙`・`逃が`)の検出の行と警告と差し戻しの文に実物のカタログの例外が入り `source` の文が入らないこと、標準入出力の符号化が日本語を表せないときの検査・警告・完了ブロック・分担の通知、状態ファイルとディレクトリがリンクのときにリンク先を書き換えず読まないこと、状態のディレクトリが他人の所有のときに書かず読まないこと、状態を保存できないとき(os.getuid の無い環境・書き込みの失敗)に error.type 付きの 1 行を出して一時ファイルを残さないこと、状態のディレクトリの名前(`claude-doc-inspection-<uid>`)、所有者だけの権限 |
| `test_rule_references.py` | `skills/write/references/rules.md`・`hooks/inspect_lib.py` | 規則の番号の重複・昇順・x00 の不使用、スキル・scripts・hooks・evals が「規則 <番号>」の形で引く番号(範囲の両端と列挙を含む)が一覧にあること、hook の指針のすべてが規則の番号を引くこと、検査 hook のパスの定数(`LINT_REL`・`PHRASE_CATALOG_REL`・`RULES_REL`)が実在のファイルを指すこと |
| `test_principles.py` | `skills/write/SKILL.md`・`skills/principle-*/` | 原則の葉の `disable-model-invocation: true`・名前とディレクトリの一致・説明文の有無、入口の原則の索引と葉の過不足のない対応、入口が説明文で起動すること |
| `test_playbooks.py` | `skills/write/SKILL.md`・`skills/write/playbooks/`・`skills/write-message/`・`skills/write-page/`・`skills/draw-diagram/`・`skills/write-pr-body/` | 13 種類の playbook の有無、各 playbook の持ち主の 1 行・1 から連番の手順・返答の行、入口の「種類と playbook」の節と playbook の過不足のない対応、3 つの薄いスキルが説明文で起動し、`SKILL.md` 1 つから入口とその playbook を指すこと(draw-diagram と write-pr-body は入口を指さず playbook だけを指すこと)、write-page が説明文で起動し、本文の手順が playbook と同じ形(持ち主の 1 行・1 から連番の手順・返答の行)であること、入口の「種類と playbook」の節が `../write-page/SKILL.md` を指すこと、規則 932 が推敲と読み手の試しに渡さないとする playbook(pr-body・message・diagram)を除く 10 の playbook と write-page と入口の `SKILL.md` の計 12 か所が、推敲と読み手の試しの手順の直後に、手順の本文の位置まで字下げした規則 917・932・933 の要点の箇条を同じ文言で持ち、箇条の各文が引いた規則の原文にあること、除いた 3 つの playbook が要点を持たないこと、入口の「種類と playbook」の節が中身と形式の表を持ち、中身の 9 つの playbook と slide と write-page がその表を指し、中身と形式の表を当てない一体の種類の message・pr-body・diagram が指さないこと |
| `test_md_rewrite_hook.py` | `hooks/guard_md_rewrite.py`・`hooks/shell_words.py` | `.md`・`.markdown`(大文字の拡張子と glob を含む)を書き換える `sed -i`(GNU・BSD の `-i ''`・`-i.bak`・`-Ei`・`-ni`・`--in-place`・スクリプトの後ろの `-i`・`cd` の後)・`perl -i`(`-pi`・`-i -pe`・`-0pi`・`-i.bak`)・`gsed -i`・`find -exec`(`-execdir`・`-ok`・`-okdir` を含む)と `xargs` の `sed -i`・`perl -i`(`-exec` は `;` か `{} +` までの区間ごとに読み、`{} +` の後ろの `-exec` も別の区間として読む、`xargs` はオプションと `-n`・`-P` のような値を読み飛ばした最初の語をコマンドとして読む。書き込み先を sed・perl 自身の引数と、find か上流の列挙するコマンド(`find`・`ls`・`git ls-files`、`sort`・`grep` を挟んだ形を含む)が列挙に含める語から探す。find は始点と包含の述語(`-name`・`-path`・`-regex` の類)の値を、`git ls-files` と `ls` はオプションでない語を読む。除外と並べて列挙した `.md` と `git ls-files ':/*.md'` を含む)・python(`-c`、`-` の有無を問わないヒアドキュメント、タブを外すヒアドキュメント、here-string、前置きの代入と `time` の後ろ、`write_text`・書き込みのモードの `open`・`Path.open`、glob で集めたパス、タプルへの代入で束縛した名前)の拒否と、止めた行が 1 行で道具名と Edit・Write を含みコマンドの中身を含まないこと、標準入出力の符号化が日本語を表せないときの拒否、検査できないコマンドと同じ行の書き換えの拒否、読むだけのコマンド(スクリプトのファイル・`uv run`・`-m`・`sed -n`・`--quiet`・`-e` の値・`perl -ne`・`-exec` の区間の後ろに `-print`・`-mtime` の述語が続く(`{} +` で閉じた区間を含む) `find -exec` の `sed -n`・`perl -ne`・`find -exec` と `xargs` で実行する grep の引数の `sed`・`perl` の語)・`.md` 以外の書き換え・スクリプトの中の `.md` の字面・コミットメッセージのヒアドキュメント・`--append-notes` の文中・python 以外へ渡したヒアドキュメント・`.md` を読んで別のファイルに書く python(タプルへの代入の形を含む)・grep で選んだファイルへの `xargs` の `sed -i`(grep のパターンの `.md`)・列挙から除いた `.md` と比較の基準の `.md`(find の `!`・`-not` の直後の述語の値・`-prune` の直前の述語の値・`-newer` や `-newermm` のような包含の述語でない述語の値、`git ls-files` の除外のパス指定 `:!`・`:^`・`:/!`・`:(exclude)`・`:(glob,exclude)` と `-x`・`--exclude`・`-X`・`--exclude-from` の値、`ls` の `-I`・`--ignore`・`--hide` の値)への `sed -i`・`perl -i`・Bash 以外のツール・不正な JSON・文字列でない `command` の素通し、閉じない引用符(`error.type=shell_unparsed`)と構文が不正な python(`error.type=python_unparsed`)と hook の内部の例外(`error.type=RecursionError`)を中身を書かない 1 行で通すこと、hooks.json の PreToolUse(Bash)に登録すること |
| `test_render.py` | `skills/write/scripts/render.py` | `.mmd` と SVG の id・辺の対応照合、禁止要素(`script`・`foreignObject`・`image`・外部参照)・整形式の検査、`data-edge` を持つ path・line の斜めの線分の検出、`classDiagram`/`erDiagram` の照合対象外扱い、収録例(`skills/write/references/diagram/examples/`)の `.mmd` と `.svg` がすべて同名の対になり、規範が名指す雛形の対が欠けず、全対が exit 0 になること |
| `test_diagram_contrast.py` | `skills/write/references/diagram/svg.md`・`examples/*.svg` | svg.md 2. の `:root` のライトとダークで、`--muted` の文字が主体の塗りと `--callout-bg` を除く面の上で 4.5:1 以上、`--fg` の文字がすべての面の上で 4.5:1 以上、`--muted` の線がすべての面の上で 3:1 以上であること(WCAG 2.2 の 1.4.3・1.4.11)、比の計算が黒と白で 21:1 になり、4.5:1 を下回る面だけを挙げること、雛形のライトとダークの `:root` が `--muted` を含む同じトークンを定義し、その値と svg.md 8. の閲覧ページのキャプションの色が svg.md 2. の値と一致すること |
| `test_yomiyasu_edge_cases.py` | `tests/corpus/yomiyasu_edge_cases/` | yomiyasu 由来の語(pattern の語を含む)と定型句(前置フィラー・定型クロージング)が、日常語の境界値 48 本のうち字義どおりの `壊れる` を含む 5 本では `壊れ` だけを検出し、残りの 43 本には発火しないこと |
| `test_slop_score.py` | `evals/slop/score.py` | 本文の文字数がフェンスのコードブロック(閉じないフェンス・別の記号のフェンス・箇条の下に字下げしたフェンスを含む)・インラインコード・URL・空白を数えず、URL に続く日本語と全角の記号は数えること、doc-lint と textlint の出力を検出にし、textlint の範囲を UTF-16 の位置で切り出すこと、表に足したスタブの検出器で、側ごとの文字数・検出数・1,000 文字あたりの検出数・検出のあったファイルの割合・カテゴリごとの数(複数の clean 側の合算・除いたカテゴリ・`*.md` だけを読むことを含む)、想定外の終了コードと JSON でない出力のファイルを失敗に数えて密度の分母に入れず終了コード 1 で終わること、成功の終了コードが検出器ごとに決まること、`--repeat` で検出を重ねず全実行の時間を数えること、抜き出しが seed で決まり行の本文を持ち id が重ならないこと、ラベルからの適合率と、slop・not 以外のラベル・重複した id・JSON でない行の拒否 |
| `corpus/yomiyasu_edge_cases/` | — | 境界値コーパス 48 本(出典 nanaism/yomiyasu の `tests/corpus/edge_cases`、MIT、`LICENSE` 同梱) |

lint.py の実行は環境変数 `WRITING_INSPECTION_LINT_CMD` でスタブへ差し替える。テストは `uv` と sudachipy に依存しない。

## 3. 書き方の規律

- **一時ディレクトリで自己決着させる**。リポジトリ内のファイルを書き換えるテストを書かない。
- **exit code とエラーメッセージはサブプロセスで確かめる**。hook は `sys.exit` を呼ぶため、関数を直接呼ぶと処理が中断する。
- **検出できることと誤検出しないことを対で書く**。違反を入れて検出を確かめるだけでは、常に検出する実装(偽陽性)を通してしまう。
- テスト名は日本語で、何が成り立つべきかを書く(`test_状態が無ければ何もしない`)。Python の識別子に使えない記号(半角スペース・括弧)を含めない。
