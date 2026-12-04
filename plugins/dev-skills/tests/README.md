# スクリプトの単体テスト

dev-skills プラグインが同梱する hooks に対する単体テスト。標準ライブラリの `unittest` だけを使い、追加インストールなしで実行できる(hooks が標準ライブラリのみで動く規律と揃える)。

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
| `helpers.py` | — | 一時ディレクトリを持つテストの基底、テストの git に渡す環境(`git rev-parse --local-env-vars` の変数を外す) |
| `test_reread_notes_hook.py` | `hooks/inject_reread_notes.py` | `source` が compact のときだけ `backlog task list --status "In Progress" --json` を入力の cwd(無ければ `CLAUDE_PROJECT_DIR`)で 1 回呼び、一覧を更新の新しい順(updatedAt、無ければ createdAt)に 20 件まで(超えた分は「ほか N 件」の行、タイトルは 200 字まで)添えた指示を注入すること、一覧ありと一覧なしの指示が指す再開の手順(`skills/track/SKILL.md` の 4.)が絶対パスで実在すること、ほかの source と source 無しでは何も出さず CLI を呼ばないこと、0 件では何も出さないこと、CLI が無い・非 0 の終了・cwd が使えないときは何も出さず標準エラーに error.type を書くこと、打ち切りと想定外の形の出力(JSON でない・kind が違う・tasks が list でない・id か title が文字列でない・不正な UTF-8)では一覧なしの指示を出すこと、id とタイトルの改行と行の区切りの文字で偽の行を注入できないこと、標準エラーにタイトル・パス・CLI の出力を書かないこと、想定外の例外では終了コード 1 で標準エラーに例外の型名だけを UTF-8 で 1 行書くこと、読めない標準入力の素通し、符号化が日本語を表せないときの ASCII の JSON、実物の CLI(あるとき)の In Progress のタスクの注入、hooks.json の SessionStart に matcher が compact の要素があること |
| `test_dive_layers_hook.py` | `hooks/inject_dive_layers.py` | UserPromptExpansion の `dev-skills:dive` の起動で、PREFACE と Backlog.md の状態の行と、`skills/track/SKILL.md` の 4 つの見出しと `skills/domain/SKILL.md` の 5 つの見出しと `skills/standards/SKILL.md` の 2 つの見出しを含み frontmatter を含まない本文を注入すること、状態の行が CLI の 0 の終了で使える・非 0 の終了と PATH に無い CLI で初期化されていない・3 秒を超える応答と想定外の形の出力と使えない cwd で確かめられないになり、使える以外では標準エラーに `inject_dive_layers:` で始まる error.type の行を書くこと、CLI を入力の cwd で 1 回呼ぶこと、`dev-skills:track`・UserPromptSubmit・command_name 無しの起動と読めない標準入力では何も出さず CLI を呼ばないこと、track・domain・standards の本文がこの順に並ぶこと、3 つの層の SKILL.md がすべて無いときと 1 つだけが無いときに何も出さず CLI を呼ばず標準エラーに `error.type=skill_unreadable` を書くこと、実物の CLI(あるとき)の初期化したプロジェクトで使える・未初期化で初期化されていないこと、hooks.json の UserPromptExpansion に matcher が `^dev-skills:dive$` の要素があること |
| `test_session_url_hook.py` | `hooks/guard_session_url.py` | コマンド文字列と本文ファイル(`-F`・`--file`・`--body-file`、空白を含むパス)にあるセッション URL と `Claude-Session:` の行の拒否、本文ファイルが読めないときの拒否、標準入力と標準エラーの符号化が日本語を表せないときの拒否、`Co-Authored-By`・`Generated with`・`git log --grep`・`-F -`・Bash 以外のツール・不正な JSON の素通し |
| `test_merge_gate_hook.py` | `hooks/merge_gate.py` | 記録(SubagentHandback と SubagentStop の gate の報告の「マージ可」からの記録、`- 点検: Claude だけ(…)` を含む gate の「マージ可」の記録と同じ PR のマージの通過、2 回の取り込みでも 1 つの記録、gate の「差し戻し」での同じ SHA の記録の削除と別の SHA の記録を削除しないこと、旧形式・相対パス・HEAD の不一致・origin が無い・本文案が読めない・256 KiB を超える本文案で記録しないこと、リンクのパスに書かないこと、ログに本文と報告の中身と origin の URL を書かないこと、所有者だけの権限)と照合(変更の無い PR を何も出力せずに通すこと、記録が無い PR とゲートの後のコミットの追加と本文の追記の deny、PR を特定できない・シェルや起動役に渡した・github.com 以外の host・gh pr view が失敗した・記録の置き場(`CLAUDE_PLUGIN_DATA` が無い・merge-gate がリンク)を使えない・照合の内部エラーでの ask、PR の指定と `-R` と前置きの代入の受け渡し、`cd` の行き先での照合と CDPATH での ask、1 つのコマンドの複数のマージの強いほうの判定、main を競合なしで取り込んだだけの PR の通過と、取り込みの後の本文の追記・競合を手で解消した取り込み・別の変更を追加した取り込み・main でない枝の取り込み・git replace で取り込みに見せたコミット・21 回目の取り込みの deny)、git の hook の中でテストを走らせても環境の GIT_DIR のリポジトリを変えないこと、hooks.json の PreToolUse(Bash)に `guard_session_url.py` と並べて登録すること |

## 3. 書き方の規律

- **一時ディレクトリで自己決着させる**。リポジトリ内のファイルを書き換えるテストを書かない。
- **exit code とエラーメッセージはサブプロセスで確かめる**。hook は `sys.exit` を呼ぶため、関数を直接呼ぶと処理が中断する。
- **検出できることと誤検出しないことを対で書く**。違反を入れて検出を確かめるだけでは、常に検出する実装(偽陽性)を通してしまう。
- テスト名は日本語で、何が成り立つべきかを書く(`test_状態が無ければ何もしない`)。Python の識別子に使えない記号(半角スペース・括弧)を含めない。
