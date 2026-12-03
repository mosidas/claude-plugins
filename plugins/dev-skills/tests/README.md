# スクリプトの単体テスト

dev-skills プラグインが同梱する hooks とスキルのスクリプトに対する単体テスト。標準ライブラリの `unittest` だけを使い、追加インストールなしで実行できる(hooks が標準ライブラリのみで動く規律と揃える)。

## 1. 実行

リポジトリのルートで実行する。全ディレクトリのテストを走らせるときは、ルートの `tests/README.md` 1. のコマンドを実行する。

```sh
python3 -m unittest discover -s plugins/dev-skills/tests -t plugins/dev-skills/tests
```

個別のファイルだけを走らせるときは次のようにする。

```sh
python3 -m unittest discover -s plugins/dev-skills/tests -t plugins/dev-skills/tests -p test_merge_gate_hook.py
```

## 2. 構成

| ファイル | 対象 | 主な検査 |
| :-- | :-- | :-- |
| `helpers.py` | — | 一時ディレクトリとサブプロセス実行の共通処理、テストの git に渡す環境(`git rev-parse --local-env-vars` の変数を外す) |
| `test_reread_notes_hook.py` | `hooks/inject_reread_notes.py` | `source` が compact のときだけ `backlog task list --status "In Progress" --json` を入力の cwd(無ければ `CLAUDE_PROJECT_DIR`)で 1 回呼び、一覧を更新の新しい順(updatedAt、無ければ createdAt)に 20 件まで(超えた分は「ほか N 件」の行、タイトルは 200 字まで)添えた指示を注入すること、一覧ありと一覧なしの指示が指す再開の手順(`skills/track/SKILL.md` の 4.)が絶対パスで実在し develop を指さないこと、ほかの source と source 無しでは何も出さず CLI を呼ばないこと、0 件では何も出さないこと、CLI が無い・非 0 の終了・cwd が使えないときは何も出さず標準エラーに error.type を書くこと、打ち切りと想定外の形の出力(JSON でない・kind が違う・tasks が list でない・id か title が文字列でない・不正な UTF-8)では一覧なしの指示を出すこと、id とタイトルの改行と行の区切りの文字で偽の行を注入できないこと、標準エラーにタイトル・パス・CLI の出力を書かないこと、想定外の例外では終了コード 1 で標準エラーに例外の型名だけを UTF-8 で 1 行書くこと、読めない標準入力の素通し、符号化が日本語を表せないときの ASCII の JSON、実物の CLI(あるとき)の In Progress のタスクの注入、hooks.json の SessionStart に matcher が compact の要素があること |
| `test_dive_layers_hook.py` | `hooks/inject_dive_layers.py` | UserPromptExpansion の `dev-skills:dive` の起動で、PREFACE と Backlog.md の状態の行と、`skills/track/SKILL.md` の 4 つの見出しと `skills/domain/SKILL.md` の 5 つの見出しと `skills/standards/SKILL.md` の 2 つの見出しを含み frontmatter を含まない本文を注入すること、状態の行が CLI の 0 の終了で使える・非 0 の終了と PATH に無い CLI で初期化されていない・3 秒を超える応答と想定外の形の出力と使えない cwd で確かめられないになり、使える以外では標準エラーに `inject_dive_layers:` で始まる error.type の行を書くこと、CLI を入力の cwd で 1 回呼ぶこと、`dev-skills:track`・UserPromptSubmit・command_name 無しの起動と読めない標準入力では何も出さず CLI を呼ばないこと、track・domain・standards の本文がこの順に並ぶこと、3 つの層の SKILL.md がすべて無いときと 1 つだけが無いときに何も出さず CLI を呼ばず標準エラーに `error.type=skill_unreadable` を書くこと、実物の CLI(あるとき)の初期化したプロジェクトで使える・未初期化で初期化されていないこと、hooks.json の UserPromptExpansion に matcher が `^dev-skills:dive$` の要素があること |
| `test_session_url_hook.py` | `hooks/guard_session_url.py` | コマンド文字列と本文ファイル(`-F`・`--file`・`--body-file`、空白を含むパス)にあるセッション URL と `Claude-Session:` の行の拒否、本文ファイルが読めないときの拒否、標準入力と標準エラーの符号化が日本語を表せないときの拒否、`Co-Authored-By`・`Generated with`・`git log --grep`・`-F -`・Bash 以外のツール・不正な JSON の素通し |
| `test_merge_gate_hook.py` | `hooks/merge_gate.py` | 記録(SubagentHandback と SubagentStop の gate と gate-reviewer の報告の「マージ可」からの記録、`- 点検: Claude だけ(…)` を含む gate の「マージ可」の記録と同じ PR のマージの通過、2 回の取り込みでも 1 つの記録、gate と gate-reviewer の「差し戻し」での同じ SHA の記録の削除と別の SHA の記録を削除しないこと、旧形式・相対パス・HEAD の不一致・origin が無い・本文案が読めない・256 KiB を超える本文案で記録しないこと、リンクのパスに書かないこと、ログに本文と報告の中身と origin の URL を書かないこと、所有者だけの権限)と照合(変更の無い PR を何も出力せずに通すこと、記録が無い PR とゲートの後のコミットの追加と本文の追記の deny、PR を特定できない・シェルや起動役に渡した・github.com 以外の host・gh pr view が失敗した・照合の内部エラーでの ask、PR の指定と `-R` と前置きの代入の受け渡し、`cd` の行き先での照合と CDPATH での ask、1 つのコマンドの複数のマージの強いほうの判定、main を競合なしで取り込んだだけの PR の通過と、取り込みの後の本文の追記・競合を手で解消した取り込み・別の変更を追加した取り込み・main でない枝の取り込み・git replace で取り込みに見せたコミット・21 回目の取り込みの deny)、git の hook の中でテストを走らせても環境の GIT_DIR のリポジトリを変えないこと、hooks.json の PreToolUse(Bash)に `guard_session_url.py` と並べて登録すること |
| `test_planner_gate_hook.py` | `hooks/planner_gate.py` | planner の起動の記録の無いセッションで 2 ステップ以上の計画(`ステップ 1/2`・`(ステップ 1/3)`・総数の最大値)の implementer の起動を deny し理由が planner の起動と `planner の計画:` の行を示すこと、同じセッションの planner の SubagentStart の後・`ステップ 1/1`・ステップ数の無いプロンプト・値のある `planner の計画:` の行の素通しと、別のセッション・値の空の行での deny、implementer でない起動と planner でない SubagentStart で何も書かないこと、`events.jsonl` の判定の名前と記録の失敗(記録のパスがリンク・名前付きパイプ・`session_id` が無い)、`CLAUDE_PLUGIN_DATA` が無いか空・置き場がリンクか他人の所有のときに通して標準エラーに `error.type=store_unavailable` を書きリンク先に書かないこと、hook の不具合で型名だけを残して通すこと、ログにプロンプトの本文と計画の所在を書かないこと、所有者だけの権限、読めない入力の素通し、符号化が日本語を表せないときの ASCII の JSON、develop 6. の手順 2 の例の行が deny と通るに分かれること、hooks.json の PreToolUse(Agent)と SubagentStart(`^dev-skills:planner$`)への登録 |
| `test_check_prd.py` | `skills/specify/scripts/check_prd.py` | 雛形を埋めた最小の PRD の合格(出力なし・exit 0)、節の欠落・要求の 4 行の欠落・受け入れ条件の箇条の欠落・依存先の ID の不整合・依存の順序の逆転・自身への依存・表の行と要求の見出しの重複・空の依存先・表に無い要求・ID が空の行・未決事項の決め方の欠落と 2 値でない値(2 値のどちらかとの併記を含む)と 1 件の問いに 2 値の決め方が 2 件以上あること(同じ値の重複を含む)・コメントと未記入の残りの指摘(行番号と直し方)、決め方が 2 値の未決事項(値をバッククォートで囲んだものを含む)の合格、コード・自動リンク・HTML タグ・比較演算子の山括弧を未記入としないこと、雛形そのものの不合格、ファイルが無いときの exit 2 |
| `test_build_loop.py` | `skills/build/scripts/loop.py` | 進捗ファイルの解析(見出し・区切りの行と `失敗(解決済み)` を数えない、停止の行と失敗の上限の検証)、停止の判定(全 Done で 0・要判断で起動しない・同一タスクの失敗が上限に達したら止まり別タスクの合計では止まらない)、進捗ファイルが更新されないとき・非 0 終了・反復の上限での停止、`--` より後ろの引数の受け渡し、反復の子プロセスに `DEV_SKILLS_BUILD_ITERATION=1` を渡すこと |

## 3. 書き方の規律

- **一時ディレクトリで自己決着させる**。リポジトリ内のファイルを書き換えるテストを書かない。
- **exit code とエラーメッセージはサブプロセスで確かめる**。hook は `sys.exit` を呼ぶため、関数を直接呼ぶと処理が中断する。
- **検出できることと誤検出しないことを対で書く**。違反を入れて検出を確かめるだけでは、常に検出する実装(偽陽性)を通してしまう。
- テスト名は日本語で、何が成り立つべきかを書く(`test_状態が無ければ何もしない`)。Python の識別子に使えない記号(半角スペース・括弧)を含めない。
