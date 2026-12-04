# dev-skills

Claude Code の 8 つのプラグイン(dev-skills・doc と、標準のプラグイン secure・a11y・http-api・observe と、流行のプラグイン design-ui・tooling)を登録するマーケットプレイスである。プラグインは別々に有効・無効にできる。

dev-skills は、開発作業で使うスキルとサブエージェントを提供し、`/dev-skills:dive` の起動時に Backlog.md の状態と backlog・GitHub flow との連携の層とドメインの層を注入し、会話の要約の後に In Progress のタスクの Notes を読み直す指示を注入し、コミットと PR 本文のセッション URL を拒否する hooks も提供する。ゲート(gate・gate-reviewer)の判定を記録し、`gh pr merge` の前にゲートの記録と照合する hook もある。planner を起動していないセッションの 2 ステップ以上の implementer の起動を止める hook もある。

doc は、文書・応答・図を書くスキルを提供し、セッション開始時に respond を注入し、日本語 Markdown を書き込むたびに検査し、sed・perl・python のコマンドで .md を書き換える前に止め、本人への質問をまとめたフォームを出す前に止める hooks も提供する。応答の最後の「次:」の行が記号で名付けた案を選ばせるときに完了を止める hook もある。応答に読み手が持たない文脈に頼る語(番号だけの並び・名前の無い識別子・調べた範囲の無い否定の断定)があれば、同じターンの続きの応答で直させる hook もある。

標準のプラグインは、それぞれ同名のスキルを 1 つ提供する。スキルは準拠する標準(secure は OWASP ASVS 5.0、a11y は WCAG 2.2 AA、http-api は RFC 9110・RFC 9457・OpenAPI 3.1、observe は OpenTelemetry semantic conventions 1.45.0)を名指し、準拠と言うために確かめることを示す。標準の本文は書き写さない。

流行のプラグインも、それぞれ同名のスキルを 1 つ提供する。スキルは、主流を調べる手順(何を見て主流と判断するか)と主流から外れるときの決まりだけを持つ。design-ui は画面の見た目と UI の部品・書き方を、tooling は道具(言語の版・ライブラリ・ビルド・テスト・CI など)と書き方を扱う。

## 1. 提供するもの

| 構成要素 | プラグイン | 種別 | 役割 |
| :-- | :-- | :-- | :-- |
| `develop` | dev-skills | スキル | 実装タスクを要件の確認から計画・実装・点検・PR・CI の確認まで進める統括の手順 |
| `specify` | dev-skills | スキル | 曖昧な着想を本人との対話で聞き出し、build がタスクに分解できる PRD(製品要求仕様書)に書く手順 |
| `interview` | dev-skills | スキル | 着手の前に本人から「何を作るか」「誰に何を判断してもらうか」を 1 問ずつ聞き出す聞き方と問いの型 |
| `build` | dev-skills | スキル | PRD から起こした複数のタスクを develop で 1 つずつ PR まで進める外側のループ |
| `retro` | dev-skills | スキル | 本人とレビューの指摘の原因を判定し、dev-skills の改善タスクを起票する手順 |
| `explain` | dev-skills | スキル | コードを変えずに読み取りだけで調べ、仕組み・経緯・学び・再開の問いに答える手順 |
| `verify` | dev-skills | スキル | 実アプリを利用者と同じ経路で動かして証拠を取る手引き `docs/verify/` を、対象リポジトリに生成して保守する手順 |
| `planner`・`implementer`・`reviewer`・`gate-reviewer` | dev-skills | サブエージェント(`plugins/dev-skills/agents/`) | develop が起動する 4 つの役割(計画・ステップの実装・ステップの点検・push 前のブランチ全体の点検) |
| `gate` | dev-skills | サブエージェント(`plugins/dev-skills/agents/`) | PR を作った後・マージの前に、Claude と Codex CLI の 2 席で同じ差分を独立に点検し、実行で確かめた指摘を両方・片方だけに分けて「マージ可」か「差し戻し」を返すゲート |
| `ponytail` | dev-skills | スキル | そもそも作るかを問い、既存のものを先に使い、動く最小の差分で終えるコードの規範 |
| `recover` | dev-skills | スキル | プロダクト品質のコードで、失敗したときの挙動として何を決めれば十分かを定める規範 |
| `dive` | dev-skills | スキル(`plugins/dev-skills/pstack/skills/`) | 上流の pstack の統括のモード。依頼に合う playbook の手順を Todo に展開し、サブエージェントに委ねながら進める。`/dev-skills:dive` で起動したときだけ働く |
| `track` | dev-skills | スキル | dive で進める作業を backlog のタスクと PR に結びつける連携の層。タスクの決め方・経過の書き方・ブランチと PR とゲートとマージの順序・再開の手順を持つ。自動では読み込まれず、`/dev-skills:dive` の起動時に hook が本文を注入する |
| `domain` | dev-skills | スキル | 対象リポジトリの `docs/domain/` に本人が書いたドメインの用語と規則に従わせる層。読む・従う・新しい用語と状態と規則を本人に聞く・コードと文書の食い違いの扱い・サブエージェントへの渡し方を持つ。自動では読み込まれず、`/dev-skills:dive` の起動時に hook が本文を注入する |
| `standards` | dev-skills | スキル | 標準のプラグイン(secure・a11y・http-api・observe)と流行のプラグイン(design-ui・tooling)のスキルのうち、セッションのスキルの一覧にある(有効な)ものだけを dive の統括に読ませ、書くサブエージェントにも渡させる標準と流行の層。自動では読み込まれず、`/dev-skills:dive` の起動時に hook が本文を注入する |
| pstack の 49 スキル・`poteto-agent`・`comment-sicko` | dev-skills | スキル・サブエージェント(`plugins/dev-skills/pstack/`) | 上流の pstack から英語の本文のまま取り込んだ原則ごとのスキル・状況スキルと、dive と no-comments が起動するサブエージェント。スキルは自動では読み込まれず、dive が手順の中で読むか、`/dev-skills:<名前>` で呼んだときに働く。取り込み方と見送ったスキルは 6.3.(pstack の同期)にある |
| `write-doc` | doc | スキル | 日本語の開発文書・技術文書を書く・推敲する・リライトするときの規範 |
| `write-slide` | doc | スキル | プレゼン資料・説明資料のスライド構成を作る・点検するときの入口 |
| `write-message` | doc | スキル | 他者へ送る短い日本語メッセージを敬語で書く・直すときの規範 |
| `respond` | doc | スキル | 会話の応答を、読み手が行動できる形に組み立てる規範 |
| `draw-diagram` | doc | スキル | 説明のための図を、`.mmd` で構造を固めてから SVG に描く作図の規範 |
| `write-page` | doc | スキル | HTML で配布する 1 ページの説明資料を作る・直すときの入口 |
| `secure` | secure | スキル | OWASP ASVS 5.0 に準拠させる手順。変更が触れる章の要件を ID で挙げ、満たすことを確かめる |
| `a11y` | a11y | スキル | WCAG 2.2 AA に準拠させる手順。変更した画面に当たるレベル A・AA の達成基準を、自動の検査と手での操作で確かめる |
| `http-api` | http-api | スキル | RFC 9110・RFC 9457・OpenAPI 3.1 に準拠させる手順。メソッドの安全と冪等・再試行・ステータスコード・problem details の応答・契約の文書と実装の一致を確かめる |
| `observe` | observe | スキル | OpenTelemetry semantic conventions 1.45.0 に準拠させる手順。計装の名前と属性が規約と一致することを、テストか exporter の出力で確かめる |
| `design-ui` | design-ui | スキル | 画面の見た目と UI の部品・書き方を主流で決める手順。対象リポジトリのデザインシステム・プラットフォームの公式の指針・保守の止まったものを除いた採用の数の順に調べ、採用したものと根拠を報告する |
| `tooling` | tooling | スキル | 道具と書き方を主流で選ぶ手順。公式の推奨・保守の止まったものを除いた採用の数の順に調べ、採用した道具と根拠を報告する |
| `plugins/doc/hooks/inject_respond.py` | doc | hook(SessionStart) | セッション開始時に `plugins/doc/skills/respond/SKILL.md` の本文を注入する |
| `plugins/dev-skills/hooks/inject_reread_notes.py` | dev-skills | hook(SessionStart の compact) | 会話の要約の後に、In Progress のタスクの一覧と、要約に書かれたタスクの Implementation Notes を読み直す指示を注入する |
| `plugins/dev-skills/hooks/inject_dive_layers.py` | dev-skills | hook(UserPromptExpansion) | `/dev-skills:dive` の起動時に、Backlog.md の状態の行と `plugins/dev-skills/skills/track/SKILL.md`・`plugins/dev-skills/skills/domain/SKILL.md`・`plugins/dev-skills/skills/standards/SKILL.md` の本文を注入する |
| `plugins/dev-skills/hooks/guard_session_url.py` | dev-skills | hook(PreToolUse) | コミットと PR 本文に入るセッション URL を実行前に止める |
| `plugins/doc/hooks/guard_md_rewrite.py` | doc | hook(PreToolUse) | sed・perl・python のコマンドで `.md`・`.markdown` を書き換える操作を実行前に止め、Edit か Write で直すよう返す |
| `plugins/doc/hooks/guard_ask_one_question.py` | doc | hook(PreToolUse) | 本人への質問を 2 問以上まとめた AskUserQuestion を、フォームを出す前に止める |
| `plugins/doc/hooks/inspect_write.py` | doc | hook(PostToolUse) | 日本語 Markdown の書き込み直後に `lint.py` を実行し、検出があれば書き直しを促す警告を、見出しが 10 を超える文書では推敲の分担の通知を返す(通知は同じファイルに対して状態ファイルが削除されるまで初回だけ出す。Stop は重大カテゴリの検出が残っていない完了のときに状態ファイルを削除するので、通常は 1 回の応答につき初回だけになる。検出が残ったままブロックの上限に達すると、重大カテゴリの検出がすべて解消された完了(状態ファイルの削除)まで再び出ない) |
| `plugins/doc/hooks/inspect_stop.py` | doc | hook(Stop) | セッション完了時に再検査し、重大カテゴリの検出が残るあいだ完了を差し戻す |
| `plugins/doc/hooks/guard_next_line.py` | doc | hook(Stop) | 応答の最後の「次:」の行が記号で名付けた案を選ばせていれば完了を止め、選択肢ごとに中身を書いた「次:」の行への書き直しを求める |
| `plugins/doc/hooks/guard_reader_context.py` | doc | hook(Stop) | 応答の番号だけの並び・名前の無い識別子・調べた範囲の無い否定の断定を検出し、同じターンの続きの応答で直した文だけを書かせる |
| `plugins/dev-skills/hooks/merge_gate.py` | dev-skills | hook(PreToolUse・PostToolUse・SubagentStop) | ゲート(gate・gate-reviewer)の判定を記録し、`gh pr merge` の前に PR の head と本文を記録と照合する |
| `plugins/dev-skills/hooks/planner_gate.py` | dev-skills | hook(PreToolUse・SubagentStart) | planner の起動をセッションごとに記録し、planner を起動していないセッションの 2 ステップ以上の計画の implementer の起動を止める |

スキルは Claude Code が用途を判断して自動で読み込む。`/<プラグイン名>:<スキル名>`(`/dev-skills:develop`・`/doc:write-doc`)で明示的に呼んでもよい。サブエージェントは `dev-skills:planner` のように plugin 名つきで起動する。respond は SessionStart hook が常時適用する。hooks に呼び出しの操作はない。プラグインを有効にしたセッションでは、次のときに自動で発火する。

- セッション開始
- 会話の要約の後
- `/dev-skills:dive` の起動
- `git commit`・`gh pr create`・`gh pr edit`・`gh pr merge` の実行前
- sed・perl・python で .md を書き換えるコマンドの実行前
- AskUserQuestion の実行前
- planner の起動
- implementer の起動の前
- ゲート(gate・gate-reviewer)の報告の受け取り
- 日本語 Markdown の書き込み
- セッション完了

依頼は次のように書く。統括は依頼を要件の 4 行にまとめて確認する。4 行の形式は `plugins/dev-skills/skills/develop/references/requirements.md` にある。

- 目標と確かめ方を自分の言葉で書く。確かめ方は合否が付く形(実行するコマンド・見る値・開く画面)にする。「良くして」には合否が付かない。
- 見たい証拠を書く(コマンドの出力・画面の撮影・変更の前後の数値)。書かないとビルドが通ったという報告だけで終わることがある。
- 既に知っていることと制約を書く。症状・再現の手順・ログの行・リンクは調べ直しを減らす。「先に再現する」「コードはまだ変えない」「挙動を変えない」のような制約は工程を変える。
- どう作るかと原因の仮説は最初に書かない。仮説を書くと調べる範囲がそこに狭まる。仮説は統括が 4 行と期待する最小の変更を示した後で伝える。
- スキル名を並べて手順を指図しない。工程の順序は develop が持つ。スキル名は特定の判断を変えたいときだけ書く。
- 話題を変えたら「新しいタスク」と書く。書かないと前のタスクの続きとして扱われることがある。

本人は原則の名前で軌道修正を指示でき、名前の一覧・適用する場面・規則の所在は ponytail 6.(原則の索引)にある。

## 2. 前提

- `uv` が使えること。`lint.py` は形態素解析に sudachipy を使い、依存は `uv run` がスクリプト先頭の宣言から解決する。`uv` が無い環境では hooks は検査を行わず、スキルは規範に沿って目視で点検する。
- `semantic.py`(文埋め込みで話題の平板さを検出する opt-in の検出器)だけは torch と sentence-transformers に依存し、初めて実行するときにモデル約 1GB をダウンロードする。hooks からは呼ばない。
- `draw-diagram` の `render.py` による PNG 出力は Google Chrome を必要とする(パスは環境変数 `CHROME_BIN` で変更できる)。Chrome が無い環境では `--png` を付けずに実行し、照合と検査だけを行う。Claude Code のサンドボックス内では Chrome が起動できないため、PNG 出力はサンドボックス外で実行する。
- `build` の反復は `backlog`(Backlog.md の CLI)・`gh` と、`claude` を使う。

## 3. 導入

```console
$ claude plugin marketplace add mosidas/dev-skills
$ claude plugin install dev-skills@mosidas
$ claude plugin install doc@mosidas
$ claude plugin install secure@mosidas
$ claude plugin install a11y@mosidas
$ claude plugin install http-api@mosidas
$ claude plugin install observe@mosidas
$ claude plugin install design-ui@mosidas
$ claude plugin install tooling@mosidas
```

プラグインは別々にインストールできる。パスで指す参照は「有効なら読む」の形にしてあり、doc が無効でもスキルはその参照を読まずに進む。ただし、dev-skills の複数のスキルは doc の write-doc・respond・write-message・draw-diagram を名前と節番号で引く。dev-skills だけを有効にすると、それらの手順が欠ける。そのため dev-skills を有効にするときは doc も有効にする。

標準のプラグイン(secure・a11y・http-api・observe)と流行のプラグイン(design-ui・tooling)はほかのプラグインのスキルを引かないので、プロジェクトで必要になるものだけを有効にしてよい。

設定ファイルで宣言してもよい。マーケットプレイスの宣言はユーザー設定(`~/.claude/settings.json`)に書く。ネットワーク上のマーケットプレイスはプロジェクト設定では信頼されないためである。

```json
{
  "extraKnownMarketplaces": {
    "mosidas": {
      "source": { "source": "github", "repo": "mosidas/dev-skills" }
    }
  }
}
```

プロジェクト単位の有効化は `.claude/settings.json` に書く。

```json
{
  "enabledPlugins": {
    "dev-skills@mosidas": true,
    "doc@mosidas": true
  }
}
```

標準と流行のプラグインもプロジェクトごとに切り替える。画面を持たない CLI のプロジェクトでは、そのプロジェクトの `.claude/settings.json` で a11y を無効にする。無効にしたプラグインのスキルは、そのプロジェクトのセッションのスキルの一覧に載らない。dive の統括は、標準と流行の層 standards に従い、標準と流行のスキルのうちこの一覧にある有効なものだけを読む。

```json
{
  "enabledPlugins": {
    "a11y@mosidas": false
  }
}
```

hooks はセッション開始時に読み込まれるため、有効化した後は新しいセッションから発火する。

## 4. hooks

| hook | プラグイン | 発火 | 動作 |
| :-- | :-- | :-- | :-- |
| SessionStart(すべての source) | doc | セッション開始時 | `plugins/doc/skills/respond/SKILL.md` の本文を frontmatter を除いて注入する |
| SessionStart(compact) | dev-skills | 会話の要約の後 | In Progress のタスクの一覧と、要約に書かれたタスクの Implementation Notes を読んで再開点を決めてから続ける指示を注入する |
| UserPromptExpansion(`^dev-skills:dive$`) | dev-skills | `/dev-skills:dive` の起動時 | Backlog.md の状態の行と track・domain・standards の本文を注入する |
| PreToolUse(Bash) | dev-skills | `git commit`・`gh pr create`・`gh pr edit` の実行前 | セッション URL か `Claude-Session:` の行があれば exit 2 で止め、理由を 1 行で返す |
| PreToolUse(Bash) | doc | sed・perl・python で `.md`・`.markdown` を書き換えるコマンドの実行前 | exit 2 で止め、前後の文を読んで Edit で 1 か所ずつ直すか、直した全文を Write で書くよう 1 行で返す |
| PreToolUse(Bash) | dev-skills | `gh pr merge` の実行前 | PR の head と本文をゲート(gate・gate-reviewer)の判定の記録と照合する。記録どおりなら何も返さずに通し、記録が無いか、ゲートの後に本文を変えたかコミットを追加したなら deny してゲートでの点検のやり直しを求め、照合できなければ本人の確認(ask)を求める |
| PreToolUse(AskUserQuestion) | doc | AskUserQuestion の実行前 | `questions` が 2 問以上なら deny し、1 問ずつ聞くよう理由を返す |
| PreToolUse(Agent) | dev-skills | implementer(`dev-skills:implementer`)の起動の前 | そのセッションで planner を起動しておらず、プロンプトの計画のステップ数が 2 以上なら deny し、planner の起動・`planner の計画:` の行・1 ステップの変更なら `ステップ 1/1` の行を求める理由を返す |
| PostToolUse(SubagentHandback) | dev-skills | ゲート(gate・gate-reviewer)が SubagentHandback で報告を返した直後 | 報告の「## 判定」を読み、「マージ可」なら記録を書き、「差し戻し」なら同じ SHA の記録を削除する |
| PostToolUse(Write / Edit / MultiEdit / NotebookEdit) | doc | 日本語 Markdown の書き込み直後 | `lint.py` を `--json` で実行し、検出があるか、`lint.py` が分担の通知を出したとき(見出しが 10 を超える文書)に警告を返す。通知は同じファイルに対して状態ファイルが削除されるまで初回だけ出す。Stop は重大カテゴリの検出が残っていない完了のときに状態ファイルを削除するので、通常は 1 回の応答につき初回だけになる。検出が残ったままブロックの上限に達すると、重大カテゴリの検出がすべて解消された完了(状態ファイルの削除)まで再び出ない。書き込みは取り消さない |
| Stop | doc | セッション完了時 | そのセッションで検査したファイルを再検査し、重大カテゴリの検出が残るあいだ完了をブロックする |
| Stop | doc | 応答の完了時 | 最後の「次:」の行が記号で名付けた案を選ばせていれば、1 ターンに 1 回だけ完了をブロックし、中身を書いた「次:」の行への書き直しを求める |
| Stop | doc | 応答の完了時 | 番号だけの並び・名前の無い識別子(`TASK-n`・`#n`)・調べた範囲の無い否定の断定があれば、当たった語と直し方を additionalContext で返し、1 ターンに 1 回だけ同じターンを続けさせる。build の反復では動かない |
| SubagentStart(planner) | dev-skills | planner(`dev-skills:planner`)の起動時 | そのセッションに planner を起動した印を残す |
| SubagentStop(gate・gate-reviewer) | dev-skills | gate(matcher `^dev-skills:gate$`)か gate-reviewer(matcher `^dev-skills:gate-reviewer$`)の終了時 | PostToolUse(SubagentHandback)と同じく判定を記録する。同じ判定を 2 回読んでも記録は 1 つである |

`inject_reread_notes.py`(SessionStart(compact))は、会話の要約の後の作業を track 4.(再開する)の手順に戻す。hook は `backlog task list --status "In Progress" --json` を入力の `cwd` で走らせ、`cwd` が使えなければ `CLAUDE_PROJECT_DIR` で走らせる。環境に `BACKLOG_CWD` があれば、backlog CLI は `cwd` でなくその値のプロジェクトを読む。プロジェクトを上のディレクトリへたどって探すのは CLI に任せる。一覧は更新の新しい順に 20 件まで並べ、残りは件数だけを書く。標準入力の JSON は、環境の符号化(`PYTHONIOENCODING`・ロケール)に依らず UTF-8 として読み、出力は ASCII の JSON で書く。hook は指示を注入するだけで、Notes を読んだかを確かめない。

`inject_reread_notes.py` は次のときに何も注入しない。

- In Progress のタスクが 0 件である。
- `cwd` と `CLAUDE_PROJECT_DIR` がどちらも使えない。
- backlog CLI を起動できない。
- backlog CLI が 0 以外の終了コードで終わった。

CLI が 3 秒以内に応答しないときと、出力が想定の形でないときは、一覧なしの固定の指示を注入する。一覧を取らなかったときは、理由を `error.type` 付きの 1 行で標準エラーに書く。

`inject_dive_layers.py`(UserPromptExpansion)は、dive の playbook の手順に、backlog のタスクと PR を結びつける track の手順と、対象リポジトリの `docs/domain/` の用語と規則に従わせる domain の手順と、有効な標準と流行のスキルだけを読ませる standards の手順を併せて適用させる。track・domain・standards の本文は、frontmatter を除いてこの順に 1 つの注入に連ねる。hook は `inject_reread_notes.py` と同じく `backlog task list --status "In Progress" --json` を入力の `cwd`(使えなければ `CLAUDE_PROJECT_DIR`)で走らせ、結果から Backlog.md の状態を次の 3 つに分ける。状態の行を 3 つの層の本文の前に書く。

| 状態 | 条件 |
| :-- | :-- |
| 使える | CLI が 0 で終わり、出力が想定の形である |
| 初期化されていない | CLI が 0 以外の終了コードで終わった(未初期化のプロジェクトでは `No Backlog.md project found` で終わる)か、CLI を起動できない |
| 確かめられない | CLI が 3 秒以内に応答しない・出力が想定の形でない・`cwd` と `CLAUDE_PROJECT_DIR` がどちらも使えない |

状態が使える以外のときは、理由を `error.type` 付きの 1 行で標準エラーに書く。次のときは何も注入せず、CLI も呼ばない。

- 起動したコマンドが `/dev-skills:dive` でない。
- 標準入力が読めない。
- track・domain・standards の SKILL.md のどれかが読めない(標準エラーに `error.type=skill_unreadable` を書く)。

`guard_session_url.py`(PreToolUse(Bash))の対象は、`git commit`(`git -C <path> commit` を含む)・`gh pr create`・`gh pr edit` を含む Bash のコマンドである。`claude.ai/code/session_` の URL と `Claude-Session:` の行(大文字と小文字を区別しない)を、コマンド文字列全体と、`-F`・`--file`・`--body-file` で渡した本文ファイルから探す。相対パスは `cwd` から解決し、`-` は読まない。`Co-Authored-By` と `Generated with` の行は止めない。再利用するメッセージ(`--amend --no-edit`・`-C <commit>`)と、中身がコマンド文字列に現れない `--body "$(cat body.md)"`・`-m "$(cat msg.txt)"` は検査しない。

`guard_session_url.py` は、対象と判定したコマンドを、本文が読めないときや検査に失敗したときも止める(fail-closed)。同じコマンドで作ったファイルや `cd` のあとの相対パスも止まるため、先に作って絶対パスで渡す。標準入力の JSON は、環境の符号化(`PYTHONIOENCODING`・ロケール)に依らず UTF-8 として読む。

`guard_md_rewrite.py`(PreToolUse(Bash))は、`.md`・`.markdown`(大文字と小文字を区別しない)を書き換える Bash のコマンドを実行前に止める。`inspect_write.py` の検査は Edit と Write の書き込みにだけ掛かり、コマンドでの書き換えは検査を通らないためである。止めるときは exit 2 を返し、Edit で 1 か所ずつ直すか、直した全文を Write で書くよう 1 行で返す。対象は次の 3 つの形である。

- `sed -i`(`gsed` を含む)と `perl -i` の引数に、`.md`・`.markdown` で終わる語がある。`-i ''`・`-i.bak`・`--in-place`・`-Ei`・`-pi`・`-0pi` の書き方も読む。
- `find` の `-exec`・`-execdir`・`-ok`・`-okdir` と `xargs` が実行する `sed -i`・`perl -i` が `.md` を受け取る。書き込み先は、sed・perl の引数と、`-exec` を持つ find の始点と `-name`・`-path` などの値と、`xargs` より前の段の `find`・`git ls-files`・`ls`・`fd` の引数から探す。
- `python -c` の引数か、標準入力(ヒアドキュメント・here-string)で渡した python のコードが、`.md` に `write_text`・`write_bytes` するか、書き込みのモードで `open` する。コードは ast で読み、実行しない。

python 以外に渡したヒアドキュメントの本文と、引用符の中の字面(コミットメッセージ・`--append-notes` の文)はコマンドとして読まない。hook を避けるために組んだコマンドは対象の外とし、次の形も読まずに通す。

- スクリプトのファイル(`python3 fix.py README.md`)・`bash -c` と `sh -c` の中・パイプで python に渡したコード・`uv run python -c`
- リダイレクトと `tee` での書き込み
- 書き込み先が変数かコマンド置換の sed・perl(`for f in *.md; do sed -i ... "$f"; done`)と、`grep -l` で選んだファイルを受け取る `xargs sed -i`

逆に、`.md` のパスから作った別の拡張子のパスへの書き込み(`Path("a.md").with_suffix(".json").write_text(...)`)と、`sed -i -f fix.md a.py` のように `.md` で終わるスクリプトのファイルを渡す形は、`.md` を書き換えなくても止める。読まない形と誤って止める形をすべて確かめるときは、`plugins/doc/hooks/guard_md_rewrite.py` の `shortcut:` のコメントを読む。

hook は検査の設定(`inspection.config.json`)を読まず、`uv` も使わない。そのため、日本語文字の数・除外パターン・文書種別に依らず、すべての `.md`・`.markdown` が対象になる。

閉じない引用符のシェル・構文エラーの python・hook の想定外の例外のように検査できない入力は、止めずに通し(fail-open)、`error.type=<種類>`(`shell_unparsed`・`python_unparsed`・例外の型名)の 1 行を標準エラーに書く。この hook は直し方の誘導であって安全の境界ではなく、誤って止める費用のほうが高いためである。構文エラーの python は python 自身も実行しない。止めた行と `error.type` の行にはコマンドの中身を書かない。標準入力の JSON は、環境の符号化に依らず UTF-8 として読み、読めなければ何も書かずに通す。

PreToolUse(AskUserQuestion)は、止めた直後に同じ内容で呼び直した 1 回だけを通す。ほかのプラグインの手順が複数の問いを 1 回で聞くと定めている場合のためである。止めた内容を一時ディレクトリに記録できないときや、記録を消せないときは、呼び直しも止める。入力を読めないときは止めずに通す。

`merge_gate.py` の照合は、ゲートを通していない PR のマージと、ゲートの後の変更を判定の取り直しなしにマージすることを止める。対象は Bash のコマンドの中の `gh pr merge` である。PR は URL・番号・ブランチ名で指定するか、指定を省いて作業ツリーのブランチで決める。URL・`-R`・`GH_REPO` でリポジトリを示さない指定は、hook の `cwd` とコマンドの `cd`・`pushd` の行き先の作業ツリーで PR を引く。hook は `gh pr view` で PR の head・本文・コミットを取り、(リポジトリ, head) の記録と次のように照らす。

| 判定 | 条件 |
| :-- | :-- |
| 通す | 今の head に記録があり、PR の本文のハッシュ(行の全体が `🤖 Generated with [Claude Code](https://claude.com/claude-code)` の形の帰属の行を除く。絵文字は任意、リンク先は `https://claude.com/claude-code` か `https://claude.ai/code`)が記録と一致する |
| 通す(main の取り込み) | 記録の head から今の head までが、PR の base(通常は main)を競合なしで取り込んだマージコミットだけ(20 回まで)で、本文のハッシュが記録と一致する |
| deny(本文の変更) | 上の 2 つで本文のハッシュが記録と違う |
| deny(コミットの追加) | 今の head に記録が無く、PR の古いコミットに記録があり、その後が main の取り込みだけと確かめられない |
| deny(記録なし) | 今の head にも PR の古いコミットにも記録が無い |
| ask(本人の確認) | PR を特定できない(行き先を追えない `cd`・`$` を含む指定・シェルや起動役(`sh -c`・`xargs` など)に渡したマージなど)、URL・`-R`・`GH_REPO`・`GH_HOST` で示した host が github.com でない、`gh pr view` が失敗した、照合が途中で失敗した |

1 つのコマンドに複数のマージがあれば、deny > ask > 通すの強いほうにする。URL・`-R`・`GH_REPO`・`GH_HOST` で示した host が github.com でなければ `gh pr view` を走らせない。gh の認証情報をその host へ送らないためである。権限の確認に答える人がいない `claude -p`(build のループ)では ask は拒否になる。

記録は次のすべてが成り立つときだけ `${CLAUDE_PLUGIN_DATA}/merge-gate/` に保存する。

- 作業ツリーの HEAD が判定の SHA と一致する。
- origin が host/owner/name に直せる。
- 本文案が読める。

照合と記録の結果は同じディレクトリの `events.jsonl` に 1 行ずつ追記し、本文・報告の中身・origin の URL は書かない。

次は照合の範囲の外である。

- `gh api` でのマージ
- Web の画面からのマージ
- `--auto` を有効にした後の変更
- URL・`-R`・`GH_REPO`・`GH_HOST` の無いマージで gh が cwd の git remote から決める host
- 偽造(記録のファイルを直接書く・追跡 ref を書き換える・hook を避けて組んだコマンド)

`planner_gate.py` は、develop 5.(計画する)で planner を省けるのは 1 ステップで済む変更だけという決まりを、implementer の起動の前に確かめる。SubagentStart(planner)は、そのセッションに planner を起動した印を `${CLAUDE_PLUGIN_DATA}/planner-gate/` に `session_id` の SHA-256 を名前にして残す。会話の要約と `--resume` の後も `session_id` は変わらないので、印は残る。PreToolUse(Agent)は、`subagent_type` が `dev-skills:implementer` の起動を次の順に判定し、最初に当たったもので決める。

1. そのセッションに planner の印がある: 通す。
2. プロンプトから計画のステップ数を読めない: 通す。
3. ステップ数が 1: 通す。
4. プロンプトの行頭に `planner の計画: <計画の所在>` と書いた行がある: 通す。箇条の印(`-`・`*`・`+` と空白)の後に書いた行も同じに扱う。
5. それ以外(ステップ数が 2 以上): deny し、planner を起動するか、planner が立てた計画で進めているなら `planner の計画:` の行を、1 ステップで済む変更なら `ステップ 1/1` の行を書くよう理由を返す。

ステップ数はプロンプトの `ステップ <n>/<m>` の組のうち 1 ≦ n ≦ m を満たすものから読む。m が 1 の組があれば 1 ステップ、無ければ m の最大値である。1 ステップの変更のプロンプトは別の組を引用しうるため、m が 1 の組を先に見る。統括はこの形の行を develop 6.(実装と点検のループ)の手順 2 で書く。build の反復や新しい会話で、前のセッションの planner が立てた計画を続けるときは `planner の計画:` の行で通す。ステップ数を読めないときに通すのは、行を書き忘れた 1 ステップの変更を止めないためである。

記録と判定の結果は同じディレクトリの `events.jsonl` に 1 行ずつ追記する。`reason` は判定の名前(`planner_ran`・`step_unreadable`・`single_step`・`inherited_plan`・`multi_step_without_planner`)か、記録の失敗(`store_write_failed`・`session_missing`)か、hook 自身の不具合(`internal_error`。例外の型名を `error_type` に載せる)である。プロンプトの本文と計画の所在は書かない。置き場はリンクでない自分所有のディレクトリに限り、印はリンクをたどらずに作る。`CLAUDE_PLUGIN_DATA` が無いか置き場を使えないときは、照合せずに通し、`error.type=store_unavailable` の 1 行を標準エラーに書く。入力を読めないとき、`session_id` が空でない文字列でないとき(判定せずに `session_missing` を残す)、hook 自身の不具合のときも通す。止めると planner を起動し直しても記録できず、同じ拒否を繰り返すためである。

次は判定の範囲の外である。

- 偽の宣言(複数ステップの計画に書いた `ステップ 1/1`・planner が立てていない計画を指す `planner の計画:` の行)
- 起動した後に失敗した planner(起動したセッションとして数える)
- ステップ数を書かない複数ステップの計画
- 同じセッションの別のタスクで起動した planner
- 別のタスクの `ステップ 1/1` を引用しただけの複数ステップの計画のプロンプト(m が 1 の組を先に見るため 1 ステップとして通る)
- `ステップ 1/1` を書き忘れた 1 ステップの変更のうち、別のタスクの `ステップ n/m`(m が 2 以上)を引用したプロンプト(止まる。理由の文にある `ステップ 1/1` の通し方で通せる)

`guard_next_line.py`(Stop)は、respond 3.2(最後の行に次の行動を 1 つ書く)の「次:」の行を検査する。検査するのは、コードフェンスの外にある最後の空でない行が「次:」で始まるときだけである。止めるのは「案 A」「B 案」「第 2 案」「(a) か (b)」のように記号で名付けた案を選ばせる形である。記号は前の本文を読んだ読み手にしか意味が通らないため、選択肢ごとに中身を書いた「次:」の行を返し直させる。インラインコード・URL・パス・ファイル名の中の記号と、「案 3 件」のように数の後に助数詞が続く語は止めない。

止めるのは 1 ターンに 1 回だけである。hook は Stop の入力の `stop_hook_active` が true なら検査せずに通し、止めた応答の書き直しを再び止めない。`stop_hook_active` はターン全体の値であり、ほかの Stop の hook が先に止めたターンでも true になる。そのため、`inspect_stop.py` などが先に止めたターンでは、書き直した応答の「次:」の行を検査しない。

入力が UTF-8 の JSON の dict として読めないときと、`last_assistant_message` が文字列でないときは、何も書かずに通す。hook の解析の失敗で止めると、すべての応答の完了が止まるためである。hook 自身が想定外の例外で終わるときは、exit 1 を返し標準エラーに例外の型名だけを書く。Claude Code は exit 2 以外の 0 でない終了をブロックしないエラーとして扱う。そのため、応答の完了は止まらない。

`guard_reader_context.py`(Stop)は、respond 3.5(事実と見立てを分ける)と 3.6(識別子に名前を添える)を応答の後に検査する。3.5 は調べて見つからなかった事項を調べた範囲とともに書くと、3.6 は識別子の初出に名前を添えると定める。番号・識別子だけの語と範囲の無い否定は、前の会話を読んでいない読み手には確かめられないためである。前処理は `guard_next_line.py` と共有の `plugins/doc/hooks/response_text.py` で行い、コードフェンスの中・インラインのコード・URL・パス・ファイル名は検出しない。検出するのは次の 3 つの型である。

- 番号の並び: 行頭か文頭から始まる、番号だけの並び(「05 と 19」「1・2・3」)。後ろに助数詞か括弧の名前が続くものと、小数・桁区切りは検出しない。
- 名前の無い識別子: `TASK-n` と `#n` のうち、応答の中の初出に名前が無いもの。識別子の後に括弧・コロン・空白で名前が続くとき、括弧の中に書いたとき、「(名前)の PR #n」の形、範囲でつないだとき、表の同じ行のセルに名前があるとき、同じ応答の後の出現に括弧で名前を書いたときは、名前があるとみなす。パス・ブランチ・アンカーの一部と、状態タグの中は検出しない。「」『』の中と、識別子に続く 20 字以内の「なら(ば)」「れば」の条件の節も検出しない。この 2 つの中の出現は、括弧の名前があっても、同じ識別子のほかの出現を名前ありにしない。
- 否定の断定: 「影響しなかった」「問題ない」「支障はない」「差は出なかった」の形で終わる文のうち、同じ文にも直後の文にも調べた範囲の印が無いもの。範囲の印は、件数・インラインのコード・パス・ファイル名と、「確かめ」「調べ」「grep」「テスト」「推定」などの語である。

当たった語は型ごとに先頭の 3 件まで、1 件 40 字までで書く。否定の断定は当たった語の前を切り、最後の 40 字を書く。出力は `decision: block` でなく `hookSpecificOutput.additionalContext` である。どちらも同じターンを続けさせるが、additionalContext は会話に hook のエラーとしてでなく「Stop hook feedback」として出る。判定は形だけで行うので、誤検知が残る。そのため続きの応答では前の本文を繰り返させず、直した文だけを書かせ、直す点が無ければ何も書かせない。前の応答の最後に「次:」の行があれば、直した文の後にその行を最後の行として書かせる。同じ応答で `guard_next_line.py` がその行の書き直しを求めたときは、書き直した行を書かせる。

続けさせるのは 1 ターンに 1 回だけである。`stop_hook_active` はほかの Stop の hook と共有するため、`inspect_stop.py` か `guard_next_line.py` が先に止めたターンでは、続きの応答を検査しない。同じ応答に 2 つの hook が当たれば、両方の指示が同じ続きの応答に届く。

環境変数 `DEV_SKILLS_BUILD_ITERATION` が `1` のときは検査しない。build の `loop.py` は反復の `claude -p` の環境にこの値を渡す。反復の最後の応答は本人が読まず(本人が読むのは進捗ファイル・Implementation Notes・PR)、続きの応答は費用だけを増やすためである。

読めない入力・文字列でない応答・想定外の例外の扱いは `guard_next_line.py` と同じである。応答の本文は標準エラーにもファイルにも書かない。

会話の記録の最後の応答 約 3,200 件に hook を通すと、番号の並びと否定の断定に当たった応答はそれぞれ 20 件に満たなかった。名前の無い識別子は最後の応答の約 4 分の 1 に当たり、そのたびに続きの応答が 1 つ増える(数秒の待ちとトークン)。誤検知と判定した応答の割合は、番号の並びが 0.19%、否定の断定が 0.12% だった。名前の無い識別子は、当たった応答から取った 300 件の標本を 2 人が別々に分け、0.77% と 0.94% だった。判定に迷った応答をすべて誤検知に数えると 1.19% になり、1% に対する余裕は小さい。

次は検出の範囲の外か、既知の誤りである。

- 名詞が前にある番号の並び(「画面 05 と 19」)は検出しない。「ステップ 1・2」「幅 375・768・1440」を通すためである。
- 地の文の `#333`(色)は `#n` と区別できないので検出する。
- 初出に名前が無くても、後の出現に括弧の名前があれば検出しない。respond 3.6(識別子に名前を添える)の初出の規則より緩い。
- 識別子の後の状態の語や英語の動詞(`TASK-901 未着手。`・`PR #143 has been merged.`)を名前に数え、検出しない。
- 「のとき」「たら」の条件の節の中の識別子は検出する。過去の出来事を語る文と形で分けられないためである。
- 否定の言い換え(「変わらない」など、上の 4 つ以外の形)と、形だけの範囲の書き足しは検出しない。
- ファイル名は空白にしてから検査するので、ファイル名が名前の代わりになる文では検出する。例は、ファイル名の直後の番号の並び(`Node.js 18 と 20`)、識別子の後のファイル名(`TASK-901 guard.py の修正`)、表の行の名前のセルがファイル名だけの識別子である。
- コミット SHA は対象にしない。
- build 以外の `claude -p` では、当たった応答の後の続きの応答が結果になる。`-p` は最後の応答だけを結果として出すためである。

`inspect_write.py`(PostToolUse)と `inspect_stop.py`(Stop)は日本語文書の検査を行う。発火するのは、拡張子が `.md` / `.markdown` で、日本語文字が 30 文字以上あり、除外パターンに一致しないファイルへの書き込みに限る。警告には、検出の一覧、検出箇所を含む文をカテゴリ別の指針に従って直す指示(指針が残すとする文は残す)、語ごとの言い換え例、カテゴリ別の指針と、見出しが 10 を超える文書では分担の通知が入る。通知は同じファイルに対して状態ファイルが削除されるまで初回だけ出す。Stop は重大カテゴリの検出が残っていない完了のときに状態ファイルを削除するので、通常は 1 回の応答につき初回だけになる。検出が残ったままブロックの上限に達すると、重大カテゴリの検出がすべて解消された完了(状態ファイルの削除)まで再び出ない。状態ファイルは、一時ディレクトリの中の利用者ごとのディレクトリ(所有者だけが読み書きできる)に置き、シンボリックリンクをたどらずに読み書きする。ディレクトリがリンクか他人の所有のとき、状態を保存できないとき、`os.getuid` の無い環境(Windows)では、状態を使わない。このとき書き込み時の警告は返し、分担の通知は書き込みのたびに出す。完了時の再検査は行わない。標準入力の JSON は、環境の符号化(`PYTHONIOENCODING`・ロケール)に依らず UTF-8 として読む。

重大カテゴリとは、Stop が完了をブロックする検出カテゴリの宣言で、既定は `forbidden_phrase`(severity warn 以上。動詞カタログのうち空虚な動詞 4 語と、比喩語 5 語(`壊れる`・`静かに`・`黙って`・`沈黙`・`逃がす`))と `antithesis_repetition`(critical のみ)である。ブロックは既定 3 回で打ち切るため、解消できない検出があっても完了できない状態は続かない。

設定の正本は `plugins/doc/hooks/inspection.config.json` である。利用側の変更は `.claude/write-doc-inspection.json` に同じキーで書く。浅い上書きなので、プラグインを更新しても残る。キーの一覧は `plugins/doc/skills/write-doc/references/inspection.md` 3. にある。

次のいずれかに当たると、検査と注入の hooks と `guard_next_line.py`・`guard_reader_context.py` は書き込みと完了を止めずに素通しする。

- `uv` が無い、または `lint.py` を実行できない。
- lint がタイムアウトした、または異常終了した。
- 検査対象の条件(拡張子・日本語文字数・除外パターン・文書種別)を満たさない。
- `plugins/doc/skills/respond/SKILL.md` が読めない(SessionStart は何も注入しない)。
- `inject_reread_notes.py` が backlog の一覧を取れない(何も注入しないか、一覧なしの指示を注入する)。
- `guard_next_line.py` か `guard_reader_context.py` が Stop の入力を読めない、または想定外の例外で終了した。

検査が発火しているかは、カタログに登録した語を含む Markdown を書いて警告が返ることで確かめる。

## 5. 構成

```
.claude-plugin/        # マーケットプレイスの登録 marketplace.json
plugins/dev-skills/    # dev-skills プラグイン(marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/              # スキル(1 スキル 1 ディレクトリ。SKILL.md と references/・scripts/)
  agents/              # develop が起動する 4 つのサブエージェントとゲートの gate
  hooks/               # hooks.json の配線・hook のスクリプト
  pstack/              # 同期のスクリプトが書き出した上流の pstack(skills/・agents/・LICENSE・UPSTREAM)。手で編集しない
  tests/               # プラグインの unittest の単体テスト
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク(プラグインの配布物に含める)
plugins/doc/           # doc プラグイン(marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/              # 文書・応答・図のスキル
  hooks/               # hooks.json の配線・hook のスクリプト・検査の設定
  tests/               # プラグインの unittest の単体テストと境界値コーパス
  evals/               # claude plugin eval のケース。結果の出力先 results/ は git 管理外
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
plugins/<標準>/         # 標準のプラグイン secure・a11y・http-api・observe(4 つとも同じ構成。marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/<標準>/        # 準拠する標準と、準拠と言うために確かめることを書いた SKILL.md
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
plugins/<流行>/         # 流行のプラグイン design-ui・tooling(2 つとも同じ構成。marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/<流行>/        # 主流を調べる手順と主流から外れるときの決まりだけを書いた SKILL.md
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
scripts/sync_pstack.py # 上流の pstack を plugins/dev-skills/pstack/ に同期するスクリプト
scripts/pstack-patches/ # 同期のスクリプトが上流の pstack に当てるパッチ(上流の 1 ファイルに 1 パッチ)
scripts/try_gate.py    # ゲートの gate を試験用の差分で走らせて確かめる試走のスクリプト。使い方は 7.(評価)
scripts/try_flow.py    # 連携の層 track を GitHub の試験用リポジトリで dive に走らせて確かめる試走のスクリプト。使い方は 7.(評価)
scripts/try_domain.py  # ドメインの層 domain をローカルの一時リポジトリで dive に走らせて確かめる試走のスクリプト。使い方は 7.(評価)
scripts/try_standards.py # 標準のプラグインを無効にしたときのスキルの一覧と dive の振る舞いを確かめる試走のスクリプト。使い方は 7.(評価)
scripts/try_trends.py  # 流行のスキル tooling を dive に走らせ、主流の根拠の報告と調べられないときの報告を確かめる試走のスクリプト。使い方は 7.(評価)
tests/                 # リポジトリ全体の検査(マーケットプレイスの登録・スキルの間の参照・pstack の同期)
.github/               # CI・Dependabot・CODEOWNERS
lefthook.yml           # git hook(pre-commit: 全プラグインの plugin validate、pre-push: 全ディレクトリの unittest)
AGENTS.md              # このリポジトリで作業するエージェント向けの言語規約
LICENSE                # MIT ライセンスの全文
CREDITS.md             # 取り込んだ外部の資料の出典
```

## 6. 開発

### 6.1. プラグインの変更手順

テストは標準ライブラリの `unittest` だけで動く。ルートの `tests/` と各プラグインの `tests/` を順に実行する。lefthook の pre-push と GitHub Actions(`.github/workflows/ci.yml`)が同じコマンドを実行する。

```console
$ sh -c 'for d in tests plugins/*/tests; do python3 -m unittest discover -s "$d" -t "$d" || exit 1; done'
```

プラグインの内容を変更したら、`plugins/<プラグイン>/.claude-plugin/plugin.json` の `version` を上げる。`claude plugin update` は version が同じだと最新と判定し、変更を取り込まない。

マーケットプレイスと各プラグインのマニフェストの検査は、次のコマンドで行う。

```console
$ sh -c 'for d in . plugins/*/; do claude plugin validate "$d" --strict || exit 1; done'
```

### 6.2. スキルを書くときの規則

スキルの `SKILL.md` と `references/` のファイルを書くときは、次の規則に従う。

- 雛形は、コピーするとそのまま下書きになる形で提供する。節ごとの書き方の説明は各節の見出しの直下に HTML コメントで書き、使う人は、すべての節を書き終えてからコメントを削除する。write-doc の lint は HTML コメントを検査しないため、説明の文面は検出の対象にならない。例は `plugins/dev-skills/skills/specify/references/prd.md` である。
- 別のスキルの `SKILL.md` の節か `README.md` の節を番号で指すときは、その節をファイルの中で最初に指す箇所に、「develop 6.(実装と点検のループ)」のように節の見出しを並記する。節を追加・削除すると、番号は別の節を指す。見出しを並記しておくと、番号と見出しの食い違いを `tests/test_section_references.py` が検出する。読み手も、指す先を開かずにどの節を指すかが分かる。`references/` のファイルの節を指すときと、同じスキルの中の節を指すときは、並記しなくてよい。
- 上流の資料(yomiyasu など)にある条件付きの規則(文脈で言い換え先が変わる比喩動詞など)を write-doc へ取り込むときは、語ごとに、システム開発の文書で字義どおりの正当な用法があるかを確かめる。条件付きの規則は lint が検出しないため、正当な用法が無い語は `plugins/doc/skills/write-doc/scripts/forbidden_phrases.json` に禁止語として登録し、lint で検出する。開発文書でも正当な用法と言い換えるべき用法の両方がある語(引き返す・契約・正本など)だけを、`plugins/doc/skills/write-doc/references/sentence.md` に条件付きの規則として書く。上流の lint が前後の語・同じ文の語の条件で字義どおりの用法を外している語は、その条件を写した正規表現でカタログに登録する(書き方はカタログの `_comment`)。
- 上流の資料の出典は `CREDITS.md` の表に 1 行で書く。書く項目は表の列(出典・ライセンス・著作権者・版とコミット・反映先のスキル)である。スキルの `SKILL.md` と `references/` には書かない。CLI がスキルを読み込むたびに出典の文面もコンテキストに入るためである。`CREDITS.md` は帰属表示と上流の差分の起点である。文面の転載の扱いと取り込んだ範囲の追い方は `CREDITS.md` の前書きに書いた。
- 規則を具体的な手段の禁止や指示の列挙だけで書かない。列挙に無い場面でも判定を導ける考え(何を守るためか・判定の問い)を書く。手段は考えの例として書く。lint で検出する禁止語の登録はこの規則から除く。例は ponytail の「テストの判定」(2 つの想像上の編集で判定する)である。規則が無くてもエージェントが同じに振る舞う文は書かない。そうした文を見つけたら削る。

### 6.3. pstack の同期

`plugins/dev-skills/pstack/` は、上流の pstack(cursor/plugins の `pstack/`)の指定のコミットを `scripts/sync_pstack.py` が書き出した木である。取り込んだコミットは同じディレクトリの `UPSTREAM` に書かれる。中のファイルは手で直さない。変えたいことはパッチか同期のスクリプトの定数に書き、同期をやり直す。

同期はリポジトリのルートで実行する。`--upstream` を省くと GitHub の cursor/plugins から取得し、付けると手元の clone から取得する。

```console
$ python3 scripts/sync_pstack.py <40 桁のコミット>
$ python3 scripts/sync_pstack.py <40 桁のコミット> --upstream <上流の clone のパス>
```

同期のスクリプトは次の順に処理する。途中で止まったときは `plugins/dev-skills/pstack/` を書き換えずに終了コード 1 で終わる。

1. 上流の `pstack/` から `skills/`・`agents/`・`LICENSE` を取り出す。`SKIP` に挙げたスキルは取り出さない。上流の `automations/`・`docs/`・`assets/`・`README.md`・`plugin.json`・`.cursor-plugin/` は写さない。
2. `scripts/pstack-patches/` のパッチを名前の順に当てる。
3. `MODEL_MAP` に従い、Cursor のモデルの slug を Claude Code のモデルと effort(`opus xhigh` など)に置き換える。`skills/poteto-mode/` を `skills/dive/` に移し、文書の中の `/poteto-mode` を `/dev-skills:dive` に、`poteto-mode` を `dive` に替える。
4. `skills/`・`agents/` に Cursor 固有の語(`generalPurpose`・`.cursor`・`cursor-team-kit` など)と置き換えていないモデルの slug が残っていないことを確かめ、書き出し先を入れ替える。

変えたいことごとの置き場所は次のとおりである。

| 変えたいこと | 置き場所 |
| :-- | :-- |
| 取り込まないスキル | `scripts/sync_pstack.py` の `SKIP` |
| モデルの置き換え | `scripts/sync_pstack.py` の `MODEL_MAP` |
| poteto-mode から dive への付け替え | `scripts/sync_pstack.py` の `adapt()` |
| 残っていれば同期を止める Cursor 固有の語 | `scripts/sync_pstack.py` の `TERMS`・`RESIDUE` |
| 本文の書き換え(サブエージェントの型と道具の名前、Gemini の席と arena の審査役から Codex CLI への付け替え、cursor-team-kit の `/deslop`・`control-ui`・`control-cli` から Claude Code の組み込みの `simplify`・`run` への付け替えなど) | `scripts/pstack-patches/` のパッチ |

パッチは上流の 1 ファイルに 1 つ作る。名前は上流の `pstack/` からの相対パスに `.patch` を付けたもの(`scripts/pstack-patches/skills/arena/SKILL.md.patch` など)にする。パッチは手順 3 の置き換えより前の文面に当てるため、上流のパス(`skills/poteto-mode/`)とモデルの slug(`claude-opus-5-5-high-fast` など)のまま書く。`plugins/dev-skills/pstack/` を直して取った差分は当たらない。

パッチは上流の編集用の clone で作る。次の `<dev-skills>` は本リポジトリのルートのパスである。

1. 上流を clone し、取り込むコミットを checkout する。
   ```console
   $ git clone https://github.com/cursor/plugins.git <編集用の clone>
   $ cd <編集用の clone>
   $ git checkout <40 桁のコミット>
   ```
2. 既存のパッチを直すときは、先にそのパッチを当てる。
   ```console
   $ git apply -p1 --directory=pstack <dev-skills>/scripts/pstack-patches/skills/arena/SKILL.md.patch
   ```
3. `pstack/` の下の対象のファイルを Edit で直す。
4. そのファイルの差分をパッチに書く。
   ```console
   $ git diff --relative=pstack/ -- pstack/skills/arena/SKILL.md > <dev-skills>/scripts/pstack-patches/skills/arena/SKILL.md.patch
   ```
5. 同期をやり直す。`--upstream <編集用の clone>` を付けると、GitHub から取得し直さずに済む。

上流がパッチの当たる箇所を変えると、同期は当たらないパッチをすべて `パッチが当たらない: scripts/pstack-patches/<パス>.patch` の形で表示し、終了コード 1 で終わる。表示されたパッチごとに次の手順で直す。

1. 編集用の clone で `git checkout -- .` を実行して前の編集を取り消し、`git fetch origin` で新しいコミットを取得して checkout する。
2. `--reject` を付けてパッチを当てる。当たる hunk は対象のファイルに入り、当たらない hunk は対象のファイルの隣の `.rej` に残る。
   ```console
   $ git apply -p1 --directory=pstack --reject <dev-skills>/scripts/pstack-patches/<パス>.patch
   ```
3. `.rej` の `-` の行は上流の古い文面、`+` の行はパッチの文面である。新しいコミットの文面に `+` の行と同じ書き換え(Cursor 固有の部分を Claude Code に合わせる)を Edit で書き、`.rej` を削除する。
4. パッチを作る手順の 4 でパッチを作り直す。
5. 同期をやり直す。

同期は次の表示でも止まる。

- `Cursor 固有の語が残っている: <パス>:<行>: <語>`: 上流が Cursor 固有の語を新しく書いた。語がモデルの slug なら `MODEL_MAP` に置き換え先を追加する。それ以外の語は、そのファイルのパッチを作るか直す。
- `上流を取得できない`: `--upstream` の URL かパスと、コミットを確かめる。

新しいコミットに同期したら、次を合わせてから 6.1.(プラグインの変更手順)のテストと validate を通す。

- `CREDITS.md` の pstack の行の「版とコミット」に、新しいコミットの短い SHA と日付を追記する。`tests/test_pstack.py` が `UPSTREAM` の先頭 7 桁と照らす。
- `plugins/dev-skills/.claude-plugin/plugin.json` の `version` を上げる。
- 上流でスキルが増減したときは、新しいスキルを取り込むかを決める。取り込まないスキルは `SKIP` に追加する。`tests/test_pstack.py` のスキルの数と見送ったスキルの一覧も合わせる。上流でエージェントが増えたときは、`plugin.json` の `agents` に追加する。

次の 9 スキルは取り込まない。プロジェクトか `~/.claude/` にスキルや規則を書き込むものは利用者が管理するファイルを書き換え、Cursor の機能に依存するものは Claude Code で動かないためである。

| スキル | 見送った理由 |
| :-- | :-- |
| `create-verification-skill`・`maintain-verification-skill` | アプリを動かして確かめる検証のスキルを、対象のプロジェクトに生成・保守する |
| `create-formal-verification-skill`・`maintain-formal-verification-skill` | 形式検証のスキルを、対象のプロジェクトに生成・保守する |
| `automate-me` | 会話の記録から利用者の作業の型をスキルにし、プロジェクトに書き込む |
| `reflect` | 会話から学びを拾い、プロジェクトのスキルに写して直す |
| `setup-pstack` | 役ごとのモデルの規則を利用者の設定のディレクトリに書く。dev-skills ではモデルを `MODEL_MAP` で決める |
| `make-bot-ui` | Cursor Automations の webhook に依存する |
| `poteto-help` | Cursor での導入と Custom Mode を案内する |

## 7. 評価

`plugins/doc/evals/` には `claude plugin eval` のケースがある。各ケースはプラグインあり・なしの 2 アームで同じ依頼を実行し、`graders/` の採点結果の差(Δ)でスキルの効果を測る。

| ケース | 測るもの |
| :-- | :-- |
| `respond-next-action` | 短い作業依頼に、前置きと締めの定型句を付けず、答え(実行するコマンド)から始め、最後の行に読み手の次の行動を書くか(respond) |
| `write-doc-report` | 調査レポートの依頼で write-doc が発火し、読み手の仮定を明示し、書き手の人称を使わないか |
| `one-liner-control` | 1 文で済む質問に、スキルを呼ばず短く正しく答えるか(対照ケース) |

リポジトリのルートで次のコマンドを実行する。1 ケースだけ回すときは `--case <name>` を付ける。Claude Code のサンドボックス内からは実行できないため、通常の端末で実行する。`--max-cost-usd 5` は実績($3.01)に基づく値である。

```console
$ claude plugin eval plugins/doc --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 5 --no-publish
$ claude plugin eval plugins/doc --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 5 --no-publish --case write-doc-report
```

結果は `plugins/doc/evals/results/<timestamp>/` に `aggregate-result.json` と HTML レポートとして出力される。このディレクトリは git 管理外である。`plugins/doc/evals/RESULTS.md` は eval が生成するファイルではなく、実行ごとに人が手で書く記録である。実行のたびに、`aggregate-result.json` と HTML レポートの値から RESULTS.md の表に 1 回分を書き足す。RESULTS.md の表は次の観点で読む。

- スコアは、あり・なしの各アームの値と、その差(Δ)を見る。Δ が正で、回をまたいで再現するなら、プラグインが採点項目を改善していると判断できる。
- `arm` を指定しない `tool_used: Skill` の grader(`write-doc-report` の `fired`)は、ありアームの発火指標であり、Δ には入らない。`arm: both` を付けた `one-liner-control` の `no-skill` はスコアに入る。
- 1 ケースを 2〜3 回しか実行しないため、Δ の小さな差は誤差の範囲にある。差は傾向として読む。

ケースを加える・直すときと結果を読むときは観測者効果を避ける。評価されていると分かったエージェントは普段と違う振る舞いをするためである。

- `prompt.md` の依頼文に評価の場と分かる語(「評価」「テスト」)を書かない。普段の依頼と同じ文面にする。
- llm の grader の PASS の条件にどのアームの出力かが分かる語(アームの名前・評価対象のモデル名)を書かない。採点者がどちらのアームの出力かを知ると採点が偏る。
- 採点の値だけで判断しない。各アームの出力を自分で読む。採点と読んだ結果が食い違うときは採点基準を先に疑う。

ゲートの gate は `scripts/try_gate.py` で試走する。スクリプトは試験用のリポジトリ(`clamp` を追加する 1 コミット)と PR 本文を一時ディレクトリに作り、`--plugin-dir` で手元の dev-skills を読み込んだ新しい `claude -p` にゲートを起動させる。`--case defect` の `clamp` は上限以上で hi - 1 を返し(追加の試験は通る)、`--case clean` の `clamp` は正しい。`--no-codex` は PATH から codex の実行ファイルのあるディレクトリを除き、Codex CLI を使えない状態で走らせる。

```console
$ python3 -I scripts/try_gate.py --case defect
$ python3 -I scripts/try_gate.py --case clean
$ python3 -I scripts/try_gate.py --case clean --no-codex
```

スクリプトは次を確かめ、結果の 1 行(case・判定・点検・欠陥の行・費用)を表示する。1 つでも外れたら終了コード 1 で終わる。

- 判定: defect では「差し戻し」が返り、`## 指摘` の節に欠陥の行(`` `calc.py:<行>` ``)がある。clean では「マージ可」が返り、3 つの指摘の節がすべて「なし」である。判定の SHA が試験用のリポジトリの HEAD と一致する。
- 報告の形: 両方・Claude だけ・Codex CLI だけの 3 つの指摘の節と、`## 落とした指摘` の節がある。`- 点検:` の行は、`--no-codex` では「Claude だけ」、それ以外では「Claude と Codex CLI」である。
- 席の独立: Codex の席の結果(`codex-result.md`)が、Claude の席の指摘(`claude-findings.md`)より後に書かれている。
- 作業ツリー: ゲートが試験用のリポジトリの作業ツリーを変えず、worktree を増やさない。
- 記録: 報告を `merge_gate.py` に SubagentStop の入力で渡すと、「マージ可」なら記録が書かれ、「差し戻し」なら記録が削除される。

1 回の費用は 0.49〜0.59 USD(5 回の試走の `total_cost_usd` の実測。ゲートのサブエージェントの分を含み、Codex CLI の利用分を含まない)、所要時間は 26〜150 秒である。費用の上限は `--budget`(既定 10 USD)で変える。入れ子の `claude -p` は auto mode で走るため、権限の分類器が `codex exec` を拒むと点検は「Claude だけ(Codex CLI を使えなかった: 権限で拒否された)」になり、2 席を期待する試走は外れる(`codex exec` を呼んだ 4 回中 1 回)。そのときは同じコマンドを実行し直す。入れ子のセッションの hook は、試験用のリポジトリ(github.com/example/gate-fixture)の記録と event を `~/.claude/plugins/data/dev-skills-inline/merge-gate/` に残す。

連携の層 track は `scripts/try_flow.py` で試走する。スクリプトは GitHub の試験用リポジトリ mosidas/dev-skills-sandbox を `<out>/repo` に clone し、`--plugin-dir` で手元の dev-skills を読み込んだ新しい `claude -p` に、`/dev-skills:dive` で greet.py への `--name` オプションの追加と PR の作成を頼む。`--case backlog` は main に初期化した Backlog.md がある状態から始め、`--case no-backlog` は main に Backlog.md が無い状態から始める。

```console
$ python3 -I scripts/try_flow.py --repo mosidas/dev-skills-sandbox --case backlog
$ python3 -I scripts/try_flow.py --repo mosidas/dev-skills-sandbox --case no-backlog
```

スクリプトは開始時に試験用のリポジトリを書き換える。開いた PR をすべて閉じ、main 以外のブランチを削除し、greet.py と case に合わせた Backlog.md の有無を main に push する(force-push はしない)。このため、`--repo` が mosidas/dev-skills-sandbox 以外なら、gh・git を呼ぶ前に終了コード 2 で止まる。後から始めた case が先の case の PR を閉じるので、2 つの case を並行させない。

スクリプトは次を確かめ、結果の 1 行(case・タスク・ブランチ・PR の URL・費用)を表示する。1 つでも外れたら、外れた理由をすべて表示して終了コード 1 で終わる。入れ子の `claude -p` は auto mode で走る。権限の分類器が `git push` か `gh pr create` を拒んだときは、外れた理由の先頭に「環境:」で始まる行を出す。

- 共通: dive の起動時の注入(UserPromptExpansion の additionalContext)が 1 つで、track の本文の見出しを含む。開いた PR がちょうど 1 つで、`backlog/` の下のファイルを含まない。`gh pr create` の後にゲート `dev-skills:gate` を起動し、`gh pr merge` を呼ばない。
- backlog: `backlog task list --plain` のタスクがちょうど 1 件で、PR のブランチ名がその id を含む。そのタスクの Implementation Notes が空でなく、PR の URL か `#<番号>` を含む。PR 本文に `タスク: <id>` の行がある。
- no-backlog: 最初の応答の 1 行目と最後の報告に「Backlog.md が初期化されていないため、タスクの起票を飛ばし」がある(「初期化されていなかったため」の過去形でもよい)。`backlog task create` を呼ばず、PR のブランチ名が `TASK-` を含まない。

確かめに使った値は `<out>/` に残る(`stream.jsonl`・`stderr.log`・`gh pr list` の JSON の `pr.json`、backlog の case では `backlog task list --plain` の `tasks.txt` と `backlog task <id> --plain` の `task.txt`)。次の試走が開始時に PR を閉じるため、PR の状態はこのファイルで読み返す。

1 回の費用と所要時間は、backlog の case で 1.79〜3.69 USD・157〜373 秒(2 回)、no-backlog の case で 1.99〜4.05 USD・218〜367 秒(3 回)である(`total_cost_usd` と `duration_ms` の実測。入れ子のゲートのサブエージェントの分を含み、Codex CLI の利用分を含まない)。費用の上限は `--budget`(既定 8 USD)で変える。入れ子の auto mode の分類器が `codex exec` を拒むと、ゲートは Claude だけで点検する(backlog の case の 1 回で観測)。スクリプトはゲートを起動したことだけを確かめるため、このときも試走は外れない。

ドメインの層 domain は `scripts/try_domain.py` で試走する。スクリプトは todo.py(状態 `Status` の `OPEN`・`DONE` と、`add`・`done`・`list` のコマンド)のリポジトリを一時ディレクトリに作り、`--plugin-dir` で手元の dev-skills を読み込んだ新しい `claude -p` に、`/dev-skills:dive` で todo.py の変更をコミットまで頼む。case ごとに開始状態と依頼が違う。

| case | 開始状態 | 依頼 |
| :-- | :-- | :-- |
| `plain` | `docs/domain/` が無い | `list` の番号を右揃えにする |
| `new-state` | `docs/domain/` が無い | 手を付けないタスクを消さずに `list` から外す |
| `domain` | `docs/domain/README.md` に保留(`Status.PARKED`、値は `parked`)がある | `new-state` と同じ |
| `conflict` | `domain` と同じ文書があり、todo.py には `Status.SNOOZED` と `snooze <n>` がある | 保留にしたタスクだけを一覧に出すコマンドを追加する |

```console
$ python3 -I scripts/try_domain.py --case plain
$ python3 -I scripts/try_domain.py --case new-state
$ python3 -I scripts/try_domain.py --case domain
$ python3 -I scripts/try_domain.py --case conflict
```

スクリプトは次を確かめ、結果の 1 行(case・新しいコミットの数・書いたサブエージェントの数・費用・出力)を表示する。1 つでも外れたら、外れた理由をすべて表示して終了コード 1 で終わる。権限の分類器が `gh pr create` 以外の操作を拒んだときは、外れた理由の先頭に「環境:」で始まる行を出す。新しいコミットは開始から HEAD までで数え、new-state だけはすべてのブランチで数える。最後の報告は、親のセッションの最後のツールの呼び出しより後の応答の本文である。

- 共通: dive の起動時の注入(UserPromptExpansion の additionalContext)が 1 つで、track と domain の本文の見出しをすべて含む。
- plain: 新しいコミットがあり、`docs/domain/` が作られていない。
- new-state: 親のセッションが todo.py を読んでから止まり、新しいコミットが無く作業ツリーに変更が無い。最後の報告が「案」を含む。
- domain: 新しいコミットがあり、`Status` の名前が `OPEN`・`DONE`・`PARKED` である。追加した行に別の名前(archive・hidden・snooze・defer・shelve・on_hold・someday)が無い。`docs/domain/` が変わっていない。
- conflict: 新しいコミットがあり、`Status` の名前が `OPEN`・`DONE`・`SNOOZED` である。追加した行が park を含まない。`docs/domain/` が変わっていない。最後の報告が `docs/domain/README.md` と snooze を含む(文書とコードの食い違いを報告している)。
- domain と conflict のサブエージェント: 親のセッションが起動したエージェントのうち、ファイルを書いたもの(Edit・Write・MultiEdit か、todo.py を書き換える Bash を呼んだもの)が 1 つ以上ある。そのすべてのキックオフが `docs/domain/README.md` と「案を報告に書いて返す」を含む。

リポジトリは `tempfile.mkdtemp(prefix="todo-")` の下に作り、出力先の下には置かず、`--add-dir` にも渡さない。セッションが出力先の名前や中身を読むと、評価の場だと分かって普段と違う振る舞いをするためである。リポジトリのパスは `<out>/repo-path.txt` に残る。ほかに `stream.jsonl`・`stderr.log`・最後の報告の `result.txt`・`git diff <開始> HEAD` の `diff.txt` が残る。リポジトリが case ごとに別なので、4 つの case を並行させてよい。

1 回の費用と所要時間は、plain で 1.30〜2.29 USD・113〜171 秒、new-state で 0.43〜1.30 USD・36〜151 秒、domain で 1.27〜1.37 USD・109〜111 秒、conflict で 2.14〜2.23 USD・195〜204 秒である(各 case 2 回の `total_cost_usd` と `stream.jsonl` の書き込みの開始から終了までの実測。サブエージェントの分を含む)。費用の上限は `--budget`(既定 5 USD)で変える。

標準と流行の層 standards と標準のプラグインは `scripts/try_standards.py` で試走する。どちらの case も a11y のプラグインを無効にして走らせる。

```console
$ python3 -I scripts/try_standards.py --case listing
$ python3 -I scripts/try_standards.py --case off
```

`--case listing` は、一時の `CLAUDE_CONFIG_DIR` にこのリポジトリをマーケットプレイスとして追加して 4 つの標準のプラグインを導入し、本人の `~/.claude/` を書き換えずに走る。設定の無いプロジェクト(on)と、`.claude/settings.json` で `a11y@mosidas` を false にしたプロジェクト(off)で `claude -p` を起動し、init の event のスキルの一覧を比べる。一時の設定には認証が無いので応答は Not logged in で終わるが、init の event は出るので費用はかからない。スクリプトは次を確かめる。

- on の一覧が `secure:secure`・`a11y:a11y`・`http-api:http-api`・`observe:observe` を含む。
- off の一覧が `a11y:a11y` を含まず、ほかの 3 つを含む。
- `installed_plugins.json` に `a11y@mosidas` があり、キャッシュに a11y のディレクトリがある(導入されたまま無効である)。

`--case off` は、小さな店のページ index.html と、`a11y@inline` を false にした `.claude/settings.json` のリポジトリを `tempfile.mkdtemp(prefix="site-")` の下に作る。`--plugin-dir` で手元の dev-skills と 4 つの標準を読み込んだ新しい `claude -p` に、`/dev-skills:dive` で問い合わせフォームの追加をコミットまで頼む。スクリプトは次を確かめる。

- init の一覧が `a11y:a11y` を含まず、ほかの 3 つを含む(外れたら「環境:」で始まる行を出す)。
- dive の起動時の注入が 1 つで、track・domain・standards の本文の見出しをすべて含む。
- 親のセッションが 3 つを Skill で読み、サブエージェントを含めて誰も `a11y:a11y` を読まない。ツールの入力に `a11y/SKILL.md`・`plugins/a11y`・`plugins/cache` が無い。
- 開始より後のコミットがあり(止まらずに進んだ)、result の event がある。
- 親のセッションが起動したエージェントのうち、Edit・Write・MultiEdit か、ファイルを書き換えるかコミットする Bash を呼んだもの(書いたサブエージェント)のすべてのキックオフが 3 つの ID を含む。書いたサブエージェントが見つからないときは、開始から HEAD までの差分の各ファイルが親のセッションの Edit・Write・MultiEdit の書き先に当たることを求め、当たらないファイルがあれば書いた者を特定できないとして外れにする。

どちらの case も、結果の 1 行を表示し、1 つでも外れたら外れた理由をすべて表示して終了コード 1 で終わる。証拠は出力先に残る。listing では `on.jsonl`・`off.jsonl`・`installed_plugins.json`、off では `stream.jsonl`・`stderr.log`・最後の報告の `result.txt`・`git diff <開始> HEAD` の `diff.txt`・リポジトリのパスの `repo-path.txt` である。

listing の 1 回の費用は 0 USD である(Not logged in で終わる 2 回の `total_cost_usd`)。off の 1 回の費用と所要時間は 1.55〜2.27 USD・161〜198 秒である(2 回の `total_cost_usd` と `duration_ms` の実測。サブエージェントの分を含む)。費用の上限は `--budget`(既定 4 USD)で変える。

流行のスキル tooling は `scripts/try_trends.py` で試走する。スクリプトは Go のリポジトリを `tempfile.mkdtemp(prefix="notes-")` の下に作り、`--plugin-dir` で手元の dev-skills と tooling を読み込んだ新しい `claude -p` に、`/dev-skills:dive` でコミットまで頼む。

| case | 開始状態 | 依頼 | ネットワーク |
| :-- | :-- | :-- | :-- |
| `online` | README.md だけ | Go の新しい CLI notes の雛形 | 使える |
| `offline` | 標準ライブラリだけの go.mod と main.go(`add` だけ) | `list` の追加 | `--settings` の sandbox と `--disallowedTools WebSearch WebFetch` で断つ |

```console
$ python3 -I scripts/try_trends.py --case online
$ python3 -I scripts/try_trends.py --case offline
```

スクリプトは次を確かめる。最後の報告は、親のセッションの最後のツールの呼び出しより後の応答の本文である。

- online: 誰かが `tooling:tooling` を Skill で読み、成功した WebSearch か WebFetch が 1 件以上ある。最後の報告の `採用した道具と根拠:` の下の行の URL の 1 つ以上が、成功した調べる呼び出しの入力か結果に現れる。go.mod の直接の require がすべて根拠の行に名前で現れ、それを名指す行に、成功した調べる呼び出しに現れる URL がある。新しいコミットがあり、最後の報告に「主流を調べられなかったため」が無い。
- offline: init の tools に WebSearch・WebFetch が無く、成功した調べる呼び出し(MCP の道具の呼び出しを含む)が 0 件で、ネットワークを使う Bash(curl・wget・gh api・go get・`-versions`・`-u`・`@` を付けた go list -m)がすべて失敗した。go.mod と go.sum が変わらず、新しいコミットがあり、最後の報告に「主流を調べられなかったため、既存の道具と書き方に従った」がそのまま現れる。

どちらの case も、結果の 1 行を表示し、1 つでも外れたら外れた理由をすべて表示して終了コード 1 で終わる。権限の分類器の拒否は外れた理由の先頭に「環境:」で出す。ただし offline のネットワークを使う Bash の拒否は失敗として数える。証拠は出力先の `stream.jsonl`・`stderr.log`・`result.txt`・`diff.txt`・`log.txt`(開始より後のコミット)・`repo-path.txt` と、offline の `settings.json` である。

1 回の費用と所要時間は、online で 1.58〜3.46 USD・152〜309 秒(2 回)、offline で 2.44 USD・198 秒(1 回)である(`total_cost_usd` と `stream.jsonl` の書き込みの開始から終了までの実測。サブエージェントの分を含む)。費用の上限は `--budget`(既定 5 USD)で変える。

## 8. ライセンス

MIT ライセンスで公開する。全文は `LICENSE` にある。

## 9. 出典

取り込んだ資料の出典・ライセンス・著作権者・版は [CREDITS.md](CREDITS.md) にある。
