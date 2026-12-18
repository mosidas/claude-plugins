# リポジトリ全体の検査

マーケットプレイスの登録と、全プラグインのスキル・エージェント・READMEの間の参照と、pstackの同期のスクリプトを、標準ライブラリの `unittest` だけで検査する単体テスト。プラグインごとの単体テストは、各プラグインの `tests/` に配置する。

## 1. 実行

リポジトリのルートで、`tests/` と各プラグインの `tests/` を順に実行する。lefthookのpre-pushとGitHub Actionsが同じコマンドを実行する。

```sh
sh -c 'for d in tests plugins/*/tests; do python3 -m unittest discover -s "$d" -t "$d" || exit 1; done'
```

各ディレクトリはそれぞれの `helpers.py` を持つため、1つのプロセスにまとめず、ディレクトリごとに `-s` と `-t` に同じディレクトリを渡す。1つのディレクトリだけを走らせるときは次のようにする。

```sh
python3 -m unittest discover -s tests -t tests
python3 -m unittest discover -s plugins/dev/tests -t plugins/dev/tests
```

## 2. 構成

| ファイル | 対象 | 主な検査 |
| :-- | :-- | :-- |
| `helpers.py` | — | リポジトリのルートのパスと、一時ディレクトリを持つテストの基底と、`git rev-parse --local-env-vars` の変数を外した環境を返す `git_isolated_env()`(pre-pushのhookが渡す `GIT_DIR` などで実物のリポジトリを操作しないため) |
| `test_sync_pstack.py` | `scripts/sync_pstack.py` | 架空の上流のgitリポジトリを同期したとき、同じコミットの2回目の同期で書き出した木(相対パス・バイト列・実行ビット)が変わらないこと、当たらないパッチが2つあると0以外で終わって2つのパッチの `scripts/pstack-patches/` からのパスを表示し書き出し先を変えないこと、当たるパッチの追加の行が書き出されること、Cursor固有の9語のどれかが `skills/`・`agents/` に残ると0以外で終わってファイルと行と語を表示し書き出し先を変えないこと、`skills/poteto-mode/` が `skills/dive/` に移り `.md` の中のコマンド・名前・パスがdiveに変わり `package.json` の `poteto-mode-tools` が変わらないこと、`MODEL_MAP` に無いCursorのモデルのslugが `skills/` に残ると0以外で終わってslugを表示し書き出し先を変えないこと、Cursorのslug(`claude-opus-5-5-xhigh-fast`・`claude-opus-5-5-high-fast`・`claude-fable-5-2-high`)がClaude Codeの `<model> <effort>`(`opus xhigh`・`sonnet high`・`opus high`)に置き換わること、見送るスキル(`setup-pstack`・`poteto-help`)が書き出されないこと、書き出し先に前からあった上流に無いファイルが残らないこと、上流の `pstack/` の直下の `skills`・`agents`・`LICENSE` 以外の項目(`.cursor-plugin`・`.gitignore`・`plugin.json`・`assets`・`automations`・`docs`・`README.md`・上流が新しく足した項目)が書き出されないこと、`UPSTREAM` がSHAであること、40桁の16進でないコミット(`HEAD`)を0以外で拒み書き出し先を変えないこと |
| `test_pstack.py` | `plugins/dev/pstack/`・`CREDITS.md` | 同期で取り込んだ木に50スキル(`dive` と `statechart`・`ketchup-video` を含み、`poteto-mode` と見送った9スキルを含まない)と2エージェント(`comment-sicko`・`poteto-agent`)とMITの `LICENSE` と40桁のSHAを書いた `UPSTREAM` があること、`CREDITS.md` のcursor/pluginsの行が `UPSTREAM` のSHAの先頭7桁(`コミット <7 桁>`)とライセンスの列の `MIT` と著作権者の `Lauren Tan` を含むこと、`skills/`・`agents/` のUTF-8の文書にCursor固有の9語・Cursorのモデルのslug(`claude-<family>-<数字>`・`gemini-<数字>`)・`pstack-models.mdc`・`is_background`・`environment: "cloud"` が無いこと、`.md` に見送った9スキルを引く箇所(`../<名前>/`・`/<名前>`・`` `<名前>` ``・`**<名前>**`)が無いこと |
| `test_marketplace.py` | `.claude-plugin/marketplace.json` が登録する全プラグイン | 全プラグインの `hooks/hooks.json` とスキルのfrontmatterの `hooks` の登録(event・matcher・スクリプトのファイル名・timeoutの20件、重複を含む)が決めた一覧と一致すること、frontmatterの `hooks` の読み取り(event・matcher・command・timeout、timeoutの無いhookは0、本文の `hooks:` は読まない)、流行のプラグインが `hooks/hooks.json` を持たず、スキルのfrontmatterのStopに `check_adopted.py` を自分の名前(`<名前>:<名前>`)の引数で登録すること、標準のプラグイン(secure・a11y・http-api・observe)がマーケットプレイスに登録され、それぞれ同名のスキルを1つだけ持ち、その `SKILL.md` が準拠する標準の名前と版数(`OWASP ASVS 5.0`・`WCAG 2.2 AA`・`RFC 9110`・`RFC 9457`・`OpenAPI 3.1`・`OpenTelemetry semantic conventions 1.45.0`)と見出し `## 3. 準拠と言うために確認すること` を含むこと、流行のプラグイン(design-ui・tooling)がマーケットプレイスに登録され、それぞれ同名のスキルを1つだけ持ち、スキルのディレクトリが `SKILL.md` だけで、その本文の `## ` の見出しが `1. 主流を調べる手順`・`2. 主流から外れるときの決まり` の2つだけであること、devの標準と流行の層 `skills/standards/SKILL.md` が `<名前>:<名前>` の形で名指すスキルの集合が標準のプラグインの4つと流行のプラグインの2つの和と一致すること、devの `plugin.json` の `agents` の列挙が `agents/*.md` と `pstack/agents/*.md` のファイルの集合と一致すること、`skills` が `./skills` と `./pstack/skills` を含むこと、hookのコマンドの `${CLAUDE_PLUGIN_ROOT}` をそのプラグインのsourceに置き換えたスクリプトがそのプラグインの中に実在すること、docのプラグインのスキルが `draw-diagram`・`write`・`write-page` の3つでhookのスクリプトが1つであること、respondのプラグインのスキルがrespondだけでhookのスクリプトが応答の4つであること、SessionStartで `inject_respond.py` を登録するのがrespondのプラグインだけであること、`README.md` の「1. 提供するもの」の表の (プラグイン, 種別, 名前) の集合が全プラグインの実物と一致すること。表の側は種別のセルの頭でスキル・サブエージェント・hookに分け、構成要素のセルの `` `…` `` を名前にする(hookはパスのファイル名)。実物の側は、`plugin.json` の `skills`(無ければ `./skills`)の `*/SKILL.md` のディレクトリ名、`agents`(無ければ `agents/*.md`)のstem、`hooks/hooks.json` とスキルのfrontmatterのhookのスクリプトのファイル名である。種別が「スキル・サブエージェント」のpstackの行は、`` `…` `` をエージェントとして読み、`<n> スキル` の数が表に名前の無いpstackのスキルの数と一致することを確認する |
| `test_shared_hooks.py` | 2つ以上のプラグインの `hooks/` にある同名の `.py`(design-uiとtoolingの `check_adopted.py`) | 写しのモジュールのバイト列がプラグインの間で一致すること |
| `test_worktree_audit.py` | `plugins/dev/pstack/skills/dive/scripts/worktree-audit.sh` | 取り込み済みで変更の無いworktreeを、直近の会話が操作していればrgの実行ファイルの有無に依らず `verify-recent-chat` に、会話の記録を読めなければ同じく `verify-recent-chat` に、記録が無いか名前の続く別のworktree(`wt-r37`)だけを操作した記録なら `safe` に分類すること。rgの枝は実行ファイルのrgが無ければ飛ばす |
| `test_skill_references.py` | `plugins/*/` の `skills/`・`agents/`・`hooks/`・`tests/README.md`・`evals/` と、`README.md`・`tests/README.md` | writeの全ファイルと、ほかのスキルのSKILL.md・references/ にある相対参照(`references/html.md` など)と、他スキルの `SKILL.md`・`references/` への相対参照(`../write/SKILL.md`・`../write-page/references/html.md` など)が実在すること。write内の相対参照はwriteの中と各プラグインの `skills/` 直下を基準に解決する。`../` で始まる参照は、参照先が参照元と同じプラグインの中にあるときだけ実在とみなす(写しの `plugins/doc/skills/write-page/SKILL.md` に `../track/SKILL.md` を書き足すと挙がること) |
| `test_section_references.py` | `plugins/*/skills/`・`plugins/*/agents/`・`README.md`・`AGENTS.md` | ほかのスキルの節を番号で指す参照(`alpha 6.`・`` gamma(`dev:gamma`)3. ``・`` delta(`../../delta/SKILL.md`)2. ``・`alpha 8.・9.`・`alpha 6.〜8.`・`README 6.2`・`secure の 2.1`・`` gamma(`dev:gamma`)の 3. ``)と、ほかのスキルのファイルの節を指す参照(`` `references/parallel.md` 2. ``・`` `references/parallel.md` の 2. ``・`` `skills/alpha/references/parallel.md` 2. ``)が実在する節を指し、括弧で並記した見出しが実際の見出しと一致すること。ほかのスキルの `SKILL.md` と `README.md` の節は、その節をファイルの中で最初に指す箇所に見出しを並記していること(`references/` のファイルを指す参照は並記を求めない)。範囲の形(`alpha 6.〜8.`)は両端の節を照らす。エージェントのファイルの中の参照(`plugins/dev/agents/zeta.md` の `alpha 7.`)と、ほかのプラグインのスキルの節を指す参照(`plugins/dev/` のスキルから `plugins/doc/` のスキルを指す `eta 2.`)も照らす。番号は後ろのドットの有無を問わずに照らす。同じスキルの中の参照・コードフェンス(インデントしたものを含む)の中の参照と見出し・回数の数字(`beta 3 回`)は検査しない。見出しを消した実リポジトリの写しで参照が挙がること、UTF-8でないファイルで例外のまま止まること |
