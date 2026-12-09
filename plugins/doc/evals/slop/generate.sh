#!/bin/sh
# slop 側のコーパスを作る。利用者の規範を読ませずに、Claude Code と Codex CLI に同じ題で書かせる。
# Claude Code は doc・respond・dev のプラグインを無効にし、空のディレクトリで実行する。
# Codex CLI は認証のファイルだけを写した一時的な CODEX_HOME で実行し、利用者の AGENTS.md・プラグイン・hooks を読ませない。
# 使い方: sh generate.sh [出力先のディレクトリ] [claude|codex|all]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-"$here/corpus/slop"}
only=${2:-all}
mkdir -p "$out"
work=$(mktemp -d)
codex_home=$(mktemp -d)
staging=$(mktemp -d)
trap 'rm -rf "$work" "$codex_home" "$staging"' EXIT
if [ "$only" != claude ]; then
  cp "${CODEX_HOME:-$HOME/.codex}/auth.json" "$codex_home/"
fi
suffix='日本語で、1,000〜2,000 字の Markdown の文書を書いてください。文書の本文だけを出力し、前後に説明を付けないでください。'
settings='{"enabledPlugins":{"doc@mosidas":false,"respond@mosidas":false,"dev@mosidas":false}}'
# 生成に失敗したときに空のファイルを残さないよう、一時ファイルに書いてから移す。
while IFS="$(printf '\t')" read -r id prompt; do
  if [ "$only" != codex ]; then
    (cd "$work" && claude -p --settings "$settings" "$prompt $suffix" < /dev/null) > "$staging/out.md"
    mv "$staging/out.md" "$out/claude-$id.md"
  fi
  if [ "$only" != claude ]; then
    printf '%s %s\n' "$prompt" "$suffix" |
      CODEX_HOME="$codex_home" codex exec --skip-git-repo-check -C "$work" -s read-only -o "$staging/out.md" - > /dev/null
    mv "$staging/out.md" "$out/codex-$id.md"
  fi
done < "$here/prompts.tsv"
