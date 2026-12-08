# 社内 REST API 命名規約

## 1. 目的と適用範囲

本規約は、社内で公開する REST API のパス・クエリパラメータ・フィールド名の命名を統一するためのものです。新規 API はすべて本規約に従います。既存 API は、次のメジャーバージョンを出すときに合わせます。やむを得ず規約から外れる場合は、API レビューで理由を記録します。

## 2. 共通ルール

- 英単語を使います。ローマ字(`torihikisaki` など)は使いません。
- 略語は `id`・`url` など広く通じるものに限ります。`cust`・`qty` のような独自の略語は使いません。
- 略語も普通の単語と同じように書きます。`userId` とし、`userID` とはしません。
- 真偽値は `is`・`has`・`can` で始めます(`isActive`、`hasChildren`)。`isNotDeleted` のような否定形は避けます。

## 3. パス

- リソース名は**複数形の名詞**を**ケバブケース**で書きます。
- コレクションと ID を交互に並べます。ネストは 2 階層までとします。
- パスに動詞は入れず、操作は HTTP メソッドで表します。メソッドで表せない操作だけ、末尾に動詞を置きます(例: `/cancel`)。
- バージョンは先頭に `/v1` の形で置きます。末尾のスラッシュと拡張子は付けません。

```
GET  /v1/purchase-orders
GET  /v1/purchase-orders/{orderId}/line-items
POST /v1/purchase-orders/{orderId}/cancel
```

| 良い例 | 悪い例 | 理由 |
| --- | --- | --- |
| `/v1/users` | `/v1/user` | 単数形 |
| `/v1/user-groups` | `/v1/userGroups` | ケバブケースでない |
| `POST /v1/users` | `POST /v1/createUser` | パスに動詞 |

## 4. クエリパラメータ

- フィールド名と揃えて**キャメルケース**で書きます。
- 絞り込みにはフィールド名をそのまま使います(`?status=active`)。複数の値はカンマで区切ります。
- 範囲は接尾辞 `From`・`To` で表します(`createdAtFrom`)。`From` は境界を含み、`To` は含みません。
- 並べ替えは `sort` を使い、降順は先頭に `-` を付けます(`?sort=-createdAt,name`)。
- ページングは `limit` と `cursor`、取得するフィールドの指定は `fields` を使います。

## 5. フィールド名

- JSON のキーは**キャメルケース**で書きます。
- 自身の識別子は `id`、他リソースへの参照は「単数形 + `Id`」とします(`customerId`)。
- 日時は接尾辞 `At` を付け、RFC 3339 形式の UTC で返します(`createdAt`)。日付だけの値は接尾辞 `Date` を付けます(`dueDate`)。
- 単位のある数値は、名前に単位を含めます(`timeoutSeconds`、`fileSizeBytes`)。
- 配列は複数形にします(`lineItems`)。
- 列挙値は大文字のスネークケースで書きます(`PENDING_APPROVAL`)。

```json
{
  "id": "ord_01H8X",
  "customerId": "cus_9F2K",
  "status": "PENDING_APPROVAL",
  "isPaid": false,
  "createdAt": "2026-12-08T01:23:45Z",
  "dueDate": "2026-12-31",
  "lineItems": [{ "productId": "prd_77A", "quantity": 2 }]
}
```

## 6. 運用

- OpenAPI の定義を正とし、CI でリンター(Spectral)を実行して規約違反を検出します。
- 規約の改訂は API ガイドラインのリポジトリへの PR で提案し、アーキテクチャ定例で承認します。
