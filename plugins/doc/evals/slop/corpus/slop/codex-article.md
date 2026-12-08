# TypeScript の型の絞り込み（narrowing）を理解する

TypeScript では、複数の型を取り得る値をユニオン型で表現できます。たとえば `string | number` は、文字列または数値を表す型です。ただし、その値に文字列専用のメソッドを呼ぶと、数値である可能性が残っているためエラーになります。

そこで使うのが「型の絞り込み（narrowing）」です。TypeScript は条件分岐や処理の流れを分析し、その場所で値が取り得る型を、より具体的な型へ絞り込みます。

## `typeof` で基本型を判定する

文字列や数値などを区別するには、JavaScript の `typeof` が使えます。

```ts
function format(value: string | number): string {
  if (typeof value === "string") {
    return value.toUpperCase();
  }

  return value.toFixed(2);
}
```

`if` の中では `value` が `string` と分かるため、`toUpperCase()` を呼べます。また、その分岐は `return` で終了するので、分岐の後に到達する値は `number` です。

このように、絞り込みは条件式だけでなく、早期リターンなどの制御フローも考慮します。

## `null` や `undefined` を除外する

値が存在しない可能性がある場合も、条件で確認してから安全に操作できます。以下は `strictNullChecks` が有効な設定を前提とします。

```ts
function greet(name: string | null | undefined) {
  if (name == null) {
    return "こんにちは";
  }

  return `こんにちは、${name.toUpperCase()}さん`;
}
```

ここでの `== null` は、`null` と `undefined` の両方に一致します。それらを除外した後の `name` は `string` です。厳密等価演算子を使うなら、`name === null || name === undefined` と書けます。

一方、`if (name)` のような真偽値による判定では、空文字列 `""` も除外されます。「値が未設定」と「文字列が空」を区別したい場合は、判定条件を明示しましょう。

## 共通のプロパティでユニオン型を区別する

オブジェクトのユニオン型では、種類を示すプロパティを持たせると扱いやすくなります。これは「判別可能なユニオン」と呼ばれる設計です。

```ts
type Result =
  | { status: "success"; data: string }
  | { status: "error"; message: string };

function describe(result: Result): string {
  if (result.status === "success") {
    return result.data;
  }

  return result.message;
}
```

`status` が `"success"` なら、`data` を持つ型だと判定できます。それ以外では `"error"` の型に絞られるため、`message` にアクセスできます。

`data` と `message` をどちらも省略可能にする設計と比べ、状態とデータの関係を型で表せる点が利点です。

## 独自の判定には型述語を使う

判定処理を関数に切り出す場合は、戻り値に型述語を指定できます。

```ts
function isString(value: unknown): value is string {
  return typeof value === "string";
}

const values = ["hello", 42, "world"];
const strings = values.filter(isString);
// strings は string[]
```

`value is string` は、関数が `true` を返す場合に、引数を `string` として扱えることを表します。配列の `filter` などでも利用できます。

ただし、TypeScript は型述語と判定処理の整合性を完全には検証しません。誤った判定を書くと型の保証が崩れるため、実装が宣言どおりの条件を確認していることが重要です。

## 型アサーションとの違い

`value as string` のような型アサーションは、実行時に値を確認する処理ではありません。実際の値が数値でも文字列に変換されず、誤ったメソッド呼び出しは実行時エラーにつながります。

絞り込みでは、実際の条件判定と型の判断を結び付けられます。まず値を確認し、その結果に応じて操作する。この流れを意識すると、TypeScript の型検査を生かした安全で読みやすいコードを書けます。