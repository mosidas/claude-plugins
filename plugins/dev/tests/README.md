# スクリプトの単体テスト

devプラグインが同梱するhooksに対する単体テスト。標準ライブラリの `unittest` だけを使い、追加インストールなしで実行できる(hooksが標準ライブラリのみで動く規律と揃える)。

## 1. 実行

リポジトリのルートで実行する。全ディレクトリのテストを走らせるときは、ルートの `tests/README.md` 1. のコマンドを実行する。

```sh
python3 -m unittest discover -s plugins/dev/tests -t plugins/dev/tests
```

個別のファイルだけを走らせるときは次のようにする。

```sh
python3 -m unittest discover -s plugins/dev/tests -t plugins/dev/tests -p test_merge_gate_hook.py
```

## 2. 構成

| ファイル | 対象 | 主な検査 |
| :-- | :-- | :-- |
| `helpers.py` | — | 一時ディレクトリを持つテストの基底、テストのgitに渡す環境(`git rev-parse --local-env-vars` の変数を外す)、検査のhookをサブプロセスで走らせる基底(状態の置き場・diveの目印・PATHの先頭の偽のgh) |
| `test_guard_bash_hook.py` | `hooks/guard_bash.py` | ゲートの中の代入していない `$W`・`$C` の参照と、timeout 600000未満か背景のCodexの段の拒否と、同じコマンドの代入・引用符の中・別の名前・ゲートの外の素通し、diveの目印が無ければbacklog・git・ghを見ないこと、別のリポジトリとlinked worktreeのbacklogの拒否と、セッションを始めたディレクトリ・その中・戻る `cd` の素通し、未初期化のセッションの起票と編集の拒否、`--notes` の拒否と `--append-notes` の素通し、PRのブランチのコミットに入る `backlog/` の変更(`-a`・`git add -A`・`git add backlog`・パスの指定・ステージ済み)の拒否と、既定のブランチ・ほかのファイルだけのコミットの素通し、規則に合わないブランチ名とタスクのidを持たないブランチ名のPRの拒否、本文に `タスク:` の行が無いPRの拒否と本文のファイル・ヒアドキュメント・本文を変えない `gh pr edit` の素通し、本文を読めないPRの作成の知らせ、`gh api` のマージと既定のブランチへのpushの知らせ、MERGEDでないPRのタスクのDoneの拒否とPRが無い・引けないときの確認、Bash以外と読めない入力の素通し、中身を書かない記録、hooks.jsonの登録 |
| `test_guard_gate_hook.py` | `hooks/guard_gate.py` | バックグラウンドのゲートの起動と、作業ツリーと本文のファイルの絶対パスが無い起動の拒否、入力がそろった起動の素通しと作業ツリーの控え、originがgithub.comでなければghを呼ばないこと、PRのheadと違うHEAD・PRの本文と違う本文のファイルの拒否と、帰属の行だけが違う本文・PRを引けないときの素通し、diveのセッションのゲートの起動の記録、判定形式どおりの報告と指摘のある差し戻しの素通しと点検の行の記録、判定の行・見出し・指摘の行・空の節・判定と件数・置き場所の行・Wの無い置き場所・点検の行の形の拒否、Codexの段の出力と違う点検の行・結果の無い2席・起動の後の指摘のファイルの変更の拒否、2回止めた後の素通し、作業ツリーの変化の知らせ、ゲートでない報告の素通し、SubagentStopの1回だけの拒否、hooks.jsonの登録 |
| `test_dive_checks_hook.py` | `hooks/record_dive.py`・`hooks/inject_kickoff.py`・`hooks/guard_dive_tools.py`・`hooks/guard_dive_reply.py`・`hooks/inject_dive_layers.py` の目印 | In Progressで起票か編集したタスクの結びつけと、そうでない起票と編集の素通し、節目のコマンドの後の追記の促しと、タスクが無い・同じコマンドで追記した・節目でないときの素通し、PRの作成・読んだスキル・ドメインの文書の記録、ドメインの文書の絶対パスと読んだスキルのキックオフへの注入と、文書が無いときの後半の2文、読むだけのサブエージェントとdiveの外の素通し、未初期化を書く前のツールの1回だけの知らせと、書いた後・サブエージェント・記録が無いときの素通し、`docs/domain/` への書き込みの確認とほかの場所の素通し、最初の書き込みの1回だけの知らせ、マージ可の後の点検の行の無い応答の1回だけの拒否と、写した応答・差し戻しの素通し、タスクのid・起票を飛ばす文・ゲートの起動の書き忘れの知らせ、diveの起動の目印と状態の書き込みと注入の本文のプラグインのパスの置き換え、hooks.jsonの登録 |
| `test_gate_script.py` | `scripts/gate.py` | prepareの段のhead・基点・範囲・2つの写しの出力と対象の作業ツリーを変えないこと、baseが無い・相対パス・写しを作れないときに置き場所を残さず止まること、Codexの段の指摘のファイルと意図のファイルが無いか空なら起動しないこと、PATHに無い・終了コード・空の結果・時間切れの理由の点検の行、固定した引数と範囲と意図を埋めた課題(Claudeの席の指摘を含まない)、prepareの段の出力でないWを受け付けないこと、後始末の段が写しだけを削除すること、課題文がgate.mdの席の課題の文であること |
| `test_resume_script.py` | `scripts/resume.py` | タスクのidからNotesとそのタスクのブランチ(TASK-27でTASK-270を拾わない)とそのブランチのstashだけを出すこと、PR番号からheadRefNameのブランチを出すこと、取れないものは理由を書いて続けること、使い方の誤り |
| `test_reread_notes_hook.py` | `hooks/inject_reread_notes.py` | `source` がcompactのときだけ `backlog task list --status "In Progress" --json` を入力のcwd(無ければ `CLAUDE_PROJECT_DIR`)で1回呼び、一覧を更新の新しい順(updatedAt、無ければcreatedAt)に20件まで(超えた分は「ほかN件」の行、タイトルは200字まで)添えた指示を注入すること、一覧ありと一覧なしの指示が指す再開の手順(`skills/track/SKILL.md` の4.)が絶対パスで実在すること、ほかのsourceとsource無しでは何も出さずCLIを呼ばないこと、0件では何も出さないこと、CLIが無い・非0の終了・cwdが使えないときは何も出さず標準エラーにerror.typeを書くこと、打ち切りと想定外の形の出力(JSONでない・kindが違う・tasksがlistでない・idかtitleが文字列でない・不正なUTF-8)では一覧なしの指示を出すこと、idとタイトルの改行と行の区切りの文字で偽の行を注入できないこと、標準エラーにタイトル・パス・CLIの出力を書かないこと、想定外の例外では終了コード1で標準エラーに例外の型名だけをUTF-8で1行書くこと、読めない標準入力の素通し、符号化が日本語を表せないときのASCIIのJSON、実物のCLI(あるとき)のIn Progressのタスクの注入、hooks.jsonのSessionStartにmatcherがcompactの要素があること |
| `test_dive_layers_hook.py` | `hooks/inject_dive_layers.py` | UserPromptExpansionの `dev:dive` の起動で、PREFACEとBacklog.mdの状態の行と、`skills/track/SKILL.md` の4つの見出しと `skills/domain/SKILL.md` の5つの見出しと `skills/standards/SKILL.md` の2つの見出しを含みfrontmatterを含まない本文を注入すること、状態の行がCLIの0の終了で使える・非0の終了とPATHに無いCLIで初期化されていない・3秒を超える応答と想定外の形の出力と使えないcwdで確認できないになり、使える以外では標準エラーに `inject_dive_layers:` で始まるerror.typeの行を書くこと、CLIを入力のcwdで1回呼ぶこと、`dev:track`・UserPromptSubmit・command_name無しの起動と読めない標準入力では何も出さずCLIを呼ばないこと、track・domain・standardsの本文がこの順に並ぶこと、3つの層のSKILL.mdがすべて無いときと1つだけが無いときに何も出さずCLIを呼ばず標準エラーに `error.type=skill_unreadable` を書くこと、実物のCLI(あるとき)の初期化したプロジェクトで使える・未初期化で初期化されていないこと、hooks.jsonのUserPromptExpansionにmatcherが `^dev:dive$` の要素があること |
| `test_session_url_hook.py` | `hooks/guard_session_url.py` | コマンド文字列と本文ファイル(`-F`・`--file`・`--body-file`、空白を含むパス)にあるセッションURLと `Claude-Session:` の行の拒否、本文ファイルが読めないときの拒否、同じコマンドのヒアドキュメントで書いた本文ファイルの素通しと、別のパス・コミットの後・展開する本文・ほかの方法・書いた後の書き換え・書いた後の場所の移動(`cd`・`-C`)と相対パス・追記・ヒアドキュメントの本文の中の `-F` での拒否、同じコマンドで直書きの値を代入した変数のパスの解決、標準入力と標準エラーの符号化が日本語を表せないときの拒否、`Co-Authored-By`・`Generated with`・`git log --grep`・`-F -`・Bash以外のツール・不正なJSONの素通し |
| `test_merge_gate_hook.py` | `hooks/merge_gate.py` | 記録(SubagentHandbackとSubagentStopのgateの報告の「マージ可」からの記録、`- 点検: Claude だけ(…)` を含むgateの「マージ可」の記録と同じPRのマージの通過、2回の取り込みでも1つの記録、gateの「差し戻し」での同じSHAの記録の削除と別のSHAの記録を削除しないこと、旧形式・相対パス・HEADの不一致・originが無い・本文案が読めない・256 KiBを超える本文案で記録しないこと、リンクのパスに書かないこと、ログに本文と報告の中身とoriginのURLを書かないこと、所有者だけの権限)と照合(変更の無いPRを何も出力せずに通すこと、記録が無いPRとゲートの後のコミットの追加と本文の追記のdeny、PRを特定できない・シェルや起動役に渡した・github.com以外のhost・gh pr viewが失敗した・記録の置き場(`CLAUDE_PLUGIN_DATA` が無い・merge-gateがリンク)を使えない・照合の内部エラーでのask、PRの指定と `-R` と前置きの代入の受け渡し、`cd` の行き先での照合とCDPATHでのask、1つのコマンドの複数のマージの強いほうの判定、mainを競合なしで取り込んだだけのPRの通過と、取り込みの後の本文の追記・競合を手で解消した取り込み・別の変更を追加した取り込み・mainでない枝の取り込み・git replaceで取り込みに見せたコミット・21回目の取り込みのdeny)、gitのhookの中でテストを走らせても環境のGIT_DIRのリポジトリを変えないこと、hooks.jsonのPreToolUse(Bash)に `guard_session_url.py` と並べて登録すること |

## 3. 書き方の規律

- **一時ディレクトリで自己決着させる**。リポジトリ内のファイルを書き換えるテストを書かない。
- **exit codeとエラーメッセージはサブプロセスで確認する**。hookは `sys.exit` を呼ぶため、関数を直接呼ぶと処理が中断する。
- **検出できることと誤検出しないことを対で書く**。違反を入れて検出を確認するだけでは、常に検出する実装(偽陽性)を通してしまう。
- テスト名は日本語で、何が成り立つべきかを書く(`test_状態が無ければ何もしない`)。Pythonの識別子に使えない記号(半角スペース・括弧)を含めない。
