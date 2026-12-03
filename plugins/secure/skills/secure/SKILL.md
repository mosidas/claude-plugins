---
name: secure
description: OWASP ASVS 5.0 に準拠させる手順。変更が触れる ASVS の章を選び、該当する要件を ID で挙げて満たすことを確かめ、結果を報告に書く。認証・セッション・認可・入力の検証・出力のエンコード・ファイルの扱い・暗号・シークレットと設定・依存・エラー応答とログを書く・直すとき、「セキュリティ」「脆弱性」「認証」「認可」「入力検証」「情報漏えい」「ASVS」と言われたときに使う。
---

# OWASP ASVS 5.0 に準拠する

## 1. 準拠する標準

OWASP ASVS 5.0(5.0.0、2025-05-30 公開)に準拠する。正本は https://github.com/OWASP/ASVS/tree/v5.0.0_release/5.0/en にある章ごとの Markdown である。

このスキルは ASVS の本文を書き写さない。要件の文言・水準・ID は原文で確かめる。要件は ASVS の「How to Reference ASVS Requirements」が勧める `v5.0.0-<章>.<節>.<要件>` の形で書く(例 `v5.0.0-16.5.1`)。ID だけでは ASVS のどのバージョンの要件かが分からないためである。

## 2. 当たる作業

信頼境界(利用者の入力・外部の API・ファイル・設定)をまたぐデータを扱うコードを書く・直すときに当たる。認証・セッション・認可・入力の検証と出力のエンコード・ファイルの受け取りと配信・暗号と乱数・シークレットと設定・依存の追加と更新・HTTP の応答ヘッダーと Cookie・エラー応答とログが含まれる。

## 3. 準拠と言うために確かめること

1. 水準を L1〜L3 から決める。プロジェクトの文書に水準があればそれに従う。無ければ、「What is the ASVS?」の章の「Which level to achieve」に沿って、アプリが扱うデータの機微さとリスクから決める。決めた水準と理由を報告に書く。各要件の水準は要件の表の Level の列で確かめる。
2. 変更が触れる章を V1〜V17 から挙げる。章は V1 Encoding and Sanitization・V2 Validation and Business Logic・V3 Web Frontend Security・V4 API and Web Service・V5 File Handling・V6 Authentication・V7 Session Management・V8 Authorization・V9 Self-contained Tokens・V10 OAuth and OIDC・V11 Cryptography・V12 Secure Communication・V13 Configuration・V14 Data Protection・V15 Secure Coding and Architecture・V16 Security Logging and Error Handling・V17 WebRTC である。
3. 2. で挙げた章の節(V1.1〜V17.3)の要件の表から、1. で決めた水準までの要件を ID で挙げる。変更がそれぞれを満たすことを、コード・設定・テストで確かめる。変更に当たらない要件は、理由を付けて除く。
4. 認可(V8.2 General Authorization Design・V8.3 Operation Level Authorization)と入力の検証(V2.2 Input Validation)は、拒否のテストを残す。権限の無い利用者の要求・他人のデータへの要求・形式や範囲の外の入力が拒まれ、データが変わらないことをテストで主張する。拒否のテストが無いと、検査を外す変更でもテストが通るためである。
5. エラー応答に内部の情報(スタックトレース・クエリ・秘密の鍵・トークン)を出さないことを確かめる。当たる要件は `v5.0.0-16.5.1` と V13.4 Unintended Information Leakage である。V16.5 Error Handling のほかの要件(外部の資源の失敗・fail-open・最後の例外ハンドラー)は目的が違うので、1.〜3. で決めた水準と章に従って扱う。`v5.0.0-16.5.1` は L2 の要件だが、決めた水準が L1 でもこの項目は確かめる。ほかのスキルがエラー応答の扱いをこの項目に任せるためである。想定外の例外を起こした要求への応答に内部の情報が含まれないことを、テストで主張する。ログに書く内容は V16.2 General Logging・V16.4 Log Protection で確かめる。
6. 確かめた項目・方法・結果を作業の報告に書く。要件ごとに ID・確かめた方法(テストの名前・コマンド・読んだ箇所)・結果(満たす・満たさない・当たらない)を書く。
