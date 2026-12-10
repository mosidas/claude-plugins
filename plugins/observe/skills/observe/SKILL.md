---
name: observe
description: OpenTelemetry semantic conventions 1.45.0 に準拠させる手順。トレース・メトリクス・ログの名前と属性を規約に合わせ、規約の安定度・HTTP の規約・error.type・schema URL を確かめ、テストか exporter の出力で一致を確かめて結果を報告に書く。計装を追加・変更するとき、HTTP のサーバーとクライアントを計装するとき、「オブザーバビリティ」「可観測性」「OpenTelemetry」「トレース」「メトリクス」「スパン」「計装」と言われたときに使う。
---

# OpenTelemetry semantic conventions 1.45.0に準拠する

## 1. 準拠する標準

OpenTelemetry semantic conventions 1.45.0(2026-11-02公開)に準拠する。正本はタグv1.45.0の文書 https://github.com/open-telemetry/semantic-conventions/tree/v1.45.0/docs である。https://opentelemetry.io/docs/specs/semconv/ は最新のバージョンを表示するので、1.45.0の記述を確認するときはタグの文書を読む。1.45.0のschema URLは https://opentelemetry.io/schemas/1.45.0 である。

このスキルは規約の本文を書き写さない。名前・属性・要求レベル・安定度は原文で確認する。以下のパスはリポジトリのルートからのパスである。

## 2. 当たる作業

OpenTelemetryのAPI・SDK・計装ライブラリで、スパン・メトリクス・ログを追加・変更するときに当たる。HTTPのサーバーとクライアントを計装するとき、エラーを記録するときも含む。

## 3. 準拠と言うために確認すること

1. 規約がある操作には、規約の名前と属性を使う。規約に無い名前を作るときは、docs/general/naming.mdの「Recommendations for application developers」に従う。規約の名前空間を独自の属性の接頭辞にしない。
2. 使う規約と属性の安定度を確認する。安定度は文書と属性の表のStatusに書いてある(Stable・Developmentなど)。HTTPのスパンの規約(docs/http/http-spans.md)は、別のStatusを書いた部分を除いてStableである。`error.type` の属性もStableである。エラーの記録の文書(docs/general/recording-errors.md)はDevelopmentである。Developmentの規約はバージョンの間で変わりうるので、使ったときは報告に書く。
3. 属性の要求レベルを確認する(docs/general/attribute-requirement-level.md)。Requiredの属性と、条件を満たすConditionally Requiredの属性を付ける。
4. HTTPを計装するときは、スパンの名前・属性・状態をdocs/http/http-spans.mdに、メトリクスの名前・単位・属性をdocs/http/http-metrics.mdに合わせる(サーバーの `http.server.request.duration`、クライアントの `http.client.request.duration` など)。
5. `error.type` は、失敗した操作にだけ付け、成功した操作には付けない。スパンの状態との関係は、docs/http/http-spans.mdの「Status」とdocs/general/recording-errors.mdの「Recording errors on spans」「Recording errors on metrics」に合わせる。
6. tracer・meter・loggerを取得するときに、schema URLとして https://opentelemetry.io/schemas/1.45.0 を渡す。渡し方はOpenTelemetryの仕様のTrace APIの「Get a Tracer」と、Metrics API・Logs APIの対応する節(引数 `schema_url`)で確認する。準拠する規約のバージョンとschema URLのバージョンを一致させる。
7. 名前と属性が1.〜5. で照らした規約の文書と一致することを、テストかconsole・OTLPのexporterの出力で確認する。テストではin-memoryのexporterで出力を受け取り、名前・属性・schema URLを主張する。
8. 確認した項目・方法・結果を作業の報告に書く。項目ごとに規約の文書・確認した方法(テストの名前・exporterの出力)・結果(満たす・満たさない・当たらない)を書く。
