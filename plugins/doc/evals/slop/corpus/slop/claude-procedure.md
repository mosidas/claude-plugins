# PostgreSQL 15 → 17 メジャーバージョンアップ手順書

## 1. 概要

本書は、PostgreSQL 15 のクラスタを `pg_upgrade` で 17 に移行する手順を示す。対象は Linux 上の単一プライマリ構成とする。パスは環境に合わせて読み替えること。

| 項目 | 値(例) |
|---|---|
| 旧バイナリ | `/usr/lib/postgresql/15/bin` |
| 新バイナリ | `/usr/lib/postgresql/17/bin` |
| 旧データ | `/var/lib/postgresql/15/main` |
| 新データ | `/var/lib/postgresql/17/main` |

## 2. 事前準備(作業日の前まで)

1. **リリースノートの確認**: 16 と 17 の「Migration」の節を読む。17 では `old_snapshot_threshold` や `db_user_namespace` などのパラメータと `adminpack` 拡張が削除された。
2. **拡張の確認**: `SELECT * FROM pg_extension;` で一覧を取り、17 に対応した版を新サーバにインストールしておく。
3. **search_path の確認**: 17 から、VACUUM や REINDEX などの保守処理は安全な `search_path` で実行される。式インデックスやマテリアライズドビューで、スキーマ名なしでオブジェクトを参照する関数がないか確認する。
4. **論理レプリケーションの確認**: 移行元が 15 のため、論理レプリケーションスロットは引き継がれない。移行後に作り直す手順を用意する。
5. **リハーサル**: 本番のコピーで本手順を通し、所要時間を測る。

## 3. 移行手順

### 3.1 バックアップの取得

```bash
pg_dumpall -U postgres > /backup/pre_upgrade_$(date +%Y%m%d).sql
```

物理バックアップ(`pg_basebackup` など)もあわせて取得する。

### 3.2 新クラスタの初期化

旧クラスタと同じエンコーディング・ロケール・データチェックサムの設定で `initdb` する。

```bash
sudo -u postgres /usr/lib/postgresql/17/bin/initdb \
  -D /var/lib/postgresql/17/main --encoding=UTF8 --locale=ja_JP.UTF-8
```

`postgresql.conf` と `pg_hba.conf` の変更点を新クラスタへ手で反映する(ファイルをそのままコピーしない)。

### 3.3 互換性チェック

```bash
sudo -u postgres /usr/lib/postgresql/17/bin/pg_upgrade \
  -b /usr/lib/postgresql/15/bin -B /usr/lib/postgresql/17/bin \
  -d /var/lib/postgresql/15/main -D /var/lib/postgresql/17/main \
  --check
```

「Clusters are compatible」と表示されるまで、指摘された問題を解消する。

### 3.4 サービスの停止とアップグレードの実行

アプリケーションを停止し、旧クラスタを止めてから、`--check` を外して実行する。

```bash
sudo systemctl stop postgresql@15-main
sudo -u postgres /usr/lib/postgresql/17/bin/pg_upgrade \
  (3.3 と同じ引数) --link
```

`--link` はハードリンクを使うので速いが、新クラスタを一度起動すると旧クラスタには戻れない。切り戻しの余地を残したい場合は `--link` を付けずにコピーする。

### 3.5 起動と統計情報の再収集

```bash
sudo systemctl start postgresql@17-main
sudo -u postgres /usr/lib/postgresql/17/bin/vacuumdb --all --analyze-in-stages
```

17 への移行では統計情報が引き継がれない。収集が終わるまで、クエリが遅くなることがある。

## 4. 移行後の確認

- `SELECT version();` で 17 になっていることを確認する。
- `pg_upgrade` が出力したメッセージに従い、必要なら `ALTER EXTENSION ... UPDATE` を実行する。
- アプリケーションの主要機能をスモークテストし、ログにエラーが出ていないことを確認する。
- スタンバイは `pg_basebackup` で再構築し、論理レプリケーションを作り直す。

## 5. 切り戻し

- **コピーモードで実行した場合**: 新クラスタを停止し、旧クラスタを起動する。
- **`--link` で新クラスタを起動済みの場合**: 3.1 のバックアップからリストアする。

問題がないことを確認できたら、`delete_old_cluster.sh` で旧データを削除する。
