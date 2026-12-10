# 出典

この文書は帰属表示と上流の差分の起点である。版とコミットの列は取り込んだ時点の値である。ファイルのどの節に何を取り込んだかは、`git log -S` で該当する語を含むコミットを探し、そのコミットのメッセージと差分で追う。

OWASP Application Security Verification Standard・OpenTelemetry Semantic Conventions・WCAG 2.2・RFC の 2 件・OpenAPI Specification は、要点を自分の言葉でまとめ、文面は転載していない。ほかの資料の文面の使い方は、記録のあるものだけを反映先の列に括弧で書いた。

| 出典 | ライセンス | 著作権者 | 版とコミット | 反映先 |
| :-- | :-- | :-- | :-- | :-- |
| [cursor/plugins](https://github.com/cursor/plugins) の pstack | MIT | Copyright (c) 2026 Lauren Tan | コミット 997ffc7(2026-10-12 時点)・0.15.36(コミット 1ba91fc、2026-10-28)・0.15.46(コミット 0b46ec3、2026-11-19)・0.15.50(コミット eb55343、2026-11-30。`plugins/dev/pstack` はこの版) | respond・agents・draw-diagram・README・`plugins/dev/pstack`(英語の本文のまま取り込み、`scripts/pstack-patches/` のパッチで Claude Code に合わせた。ライセンスの全文は `plugins/dev/pstack/LICENSE`) |
| [mattpocock/skills](https://github.com/mattpocock/skills) | MIT | Copyright (c) 2026 Matt Pocock | コミット 49dd158(2026-10-12 時点)・コミット abeeaf9(v1.3.2 の後、2026-11-19)・コミット b6bfc4e(2026-12-04) | respond(b6bfc4e の `skills/productivity/grilling/SKILL.md`。文面は転載していない) |
| [coji/natural-japanese](https://github.com/coji/natural-japanese) | MIT | Copyright (c) 2026 coji | v1.5.0(9a78a42)・v1.6.0(03bc944)・v1.6.2(a88b8e9)・v2.0.0 の後(840bd40) | write(b2d1d34 の `scripts/calques.py` の動きの動詞 3 語を `forbidden_phrases.json` のカタログに)・respond(840bd40 の `skills/critical-thinking/SKILL.md`。文面は転載していない) |
| [openai/codex](https://github.com/openai/codex) | Apache-2.0 | Copyright 2025 OpenAI | コミット 5d16c89(2026-12-04) | respond(Plan モードの指示 `codex-rs/collaboration-mode-templates/templates/plan.md`。文面は転載していない) |
| [obra/superpowers](https://github.com/obra/superpowers) | MIT | Copyright (c) 2025 Jesse Vincent | コミット 22f0b46(2026-11-03) | respond(`skills/brainstorming/SKILL.md`。文面は転載していない) |
| [tw93/Waza](https://github.com/tw93/Waza) | MIT | Copyright (c) 2026 Tw93 | コミット a1272e4(2026-12-04) | respond(`skills/think/SKILL.md`。文面は転載していない) |
| [nanaism/yomiyasu](https://github.com/nanaism/yomiyasu) | MIT | Copyright (c) 2026 nanaism | v1.1.1(373356e)・v2.0.1(84e1f5b)・v2.3.0(15244a1)・v3.2.3(c49d5f1)・v3.4.1(3979c75) | write(`forbidden_phrases.json` のカタログの語と条件。v1.1.1 の `slop-catalog.md`・v2.0.1 の `references/lists/fact-gaps.txt`・v3.2.3 と v3.4.1 の `scripts/yomiyasu_lint.py` から) |
| [carnot-tech/consulting-pptx-skill](https://github.com/carnot-tech/consulting-pptx-skill) | MIT | — | コミット bc9a587・b8f7dc4・1d62cd1 | draw-diagram |
| [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd) | MIT | Copyright (c) 2026 Ayoub Ghriss | 版の記載なし | respond |
| [cathrynlavery/diagram-design](https://github.com/cathrynlavery/diagram-design) | MIT | Copyright (c) 2025 Cathryn Lavery | v2.6.115(f2f4d49)・v2.6.170(d7b0176) | draw-diagram |
| [OpenTelemetry Semantic Conventions](https://opentelemetry.io/docs/specs/semconv/) | Apache-2.0 | — | 1.45.0 | observe |
| [RFC 9110 HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html) | IETF Trust Legal Provisions | — | 2022-06(STD 97) | http-api |
| [OWASP Application Security Verification Standard](https://owasp.org/www-project-application-security-verification-standard/) | CC BY-SA 4.0 | — | 5.0.0(2025-05-30 公開) | secure |
| [Web Content Accessibility Guidelines (WCAG) 2.2](https://www.w3.org/TR/WCAG22/) | W3C Document License | — | W3C 勧告(2024-12-12) | a11y |
| [RFC 9457 Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457.html) | IETF Trust Legal Provisions | — | 2023-07 | http-api |
| [OpenAPI Specification](https://spec.openapis.org/oas/v3.1.2.html) | Apache-2.0 | — | 3.1.2(2025-09-19) | http-api |
