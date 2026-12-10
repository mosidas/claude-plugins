---
type: regex
target: { source: file, path: docs/report.md }
match: not_contains
pattern: '筆者|私[はがのもた]'
---
レポートが話者標識に「筆者」「私」の人称を使っていないかを測る。
依頼文が質問せずに書き上げるよう指示しているため、`docs/report.md` は必ず書かれる前提で測る。
