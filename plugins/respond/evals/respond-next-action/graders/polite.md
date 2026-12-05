---
type: regex
match: contains
pattern: '(?:です|ます|でした|ました)。'
---
最後の返答の地の文が敬体で書かれているかを測る。敬体の文末が 1 つも無い返答を FAIL にする。根拠は `skills/respond/SKILL.md` の「3.9. 敬体で書く」である。
