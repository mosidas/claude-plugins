---
name: track
description: dive で進める作業を backlog のタスクと PR に結びつける連携の層。/dev:dive の起動時に hook が本文を注入する。会話の要約の後の再開の手順も持つ。
disable-model-invocation: true
---

# backlogとGitHub flowとの連携

diveで進める作業をbacklogのタスクとPRに結びつける。diveのplaybookの手順に、次の手順を追加する。backlogのコマンドは、セッションを始めたディレクトリで実行する。worktreeの中では実行しない。

## 1. タスクを決める

playbookを開く前に行う。

1. hookが注入の冒頭に書いたBacklog.mdの状態に従う。状態が無いか「確かめられない」なら、自分で `backlog task list --plain` を実行して決める。出力が `No Backlog.md project found` で終わるかbacklogコマンドが無ければ、Backlog.mdは初期化されていない。初期化されていないと分かったら、次のツールを呼ぶ前に、本人への1行目として「Backlog.mdが初期化されていないため、タスクの起票を飛ばし、PRだけで進めます。」と書く。最後の報告にも同じ文を書く(過去形でよい)。以後は1. の残りと2. を省き、3. のタスクの操作を省く。
2. `backlog task list --plain` で一覧を取る。依頼が既存のタスクのidを名指すか、一覧に同じ作業のタスクがあれば、そのタスクに結びつけ、`backlog task edit <id> -s "In Progress"` にする。無ければ `backlog task create "<題>" -d "<目的と完了条件>" -s "In Progress" --plain` で1件起票する。
3. 結びつけたタスクのidを本人への最初の返答に書く。

## 2. 経過を書く

節目ごとに、`backlog task edit <id> --append-notes "<したこと・決めたこと・所在>"` で1件ずつ追記する。節目は、タスクを決めた・ブランチを切った・設計を決めた・PRを作った・ゲートの判定が出た・マージした・中断したときである。所在には、コミットのSHA・PRのURL・ファイルを書く。`--notes` は既存のNotesを置き換えるので使わない。`backlog/` の下のファイルの変更はPRのコミットに入れない。

## 3. ブランチ・PR・ゲート・マージ

この順で進める。

1. ブランチの名前を `<type>/<TASK-id>-<slug>`(例: `feat/TASK-12-export-csv`)にする。タスクが無ければ `<type>/<slug>` にする。worktreeで作業するときも、この名前のブランチを切る。
2. タスクがあれば、PRの本文に `タスク: <TASK-id>` の行を書く。
3. PRを作った後、マージの前に、サブエージェント `dev:gate` を `run_in_background: false` で起動する。渡すのは、リポジトリの絶対パス・baseのref・PR本文のファイルである。PR本文のファイルは `gh pr view <番号> --json body -q .body` で書く。「差し戻し」なら直してpushし、ゲートをやり直す。ゲートの後にPRの本文かコミットを変えたら、ゲートをやり直す。
4. ゲートが「マージ可」を返したら、本人にマージの承認を求める。依頼がマージまで含んでいれば、それを承認とみなす。承認を求める報告(承認とみなしたときはマージの後の報告)に、ゲートの判定の `- 点検:` の行を書き換えずに写す。承認があれば `gh pr merge` だけでマージし、`gh pr view <番号> --json state -q .state` が `MERGED` を返したら `backlog task edit <id> -s Done` にする。`gh pr merge` が拒まれたとき、`merge_gate.py` のhookがゲートのやり直しを求めたのなら3. に戻る。それ以外の権限(auto modeの分類器など)で拒まれたなら、別の手段で回避せず、PRのURLとマージのコマンドを本人に渡して止まり、タスクをDoneにしない。

## 4. 再開する

会話の要約・中断・別のセッションからの引き継ぎの後は、次の順で再開点を決めてから続ける。

1. `backlog task <id> --plain` でNotesを読む。タスクが無いときは、PRの本文と `gh pr view` の結果から決める。
2. `git branch --list '*/<TASK-id>-*'` でブランチを探す。`*<TASK-id>*` ではTASK-27がTASK-270のブランチにも当たる。タスクが無いときは、PRのheadRefName(`gh pr view <PR 番号> --json headRefName`)をブランチにする。`git log --oneline <base>..<ブランチ>`・`git status`・`git stash list`・`gh pr view <ブランチ> --json number,state` で実物を確認する。
3. そのブランチで作ったstashがあれば、作業ツリーに戻す。そのブランチのstashは `git stash list | grep -F -e ': On <ブランチ>:' -e ': WIP on <ブランチ>:'` の行である。ほかのブランチのstashは別の作業の変更なので戻さない。Notesと実物から済んだことを決め、繰り返さずに続ける。
