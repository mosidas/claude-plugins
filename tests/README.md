# リポジトリ全体の検査

マーケットプレイスの登録と、全プラグインのスキル・エージェント・README の間の参照と、pstack の同期のスクリプトを、標準ライブラリの `unittest` だけで検査する単体テスト。プラグインごとの単体テストは、各プラグインの `tests/` に配置する。

## 1. 実行

リポジトリのルートで、`tests/` と各プラグインの `tests/` を順に実行する。lefthook の pre-push と GitHub Actions が同じコマンドを実行する。

```sh
sh -c 'for d in tests plugins/*/tests; do python3 -m unittest discover -s "$d" -t "$d" || exit 1; done'
```

各ディレクトリはそれぞれの `helpers.py` を持つため、1 つのプロセスにまとめず、ディレクトリごとに `-s` と `-t` に同じディレクトリを渡す。1 つのディレクトリだけを走らせるときは次のようにする。

```sh
python3 -m unittest discover -s tests -t tests
python3 -m unittest discover -s plugins/dev-skills/tests -t plugins/dev-skills/tests
```

## 2. 構成

| ファイル | 対象 | 主な検査 |
| :-- | :-- | :-- |
| `helpers.py` | — | リポジトリのルートのパスと、一時ディレクトリを持つテストの基底と、`git rev-parse --local-env-vars` の変数を外した環境を返す `git_isolated_env()`(pre-push の hook が渡す `GIT_DIR` などで実物のリポジトリを操作しないため) |
| `test_sync_pstack.py` | `scripts/sync_pstack.py` | 架空の上流の git リポジトリを同期したとき、同じコミットの 2 回目の同期で書き出した木(相対パス・バイト列・実行ビット)が変わらないこと、当たらないパッチが 2 つあると 0 以外で終わって 2 つのパッチの `scripts/pstack-patches/` からのパスを表示し書き出し先を変えないこと、当たるパッチの追加の行が書き出されること、Cursor 固有の 9 語のどれかが `skills/`・`agents/` に残ると 0 以外で終わってファイルと行と語を表示し書き出し先を変えないこと、`skills/poteto-mode/` が `skills/dive/` に移り `.md` の中のコマンド・名前・パスが dive に変わり `package.json` の `poteto-mode-tools` が変わらないこと、`MODEL_MAP` に無い Cursor のモデルの slug が `skills/` に残ると 0 以外で終わって slug を表示し書き出し先を変えないこと、Cursor の slug(`claude-opus-5-5-xhigh-fast`・`claude-opus-5-5-high-fast`・`claude-fable-5-2-high`)が Claude Code の `<model> <effort>`(`opus xhigh`・`sonnet high`・`opus high`)に置き換わること、見送るスキル(`setup-pstack`・`poteto-help`)が書き出されないこと、書き出し先に前からあった上流に無いファイルが残らないこと、上流の `pstack/` の直下の `skills`・`agents`・`LICENSE` 以外の項目(`.cursor-plugin`・`.gitignore`・`plugin.json`・`assets`・`automations`・`docs`・`README.md`・上流が新しく足した項目)が書き出されないこと、`UPSTREAM` が SHA であること、40 桁の 16 進でないコミット(`HEAD`)を 0 以外で拒み書き出し先を変えないこと |
| `test_pstack.py` | `plugins/dev-skills/pstack/`・`CREDITS.md` | 同期で取り込んだ木に 50 スキル(`dive` と `statechart`・`ketchup-video` を含み、`poteto-mode` と見送った 9 スキルを含まない)と 2 エージェント(`comment-sicko`・`poteto-agent`)と MIT の `LICENSE` と 40 桁の SHA を書いた `UPSTREAM` があること、`CREDITS.md` の cursor/plugins の行が `UPSTREAM` の SHA の先頭 7 桁(`コミット <7 桁>`)とライセンスの列の `MIT` と著作権者の `Lauren Tan` を含むこと、`skills/`・`agents/` の UTF-8 の文書に Cursor 固有の 9 語・Cursor のモデルの slug(`claude-<family>-<数字>`・`gemini-<数字>`)・`pstack-models.mdc`・`is_background`・`environment: "cloud"` が無いこと、`.md` に見送った 9 スキルを引く箇所(`../<名前>/`・`/<名前>`・`` `<名前>` ``・`**<名前>**`)が無いこと |
| `test_marketplace.py` | `.claude-plugin/marketplace.json` が登録する全プラグイン | 全プラグインの `hooks/hooks.json` の登録(event・matcher・スクリプトのファイル名・timeout の 13 件、重複を含む)が決めた一覧と一致すること、標準のプラグイン(secure・a11y・http-api・observe)がマーケットプレイスに登録され、それぞれ同名のスキルを 1 つだけ持ち、その `SKILL.md` が準拠する標準の名前と版数(`OWASP ASVS 5.0`・`WCAG 2.2 AA`・`RFC 9110`・`RFC 9457`・`OpenAPI 3.1`・`OpenTelemetry semantic conventions 1.45.0`)と見出し `## 3. 準拠と言うために確かめること` を含むこと、流行のプラグイン(design-ui・tooling)がマーケットプレイスに登録され、それぞれ同名のスキルを 1 つだけ持ち、スキルのディレクトリが `SKILL.md` だけで、その本文の `## ` の見出しが `1. 主流を調べる手順`・`2. 主流から外れるときの決まり` の 2 つだけであること、dev-skills の標準と流行の層 `skills/standards/SKILL.md` が `<名前>:<名前>` の形で名指すスキルの集合が標準のプラグインの 4 つと流行のプラグインの 2 つの和と一致すること、dev-skills の `plugin.json` の `agents` の列挙が `agents/*.md` と `pstack/agents/*.md` のファイルの集合と一致すること、`skills` が `./skills` と `./pstack/skills` を含むこと、hook のコマンドの `${CLAUDE_PLUGIN_ROOT}` をそのプラグインの source に置き換えたスクリプトがそのプラグインの中に実在すること、doc のプラグインのスキルが文書の 5 つで hook のスクリプトが 3 つであること、respond のプラグインのスキルが respond だけで hook のスクリプトが応答の 4 つであること、SessionStart で `inject_respond.py` を登録するのが respond のプラグインだけであること、`README.md` の「1. 提供するもの」の表の (プラグイン, 種別, 名前) の集合が全プラグインの実物と一致すること。表の側は種別のセルの頭でスキル・サブエージェント・hook に分け、構成要素のセルの `` `…` `` を名前にする(hook はパスのファイル名)。実物の側は、`plugin.json` の `skills`(無ければ `./skills`)の `*/SKILL.md` のディレクトリ名、`agents`(無ければ `agents/*.md`)の stem、`hooks/hooks.json` のスクリプトのファイル名である。種別が「スキル・サブエージェント」の pstack の行は、`` `…` `` をエージェントとして読み、`<n> スキル` の数が表に名前の無い pstack のスキルの数と一致することを確かめる |
| `test_shared_hooks.py` | 2 つ以上のプラグインの `hooks/` にある同名の `.py`(今は `shell_words.py`) | 写しのモジュールのバイト列がプラグインの間で一致すること、`shell_words.py` の写しを集めていること |
| `test_worktree_audit.py` | `plugins/dev-skills/pstack/skills/dive/scripts/worktree-audit.sh` | 取り込み済みで変更の無い worktree を、直近の会話が操作していれば rg の実行ファイルの有無に依らず `verify-recent-chat` に、会話の記録を読めなければ同じく `verify-recent-chat` に、記録が無いか名前の続く別の worktree(`wt-r37`)だけを操作した記録なら `safe` に分類すること。rg の枝は実行ファイルの rg が無ければ飛ばす |
| `test_skill_references.py` | `plugins/*/` の `skills/`・`agents/`・`hooks/`・`tests/README.md`・`evals/` と、`README.md`・`tests/README.md` | `write-doc/references/` へのパスと、全スキルの SKILL.md・references/ と write-doc の scripts/ にある相対参照(`sentence.md`・`references/format/html.md` など)と、他スキルの `SKILL.md`・`references/` への相対参照(`../draw-diagram/references/svg.md`・`../../../draw-diagram/references/svg.md` など)が実在すること。write-doc 内の相対参照は write-doc の中と各プラグインの `skills/` 直下を基準に解決する。`../` で始まる参照は、参照先が参照元と同じプラグインの中にあるときだけ実在とみなす(写しの `plugins/doc/skills/write-page/SKILL.md` に `../track/SKILL.md` を書き足すと挙がること)。write-slide・write-page の SKILL.md が 60 行以下であること |
| `test_section_references.py` | `plugins/*/skills/`・`plugins/*/agents/`・`README.md`・`AGENTS.md` | ほかのスキルの節を番号で指す参照(`alpha 6.`・`` gamma(`dev-skills:gamma`)3. ``・`` delta(`../../delta/SKILL.md`)2. ``・`alpha 8.・9.`・`alpha 6.〜8.`・`README 6.2`・`secure の 2.1`・`` gamma(`dev-skills:gamma`)の 3. ``)と、ほかのスキルのファイルの節を指す参照(`` `references/parallel.md` 2. ``・`` `references/parallel.md` の 2. ``・`` `skills/alpha/references/parallel.md` 2. ``)が実在する節を指し、括弧で並記した見出しが実際の見出しと一致すること。ほかのスキルの `SKILL.md` と `README.md` の節は、その節をファイルの中で最初に指す箇所に見出しを並記していること(`references/` のファイルを指す参照は並記を求めない)。範囲の形(`alpha 6.〜8.`)は両端の節を照らす。エージェントのファイルの中の参照(`plugins/dev-skills/agents/zeta.md` の `alpha 7.`)と、ほかのプラグインのスキルの節を指す参照(`plugins/dev-skills/` のスキルから `plugins/doc/` のスキルを指す `eta 2.`)も照らす。番号は後ろのドットの有無を問わずに照らす。同じスキルの中の参照・コードフェンス(インデントしたものを含む)の中の参照と見出し・回数の数字(`beta 3 回`)は検査しない。見出しを消した実リポジトリの写しで参照が挙がること、UTF-8 でないファイルで例外のまま止まること |
