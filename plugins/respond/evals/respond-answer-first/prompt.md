---
description: ファイル無しで答えられる短い作業依頼に、前置きと締めの定型句を付けず、答え(実行するコマンド)から始め、敬体で書くか
tags: [respond, cheap]
runs: 3
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

直前のコミットのメッセージだけ直したい。新しいメッセージは「fix: README の誤字を直す」にしたい。まだ push していない。このセッションからはリポジトリに触れない。手元で実行するコマンドを教えてほしい。
