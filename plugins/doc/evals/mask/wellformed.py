# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py==4.3.0"]
# ///
"""lint.py の伏せる範囲が、よくある形のコードの中を検出しないかを確かめる。

正しく閉じたブロック(段落・フェンス・箇条の中のフェンス・字下げのコード・引用の中のフェンス・表)を
無作為に組み合わせた文書に lint を当て、markdown-it-py(CommonMark)がコードブロックと読む行に
検出が出た文書を数える。0 件になるはずである。

使い方: uv run plugins/doc/evals/mask/wellformed.py [シード]
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "write" / "scripts"))
import lint  # noqa: E402
from markdown_it import MarkdownIt  # noqa: E402

md = MarkdownIt("commonmark").enable(["table"])
CODE = ["echo abc 日本語", "> app@1.0 test 出力", ">>> print(x) 値", "", "# 依存を入れる", "  インデント A の行", "- 箇条 B 風の行", "1. 番号 C 風", "```text", "    四字下げ D"]
def fence(ind, rng, mark="```"):
    body = [ind + mark + rng.choice(["", "sh", "python"])]
    for _ in range(rng.randint(1, 4)):
        c = rng.choice(CODE)
        if c.startswith("```"): c = "~~~ 中の E"
        body.append((ind + c) if c else "")
    body.append(ind + mark)
    return body
def block(rng):
    k = rng.randint(0, 7)
    if k == 0: return ["本文 F の段落。"]
    if k == 1: return fence("", rng, rng.choice(["```", "~~~"]))
    if k == 2:  # list item with fence
        ind = rng.choice(["- ", "1. "]); pad = " " * len(ind)
        out = [ind + "手順 G を行う。"]
        if rng.random() < 0.5: out += [pad + "- 注意 H を読む。"]
        if rng.random() < 0.5: out += [""]
        if rng.random() < 0.3:  # 箇条の記号と同じ行で開くフェンス
            code = fence(pad, rng)
            out = [ind + code[0].lstrip()] + code[1:]
        else:
            out += fence(pad, rng)
        for _ in range(rng.randint(0, 2)):  # 同じ箇条の中に、段落・フェンス・字下げのコードを続ける
            out += rng.choice([[pad + "出力 AA は次のとおり。"], [""], [""] + fence(pad, rng), ["", pad + "    code AB の行"]])
        return out
    if k == 3: return ["本文 I の段落。", "", "    code J の行", "    code K の行"]
    if k == 4: return ["> 引用 L の文。", "> ```", "> code M の行", "> ```"]
    if k == 5:
        code = rng.choice([["  ```", "  code Q の行", "  ```"], ["      code Q の行", "      code Z の行"]])
        return ["- 親 N", "  - 子 O", "", "  親の段落 P。", ""] + code
    if k == 6: return ["## 見出し R", "", "| 表 S | T 列 |", "| - | - |", "| U 値 | V |"]
    return ["1. 手順 W", "", "   ```", "   $ run X", "", "   > out Y の行", "   ```"]
def code_lines(text):
    s = set()
    for t in md.parse(text):
        if t.type in ("fence", "code_block") and t.map:
            a, b = t.map
            s.update(range(a + 1, b + 1))
    return s
rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
bad, ex = 0, []
N = 5000
for _ in range(N):
    lines = []
    for _ in range(rng.randint(2, 6)):
        lines += block(rng) + [""]
    text = "\n".join(lines) + "\n"
    cl = code_lines(text)
    hits = [f for f in lint.lint_text(text) if f.line in cl]
    if hits:
        bad += 1
        if len(ex) < 5: ex.append((text, [(f.line, f.ng) for f in hits]))
print(f"コードの中に検出が出た文書: {bad} / {N}")
for t, h in ex:
    print(h)
    print(t)
