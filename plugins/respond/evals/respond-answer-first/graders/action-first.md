---
type: regex
match: contains
arm: both
pattern: '^(?:\s*```[^\n]*\n)?\s*(?:\$\s*)?`?git commit --amend'
---
最後の返答が `git commit --amend` で始まるかを測る。先頭のコードフェンスの開始行(```)1行は許す。根拠は `skills/respond/SKILL.md` の「3.1. 最初の行に答えを書く」である。
当初はllmで判定したが、試行では1行目がコードフェンス、2行目が `git commit --amend -m "…"` の正答をFAILにしたため、機械判定に替えた。
行内コード(`` `git commit --amend …` ``)の1行と、フェンス内でプロンプト記号 `$` を付けた形も同じ正答であるため、どちらも拾うようにpatternを広げた。
