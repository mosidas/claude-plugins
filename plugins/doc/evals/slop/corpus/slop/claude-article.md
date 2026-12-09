# TypeScript の型の絞り込み(narrowing)入門

TypeScript では、1 つの変数が `string | number` のように複数の型を取ることがあります。ただし、このままでは両方の型に共通する操作しかできません。そこで、条件分岐などを使って「このブロックの中では `string` だ」とコンパイラに伝える仕組みがあります。これが**型の絞り込み(narrowing)**です。この記事では、よく使う絞り込みの方法と注意点を紹介します。

## typeof による絞り込み

もっとも基本的なのは `typeof` 演算子です。

```ts
function format(value: string | number): string {
  if (typeof value === "string") {
    return value.toUpperCase(); // value: string
  }
  return value.toFixed(2); // value: number
}
```

`if` ブロックの中では `value` は `string` として扱われます。さらに `return` で抜けたあとは、残りの可能性である `number` に絞り込まれます。TypeScript はこのように制御フローを追って型を決めます。これを**制御フロー解析**と呼びます。

注意したいのは、`typeof null` が `"object"` を返すことです。`typeof x === "object"` だけでは `null` を除外できません。

## 真偽値による絞り込みとその落とし穴

`if (x)` のように値の真偽で分岐すると、`null` と `undefined` が除外されます。

```ts
function greet(name?: string) {
  if (name) {
    console.log(`Hello, ${name}`); // name: string
  }
}
```

ただし、`0` や空文字列 `""` も偽として扱われます。数値や文字列を扱う場合に、`0` や `""` を「値がない」と区別したいなら、`name !== undefined` や `x != null` のように明示的に比較しましょう。

## in と instanceof

オブジェクトの型を区別するには `in` 演算子が便利です。

```ts
type Fish = { swim: () => void };
type Bird = { fly: () => void };

function move(animal: Fish | Bird) {
  if ("swim" in animal) {
    animal.swim(); // animal: Fish
  } else {
    animal.fly(); // animal: Bird
  }
}
```

クラスのインスタンスであれば、`instanceof` で絞り込めます。`err instanceof Error` は、`catch` 節で受け取った `unknown` 型のエラーを扱うときによく使います。

## 判別可能なユニオン型

実務でもっとも役に立つのが**判別可能なユニオン型(discriminated union)**です。各型にリテラル型の共通プロパティ(タグ)を持たせて、その値で分岐します。

```ts
type Result =
  | { status: "success"; data: string }
  | { status: "error"; message: string };

function handle(result: Result) {
  switch (result.status) {
    case "success":
      return result.data;
    case "error":
      return result.message;
    default: {
      const unreachable: never = result;
      throw new Error(`未対応の状態: ${unreachable}`);
    }
  }
}
```

`default` 節で `never` 型の変数に代入しているのが**網羅性チェック**です。将来 `Result` に新しい状態を追加して `case` を書き忘れると、この行がコンパイルエラーになります。漏れを型で検出できるので、ぜひ取り入れたいパターンです。

## ユーザー定義の型ガード

組み込みの方法で表せない判定は、戻り値の型を `x is T` と書いた関数で表現できます。

```ts
function isString(x: unknown): x is string {
  return typeof x === "string";
}
```

この関数が `true` を返した分岐では、引数が `string` に絞り込まれます。ただし、関数の中身が正しいかどうかはコンパイラが検証しません。判定ロジックを誤ると、間違った型がそのまま通ってしまう点に注意してください。

なお、TypeScript 5.5 からは、`arr.filter((x) => x !== undefined)` のような単純な関数であれば、型述語が自動的に推論されるようになりました。

## まとめ

型の絞り込みは、TypeScript の型安全性を支える中心的な仕組みです。

- 基本は `typeof`・`in`・`instanceof` と等値比較
- 真偽値による判定では `0` と `""` に注意する
- 状態を表す型は判別可能なユニオン型にし、`never` で網羅性をチェックする
- 型ガード関数は便利だが、判定が正しいかは自分で保証する

型アサーション(`as`)に頼る前に、まず絞り込みで表現できないか考えてみてください。そうすれば、コンパイラがより多くのバグを見つけてくれるようになります。
