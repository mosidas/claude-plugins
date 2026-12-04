---
name: track
description: dive で進める作業を backlog のタスクと PR に結びつける連携の層。/dev-skills:dive の起動時に hook が本文を注入する。会話の要約の後の再開の手順も持つ。
disable-model-invocation: true
---

# backlog と GitHub flow との連携

dive で進める作業を backlog のタスクと PR に結びつける。dive の playbook の手順に、次の手順を追加する。backlog のコマンドは、セッションを始めたディレクトリで実行する。worktree の中では実行しない。

## 1. タスクを決める

playbook を開く前に行う。

1. hook が注入の冒頭に書いた Backlog.md の状態に従う。状態が無いか「確かめられない」なら、自分で `backlog task list --plain` を実行して決める。出力が `No Backlog.md project found` で終わるか backlog コマンドが無ければ、Backlog.md は初期化されていない。初期化されていないと分かったら、次のツールを呼ぶ前に、本人への 1 行目として「Backlog.md が初期化されていないため、タスクの起票を飛ばし、PR だけで進めます。」と書く。最後の報告にも同じ文を書く(過去形でよい)。以後は 1. の残りと 2. を省き、3. のタスクの操作を省く。
2. `backlog task list --plain` で一覧を取る。依頼が既存のタスクの id を名指すか、一覧に同じ作業のタスクがあれば、そのタスクに結びつけ、`backlog task edit <id> -s "In Progress"` にする。無ければ `backlog task create "<題>" -d "<目的と完了条件>" -s "In Progress" --plain` で 1 件起票する。
3. 結びつけたタスクの id を本人への最初の返答に書く。

## 2. 経過を書く

節目ごとに、`backlog task edit <id> --append-notes "<したこと・決めたこと・所在>"` で 1 件ずつ追記する。節目は、タスクを決めた・ブランチを切った・設計を決めた・PR を作った・ゲートの判定が出た・マージした・中断したときである。所在には、コミットの SHA・PR の URL・ファイルを書く。`--notes` は既存の Notes を置き換えるので使わない。`backlog/` の下のファイルの変更は PR のコミットに入れない。

## 3. ブランチ・PR・ゲート・マージ

この順で進める。

1. ブランチの名前を `<type>/<TASK-id>-<slug>`(例: `feat/TASK-12-export-csv`)にする。タスクが無ければ `<type>/<slug>` にする。worktree で作業するときも、この名前のブランチを切る。
2. タスクがあれば、PR の本文に `タスク: <TASK-id>` の行を書く。
3. PR を作った後、マージの前に、サブエージェント `dev-skills:gate` を `run_in_background: false` で起動する。渡すのは、リポジトリの絶対パス・base の ref・PR 本文のファイルである。PR 本文のファイルは `gh pr view <番号> --json body -q .body` で書く。「差し戻し」なら直して push し、ゲートをやり直す。ゲートの後に PR の本文かコミットを変えたら、ゲートをやり直す。
4. ゲートが「マージ可」を返したら、本人にマージの承認を求める。依頼がマージまで含んでいれば、それを承認とみなす。承認を求める報告(承認とみなしたときはマージの後の報告)に、ゲートの判定の `- 点検:` の行を書き換えずに写す。承認があれば `gh pr merge` だけでマージし、`gh pr view <番号> --json state -q .state` が `MERGED` を返したら `backlog task edit <id> -s Done` にする。`gh pr merge` が拒まれたとき、`merge_gate.py` の hook がゲートのやり直しを求めたのなら 3. に戻る。それ以外の権限(auto mode の分類器など)で拒まれたなら、別の手段で回避せず、PR の URL とマージのコマンドを本人に渡して止まり、タスクを Done にしない。

## 4. 再開する

会話の要約・中断・別のセッションからの引き継ぎの後は、次の順で再開点を決めてから続ける。

1. `backlog task <id> --plain` で Notes を読む。タスクが無いときは、PR の本文と `gh pr view` の結果から決める。
2. `git branch --list '*/<TASK-id>-*'` でブランチを探す。`*<TASK-id>*` では TASK-27 が TASK-270 のブランチにも当たる。タスクが無いときは、PR の headRefName(`gh pr view <PR 番号> --json headRefName`)をブランチにする。`git log --oneline <base>..<ブランチ>`・`git status`・`git stash list`・`gh pr view <ブランチ> --json number,state` で実物を確かめる。
3. そのブランチで作った stash があれば、作業ツリーに戻す。そのブランチの stash は `git stash list | grep -F -e ': On <ブランチ>:' -e ': WIP on <ブランチ>:'` の行である。ほかのブランチの stash は別の作業の変更なので戻さない。Notes と実物から済んだことを決め、繰り返さずに続ける。
