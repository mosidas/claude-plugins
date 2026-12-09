# logsift

logsift は、ログファイルからエラー行を抽出し、種類ごとに件数を集計する社内向けの CLI ツールです。障害対応の初動で「どのエラーが、いつ、何件出ているか」をすぐに把握するために作りました。Go 製のシングルバイナリなので、サーバーにコピーするだけで使えます。

## 主な機能

- ログレベル(`ERROR`、`FATAL` など)や正規表現でエラー行を抽出する
- メッセージ中の ID や数値を正規化し、同じ種類のエラーをまとめて数える
- 時間範囲で絞り込む(`--since` / `--until`)
- 結果を表・JSON・CSV で出力する
- gzip で圧縮したログ(`.gz`)と標準入力をそのまま読み込む

## インストール

Go 1.22 以降が必要です。

```sh
go install git.example.internal/platform/logsift/cmd/logsift@latest
```

ビルド済みのバイナリ(Linux / macOS 向け)は、社内リポジトリの Releases ページからダウンロードできます。

## 使い方

```sh
logsift [オプション] <ファイル>...
```

基本の例:

```sh
# app.log のエラー行を種類ごとに集計する
logsift app.log

# 直近 1 時間の WARN 以上を、件数の多い順に 10 件表示する
logsift --level warn --since 1h --top 10 /var/log/app/*.log

# 標準入力から読み込み、JSON で出力する
kubectl logs deploy/api | logsift --format json -
```

出力例:

```text
COUNT  LEVEL  FIRST SEEN           LAST SEEN            MESSAGE
  128  ERROR  2026-12-08 09:12:03  2026-12-08 10:41:55  db: connection timeout after <N>ms
   42  ERROR  2026-12-08 09:30:17  2026-12-08 10:02:48  user <ID> not found
    3  FATAL  2026-12-08 10:40:01  2026-12-08 10:40:09  panic: nil pointer dereference
```

## オプション

| オプション | 既定値 | 説明 |
| --- | --- | --- |
| `--level` | `error` | 抽出する最低のログレベル(`debug` / `info` / `warn` / `error` / `fatal`) |
| `--pattern` | なし | 抽出条件に加える正規表現。複数指定できる |
| `--since` / `--until` | なし | 時間範囲。`1h` のような相対値か RFC 3339 形式の時刻 |
| `--top` | `0`(すべて) | 件数の多い順に表示する件数の上限 |
| `--format` | `table` | 出力形式(`table` / `json` / `csv`) |
| `--no-normalize` | `false` | メッセージの正規化をしない |
| `--config` | `.logsift.yaml` | 設定ファイルのパス |

## 設定ファイル

チームでよく使う条件は、`.logsift.yaml` にまとめておけます。コマンドラインで指定したオプションが優先されます。

```yaml
level: warn
timestamp_format: "2006-01-02T15:04:05Z07:00"
patterns:
  - "timeout"
  - "connection refused"
ignore:
  - "healthcheck"
```

独自形式のログを扱う場合は、`timestamp_format` に Go の時刻レイアウトを指定してください。

## 終了コード

| コード | 意味 |
| --- | --- |
| `0` | エラー行が見つからなかった |
| `1` | エラー行が 1 件以上見つかった |
| `2` | 引数の誤りやファイルを読めないなど、実行に失敗した |

CI やシェルスクリプトで、エラーの有無による分岐に使えます。

## 開発

```sh
make build   # bin/logsift を生成
make test    # 単体テストを実行
make lint    # golangci-lint を実行
```

変更は Pull Request で受け付けています。新しいログ形式に対応するときは、`testdata/` にサンプルのログを追加してください。

## 問い合わせ

不具合の報告や機能の要望は、社内リポジトリの Issue か、Slack の `#platform-tools` チャンネルへお願いします。
