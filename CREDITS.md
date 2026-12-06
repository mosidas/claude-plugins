# 出典

この文書は帰属表示と上流の差分の起点である。版とコミットの列は取り込んだ時点の値である。ファイルのどの節に何を取り込んだかは、`git log -S` で該当する語を含むコミットを探し、そのコミットのメッセージと差分で追う。

ライセンスの列の「明示なし」は資料にライセンスの表記が無いことを、「未確認」はライセンスを確かめていないことを示す。OWASP Application Security Verification Standard・OpenTelemetry Semantic Conventions・WCAG 2.2・RFC の 2 件・OpenAPI Specification は、要点を自分の言葉でまとめ、文面は転載していない。ほかの資料の文面の使い方は、記録のあるものだけを反映先の列に括弧で書いた。

| 出典 | ライセンス | 著作権者 | 版とコミット | 反映先 |
| :-- | :-- | :-- | :-- | :-- |
| [cursor/plugins](https://github.com/cursor/plugins) の pstack | MIT | Copyright (c) 2026 Lauren Tan | コミット 997ffc7(2026-10-12 時点)・0.15.36(コミット 1ba91fc、2026-10-28)・0.15.46(コミット 0b46ec3、2026-11-19)・0.15.50(コミット eb55343、2026-11-30。`plugins/dev-skills/pstack` はこの版) | respond・agents・write・draw-diagram・README・`plugins/dev-skills/pstack`(英語の本文のまま取り込み、`scripts/pstack-patches/` のパッチで Claude Code に合わせた。ライセンスの全文は `plugins/dev-skills/pstack/LICENSE`) |
| [mattpocock/skills](https://github.com/mattpocock/skills) | MIT | Copyright (c) 2026 Matt Pocock | コミット 49dd158(2026-10-12 時点)・コミット abeeaf9(v1.3.2 の後、2026-11-19)・コミット bc50b96(2026-12-04。write の差分の起点)・コミット b6bfc4e(2026-12-04) | write(bc50b96 の `skills/engineering/domain-modeling/ADR-FORMAT.md` を `playbooks/adr.md` に。文面は転載していない)・respond(b6bfc4e の `skills/productivity/grilling/SKILL.md`。文面は転載していない) |
| [coji/natural-japanese](https://github.com/coji/natural-japanese) | MIT | Copyright (c) 2026 coji | v1.5.0(9a78a42)・v1.6.0(03bc944)・v1.6.2(a88b8e9)・v2.0.0 の後(840bd40) | write(`playbooks/slide.md` を含む)・write-message・respond(840bd40 の `skills/critical-thinking/SKILL.md`。文面は転載していない) |
| [openai/codex](https://github.com/openai/codex) | Apache-2.0 | Copyright 2025 OpenAI | コミット 5d16c89(2026-12-04) | respond(Plan モードの指示 `codex-rs/collaboration-mode-templates/templates/plan.md`。文面は転載していない) |
| [obra/superpowers](https://github.com/obra/superpowers) | MIT | Copyright (c) 2025 Jesse Vincent | コミット 22f0b46(2026-11-03) | respond(`skills/brainstorming/SKILL.md`。文面は転載していない) |
| [tw93/Waza](https://github.com/tw93/Waza) | MIT | Copyright (c) 2026 Tw93 | コミット a1272e4(2026-12-04) | respond(`skills/think/SKILL.md`。文面は転載していない) |
| [nanaism/yomiyasu](https://github.com/nanaism/yomiyasu) | MIT | Copyright (c) 2026 nanaism | v1.1.1(373356e)・v2.0.1(84e1f5b)・v2.3.0(15244a1)・v3.2.3(c49d5f1)・v3.4.1(3979c75) | write(3979c75 の `references/doc-types/pr.md` を `playbooks/pr-body.md` と規則 329 に。体言止めの箇条の例文を写した)・write-message |
| [iwasa-kosui/tanteki](https://github.com/iwasa-kosui/tanteki) | MIT | Copyright (c) 2026 Kosui Iwasa | コミット e9c4ae7(2026-10-05) | write(e9c4ae7 の `references/types/design.md` を規則 330・331 と `playbooks/adr.md`・`playbooks/design-doc.md` に。キューの上限の例は言い換えた) |
| [adr/madr](https://github.com/adr/madr) | MIT または CC0-1.0 | — | コミット 0aeec91(2026-12-04) | write(`template/adr-template-minimal.md` の節の並びを `playbooks/adr.md` に。文面は転載していない) |
| [mizchi/explainer](https://github.com/mizchi/explainer) | MIT | — | 版の記載なし | write |
| [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) | Apache-2.0 | — | 版の記載なし | write(explainer を経由) |
| [carnot-tech/consulting-pptx-skill](https://github.com/carnot-tech/consulting-pptx-skill) | MIT | — | コミット bc9a587・b8f7dc4・1d62cd1 | write(`playbooks/slide.md` を含む)・draw-diagram |
| [iKora128/stop-ai-slop-jp](https://github.com/iKora128/stop-ai-slop-jp) | MIT | — | コミット e09d327 | write-message |
| [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd) | MIT | Copyright (c) 2026 Ayoub Ghriss | 版の記載なし | respond |
| [cathrynlavery/diagram-design](https://github.com/cathrynlavery/diagram-design) | MIT | Copyright (c) 2025 Cathryn Lavery | v2.6.115(f2f4d49)・v2.6.170(d7b0176) | draw-diagram |
| [misskey-dev/misskey のバグ報告テンプレート](https://github.com/misskey-dev/misskey/blob/develop/.github/ISSUE_TEMPLATE/01_bug-report.yml) | AGPL-3.0 | — | 版の記載なし | write-message(バグ報告テンプレートの文面は取り込んでいない) |
| [asciidwango/js-primer](https://github.com/asciidwango/js-primer) | CC BY 4.0 | — | 版の記載なし | write-message([バグ報告テンプレート](https://github.com/asciidwango/js-primer/blob/master/.github/ISSUE_TEMPLATE/bug_report.md)の文面は取り込んでいない) |
| [vim-jp/vimdoc-ja](https://github.com/vim-jp/vimdoc-ja) | 未確認 | — | 版の記載なし | write-message(コメントの集計) |
| [textlint-ja/textlint-rule-preset-ja-technical-writing](https://github.com/textlint-ja/textlint-rule-preset-ja-technical-writing) | 未確認 | — | 版の記載なし | write-message(コメントの集計) |
| [OpenTelemetry Semantic Conventions](https://opentelemetry.io/docs/specs/semconv/) | Apache-2.0 | — | 1.45.0 | observe |
| [RFC 9110 HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html) | IETF Trust Legal Provisions | — | 2022-06(STD 97) | http-api |
| [OWASP Application Security Verification Standard](https://owasp.org/www-project-application-security-verification-standard/) | CC BY-SA 4.0 | — | 5.0.0(2025-05-30 公開) | secure |
| [Web Content Accessibility Guidelines (WCAG) 2.2](https://www.w3.org/TR/WCAG22/) | W3C Document License | — | W3C 勧告(2024-12-12) | a11y |
| [RFC 9457 Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457.html) | IETF Trust Legal Provisions | — | 2023-07 | http-api |
| [OpenAPI Specification](https://spec.openapis.org/oas/v3.1.2.html) | Apache-2.0 | — | 3.1.2(2025-09-19) | http-api |
| 木下是雄『理科系の作文技術』 | 未確認 | — | 版の記載なし | write |
| 結城浩『数学文章作法 基礎編・推敲編』 | 未確認 | — | 版の記載なし | write |
| [敬語の指針](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/keigo_tosin.pdf) | 未確認 | — | 平成 19 年 2 月 2 日 | write-message |
| [公用文作成の考え方](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93651301_01.pdf) | 未確認 | — | 令和 4 年 1 月 7 日 | write-message |
| [分かり合うための言語コミュニケーション(報告)](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/wakariau/pdf/r1403493_01.pdf) | 未確認 | — | 平成 30 年 3 月 2 日 | write-message |
| [平成 25 年度「国語に関する世論調査」報告書](https://www.bunka.go.jp/tokei_hakusho_shuppan/tokeichosa/kokugo_yoronchosa/pdf/92701201_06.pdf) | 未確認 | — | 平成 25 年度 | write-message |
| [洞澤伸・岡江里子「「バイト敬語」を使う若者たち」](https://gifu-u.repo.nii.ac.jp/record/68522/files/reg_030019001.pdf) | 未確認 | — | 2006 年 | write-message |
| [ビジネスメールの基本構成(マイナビニュース)](https://news.mynavi.jp/article/businessmail-6/) | 明示なし | — | 版の記載なし | write-message(文面は転載していない) |
| [メールの書き方について(神田外語大学 学生課)](https://www.kandagaigo.ac.jp/kuis/cms/wp-content/uploads/2020/04/c7fa5f7a72fa9eb5d79262912a336d08.pdf) | 明示なし | — | 版の記載なし | write-message(文面は転載していない) |
| [Slack 公式ブログのチャットのエチケット](https://slack.com/intl/ja-jp/blog/collaboration/etiquette-tips-in-slack) | 明示なし | — | 版の記載なし | write-message(文面は転載していない) |
| [ITmedia NEWS の Slack マナーの記事](https://www.itmedia.co.jp/news/articles/2001/09/news073.html) | 明示なし | — | 版の記載なし | write-message(文面は転載していない) |
| [How to Report Bugs Effectively(Simon Tatham)](https://www.chiark.greenend.org.uk/~sgtatham/bugs.html) | OpenContent License | — | 版の記載なし | write-message(バグ報告テンプレートの文面は取り込んでいない) |
| [OSS Issue投稿ガイド(Zenn)](https://zenn.dev/immedio/articles/15c1b953696841) | 明示なし | — | 版の記載なし | write-message(文面は取り込まず URL だけを示す) |
| [OSS に Issue 報告する際の作法(DevelopersIO)](https://dev.classmethod.jp/articles/issue-report-to-oss/) | 明示なし | — | 版の記載なし | write-message(文面は取り込まず URL だけを示す) |
| [How to write code review comments(Google Engineering Practices)](https://google.github.io/eng-practices/review/reviewer/comments.html) | CC BY 3.0 | — | 版の記載なし | write-message(悪い例を日本語に訳して Before の例文にした) |
| [Writing good CL descriptions(Google Engineering Practices)](https://google.github.io/eng-practices/review/developer/cl-descriptions.html) | CC BY 3.0 | — | [google/eng-practices](https://github.com/google/eng-practices) のコミット 3bb3ec2(2024-09-19) | write(`playbooks/pr-body.md`。悪い説明の例を日本語に訳して使った) |
| [Design Docs at Google](https://www.industrialempathy.com/posts/design-docs-at-google/)(Malte Ubl) | 明示なし | — | 2020-07-06 の記事 | write(`playbooks/design-doc.md`。文面は転載していない) |
| [Conventional Comments](https://conventionalcomments.org/) | CC BY 3.0 | — | 版の記載なし | write-message |
| [レビューコメントで頻繁に使うプレフィックス(DevelopersIO)](https://dev.classmethod.jp/articles/prefixes-for-frequently-used-review-comments/) | 明示なし | — | 版の記載なし | write-message(文面は取り込まず URL だけを示す) |
| [Wikipedia:Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing) | CC BY-SA 4.0 | — | 版の記載なし | write-message(文面を訳さずに規則として取り込んだ) |
| [大西夢「AI 生成文からみた「自然な日本語」についての研究」(広島大学文学部、卒業論文)](https://home.hiroshima-u.ac.jp/jshira/papers/AI生成文からみた「自然な日本語」についての研究（大西夢）.pdf) | 明示なし | — | 令和 7 年度 | write-message |
| [マナーべるの記事](https://mannerbell.com/ai-email-revise-manner/) | 明示なし | — | 2026-04-17 の記事 | write-message(文面は取り込まず URL だけを示す) |
| [KDDI のコラム](https://biz.kddi.com/content/column/smb/making-of-sentence/) | 明示なし | — | 版の記載なし | write-message(文面は取り込まず URL だけを示す) |
| [プレジデントオンラインの記事](https://news.yahoo.co.jp/articles/032bcc2f342a768b8ff275e43fa98dbc14febb1a) | 明示なし | — | 版の記載なし | write-message(文面は取り込まず URL だけを示す) |
