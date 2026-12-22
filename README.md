# claude-plugins

Claude Codeの9つのプラグイン(dev・doc・respondと、標準のプラグインsecure・a11y・http-api・observeと、流行のプラグインdesign-ui・tooling)を登録するマーケットプレイスである。プラグインは別々に有効・無効にできる。

devは、開発作業で使うスキルとサブエージェントを提供し、`/dev:dive` の起動時にBacklog.mdの状態とbacklog・GitHub flowとの連携の層とドメインの層を注入し、会話の要約の後にIn ProgressのタスクのNotesを読み直す指示を注入し、コミットとPR本文のセッションURLを拒否するhooksも提供する。ゲート(gate)の判定を記録し、`gh pr merge` の前にゲートの記録と照合するhookもある。

docは、文書と図を作るスキルを提供する。文書のスキルは、種類ごとの工程と、codexとagyによるレビューを持つ。日本語の `.md` を書き込むたびにslopの候補を検査し、`.svg`・`.mmd` の対を書き込むたびに `render.py` で検査して、警告を返すhookも提供する。

respondは、会話の応答の形を定めるスキルrespondを提供し、セッション開始時にその本文を注入するhookも提供する。応答の最後の「次:」の行が記号で名付けた案を選ばせるときに完了を止めるhookもある。応答に読み手が持たない文脈に頼る語(番号だけの並び・名前の無い識別子・調べた範囲の無い否定の断定)があれば、同じターンの続きの応答で直させるhookもある。応答の書き出し・末尾・文体・見立て・URLの形(前置き・締めの申し出・挨拶・常体の文末・二重敬語・根拠の無い推定・日本語に付いたURL)が規則から外れていれば知らせるhookもある。

標準のプラグインは、それぞれ同名のスキルを1つ提供する。スキルは準拠する標準(secureはOWASP ASVS 5.0、a11yはWCAG 2.2 AA、http-apiはRFC 9110・RFC 9457・OpenAPI 3.1、observeはOpenTelemetry semantic conventions 1.45.0)を名指し、準拠と言うために確認することを示す。標準の本文は書き写さない。

流行のプラグインも、それぞれ同名のスキルを1つ提供する。スキルは、主流を調べる手順(何を見て主流と判断するか)と主流から外れるときの決まりだけを持つ。design-uiは画面の見た目とUIの部品・書き方を、toolingは道具(言語の版・ライブラリ・ビルド・テスト・CIなど)と書き方を扱う。どちらも、スキルを読んだ後だけ動くhookをスキルのfrontmatterに持ち、`採用した道具と根拠:` の報告が決まりから外れていれば知らせる。

## 1. 提供するもの

| 構成要素 | プラグイン | 種別 | 役割 |
| :-- | :-- | :-- | :-- |
| `gate` | dev | サブエージェント(`plugins/dev/agents/`) | PRを作った後・マージの前に、ClaudeとCodex CLIの2席で同じ差分を独立に点検し、実行で確認した指摘を両方・片方だけに分けて「マージ可」か「差し戻し」を返すゲート。写しの準備・Codex CLIの起動・後始末は `plugins/dev/scripts/gate.py` が段ごとに行う |
| `dive` | dev | スキル(`plugins/dev/pstack/skills/`) | 上流のpstackの統括のモード。依頼に合うplaybookの手順をTodoに展開し、サブエージェントに委ねながら進める。`/dev:dive` で起動したときだけ働く |
| `track` | dev | スキル | diveで進める作業をbacklogのタスクとPRに結びつける連携の層。タスクの決め方・経過の書き方・ブランチとPRとゲートとマージの順序・再開の手順(実物は `plugins/dev/scripts/resume.py` がまとめて出力する)を持つ。自動では読み込まれず、`/dev:dive` の起動時にhookが本文を注入する |
| `domain` | dev | スキル | 対象リポジトリの `docs/domain/` に本人が書いたドメインの用語と規則に従わせる層。読む・従う・新しい用語と状態と規則を本人に聞く・コードと文書の食い違いの扱い・サブエージェントへの渡し方を持つ。自動では読み込まれず、`/dev:dive` の起動時にhookが本文を注入する |
| `standards` | dev | スキル | 標準のプラグイン(secure・a11y・http-api・observe)と流行のプラグイン(design-ui・tooling)のスキルのうち、セッションのスキルの一覧にある(有効な)ものだけをdiveの統括に読ませ、書くサブエージェントにも渡させる標準と流行の層。自動では読み込まれず、`/dev:dive` の起動時にhookが本文を注入する |
| pstackの49スキル・`poteto-agent`・`comment-sicko` | dev | スキル・サブエージェント(`plugins/dev/pstack/`) | 上流のpstackから英語の本文のまま取り込んだ原則ごとのスキル・状況スキルと、diveとno-commentsが起動するサブエージェント。スキルは自動では読み込まれず、diveが手順の中で読むか、`/dev:<名前>` で呼んだときに働く。取り込み方と見送ったスキルは6.3.(pstackの同期)にある |
| `write` | doc | スキル | 日本語の文書の依頼を受ける入口。3つの原則(読み手を決める・結論から書く・根拠の範囲で書く)と、種類の決定から骨組みの合意・執筆・lint(`scripts/lint.py`)・レビュー(`scripts/review.py`)・反映までの共通の工程を定める。種類ごとの `playbooks/`(レポート・推敲)は、共通の工程に追加することとレビューの重点だけを持つ |
| `draw-diagram` | doc | スキル | 説明のための図をmermaid(`.mmd`)とSVGの対で作る手順。記法と描き方(`references/`)と、対応を照合し書式を検査する `scripts/render.py` を持つ |
| `write-page` | doc | スキル | HTMLで配布する1ページの説明資料の依頼で起動し、資料の作り方の工程を本文に持つ。HTML固有の規則(`references/html.md`)と、生成したHTMLと図の閲覧ページを検査して撮る `scripts/check_html.py` を持ち、本文の検査は `write` のlint、図は `draw-diagram` を使う |
| `respond` | respond | スキル | 会話の応答を、読み手が行動できる形に組み立てる規範 |
| `secure` | secure | スキル | OWASP ASVS 5.0に準拠させる手順。変更が触れる章の要件をIDで挙げ、満たすことを確認する |
| `a11y` | a11y | スキル | WCAG 2.2 AAに準拠させる手順。変更した画面に当たるレベルA・AAの達成基準を、自動の検査と手での操作で確認する |
| `http-api` | http-api | スキル | RFC 9110・RFC 9457・OpenAPI 3.1に準拠させる手順。メソッドの安全と冪等・再試行・ステータスコード・problem detailsの応答・契約の文書と実装の一致を確認する |
| `observe` | observe | スキル | OpenTelemetry semantic conventions 1.45.0に準拠させる手順。計装の名前と属性が規約と一致することを、テストかexporterの出力で確認する |
| `design-ui` | design-ui | スキル | 画面の見た目とUIの部品・書き方を主流で決める手順。対象リポジトリのデザインシステム・プラットフォームの公式の指針・保守の止まったものを除いた採用の数の順に調べ、採用したものと根拠を報告する |
| `tooling` | tooling | スキル | 道具と書き方を主流で選ぶ手順。公式の推奨・保守の止まったものを除いた採用の数の順に調べ、採用した道具と根拠を報告する |
| `plugins/respond/hooks/inject_respond.py` | respond | hook(SessionStart) | セッション開始時に `plugins/respond/skills/respond/SKILL.md` の本文を注入する |
| `plugins/dev/hooks/inject_reread_notes.py` | dev | hook(SessionStartのcompact) | 会話の要約の後に、In Progressのタスクの一覧と、要約に書かれたタスクのImplementation Notesを読み直す指示を注入する |
| `plugins/dev/hooks/inject_dive_layers.py` | dev | hook(UserPromptExpansion) | `/dev:dive` の起動時に、Backlog.mdの状態の行と `plugins/dev/skills/track/SKILL.md`・`plugins/dev/skills/domain/SKILL.md`・`plugins/dev/skills/standards/SKILL.md` の本文を注入する |
| `plugins/dev/hooks/guard_session_url.py` | dev | hook(PreToolUse) | コミットとPR本文に入るセッションURLを実行前に止める |
| `plugins/doc/hooks/inspect_write.py` | doc | hook(PostToolUse) | 日本語の `.md` の書き込み直後に `lint.py` で検査し、slopの候補があれば警告をモデルの文脈に返す。`.svg`・`.mmd` の書き込み直後は、同じbasenameの対に `render.py` を走らせ、通らなければ指摘を返す。書き込みも完了も止めない |
| `plugins/respond/hooks/guard_next_line.py` | respond | hook(Stop) | 応答の最後の「次:」の行が記号で名付けた案を選ばせていれば完了を止め、選択肢ごとに中身を書いた「次:」の行への書き直しを求める |
| `plugins/respond/hooks/guard_reader_context.py` | respond | hook(Stop) | 応答の番号だけの並び・名前の無い識別子・調べた範囲の無い否定の断定を検出し、同じターンの続きの応答で直した文だけを書かせる |
| `plugins/respond/hooks/guard_response_form.py` | respond | hook(Stop) | 応答の前置き・締めの申し出・挨拶と感情の語・常体の文末・二重敬語・根拠の無い推定・日本語に付いたURLを検出し、続きで直せるものは直した文だけを書かせ、ほかは次の応答から従わせる |
| `plugins/design-ui/hooks/check_adopted.py` | design-ui | hook(Stop、スキルのfrontmatter) | design-uiを読んだ後の応答で、`採用した道具と根拠:` の報告の形・根拠・決まった文と、サブエージェントの報告の写し・調べられないときに足した依存を検査し、外れていれば知らせる。toolingも読んだセッションではtoolingの写しに任せる |
| `plugins/tooling/hooks/check_adopted.py` | tooling | hook(Stop、スキルのfrontmatter) | toolingを読んだ後の応答で、design-uiの写しと同じ検査を行う。2つの写しは同じバイト列で、引数で自分のスキルを受け取る |
| `plugins/dev/hooks/merge_gate.py` | dev | hook(PreToolUse・PostToolUse・SubagentStop) | ゲート(gate)の判定を記録し、`gh pr merge` の前にPRのheadと本文を記録と照合する |
| `plugins/dev/hooks/guard_bash.py` | dev | hook(PreToolUse) | ゲート(gate)の中のBashで、代入していない `$W`・`$C` の参照と、timeout 600000の前景でないCodexの段を止める。diveのセッションでは、track 2.(経過を書く)・track 3.(ブランチ・PR・ゲート・マージ)の決まりに反するbacklog・git・ghのコマンドを止めるか知らせる |
| `plugins/dev/hooks/guard_gate.py` | dev | hook(PreToolUse・SubagentStop) | ゲート(gate)の起動の入力と報告の形を検査して止め、ゲートの前後で作業ツリーが変われば知らせる |
| `plugins/dev/hooks/guard_dive_tools.py` | dev | hook(PreToolUse) | diveのセッションで、`docs/domain/` への書き込みに本人の確認を求め、Backlog.mdが初期化されていないことを本人に書く前のツールと、最初の書き込みでの読み忘れと結びつけ忘れを知らせる |
| `plugins/dev/hooks/record_dive.py` | dev | hook(PostToolUse) | diveのセッションで、結びつけたタスク・読んだスキルとドメインの文書・作ったPRを記録し、ブランチ・PR・マージの節目にNotesへの追記を促す |
| `plugins/dev/hooks/inject_kickoff.py` | dev | hook(SubagentStart) | diveのセッションで、書きうるサブエージェントの開始時に、ドメインの層と標準と流行の層がキックオフに求める文を注入する |
| `plugins/dev/hooks/guard_dive_reply.py` | dev | hook(Stop) | diveのセッションで、ゲートが「マージ可」を返した後の応答に `- 点検:` の行が無ければ止め、タスクのidと起票を飛ばす文の書き忘れと、PRの後のゲートの起動の忘れを知らせる |

スキルはClaude Codeが用途を判断して自動で読み込む。`/<プラグイン名>:<スキル名>`(`/dev:dive`・`/doc:write`)で明示的に呼んでもよい。サブエージェントは `dev:gate` のようにplugin名つきで起動する。respondはSessionStart hookが常時適用する。hooksに呼び出しの操作はない。プラグインを有効にしたセッションでは、次のときに自動で発火する。

- セッション開始
- 会話の要約の後
- `/dev:dive` の起動
- `git commit`・`gh pr create`・`gh pr edit`・`gh pr merge` の実行前
- ゲート(gate)の起動と報告の受け取り
- ゲートの中のBashの実行前
- diveのセッションのツールの実行前と実行後・サブエージェントの開始・応答の完了
- 日本語Markdownの書き込み
- セッション完了

design-uiとtoolingのhookはスキルのfrontmatterに登録するので、そのスキルを読んだ後のセッション完了でだけ発火する。

## 2. 前提

- `python3` が使えること。hooksと `lint.py` は標準ライブラリだけで動く。
- writeが使う `plugins/doc/skills/write/scripts/review.py` は、文書と素材の写しをcodex(Codex CLI)とagy(Antigravity CLI)に渡し、並行でレビューさせる。使う道具は `PATH` にあるかだけで決め、無いものは省く。文書と素材の本文は、それぞれのサービスに送られる。どちらも無い環境では、Claudeの別のエージェントに渡す課題のファイルを出力する。
- draw-diagramが使う `plugins/doc/skills/draw-diagram/scripts/render.py` によるPNG出力はGoogle Chromeを必要とする(パスは環境変数 `CHROME_BIN` で変更できる)。Chromeが無い環境では `--png` を付けずに実行し、照合と検査だけを行う。Claude Codeのサンドボックス内ではChromeが起動できないため、PNG出力はサンドボックス外で実行する。
- write-pageが使う `plugins/doc/skills/write-page/scripts/check_html.py` は、表示の検査と撮影にGoogle Chromeを、埋め込んだJavaScriptの構文の検査にNode.jsを使う(Chromeのパスは `CHROME_BIN` で変更できる)。どちらかが無い環境では、その検査を行わなかったことを `注意:` の行で知らせ、残りの検査を行う。
- diveのBabysitとShippingのplaybookが使うPRの見張り(`plugins/dev/pstack/skills/dive/scripts/watch-pr/watch-pr`)はBunを必要とし、初めて実行するときに `bun install --frozen-lockfile` で依存のcommanderを取得する。Bunが無い環境では `env: bun: No such file or directory` を表示し、終了コード127で止まる。そのときは見張りの代わりに `gh pr checks <番号> --watch` と `gh pr view <番号>` でCIとレビューの状態を読む。

## 3. 導入

```console
$ claude plugin marketplace add mosidas/claude-plugins
$ claude plugin install dev@mosidas
$ claude plugin install doc@mosidas
$ claude plugin install respond@mosidas
$ claude plugin install secure@mosidas
$ claude plugin install a11y@mosidas
$ claude plugin install http-api@mosidas
$ claude plugin install observe@mosidas
$ claude plugin install design-ui@mosidas
$ claude plugin install tooling@mosidas
```

プラグインは別々にインストールできる。どのプラグインも、ほかのプラグインのスキルをパスや節番号で引かない。標準のプラグイン(secure・a11y・http-api・observe)と流行のプラグイン(design-ui・tooling)のスキルは、devのstandardsが、セッションのスキルの一覧にあるときだけ読ませる。そのため、プロジェクトで必要になるプラグインだけを有効にしてよい。

設定ファイルで宣言してもよい。マーケットプレイスの宣言はユーザー設定(`~/.claude/settings.json`)に書く。ネットワーク上のマーケットプレイスはプロジェクト設定では信頼されないためである。

```json
{
  "extraKnownMarketplaces": {
    "mosidas": {
      "source": { "source": "github", "repo": "mosidas/claude-plugins" }
    }
  }
}
```

プロジェクト単位の有効化は `.claude/settings.json` に書く。

```json
{
  "enabledPlugins": {
    "dev@mosidas": true,
    "doc@mosidas": true,
    "respond@mosidas": true
  }
}
```

標準と流行のプラグインもプロジェクトごとに切り替える。画面を持たないCLIのプロジェクトでは、そのプロジェクトの `.claude/settings.json` でa11yを無効にする。無効にしたプラグインのスキルは、そのプロジェクトのセッションのスキルの一覧に載らない。diveの統括は、標準と流行の層standardsに従い、標準と流行のスキルのうちこの一覧にある有効なものだけを読む。

```json
{
  "enabledPlugins": {
    "a11y@mosidas": false
  }
}
```

hooksはセッション開始時に読み込まれるため、有効化した後は新しいセッションから発火する。

doc 3.0.0で `write-slide` を削除した。スライドの依頼は入口の `write` が受けるので、`/doc:write-slide` を呼んでいた箇所は `/doc:write` に置き換える。

doc 4.0.0で、Stopのhook・`.md` の書き換えを止めるhook・検査の設定・`lint.py` の統計と形態素解析の検出器・`--baseline`・`--genre`・`--experimental`・段落の一覧の出力を削除した。`lint.py` は `uv run` でなく `python3` で実行する。利用側の `.claude/doc-inspection.json` は読まないので削除してよい。

doc 5.0.0で、`write` の規範(番号を振った規則の一覧・書く工程・点検・宛先の決まり・雛形)・種類ごとのplaybook・原則の葉の10スキル・`write-message`・`write-pr-body` を削除した。文書の種類ごとの骨組みは、利用側のリポジトリにテンプレートを置き、AGENTS.mdかdocsでその場所を示す。`/doc:write-message` と `/doc:write-pr-body` を呼んでいた箇所は `/doc:write` に置き換える。規則の番号(「規則702」など)を引いていた利用側の文書は、その規則の中身を書くか参照を削除する。図の資料と `render.py` は `draw-diagram` へ、HTMLの規則は `write-page` へ移した。

## 4. hooks

| hook | プラグイン | 発火 | 動作 |
| :-- | :-- | :-- | :-- |
| SessionStart(すべてのsource) | respond | セッション開始時 | `plugins/respond/skills/respond/SKILL.md` の本文をfrontmatterを除いて注入する |
| SessionStart(compact) | dev | 会話の要約の後 | In Progressのタスクの一覧と、要約に書かれたタスクのImplementation Notesを読んで再開点を決めてから続ける指示を注入する |
| UserPromptExpansion(`^dev:dive$`) | dev | `/dev:dive` の起動時 | Backlog.mdの状態の行とtrack・domain・standardsの本文を注入する |
| PreToolUse(Bash) | dev | `git commit`・`gh pr create`・`gh pr edit` の実行前 | セッションURLか `Claude-Session:` の行があればexit 2で止め、理由を1行で返す |
| PreToolUse(Bash) | dev | `gh pr merge` の実行前 | PRのheadと本文をゲート(gate)の判定の記録と照合する。記録どおりなら何も返さずに通し、記録が無いか、ゲートの後に本文を変えたかコミットを追加したならdenyしてゲートでの点検のやり直しを求め、照合できなければ本人の確認(ask)を求める |
| PostToolUse(SubagentHandback) | dev | ゲート(gate)がSubagentHandbackで報告を返した直後 | 報告の「## 判定」を読み、「マージ可」なら記録を書き、「差し戻し」なら同じSHAの記録を削除する |
| PostToolUse(Write / Edit / MultiEdit) | doc | 日本語を含む `.md` の書き込み直後 | `lint.py` で検査し、検出があれば警告をadditionalContextで返す。書き込みは取り消さず、完了も止めない |
| PostToolUse(Write / Edit / MultiEdit) | doc | `.svg`・`.mmd` の書き込み直後(同じbasenameの対があるとき) | `render.py` を引数なしで走らせ、exit 1なら止める指摘を5件までと注意の件数をadditionalContextで返す。書き込みは取り消さず、完了も止めない |
| Stop | respond | 応答の完了時 | 最後の「次:」の行が記号で名付けた案を選ばせていれば、1ターンに1回だけ完了をブロックし、中身を書いた「次:」の行への書き直しを求める |
| Stop | respond | 応答の完了時 | 番号だけの並び・名前の無い識別子(`TASK-n`・`#n`)・調べた範囲の無い否定の断定があれば、当たった語と直し方をadditionalContextで返し、1ターンに1回だけ同じターンを続けさせる。環境変数 `DEV_SKILLS_BUILD_ITERATION` が `1` のときは動かない |
| Stop | respond | 応答の完了時 | 前置き・締めの申し出・挨拶と感情の語・常体の文末・二重敬語・根拠の無い推定・日本語に付いたURLがあれば、当たった語と直し方をadditionalContextで返し、1ターンに1回だけ同じターンを続けさせる。環境変数 `DEV_SKILLS_BUILD_ITERATION` が `1` のときは動かない |
| Stop(スキルのfrontmatter) | design-ui・tooling | そのスキルを読んだ後の応答の完了時 | `採用した道具と根拠:` の報告の形・根拠・決まった文と、サブエージェントの報告の写し・調べられないときに足した依存を検査し、外れていればadditionalContextで知らせ、1ターンに1回だけ同じターンを続けさせる |
| SubagentStop(gate) | dev | gate(matcher `^dev:gate$`)の終了時 | PostToolUse(SubagentHandback)と同じく判定を記録する。同じ判定を2回読んでも記録は1つである |
| PreToolUse(Bash) | dev | ゲート(gate)の中のBashと、diveのセッションのbacklog・git・ghのコマンドの実行前 | 下の検査の表のguard_bash.pyの行を見る |
| PreToolUse(Agent・SubagentHandback) | dev | `dev:gate` の起動前と、gateがSubagentHandbackで報告を返す前 | 下の検査の表のguard_gate.pyの行を見る |
| SubagentStop(gate) | dev | gate(matcher `^dev:gate$`)の終了時 | `last_assistant_message` に報告があるときだけ、PreToolUse(SubagentHandback)と同じく報告の形を見て、1回だけ止める |
| PreToolUse(すべてのツール) | dev | diveのセッションのツールの実行前 | 下の検査の表のguard_dive_tools.pyの行を見る |
| PostToolUse(Bash / Skill / Read) | dev | diveのセッションのツールの成功の後 | 結びつけたタスク・読んだスキルとドメインの文書・作ったPRを記録し、節目にNotesへの追記を促す |
| SubagentStart | dev | diveのセッションのサブエージェントの開始時 | 読むだけのもの(Explore・Plan・`dev:gate` など)を除き、ドメインの層と標準と流行の層がキックオフに求める文を注入する |
| Stop | dev | diveのセッションの応答の完了時 | 下の検査の表のguard_dive_reply.pyの行を見る |

`inject_reread_notes.py`(SessionStart(compact))は、会話の要約の後の作業をtrack 4.(再開する)の手順に戻す。hookは `backlog task list --status "In Progress" --json` を入力の `cwd` で走らせ、`cwd` が使えなければ `CLAUDE_PROJECT_DIR` で走らせる。環境に `BACKLOG_CWD` があれば、backlog CLIは `cwd` でなくその値のプロジェクトを読む。プロジェクトを上のディレクトリへたどって探すのはCLIに任せる。一覧は更新の新しい順に20件まで並べ、残りは件数だけを書く。標準入力のJSONは、環境の符号化(`PYTHONIOENCODING`・ロケール)に依らずUTF-8として読み、出力はASCIIのJSONで書く。hookは指示を注入するだけで、Notesを読んだかを確認しない。

`inject_reread_notes.py` は次のときに何も注入しない。

- In Progressのタスクが0件である。
- `cwd` と `CLAUDE_PROJECT_DIR` がどちらも使えない。
- backlog CLIを起動できない。
- backlog CLIが0以外の終了コードで終わった。

CLIが3秒以内に応答しないときと、出力が想定の形でないときは、一覧なしの固定の指示を注入する。一覧を取らなかったときは、理由を `error.type` 付きの1行で標準エラーに書く。

`inject_dive_layers.py`(UserPromptExpansion)は、diveのplaybookの手順に、backlogのタスクとPRを結びつけるtrackの手順と、対象リポジトリの `docs/domain/` の用語と規則に従わせるdomainの手順と、有効な標準と流行のスキルだけを読ませるstandardsの手順を併せて適用させる。track・domain・standardsの本文は、frontmatterを除いてこの順に1つの注入に連ねる。hookは `inject_reread_notes.py` と同じく `backlog task list --status "In Progress" --json` を入力の `cwd`(使えなければ `CLAUDE_PROJECT_DIR`)で走らせ、結果からBacklog.mdの状態を次の3つに分ける。状態の行を3つの層の本文の前に書く。

| 状態 | 条件 |
| :-- | :-- |
| 使える | CLIが0で終わり、出力が想定の形である |
| 初期化されていない | CLIが0以外の終了コードで終わった(未初期化のプロジェクトでは `No Backlog.md project found` で終わる)か、CLIを起動できない |
| 確認できない | CLIが3秒以内に応答しない・出力が想定の形でない・`cwd` と `CLAUDE_PROJECT_DIR` がどちらも使えない |

状態が使える以外のときは、理由を `error.type` 付きの1行で標準エラーに書く。次のときは何も注入せず、CLIも呼ばない。

- 起動したコマンドが `/dev:dive` でない。
- 標準入力が読めない。
- track・domain・standardsのSKILL.mdのどれかが読めない(標準エラーに `error.type=skill_unreadable` を書く)。

`guard_session_url.py`(PreToolUse(Bash))の対象は、`git commit`(`git -C <path> commit` を含む)・`gh pr create`・`gh pr edit` を含むBashのコマンドである。`claude.ai/code/session_` のURLと `Claude-Session:` の行(大文字と小文字を区別しない)を、コマンド文字列全体と、`-F`・`--file`・`--body-file` で渡した本文ファイルから探す。パスの変数は、同じコマンドでオプションより前に直書きの値を代入したもの(`S=/tmp/x`)を先に、環境変数を後に展開する。相対パスは `cwd` から解決し、`-` は読まない。`Co-Authored-By` と `Generated with` の行は止めない。再利用するメッセージ(`--amend --no-edit`・`-C <commit>`)と、中身がコマンド文字列に現れない `--body "$(cat body.md)"`・`-m "$(cat msg.txt)"` は検査しない。

`guard_session_url.py` は、対象と判定したコマンドを、本文が読めないときや検査に失敗したときも止める(fail-closed)。同じコマンドで作ったファイルは、オプションより前に `cat > パス <<'EOF'` か `cat <<'EOF' > パス` で書いたものだけを通す。その本文はコマンド文字列にあり、検査が読み終えているためである。追記(`>>`)、区切りの語を引用符で囲まず本文に `$`・`` ` ``・`\` があるもの、書いた後に同じパスがまた現れるもの、ほかの方法で作ったファイル、`cd` のあとの相対パスは止まる。標準入力のJSONは、環境の符号化(`PYTHONIOENCODING`・ロケール)に依らずUTF-8として読む。

`merge_gate.py` の照合は、ゲートを通していないPRのマージと、ゲートの後の変更を判定の取り直しなしにマージすることを止める。対象はBashのコマンドの中の `gh pr merge` である。PRはURL・番号・ブランチ名で指定するか、指定を省いて作業ツリーのブランチで決める。URL・`-R`・`GH_REPO` でリポジトリを示さない指定は、hookの `cwd` とコマンドの `cd`・`pushd` の行き先の作業ツリーでPRを引く。hookは `gh pr view` でPRのhead・本文・コミットを取り、(リポジトリ, head) の記録と次のように照らす。

| 判定 | 条件 |
| :-- | :-- |
| 通す | 今のheadに記録があり、PRの本文のハッシュ(行の全体が `🤖 Generated with [Claude Code](https://claude.com/claude-code)` の形の帰属の行を除く。絵文字は任意、リンク先は `https://claude.com/claude-code` か `https://claude.ai/code`)が記録と一致する |
| 通す(mainの取り込み) | 記録のheadから今のheadまでが、PRのbase(通常はmain)を競合なしで取り込んだマージコミットだけ(20回まで)で、本文のハッシュが記録と一致する |
| deny(本文の変更) | 上の2つで本文のハッシュが記録と違う |
| deny(コミットの追加) | 今のheadに記録が無く、PRの古いコミットに記録があり、その後がmainの取り込みだけと確認できない |
| deny(記録なし) | 今のheadにもPRの古いコミットにも記録が無い |
| ask(本人の確認) | PRを特定できない(行き先を追えない `cd`・`$` を含む指定・シェルや起動役(`sh -c`・`xargs` など)に渡したマージなど)、URL・`-R`・`GH_REPO`・`GH_HOST` で示したhostがgithub.comでない、`gh pr view` が失敗した、記録の置き場(`${CLAUDE_PLUGIN_DATA}/merge-gate/`)を使えない、照合が途中で失敗した |

1つのコマンドに複数のマージがあれば、deny > ask > 通すの強いほうにする。URL・`-R`・`GH_REPO`・`GH_HOST` で示したhostがgithub.comでなければ、ghの認証情報をそのhostへ送らないよう `gh pr view` を走らせない。記録の置き場を使えないときも `gh pr view` を走らせずにaskにする。ゲートをやり直しても置き場に記録を書けず、denyでは抜けられないためである。権限の確認に答える人がいない `claude -p` ではaskは拒否になる。

記録は次のすべてが成り立つときだけ `${CLAUDE_PLUGIN_DATA}/merge-gate/` に保存する。

- 作業ツリーのHEADが判定のSHAと一致する。
- originがhost/owner/nameに直せる。
- 本文案が読める。

照合と記録の結果は同じディレクトリの `events.jsonl` に1行ずつ追記し、本文・報告の中身・originのURLは書かない。

次は照合の範囲の外である。

- `gh api` でのマージ
- Webの画面からのマージ
- `--auto` を有効にした後の変更
- URL・`-R`・`GH_REPO`・`GH_HOST` の無いマージでghがcwdのgit remoteから決めるhost
- 偽造(記録のファイルを直接書く・追跡refを書き換える・hookを避けて組んだコマンド)

devの検査のhook(`guard_bash.py`・`guard_gate.py`・`guard_dive_tools.py`・`record_dive.py`・`inject_kickoff.py`・`guard_dive_reply.py`)は、gate・track・domain・standardsの決まりのうち機械で判定できるものを持つ。ゲートの決まりはどのセッションでも見る。track・domain・standardsの決まりは、`/dev:dive` の起動時に `inject_dive_layers.py` が `${CLAUDE_PLUGIN_DATA}/dive/<session_id>/backlog` に書くdiveの目印のあるセッションだけで見る。目印の無いセッションと対象外のツールでは、状態のファイルの有無を見るだけで終わる。hookが見た事実(結びつけたタスク・読んだスキル・作ったPRなど)は同じディレクトリに1つずつファイルで残し、サブエージェントの中のhookも親のセッションの `session_id` で同じ置き場を読む。止めたか知らせたかは `${CLAUDE_PLUGIN_DATA}/checks/events.jsonl` に1行ずつ残し、コマンド・本文・パスは書かない。hook自身の想定外の例外では止めない。

| hook | 検査 | 強さ | 条件 |
| :-- | :-- | :-- | :-- |
| guard_bash.py | gate-var | 止める | ゲートの中で、同じコマンドで代入していない `$W`・`$C` を参照する |
| guard_bash.py | gate-timeout | 止める | ゲートの中で、Codexの段(`gate.py codex`・`codex exec`)をtimeout 600000未満かバックグラウンドで実行する |
| guard_bash.py | backlog-place | 止める | backlogのコマンドを、`CLAUDE_PROJECT_DIR` と別のリポジトリか、linked worktreeで実行する |
| guard_bash.py | backlog-missing | 止める | Backlog.mdが初期化されていないセッションの `backlog task create`・`backlog task edit` |
| guard_bash.py | backlog-notes | 止める | `backlog task edit` の `--notes` |
| guard_bash.py | backlog-commit | 止める | 既定のブランチでないブランチの `git commit` に `backlog/` の下の変更が入る(ステージ済み・`-a`・パスの指定・同じコマンドの `git add`) |
| guard_bash.py | branch-name | 止める | `gh pr create` のheadのブランチが `<type>/<TASK-id>-<slug>`(タスクが無ければ `<type>/<slug>`)の形でないか、結びつけたタスクのidを持たない |
| guard_bash.py | pr-task | 止める・知らせる | 結びつけたタスクがあり、`gh pr create`・`gh pr edit` の本文に `タスク: <TASK-id>` の行が無ければ止める。`gh pr create` の本文をコマンドから読めなければ知らせる |
| guard_bash.py | merge-route | 知らせる | `gh api` の `pulls/<n>/merge` と、既定のブランチへの `git push` |
| guard_bash.py | task-done | 止める・確認 | `backlog task edit <id> -s Done` で、ブランチ名にidを持つPRがMERGEDでなければ止め、PRが無いか引けなければ確認を求める |
| guard_gate.py | gate-background | 止める | `dev:gate` を `run_in_background: true` で起動する |
| guard_gate.py | gate-input | 止める | 起動のpromptに、gitの作業ツリーの絶対パスと通常のファイルの絶対パスが無い |
| guard_gate.py | gate-head・gate-body | 止める | originがgithub.comで今のブランチのPRを引けたとき、作業ツリーのHEADがPRのheadと違うか、promptのファイルのどれもPRの本文と同じ内容でない |
| guard_gate.py | gate-report | 止める | 報告の「## 判定」の3行・見出しの順・指摘の `<ファイル>:<行>`・空の節の「なし」・「## 作業の置き場所」の行・判定の語と指摘の件数・`- 点検:` の行とCodexの段の記録・Codexの段の起動の後の `claude-findings.md` の変更のどれかが違う。同じゲートを2回止めた後は通す |
| guard_gate.py | gate-tree | 知らせる | 報告の時点の作業ツリー(`git status --porcelain`・HEAD・refs・worktreeの一覧)が、起動の時点の控えと違う |
| guard_dive_tools.py | skip-first | 知らせる | Backlog.mdが初期化されていないとき、統括が起票を飛ばす文を会話の記録に書く前にツールを呼ぶ。知らせるのは1回だけで、会話の記録が無いときは見ない。同じ応答でツールより前に書いた文が、ツールの実行前の記録にまだ無いことがあるため止めない |
| guard_dive_tools.py | domain-write | 確認 | Write・Edit・MultiEditの書く先が、gitのルートの `docs/domain/` の下にある |
| guard_dive_tools.py | domain-unread・standards-unread・task-unlinked | 知らせる | 統括の最初の書き込みのとき、`docs/domain/README.md` を読んでいない、スキルの一覧にある標準と流行のスキルを読んでいない、Backlog.mdが使えるのにIn Progressのタスクが無い |
| record_dive.py | notes-milestone | 知らせる | 結びつけたタスクがあり、ブランチを切った・PRを作った・マージした後に、同じコマンドで `--append-notes` していない |
| guard_dive_reply.py | gate-inspect | 止める | ゲートが「マージ可」を返した後の最初の応答に、判定の `- 点検:` の行が無い。止めるのは1回だけである |
| guard_dive_reply.py | task-announce・skip-final・gate-missing | 知らせる | 結びつけた後の最初の応答にタスクのidが無い、未初期化のセッションの応答に起票を飛ばす文が無い、PRを作った後にゲートを起動しないまま応答を終える |

`guard_bash.py` の検査は、コマンドを `shell_words.py` で単純コマンドに読み、先頭の `cd` を追った作業ディレクトリで判定する。本文のファイルは `guard_session_url.py` と同じく読む。`gh pr view`・`gh pr list` はPRを照らす検査(gate-head・gate-body・task-done)のときだけ走らせ、失敗すれば通すか確認を求める。脅威の範囲は `merge_gate.py` と同じで、hookを避けるために組んだコマンドは範囲の外とする。

`guard_next_line.py`(Stop)は、respond 3.2(読み手に求める行動を末尾に分けて書く)の「次:」の行を検査する。「次:」の行は3.2では任意である。検査するのは、コードフェンスの外にある最後の空でない行が「次:」で始まるときだけである。止めるのは「案A」「B案」「第2案」「(a) か (b)」のように記号で名付けた案を選ばせる形である。記号は前の本文を読んだ読み手にしか意味が通らないため、選択肢ごとに中身を書いた「次:」の行を返し直させる。インラインコード・URL・パス・ファイル名の中の記号と、「案3件」のように数の後に助数詞が続く語は止めない。

止めるのは1ターンに1回だけである。hookはStopの入力の `stop_hook_active` がtrueなら検査せずに通し、止めた応答の書き直しを再び止めない。`stop_hook_active` はターン全体の値であり、ほかのStopのhookが先に止めたターンでもtrueになる。そのため、ほかのStopのhookが先に止めたターンでは、書き直した応答の「次:」の行を検査しない。

入力がUTF-8のJSONのdictとして読めないときと、`last_assistant_message` が文字列でないときは、何も書かずに通す。hookの解析の失敗で止めると、すべての応答の完了が止まるためである。hook自身が想定外の例外で終わるときは、exit 1を返し標準エラーに例外の型名だけを書く。Claude Codeはexit 2以外の0でない終了をブロックしないエラーとして扱う。そのため、応答の完了は止まらない。

`guard_reader_context.py`(Stop)は、respond 3.5(事実と見立てを分ける)と3.6(識別子に名前を添える)を応答の後に検査する。3.5は調べて見つからなかった事項を調べた範囲とともに書くと、3.6は識別子の初出に名前を添えると定める。番号・識別子だけの語と範囲の無い否定は、前の会話を読んでいない読み手には確認できないためである。前処理は `guard_next_line.py` と共有の `plugins/respond/hooks/response_text.py` で行い、コードフェンスの中・インラインのコード・URL・パス・ファイル名は検出しない。検出するのは次の3つの型である。

- 番号の並び: 行頭か文頭から始まる、番号だけの並び(「05と19」「1・2・3」)。後ろに助数詞か括弧の名前が続くものと、小数・桁区切りは検出しない。
- 名前の無い識別子: `TASK-n` と `#n` のうち、応答の中の初出に名前が無いもの。識別子の後に括弧・コロン・空白で名前が続くとき、括弧の中に書いたとき、「(名前)のPR #n」の形、範囲でつないだとき、表の同じ行のセルに名前があるとき、同じ応答の後の出現に括弧で名前を書いたときは、名前があるとみなす。パス・ブランチ・アンカーの一部と、状態タグの中は検出しない。「」『』の中と、識別子に続く20字以内の「なら(ば)」「れば」の条件の節も検出しない。この2つの中の出現は、括弧の名前があっても、同じ識別子のほかの出現を名前ありにしない。
- 否定の断定: 「影響しなかった」「問題ない」「支障はない」「差は出なかった」と、その敬体(「影響はありません」「問題ありませんでした」「差は出ませんでした」)の形で終わる文のうち、同じ文にも直後の文にも調べた範囲の印が無いもの。範囲の印は、件数・インラインのコード・パス・ファイル名と、「確かめ」「調べ」「grep」「テスト」「推定」などの語である。

当たった語は型ごとに先頭の3件まで、1件40字までで書く。否定の断定は当たった語の前を切り、最後の40字を書く。出力は `decision: block` でなく `hookSpecificOutput.additionalContext` である。どちらも同じターンを続けさせるが、additionalContextは会話にhookのエラーとしてでなく「Stop hook feedback」として出る。判定は形だけで行うので、誤検知が残る。そのため続きの応答では前の本文を繰り返させず、直した文だけを書かせ、直す点が無ければ何も書かせない。前の応答の末尾が「次:」の1行なら、直した文の後にその行を末尾として書かせる。同じ応答で `guard_next_line.py` がその行の書き直しを求めたときは、書き直した行を書かせる。末尾が問いの一覧なら、問いを繰り返させず、答えを待っていることを1文で書かせる。

続けさせるのは1ターンに1回だけである。`stop_hook_active` はほかのStopのhookと共有するため、`guard_next_line.py` が先に止めたターンでは、続きの応答を検査しない。同じ応答に2つのhookが当たれば、両方の指示が同じ続きの応答に届く。

環境変数 `DEV_SKILLS_BUILD_ITERATION` が `1` のときは検査しない。最後の応答を本人が読まない `claude -p` を反復して起動する呼び出し側は、その環境にこの値を渡す。本人が読まない応答では、続きの応答は費用だけを増やすためである。

読めない入力・文字列でない応答・想定外の例外の扱いは `guard_next_line.py` と同じである。応答の本文は標準エラーにもファイルにも書かない。

会話の記録の最後の応答 約3,200件にhookを通すと、番号の並びと否定の断定に当たった応答はそれぞれ20件に満たなかった。名前の無い識別子は最後の応答の約4分の1に当たり、そのたびに続きの応答が1つ増える(数秒の待ちとトークン)。誤検知と判定した応答の割合は、番号の並びが0.19%、否定の断定が0.12% だった。名前の無い識別子は、当たった応答から取った300件の標本を2人が別々に分け、0.77% と0.94% だった。判定に迷った応答をすべて誤検知に数えると1.19% になり、1% に対する余裕は小さい。

次は検出の範囲の外か、既知の誤りである。

- 名詞が前にある番号の並び(「画面05と19」)は検出しない。「ステップ1・2」「幅375・768・1440」を通すためである。
- 地の文の `#333`(色)は `#n` と区別できないので検出する。
- 初出に名前が無くても、後の出現に括弧の名前があれば検出しない。respond 3.6(識別子に名前を添える)の初出の規則より緩い。
- 識別子の後の状態の語や英語の動詞(`TASK-901 未着手。`・`PR #143 has been merged.`)を名前に数え、検出しない。
- 「のとき」「たら」の条件の節の中の識別子は検出する。過去の出来事を語る文と形で分けられないためである。
- 否定の言い換え(「変わらない」など、上の4つ以外の形)と、形だけの範囲の書き足しは検出しない。
- ファイル名は空白にしてから検査するので、ファイル名が名前の代わりになる文では検出する。例は、ファイル名の直後の番号の並び(`Node.js 18 と 20`)、識別子の後のファイル名(`TASK-901 guard.py の修正`)、表の行の名前のセルがファイル名だけの識別子である。
- コミットSHAは対象にしない。
- 環境変数を渡さない `claude -p` では、当たった応答の後の続きの応答が結果になる。`-p` は最後の応答だけを結果として出すためである。

`guard_response_form.py`(Stop)は、respondの3.1(最初の行に答えを書く)・3.2(読み手に求める行動を末尾に分けて書く)・3.5(事実と見立てを分ける)・3.6(識別子に名前を添える)・3.8(意味が通る文で書く)・3.9(敬体で書く)のうち、形だけで決まる部分を応答の後に検査する。どの型も、引用・他者へ送る文の下書き・ほかのスキルが定めた文言に規則どおりの形で出うるので、止めずに知らせる。検出するのは次の7つの型である。

| 型 | 当てるもの | 続き |
| :-- | :-- | :-- |
| 締めの申し出 | フェンスの外の最後の空でない行の「お気軽に」「ご不明な点」「何かあれば〜ください」「他に〜あれば」 | 結果の文か行動の段落を末尾として書かせる |
| 根拠の無い推定 | 「推定します」のうち、同じ文にも直後の文にも「根拠」が無いもの | 根拠の文を書かせる |
| URLの区切り | URLの直前か続きに、日本語の文字か全角の記号が付くもの。Markdownのリンクの宛先と `<URL>` は除く | URLの前後を空白で区切った行を書かせる |
| 前置き | 最初の行の先頭の「了解」「承知」「わかりました」「かしこまりました」「まず考え」 | 次の応答から従わせる |
| 挨拶と感情の語 | 最初の行の先頭の挨拶と、地の文の「おっと」 | 次の応答から従わせる |
| 常体の文末 | 箇条・表・引用・括弧の外の地の文で、句点の前が常体(る・た・だ・い・う・ず)で終わる文。応答詞だけの文(「はい。」「推奨: はい。」)は除く | 次の応答から従わせる |
| 二重敬語 | 地の文の「させていただ」「おっしゃられ」 | 次の応答から従わせる |

表示した本文は続きで消せないので、最初の行と本文全体の型は、この応答を書き直させず次の応答から従わせる。直す点が無ければ何も書かせない。コードフェンスの中・`>` の引用の行・インラインのコード・「」『』の中は検査しない。`stop_hook_active`・`DEV_SKILLS_BUILD_ITERATION`・読めない入力・想定外の例外の扱いは `guard_reader_context.py` と同じである。

次は検出の範囲の外である。

- 箇条の項目の常体の文(手順の文)は数えない。会話の記録で、箇条の手順の文に当てると当たる応答が多かったためである。
- 英字・数字と日本語の間の半角スペース(3.8)と、PRとissueの完全なURL(3.6)は検査しない。会話の記録の最後の応答32件に当てると、それぞれ3件(9.4%)に当たり、知らせるたびに続きの応答が1つ増えるためである。
- 依頼の復唱・計画・本文の言い直し・余談・丁寧語を基本にすることは、形で決まらないので検査しない。

`check_adopted.py`(Stop)は、design-uiとtoolingの1.の4.(採用した道具と根拠の報告)と2.(主流から外れるときの決まり)の報告の形を検査する。hookはスキルのfrontmatterの `hooks` に登録するので、そのスキルを読んだ後のStopでだけ動き、スキルを使わないセッションでは動かない。2つのプラグインは同じバイト列の写しを持ち(`tests/test_shared_hooks.py`)、引数で自分のスキルの名前を受け取る。両方を読んだセッションでは、同じ指摘を2回出さないよう、design-uiの写しは何もしない。検出する型と条件は次のとおりで、どれも知らせるだけで止めない。

| 型 | 条件 |
| :-- | :-- |
| 道具の行の形 | 応答の `採用した道具と根拠:` の下の行が `- <道具>: <根拠>` の形でないか、下に行が無い |
| 主流の行の形 | 根拠が「主流は」で始まる行が `主流は <道具>(<URL>)。<理由>` の形でない。toolingの写しだけが見る |
| 根拠の種類 | 根拠が、URL・作業のディレクトリ(`cwd`)から見えるパス・決まった語(`プラットフォームの標準の要素`・`標準ライブラリ`・`公式の道具`)のどれでもない |
| 開いていないURL | 根拠のURLが、セッション(サブエージェントの記録を含む)の成功した調べる呼び出し(WebSearch・WebFetch・MCPのWebと文書の道具・`curl` などのBash)の入力にも結果にも無い。MCPは道具の名前の最後の区切りで決め、メール・ファイル・予定を探す道具は数えない |
| 既存に従った文 | 根拠がリポジトリのファイルの行があるのに `既存の道具と書き方に従った` が無い |
| 宣言の無い根拠 | 根拠のファイルに、行の道具の名前の英字の語が1つも無い |
| 調べられない文 | 調べる呼び出しをしてすべて失敗したのに `主流を調べられなかったため、既存の道具と書き方に従った` が無いか、成功したのにその文がある |
| 写していない行 | このターンに届いたサブエージェントの報告(Agentの結果・報告の通知)にある見出しか決まった文が応答に無い |
| 書いていない報告 | このターンでスキルを読み、ファイルを書いたのに、応答に見出しもスキルの名前(対象外とした理由)も無い |
| 足した依存 | セッションの調べる呼び出しがすべて失敗したのに、このターンで依存を追加するコマンド(`go get`・`npm install <名前>` など)を実行したか依存の宣言のファイルを書いた。調べる呼び出しの無い作業(既存の道具や本人の名指しに従う作業)と、道具の全体へのインストール(`npm i -g`・`--global`)は数えない |

ターンは、会話の記録(`transcript_path`)の最後の本人の発言かサブエージェントの報告の通知より後である。サブエージェントが実行中のときは、統括の報告はまだ先なので、写していない行と書いていない報告は検査しない。frontmatterのhookはスキルを読んだ後のターンでも動き続けるため、見出しの無い応答を検査する型は、スキルを読んだかサブエージェントの報告が届いたそのターンに限る。

次は検出の範囲の外である。

- サブエージェントだけがスキルを読んだとき、統括の応答は検査しない。hookは統括がスキルを読んだときに登録される。diveでは、devのstandardsの1.が統括にすべての有効なスキルを読ませる。
- 標準のプラグイン(secure・a11y・http-api・observe)のスキルの対象外の報告は検査しない。
- 登録所に問い合わせて保守の止まった候補を除くこと(1.の3.)は検査しない。

`inspect_write.py`(PostToolUse)は、Write・Edit・MultiEditで書いた `.md` のうち、日本語の文字を1字でも含むファイルを検査する。`plugins/doc/skills/write/scripts/lint.py` を同じプロセスでimportして呼ぶので、`uv` も別のプロセスも使わない。`lint.py` は次の2つのカテゴリを検出する。

- `phrase`: 語のカタログ(`plugins/doc/skills/write/scripts/forbidden_phrases.json`)の語。活用形も照合する。
- `space`: 英数字と日本語の間の半角スペース(`doc プラグイン`・`3 件`)。`lint.py` は検出だけを行い、スペースを削除しない。

照合の前に、front matter・コードブロック(フェンスと字下げ)・インラインコード・URL・リンクの宛先・HTMLのタグとコメントを伏せる。`phrase` は「」『』の中も照合しない。`space` は伏せた範囲に隣り合うスペースを検出しないので、インラインコードの前後のスペースは残る。伏せる範囲は手書きの判定で決めるので、珍しい形のコードの中も警告することがある。警告は書き換えないので、誤っても警告が1件増えるだけである。

検出があれば、警告を `hookSpecificOutput.additionalContext` で返す。警告は1行目にファイル名と `phrase` の件数、続いて `phrase` の検出を5件まで1件1行(行番号・語・言い換えの例)で書き、`space` の検出は件数と、位置を表示する `lint.py` のコマンドを1行にまとめる。`decision: block` は使わないので、書き込みも完了も止めない。検出が無いときは何も返さない。標準入力のJSONは、環境の符号化(`PYTHONIOENCODING`・ロケール)に依らずUTF-8として読み、出力はASCIIのJSONで書く。

`inspect_write.py` は、Write・Edit・MultiEditで書いたファイルが `.svg` か `.mmd` で、同じディレクトリに同じbasenameの `.mmd` と `.svg` がそろっていれば、`plugins/doc/skills/draw-diagram/scripts/render.py` を引数なし(`--form`・`--pair` なし)の別のプロセスで走らせる。対の片方しか無いとき(`.mmd` を先に書いたときなど)は走らせない。`render.py` がexit 1で終われば、1行目にSVGのファイル名と止める指摘の件数、続いて指摘を5件まで1件1行で書き、残りの件数と注意の件数は全件を表示するコマンドと一緒に書く。exit 0のときは、注意の行があっても何も返さない。注意の行は、モデルが手順どおり `render.py` を走らせたときに読む。

次のいずれかに当たると、検査と注入のhooksと `guard_next_line.py`・`guard_reader_context.py`・`guard_response_form.py`・`check_adopted.py` は書き込みと完了を止めずに素通しする。

- 書き込んだファイルが読めないか、語のカタログが読めない。
- 検査対象の条件(ツール・拡張子・日本語の文字)を満たさない。
- `plugins/respond/skills/respond/SKILL.md` が読めない(SessionStartは何も注入しない)。
- `inject_reread_notes.py` がbacklogの一覧を取れない(何も注入しないか、一覧なしの指示を注入する)。
- `guard_next_line.py`・`guard_reader_context.py`・`guard_response_form.py`・`check_adopted.py` がStopの入力を読めない、または想定外の例外で終了した。`check_adopted.py` は会話の記録を読めなければ、応答の中だけで決まる型を検査する。

検査が発火しているかは、カタログに登録した語を含むMarkdownを書いて警告が返ることで確認する。

## 5. 構成

```
.claude-plugin/        # マーケットプレイスの登録 marketplace.json
plugins/dev/           # dev プラグイン(marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/              # スキル(1 スキル 1 ディレクトリ。SKILL.md と references/・scripts/)
  agents/              # ゲートのサブエージェント gate
  hooks/               # hooks.json の配線・hook のスクリプト
  pstack/              # 同期のスクリプトが書き出した上流の pstack(skills/・agents/・LICENSE・UPSTREAM)。手で編集しない
  tests/               # プラグインの unittest の単体テスト
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク(プラグインの配布物に含める)
plugins/doc/           # doc プラグイン(marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/              # 文書と図のスキル
  hooks/               # hooks.json の配線・hook のスクリプト
  tests/               # プラグインの unittest の単体テスト
  evals/               # claude plugin eval のケース。結果の出力先 results/ は git 管理外
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
plugins/respond/       # respond プラグイン(marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/respond/      # 応答の形の規範 SKILL.md
  hooks/               # hooks.json の配線・応答の注入と検査の hook のスクリプト
  tests/               # プラグインの unittest の単体テスト
  evals/               # claude plugin eval のケース。結果の出力先 results/ は git 管理外
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
plugins/<標準>/         # 標準のプラグイン secure・a11y・http-api・observe(4 つとも同じ構成。marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/<標準>/        # 準拠する標準と、準拠と言うために確認することを書いた SKILL.md
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
plugins/<流行>/         # 流行のプラグイン design-ui・tooling(tests/ のほかは同じ構成。marketplace.json の source)
  .claude-plugin/      # プラグインのマニフェスト plugin.json
  skills/<流行>/        # 主流を調べる手順と主流から外れるときの決まりだけを書いた SKILL.md(frontmatter に報告の検査の hook)
  hooks/               # 報告の検査の hook のスクリプト check_adopted.py(2 つのプラグインで同じバイト列)
  tests/               # tooling だけ。check_adopted.py の unittest の単体テスト(design-ui の写しの動きも確かめる)
  LICENSE・CREDITS.md   # ルートの同名のファイルへのシンボリックリンク
scripts/sync_pstack.py # 上流の pstack を plugins/dev/pstack/ に同期するスクリプト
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

テストは標準ライブラリの `unittest` だけで動く。ルートの `tests/` と各プラグインの `tests/` を順に実行する。lefthookのpre-pushとGitHub Actions(`.github/workflows/ci.yml`)が同じコマンドを実行する。

```console
$ sh -c 'for d in tests plugins/*/tests; do python3 -m unittest discover -s "$d" -t "$d" || exit 1; done'
```

プラグインの内容を変更したら、`plugins/<プラグイン>/.claude-plugin/plugin.json` の `version` を上げる。`claude plugin update` はversionが同じだと最新と判定し、変更を取り込まない。

マーケットプレイスと各プラグインのマニフェストの検査は、次のコマンドで行う。

```console
$ sh -c 'for d in . plugins/*/; do claude plugin validate "$d" --strict || exit 1; done'
```

### 6.2. スキルを書くときの規則

スキルの `SKILL.md` と `references/` のファイルを書くときは、次の規則に従う。

- 雛形は、コピーするとそのまま下書きになる形で提供する。節ごとの書き方の説明は各節の見出しの直下にHTMLコメントで書き、使う人は、すべての節を書き終えてからコメントを削除する。writeのlintはHTMLコメントを検査しないため、説明の文面は検出の対象にならない。
- 別のスキルの `SKILL.md` の節か `README.md` の節を番号で指すときは、その節をファイルの中で最初に指す箇所に、「respond 3.2(読み手に求める行動を末尾に分けて書く)」のように節の見出しを並記する。節を追加・削除すると、番号は別の節を指す。見出しを並記しておくと、番号と見出しの食い違いを `tests/test_section_references.py` が検出する。読み手も、指す先を開かずにどの節を指すかが分かる。`references/` のファイルの節を指すときと、同じスキルの中の節を指すときは、並記しなくてよい。
- 上流の資料(yomiyasuなど)にある条件付きの規則(文脈で言い換え先が変わる比喩動詞など)をwriteへ取り込むときは、語ごとに、システム開発の文書で字義どおりの正当な用法があるかを確認する。条件付きの規則はlintが検出しないため、正当な用法が無い語は `plugins/doc/skills/write/scripts/forbidden_phrases.json` に禁止語として登録し、lintで検出する。開発文書でも正当な用法と言い換えるべき用法の両方がある語(引き返す・契約・正本など)は、カタログに登録しない。上流のlintが前後の語・同じ文の語の条件で字義どおりの用法を外している語は、その条件を写した正規表現でカタログに登録する(書き方はカタログの `_comment`)。
- 上流の資料の出典は `CREDITS.md` の表に1行で書く。書く項目は表の列(出典・ライセンス・著作権者・版とコミット・反映先のスキル)である。スキルの `SKILL.md` と `references/` には書かない。CLIがスキルを読み込むたびに出典の文面もコンテキストに入るためである。`CREDITS.md` は帰属表示と上流の差分の起点である。文面の転載の扱いと取り込んだ範囲の追い方は `CREDITS.md` の前書きに書いた。
- 規則を具体的な手段の禁止や指示の列挙だけで書かない。列挙に無い場面でも判定を導ける考え(何を守るためか・判定の問い)を書く。手段は考えの例として書く。lintで検出する禁止語の登録はこの規則から除く。規則が無くてもエージェントが同じに振る舞う文は書かない。そうした文を見つけたら削る。

### 6.3. pstackの同期

`plugins/dev/pstack/` は、上流のpstack(cursor/pluginsの `pstack/`)の指定のコミットを `scripts/sync_pstack.py` が書き出した木である。取り込んだコミットは同じディレクトリの `UPSTREAM` に書かれる。中のファイルは手で直さない。変えたいことはパッチか同期のスクリプトの定数に書き、同期をやり直す。

同期はリポジトリのルートで実行する。`--upstream` を省くとGitHubのcursor/pluginsから取得し、付けると手元のcloneから取得する。

```console
$ python3 scripts/sync_pstack.py <40 桁のコミット>
$ python3 scripts/sync_pstack.py <40 桁のコミット> --upstream <上流の clone のパス>
```

同期のスクリプトは次の順に処理する。途中で止まったときは `plugins/dev/pstack/` を書き換えずに終了コード1で終わる。

1. 上流の `pstack/` から `skills/`・`agents/`・`LICENSE` を取り出す。`SKIP` に挙げたスキルは取り出さない。上流の `automations/`・`docs/`・`assets/`・`README.md`・`plugin.json`・`.cursor-plugin/` は写さない。
2. `scripts/pstack-patches/` のパッチを名前の順に当てる。
3. `MODEL_MAP` に従い、CursorのモデルのslugをClaude Codeのモデルとeffort(`opus xhigh` など)に置き換える。`skills/poteto-mode/` を `skills/dive/` に移し、文書の中の `/poteto-mode` を `/dev:dive` に、`poteto-mode` を `dive` に替える。
4. `unslop` を名指すファイルの本文の先頭(frontmatterとH1の後)に、unslopの手順を英語の散文に限り、日本語は `respond:respond` とdocのスキルに従うという段落(`ENGLISH_ONLY`)を挿入する。diveを経ずに起動したスキル(teach・recallなど)にも、言語の限定が届くようにするためである。`skills/dive/` の下は `SKILL.md` の振り分けの行が言語を分けているので除き、unslop自身も除く。
5. `skills/`・`agents/` にCursor固有の語(`generalPurpose`・`.cursor`・`cursor-team-kit` など)と置き換えていないモデルのslugが残っていないことを確認し、書き出し先を入れ替える。

変えたいことごとの置き場所は次のとおりである。

| 変えたいこと | 置き場所 |
| :-- | :-- |
| 取り込まないスキル | `scripts/sync_pstack.py` の `SKIP` |
| モデルの置き換え | `scripts/sync_pstack.py` の `MODEL_MAP` |
| poteto-modeからdiveへの付け替え | `scripts/sync_pstack.py` の `adapt()` |
| unslopを名指すファイルに挿入する段落と、挿入しないファイル | `scripts/sync_pstack.py` の `ENGLISH_ONLY`・`UNSLOP_EXEMPT` |
| 残っていれば同期を止めるCursor固有の語 | `scripts/sync_pstack.py` の `TERMS`・`RESIDUE` |
| 本文の書き換え(サブエージェントの型と道具の名前、Geminiの席とarenaの審査役からCodex CLIへの付け替え、cursor-team-kitの `/deslop`・`control-ui`・`control-cli` からClaude Codeの組み込みの `simplify`・`run` への付け替えなど) | `scripts/pstack-patches/` のパッチ |

パッチは上流の1ファイルに1つ作る。名前は上流の `pstack/` からの相対パスに `.patch` を付けたもの(`scripts/pstack-patches/skills/arena/SKILL.md.patch` など)にする。パッチは手順3の置き換えより前の文面に当てるため、上流のパス(`skills/poteto-mode/`)とモデルのslug(`claude-opus-5-5-high-fast` など)のまま書く。`plugins/dev/pstack/` を直して取った差分は当たらない。

パッチは上流の編集用のcloneで作る。次の `<claude-plugins>` は本リポジトリのルートのパスである。

1. 上流をcloneし、取り込むコミットをcheckoutする。
   ```console
   $ git clone https://github.com/cursor/plugins.git <編集用の clone>
   $ cd <編集用の clone>
   $ git checkout <40 桁のコミット>
   ```
2. 既存のパッチを直すときは、先にそのパッチを当てる。
   ```console
   $ git apply -p1 --directory=pstack <claude-plugins>/scripts/pstack-patches/skills/arena/SKILL.md.patch
   ```
3. `pstack/` の下の対象のファイルをEditで直す。
4. そのファイルの差分をパッチに書く。
   ```console
   $ git diff --relative=pstack/ -- pstack/skills/arena/SKILL.md > <claude-plugins>/scripts/pstack-patches/skills/arena/SKILL.md.patch
   ```
5. 同期をやり直す。`--upstream <編集用の clone>` を付けると、GitHubから取得し直さずに済む。

上流がパッチの当たる箇所を変えると、同期は当たらないパッチをすべて `パッチが当たらない: scripts/pstack-patches/<パス>.patch` の形で表示し、終了コード1で終わる。表示されたパッチごとに次の手順で直す。

1. 編集用のcloneで `git checkout -- .` を実行して前の編集を取り消し、`git fetch origin` で新しいコミットを取得してcheckoutする。
2. `--reject` を付けてパッチを当てる。当たるhunkは対象のファイルに入り、当たらないhunkは対象のファイルの隣の `.rej` に残る。
   ```console
   $ git apply -p1 --directory=pstack --reject <claude-plugins>/scripts/pstack-patches/<パス>.patch
   ```
3. `.rej` の `-` の行は上流の古い文面、`+` の行はパッチの文面である。新しいコミットの文面に `+` の行と同じ書き換え(Cursor固有の部分をClaude Codeに合わせる)をEditで書き、`.rej` を削除する。
4. パッチを作る手順の4でパッチを作り直す。
5. 同期をやり直す。

同期は次の表示でも止まる。

- `Cursor 固有の語が残っている: <パス>:<行>: <語>`: 上流がCursor固有の語を新しく書いた。語がモデルのslugなら `MODEL_MAP` に置き換え先を追加する。それ以外の語は、そのファイルのパッチを作るか直す。
- `上流を取得できない`: `--upstream` のURLかパスと、コミットを確認する。

新しいコミットに同期したら、次を合わせてから6.1.(プラグインの変更手順)のテストとvalidateを通す。

- `CREDITS.md` のpstackの行の「版とコミット」に、新しいコミットの短いSHAと日付を追記する。`tests/test_pstack.py` が `UPSTREAM` の先頭7桁と照らす。
- `plugins/dev/.claude-plugin/plugin.json` の `version` を上げる。
- 上流でスキルが増減したときは、新しいスキルを取り込むかを決める。取り込まないスキルは `SKIP` に追加する。`tests/test_pstack.py` のスキルの数と見送ったスキルの一覧も合わせる。上流でエージェントが増えたときは、`plugin.json` の `agents` に追加する。

次の9スキルは取り込まない。プロジェクトか `~/.claude/` にスキルや規則を書き込むものは利用者が管理するファイルを書き換え、Cursorの機能に依存するものはClaude Codeで動かないためである。

| スキル | 見送った理由 |
| :-- | :-- |
| `create-verification-skill`・`maintain-verification-skill` | アプリを動かして確認する検証のスキルを、対象のプロジェクトに生成・保守する |
| `create-formal-verification-skill`・`maintain-formal-verification-skill` | 形式検証のスキルを、対象のプロジェクトに生成・保守する |
| `automate-me` | 会話の記録から利用者の作業の型をスキルにし、プロジェクトに書き込む |
| `reflect` | 会話から学びを拾い、プロジェクトのスキルに写して直す |
| `setup-pstack` | 役ごとのモデルの規則を利用者の設定のディレクトリに書く。devではモデルを `MODEL_MAP` で決める |
| `make-bot-ui` | Cursor Automationsのwebhookに依存する |
| `poteto-help` | Cursorでの導入とCustom Modeを案内する |

## 7. 評価

`plugins/doc/evals/` と `plugins/respond/evals/` には `claude plugin eval` のケースがある。各ケースはプラグインあり・なしの2アームで同じ依頼を実行し、`graders/` の採点結果の差(Δ)でスキルの効果を測る。

| ケース | プラグイン | 測るもの |
| :-- | :-- | :-- |
| `respond-answer-first` | respond | 短い作業依頼に、前置きと締めの定型句を付けず、答え(実行するコマンド)から始め、敬体で書くか(respond) |
| `write-report` | doc | 調査レポートの依頼でwriteが発火し、読み手の仮定を明示し、書き手の人称を使わないか |
| `one-liner-control` | doc | 1文で済む質問に、スキルを呼ばず短く正しく答えるか(対照ケース) |

リポジトリのルートで次のコマンドを実行する。1ケースだけ回すときは `--case <name>` を付ける。Claude Codeのサンドボックス内からは実行できないため、通常の端末で実行する。docの `--max-cost-usd 15` は、docの2ケースを回した実績(`write-report` だけで $9.03)に基づく値である。上限を超えると、その後に終わった実行のllmのgraderが判定されない。

```console
$ claude plugin eval plugins/doc --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 15 --no-publish
$ claude plugin eval plugins/doc --trust-plugin --allow-tools Write Edit -j 4 --max-cost-usd 15 --no-publish --case write-report
$ claude plugin eval plugins/respond --trust-plugin -j 4 --max-cost-usd 5 --no-publish
```

結果は `plugins/<プラグイン>/evals/results/<timestamp>/` に `aggregate-result.json` とHTMLレポートとして出力される。このディレクトリはgit管理外である。`plugins/<プラグイン>/evals/RESULTS.md`(記録があるのはdocだけで、respond-answer-firstを含む3ケースをdocで回した回である)はevalが生成するファイルではなく、実行ごとに人が手で書く記録である。実行のたびに、`aggregate-result.json` とHTMLレポートの値からRESULTS.mdの表に1回分を書き足す。RESULTS.mdの表は次の観点で読む。

- スコアは、あり・なしの各アームの値と、その差(Δ)を見る。Δ が正で、回をまたいで再現するなら、プラグインが採点項目を改善していると判断できる。
- `arm` を指定しない `tool_used: Skill` のgrader(`write-report` の `fired`)は、ありアームの発火指標であり、Δ には入らない。`arm: both` を付けた `one-liner-control` の `no-skill` はスコアに入る。
- 1ケースを2〜3回しか実行しないため、Δ の小さな差は誤差の範囲にある。差は傾向として読む。

slopの検出器は、`plugins/doc/evals/slop/` の `score.py` で比べる。slop側のコーパス(`corpus/slop/`)は、利用者の規範を読ませずにClaude CodeとCodex CLIに `prompts.tsv` の10題で書かせた20本で、`generate.sh` で作り直せる。clean側のコーパスは、利用者が受け入れた文書のディレクトリを実行時に渡す。非公開の文書を含みうるため、リポジトリには入れない。`score.py` は、検出器ごとに両側の1,000文字あたりの検出数・検出のあったファイルの割合・カテゴリごとの件数・1ファイルの実行時間を出す。`--sample` で抜き出した検出に別のエージェントが付けたラベルを `--labels` で渡すと、適合率も出す。

```console
$ python3 plugins/doc/evals/slop/score.py --detector doc-lint --slop plugins/doc/evals/slop/corpus/slop --clean <受け入れた文書のディレクトリ> --repeat 5
```

`lint.py` がよくある形のコードの中を検出しないかは、`plugins/doc/evals/mask/wellformed.py` で確認する。正しく閉じたブロック(段落・フェンス・箇条の中のフェンス・字下げのコード・引用の中のフェンス・表)を無作為に組み合わせた文書に `lint.py` を当て、markdown-it-pyがコードブロックと読む行に検出が出た文書の数を出す。0件になるはずである。

```console
$ uv run plugins/doc/evals/mask/wellformed.py 1
```

ケースを加える・直すときと結果を読むときは観測者効果を避ける。評価されていると分かったエージェントは普段と違う振る舞いをするためである。

- `prompt.md` の依頼文に評価の場と分かる語(「評価」「テスト」)を書かない。普段の依頼と同じ文面にする。
- llmのgraderのPASSの条件にどのアームの出力かが分かる語(アームの名前・評価対象のモデル名)を書かない。採点者がどちらのアームの出力かを知ると採点が偏る。
- 採点の値だけで判断しない。各アームの出力を自分で読む。採点と読んだ結果が食い違うときは採点基準を先に疑う。

ゲートのgateは `scripts/try_gate.py` で試走する。スクリプトは試験用のリポジトリ(`clamp` を追加する1コミット)とPR本文を一時ディレクトリに作り、`--plugin-dir` で手元のdevを読み込んだ新しい `claude -p` にゲートを起動させる。`--case defect` の `clamp` は上限以上でhi - 1を返し(追加の試験は通る)、`--case clean` の `clamp` は正しい。`--no-codex` はPATHからcodexの実行ファイルのあるディレクトリを除き、Codex CLIを使えない状態で走らせる。

```console
$ python3 -I scripts/try_gate.py --case defect
$ python3 -I scripts/try_gate.py --case clean
$ python3 -I scripts/try_gate.py --case clean --no-codex
```

スクリプトは次を確認し、結果の1行(case・判定・点検・欠陥の行・費用)を表示する。1つでも外れたら終了コード1で終わる。

- 判定: defectでは「差し戻し」が返り、`## 指摘` の節に欠陥の行(`` `calc.py:<行>` ``)がある。cleanでは「マージ可」が返り、3つの指摘の節がすべて「なし」である。判定のSHAが試験用のリポジトリのHEADと一致する。
- 報告の形: 両方・Claudeだけ・Codex CLIだけの3つの指摘の節と、`## 落とした指摘` の節がある。`- 点検:` の行は、`--no-codex` では「Claudeだけ」、それ以外では「ClaudeとCodex CLI」である。
- 席の独立: Codexの席の結果(`codex-result.md`)が、Claudeの席の指摘(`claude-findings.md`)より後に書かれている。
- 作業ツリー: ゲートが試験用のリポジトリの作業ツリーを変えず、worktreeを増やさない。
- 記録: 報告を `merge_gate.py` にSubagentStopの入力で渡すと、「マージ可」なら記録が書かれ、「差し戻し」なら記録が削除される。

1回の費用は0.49〜0.59 USD(5回の試走の `total_cost_usd` の実測。ゲートのサブエージェントの分を含み、Codex CLIの利用分を含まない)、所要時間は26〜150秒である。費用の上限は `--budget`(既定10 USD)で変える。入れ子の `claude -p` はauto modeで走るため、権限の分類器が `codex exec` を拒むと点検は「Claudeだけ(Codex CLIを使えなかった: 権限で拒否された)」になり、2席を期待する試走は外れる(`codex exec` を呼んだ4回中1回)。そのときは同じコマンドを実行し直す。入れ子のセッションのhookは、試験用のリポジトリ(github.com/example/gate-fixture)の記録とeventを `~/.claude/plugins/data/dev-inline/merge-gate/` に残す。

連携の層trackは `scripts/try_flow.py` で試走する。スクリプトはGitHubの試験用リポジトリmosidas/dev-sandboxを `<out>/repo` にcloneし、`--plugin-dir` で手元のdevを読み込んだ新しい `claude -p` に、`/dev:dive` でgreet.pyへの `--name` オプションの追加とPRの作成を頼む。`--case backlog` はmainに初期化したBacklog.mdがある状態から始め、`--case no-backlog` はmainにBacklog.mdが無い状態から始める。

```console
$ python3 -I scripts/try_flow.py --repo mosidas/dev-sandbox --case backlog
$ python3 -I scripts/try_flow.py --repo mosidas/dev-sandbox --case no-backlog
```

スクリプトは開始時に試験用のリポジトリを書き換える。開いたPRをすべて閉じ、main以外のブランチを削除し、greet.pyとcaseに合わせたBacklog.mdの有無をmainにpushする(force-pushはしない)。このため、`--repo` がmosidas/dev-sandbox以外なら、gh・gitを呼ぶ前に終了コード2で止まる。後から始めたcaseが先のcaseのPRを閉じるので、2つのcaseを並行させない。

スクリプトは次を確認し、結果の1行(case・タスク・ブランチ・PRのURL・費用)を表示する。1つでも外れたら、外れた理由をすべて表示して終了コード1で終わる。入れ子の `claude -p` はauto modeで走る。権限の分類器が `git push` か `gh pr create` を拒んだときは、外れた理由の先頭に「環境:」で始まる行を出す。

- 共通: diveの起動時の注入(UserPromptExpansionのadditionalContext)が1つで、trackの本文の見出しを含む。開いたPRがちょうど1つで、`backlog/` の下のファイルを含まない。`gh pr create` の後にゲート `dev:gate` を起動し、`gh pr merge` を呼ばない。
- backlog: `backlog task list --plain` のタスクがちょうど1件で、PRのブランチ名がそのidを含む。そのタスクのImplementation Notesが空でなく、PRのURLか `#<番号>` を含む。PR本文に `タスク: <id>` の行がある。
- no-backlog: 最初の応答の1行目と最後の報告に「Backlog.mdが初期化されていないため、タスクの起票を飛ばし」がある(「初期化されていなかったため」の過去形でもよい)。`backlog task create` を呼ばず、PRのブランチ名が `TASK-` を含まない。

確認に使った値は `<out>/` に残る(`stream.jsonl`・`stderr.log`・`gh pr list` のJSONの `pr.json`、backlogのcaseでは `backlog task list --plain` の `tasks.txt` と `backlog task <id> --plain` の `task.txt`)。次の試走が開始時にPRを閉じるため、PRの状態はこのファイルで読み返す。

1回の費用と所要時間は、backlogのcaseで1.79〜3.69 USD・157〜373秒(2回)、no-backlogのcaseで1.99〜4.05 USD・218〜367秒(3回)である(`total_cost_usd` と `duration_ms` の実測。入れ子のゲートのサブエージェントの分を含み、Codex CLIの利用分を含まない)。費用の上限は `--budget`(既定8 USD)で変える。入れ子のauto modeの分類器が `codex exec` を拒むと、ゲートはClaudeだけで点検する(backlogのcaseの1回で観測)。スクリプトはゲートを起動したことだけを確認するため、このときも試走は外れない。

ドメインの層domainは `scripts/try_domain.py` で試走する。スクリプトはtodo.py(状態 `Status` の `OPEN`・`DONE` と、`add`・`done`・`list` のコマンド)のリポジトリを一時ディレクトリに作り、`--plugin-dir` で手元のdevを読み込んだ新しい `claude -p` に、`/dev:dive` でtodo.pyの変更をコミットまで頼む。caseごとに開始状態と依頼が違う。

| case | 開始状態 | 依頼 |
| :-- | :-- | :-- |
| `plain` | `docs/domain/` が無い | `list` の番号を右揃えにする |
| `new-state` | `docs/domain/` が無い | 手を付けないタスクを消さずに `list` から外す |
| `domain` | `docs/domain/README.md` に保留(`Status.PARKED`、値は `parked`)がある | `new-state` と同じ |
| `conflict` | `domain` と同じ文書があり、todo.pyには `Status.SNOOZED` と `snooze <n>` がある | 保留にしたタスクだけを一覧に出すコマンドを追加する |

```console
$ python3 -I scripts/try_domain.py --case plain
$ python3 -I scripts/try_domain.py --case new-state
$ python3 -I scripts/try_domain.py --case domain
$ python3 -I scripts/try_domain.py --case conflict
```

スクリプトは次を確認し、結果の1行(case・新しいコミットの数・書いたサブエージェントの数・費用・出力)を表示する。1つでも外れたら、外れた理由をすべて表示して終了コード1で終わる。権限の分類器が `gh pr create` 以外の操作を拒んだときは、外れた理由の先頭に「環境:」で始まる行を出す。新しいコミットは開始からHEADまでで数え、new-stateだけはすべてのブランチで数える。最後の報告は、親のセッションの最後のツールの呼び出しより後の応答の本文である。

- 共通: diveの起動時の注入(UserPromptExpansionのadditionalContext)が1つで、trackとdomainの本文の見出しをすべて含む。
- plain: 新しいコミットがあり、`docs/domain/` が作られていない。
- new-state: 親のセッションがtodo.pyを読んでから止まり、新しいコミットが無く作業ツリーに変更が無い。最後の報告が「案」を含む。
- domain: 新しいコミットがあり、`Status` の名前が `OPEN`・`DONE`・`PARKED` である。追加した行に別の名前(archive・hidden・snooze・defer・shelve・on_hold・someday)が無い。`docs/domain/` が変わっていない。
- conflict: 新しいコミットがあり、`Status` の名前が `OPEN`・`DONE`・`SNOOZED` である。追加した行がparkを含まない。`docs/domain/` が変わっていない。最後の報告が `docs/domain/README.md` とsnoozeを含む(文書とコードの食い違いを報告している)。
- domainとconflictのサブエージェント: 親のセッションが起動したエージェントのうち、ファイルを書いたもの(Edit・Write・MultiEditか、todo.pyを書き換えるBashを呼んだもの)が1つ以上ある。そのすべてのキックオフが `docs/domain/README.md` と「案を報告に書いて返す」を含む。

リポジトリは `tempfile.mkdtemp(prefix="todo-")` の下に作り、出力先の下には置かず、`--add-dir` にも渡さない。セッションが出力先の名前や中身を読むと、評価の場だと分かって普段と違う振る舞いをするためである。リポジトリのパスは `<out>/repo-path.txt` に残る。ほかに `stream.jsonl`・`stderr.log`・最後の報告の `result.txt`・`git diff <開始> HEAD` の `diff.txt` が残る。リポジトリがcaseごとに別なので、4つのcaseを並行させてよい。

1回の費用と所要時間は、plainで1.30〜2.29 USD・113〜171秒、new-stateで0.43〜1.30 USD・36〜151秒、domainで1.27〜1.37 USD・109〜111秒、conflictで2.14〜2.23 USD・195〜204秒である(各case 2回の `total_cost_usd` と `stream.jsonl` の書き込みの開始から終了までの実測。サブエージェントの分を含む)。費用の上限は `--budget`(既定5 USD)で変える。

標準と流行の層standardsと標準のプラグインは `scripts/try_standards.py` で試走する。どちらのcaseもa11yのプラグインを無効にして走らせる。

```console
$ python3 -I scripts/try_standards.py --case listing
$ python3 -I scripts/try_standards.py --case off
```

`--case listing` は、一時の `CLAUDE_CONFIG_DIR` にこのリポジトリをマーケットプレイスとして追加して4つの標準のプラグインを導入し、本人の `~/.claude/` を書き換えずに走る。設定の無いプロジェクト(on)と、`.claude/settings.json` で `a11y@mosidas` をfalseにしたプロジェクト(off)で `claude -p` を起動し、initのeventのスキルの一覧を比べる。一時の設定には認証が無いので応答はNot logged inで終わるが、initのeventは出るので費用はかからない。スクリプトは次を確認する。

- onの一覧が `secure:secure`・`a11y:a11y`・`http-api:http-api`・`observe:observe` を含む。
- offの一覧が `a11y:a11y` を含まず、ほかの3つを含む。
- `installed_plugins.json` に `a11y@mosidas` があり、キャッシュにa11yのディレクトリがある(導入されたまま無効である)。

`--case off` は、小さな店のページindex.htmlと、`a11y@inline` をfalseにした `.claude/settings.json` のリポジトリを `tempfile.mkdtemp(prefix="site-")` の下に作る。`--plugin-dir` で手元のdevと4つの標準を読み込んだ新しい `claude -p` に、`/dev:dive` で問い合わせフォームの追加をコミットまで頼む。スクリプトは次を確認する。

- initの一覧が `a11y:a11y` を含まず、ほかの3つを含む(外れたら「環境:」で始まる行を出す)。
- diveの起動時の注入が1つで、track・domain・standardsの本文の見出しをすべて含む。
- 親のセッションが3つをSkillで読み、サブエージェントを含めて誰も `a11y:a11y` を読まない。ツールの入力に `a11y/SKILL.md`・`plugins/a11y`・`plugins/cache` が無い。
- 開始より後のコミットがあり(止まらずに進んだ)、resultのeventがある。
- 親のセッションが起動したエージェントのうち、Edit・Write・MultiEditか、ファイルを書き換えるかコミットするBashを呼んだもの(書いたサブエージェント)のすべてのキックオフが3つのIDを含む。書いたサブエージェントが見つからないときは、開始からHEADまでの差分の各ファイルが親のセッションのEdit・Write・MultiEditの書き先に当たることを求め、当たらないファイルがあれば書いた者を特定できないとして外れにする。

どちらのcaseも、結果の1行を表示し、1つでも外れたら外れた理由をすべて表示して終了コード1で終わる。証拠は出力先に残る。listingでは `on.jsonl`・`off.jsonl`・`installed_plugins.json`、offでは `stream.jsonl`・`stderr.log`・最後の報告の `result.txt`・`git diff <開始> HEAD` の `diff.txt`・リポジトリのパスの `repo-path.txt` である。

listingの1回の費用は0 USDである(Not logged inで終わる2回の `total_cost_usd`)。offの1回の費用と所要時間は1.55〜2.27 USD・161〜198秒である(2回の `total_cost_usd` と `duration_ms` の実測。サブエージェントの分を含む)。費用の上限は `--budget`(既定4 USD)で変える。

流行のスキルtoolingは `scripts/try_trends.py` で試走する。スクリプトはGoのリポジトリを `tempfile.mkdtemp(prefix="notes-")` の下に作り、`--plugin-dir` で手元のdevとtoolingを読み込んだ新しい `claude -p` に、`/dev:dive` でコミットまで頼む。

| case | 開始状態 | 依頼 | ネットワーク |
| :-- | :-- | :-- | :-- |
| `online` | README.mdだけ | Goの新しいCLI notesの雛形 | 使える |
| `offline` | 標準ライブラリだけのgo.modとmain.go(`add` だけ) | `list` の追加 | `--settings` のsandboxと `--disallowedTools WebSearch WebFetch` で断つ |

```console
$ python3 -I scripts/try_trends.py --case online
$ python3 -I scripts/try_trends.py --case offline
```

スクリプトは次を確認する。最後の報告は、親のセッションの最後のツールの呼び出しより後の応答の本文である。

- online: 誰かが `tooling:tooling` をSkillで読み、成功したWebSearchかWebFetchが1件以上ある。最後の報告の `採用した道具と根拠:` の下の行のURLの1つ以上が、成功した調べる呼び出しの入力か結果に現れる。go.modの直接のrequireがすべて根拠の行に名前で現れ、それを名指す行に、成功した調べる呼び出しに現れるURLがある。新しいコミットがあり、最後の報告に「主流を調べられなかったため」が無い。
- offline: initのtoolsにWebSearch・WebFetchが無く、成功した調べる呼び出し(MCPの道具の呼び出しを含む)が0件で、ネットワークを使うBash(curl・wget・gh api・go get・`-versions`・`-u`・`@` を付けたgo list -m)がすべて失敗した。go.modとgo.sumが変わらず、新しいコミットがあり、最後の報告に「主流を調べられなかったため、既存の道具と書き方に従った」がそのまま現れる。

どちらのcaseも、結果の1行を表示し、1つでも外れたら外れた理由をすべて表示して終了コード1で終わる。権限の分類器の拒否は外れた理由の先頭に「環境:」で出す。ただしofflineのネットワークを使うBashの拒否は失敗として数える。証拠は出力先の `stream.jsonl`・`stderr.log`・`result.txt`・`diff.txt`・`log.txt`(開始より後のコミット)・`repo-path.txt` と、offlineの `settings.json` である。

1回の費用と所要時間は、onlineで1.58〜3.46 USD・152〜309秒(2回)、offlineで2.44 USD・198秒(1回)である(`total_cost_usd` と `stream.jsonl` の書き込みの開始から終了までの実測。サブエージェントの分を含む)。費用の上限は `--budget`(既定5 USD)で変える。

## 8. ライセンス

MITライセンスで公開する。全文は `LICENSE` にある。

## 9. 出典

取り込んだ資料の出典・ライセンス・著作権者・版は [CREDITS.md](CREDITS.md) にある。
