---
name: http-api
description: RFC 9110(HTTP Semantics)・RFC 9457(Problem Details for HTTP APIs)・OpenAPI 3.1 に準拠させる手順。メソッドの安全と冪等・再試行・ステータスコード・Retry-After・タイムアウト・エラー応答・契約の文書と実装の一致を確かめ、結果を報告に書く。HTTP API のエンドポイント・HTTP クライアント・エラー応答・OpenAPI の文書を作る・直すとき、「HTTP API」「REST」「ステータスコード」「リトライ」「再試行」「冪等」「タイムアウト」「problem details」「OpenAPI」と言われたときに使う。
---

# RFC 9110・RFC 9457・OpenAPI 3.1 に準拠する

## 1. 準拠する標準

次の 3 つに準拠する。

| 標準 | バージョン | 正本 |
| :-- | :-- | :-- |
| RFC 9110 HTTP Semantics | 2022-06(STD 97) | https://www.rfc-editor.org/rfc/rfc9110.html |
| RFC 9457 Problem Details for HTTP APIs | 2023-07 | https://www.rfc-editor.org/rfc/rfc9457.html |
| OpenAPI 3.1 | 3.1 系の最新の 3.1.2(2025-09-19) | https://spec.openapis.org/oas/v3.1.2.html |

このスキルは標準の本文を書き写さない。要件の文言と節番号は原文で確認する。OpenAPI の節番号は 3.1.2 の文書の番号である。

## 2. 当たる作業

HTTP API のエンドポイントを追加・変更するとき、HTTP クライアントで外部の API を呼ぶコードを書く・直すときに当たる。エラー応答の形を決めるとき、OpenAPI の文書を書く・直すときも含む。

## 3. 準拠と言うために確認すること

1. メソッドの意味が RFC 9110 の定義に合うことを確認する。安全なメソッド(GET・HEAD など、9.2.1 Safe Methods)で状態を変えない。冪等なメソッド(PUT・DELETE と安全なメソッド、9.2.2 Idempotent Methods)は、同じ要求を繰り返しても 1 回と同じ結果になる。
2. 自動の再試行は冪等な要求に限ることを確認する(RFC 9110 9.2.2)。冪等でないメソッドの要求は、要求の意味が冪等だと分かる手段(冪等キーなど)か、元の要求が適用されなかったと分かる手段が無い限り、自動で再試行しない。自動の再試行が失敗したときは、その再試行をさらに自動で再試行しない。
3. ステータスコードが RFC 9110 の 15 Status Codes の定義に合うことを確認する。クライアントの誤りは 4xx(15.5)、サーバーの失敗は 5xx(15.6)で返す。
4. 一時的に応じられない応答(503 Service Unavailable、15.6.4)には、復旧の見込みが分かれば Retry-After(10.2.3)を付ける。RFC 9110 は、クライアントが Retry-After の時間を待つことを MUST・SHOULD では求めず「ought to wait」と書くにとどめる。それでもこのスキルでは、クライアントが受け取った Retry-After の時間より前に再試行しないことを確認する。
5. 外への HTTP の呼び出しすべてにタイムアウトを設けることを確認する。RFC 9110 は時間の値を定めないので、値と根拠を報告に書く。タイムアウトを応答で表すときは、408 Request Timeout(15.5.9)と 504 Gateway Timeout(15.6.5)の意味に合わせる。
6. エラー応答が RFC 9457 の problem details であることを確認する。メディアタイプは `application/problem+json` で、メンバーは 3.1 Members of a Problem Details Object(3.1.1 type〜3.1.5 instance)の意味に合わせる。拡張のメンバーは 3.2 Extension Members に従う。detail と拡張のメンバーに内部の情報(スタックトレース・クエリ・内部のホスト名)を出さないことを、5. Security Considerations に照らして確認する。
7. OpenAPI 3.1 の文書を契約とし、実装と一致することを検証器で確認する。文書そのものを OpenAPI 3.1 の検証器で検査する。実装の要求と応答を、文書の 4.8.8 Paths Object〜4.8.17 Response Object と 4.8.24 Schema Object の定義と照らすテストを残す。エラー応答のスキーマも文書に書く。
8. 確認した項目・方法・結果を作業の報告に書く。項目ごとに標準と節・確認した方法(テストの名前・検証器とそのバージョン・コマンド)・結果(満たす・満たさない・当たらない)を書く。
