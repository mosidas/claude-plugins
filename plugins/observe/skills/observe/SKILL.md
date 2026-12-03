---
name: observe
description: OpenTelemetry semantic conventions 1.45.0 に準拠させる手順。トレース・メトリクス・ログの名前と属性を規約に合わせ、規約の安定度・HTTP の規約・error.type・schema URL を確かめ、テストか exporter の出力で一致を確かめて結果を報告に書く。計装を追加・変更するとき、HTTP のサーバーとクライアントを計装するとき、「オブザーバビリティ」「可観測性」「OpenTelemetry」「トレース」「メトリクス」「スパン」「計装」と言われたときに使う。
---

# OpenTelemetry semantic conventions 1.45.0 に準拠する

## 1. 準拠する標準

OpenTelemetry semantic conventions 1.45.0(2026-11-02 公開)に準拠する。正本はタグ v1.45.0 の文書 https://github.com/open-telemetry/semantic-conventions/tree/v1.45.0/docs である。https://opentelemetry.io/docs/specs/semconv/ は最新のバージョンを表示するので、1.45.0 の記述を確かめるときはタグの文書を読む。1.45.0 の schema URL は https://opentelemetry.io/schemas/1.45.0 である。

このスキルは規約の本文を書き写さない。名前・属性・要求レベル・安定度は原文で確かめる。以下のパスはリポジトリのルートからのパスである。

## 2. 当たる作業

OpenTelemetry の API・SDK・計装ライブラリで、スパン・メトリクス・ログを追加・変更するときに当たる。HTTP のサーバーとクライアントを計装するとき、エラーを記録するときも含む。

## 3. 準拠と言うために確かめること

1. 規約がある操作には、規約の名前と属性を使う。規約に無い名前を作るときは、docs/general/naming.md の「Recommendations for application developers」に従う。規約の名前空間を独自の属性の接頭辞にしない。
2. 使う規約と属性の安定度を確かめる。安定度は文書と属性の表の Status に書いてある(Stable・Development など)。HTTP のスパンの規約(docs/http/http-spans.md)は、別の Status を書いた部分を除いて Stable である。`error.type` の属性も Stable である。エラーの記録の文書(docs/general/recording-errors.md)は Development である。Development の規約はバージョンの間で変わりうるので、使ったときは報告に書く。
3. 属性の要求レベルを確かめる(docs/general/attribute-requirement-level.md)。Required の属性と、条件を満たす Conditionally Required の属性を付ける。
4. HTTP を計装するときは、スパンの名前・属性・状態を docs/http/http-spans.md に、メトリクスの名前・単位・属性を docs/http/http-metrics.md に合わせる(サーバーの `http.server.request.duration`、クライアントの `http.client.request.duration` など)。
5. `error.type` は、失敗した操作にだけ付け、成功した操作には付けない。スパンの状態との関係は、docs/http/http-spans.md の「Status」と docs/general/recording-errors.md の「Recording errors on spans」「Recording errors on metrics」に合わせる。
6. tracer・meter・logger を取得するときに、schema URL として https://opentelemetry.io/schemas/1.45.0 を渡す。渡し方は OpenTelemetry の仕様の Trace API の「Get a Tracer」と、Metrics API・Logs API の対応する節(引数 `schema_url`)で確かめる。準拠する規約のバージョンと schema URL のバージョンを一致させる。
7. 名前と属性が 1.〜5. で照らした規約の文書と一致することを、テストか console・OTLP の exporter の出力で確かめる。テストでは in-memory の exporter で出力を受け取り、名前・属性・schema URL を主張する。
8. 確かめた項目・方法・結果を作業の報告に書く。項目ごとに規約の文書・確かめた方法(テストの名前・exporter の出力)・結果(満たす・満たさない・当たらない)を書く。
