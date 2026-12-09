"""lint.py の --fix がコードを書き換えないかを、CommonMark のパーサーと突き合わせて確かめる。

Markdown の断片を無作為に組み合わせた文書に fix_spaces を当て、markdown-it-py が読むコードブロック・
フェンス・インラインコードの中身が前後で変わった文書を数える。front matter で始まる文書は、
CommonMark に無い約束なので比べない。

使い方: uv run --with markdown-it-py python fuzz.py [シード] [文書の数]
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

from markdown_it import MarkdownIt

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "write" / "scripts"))
import lint  # noqa: E402

FRAGMENTS = [
    "本文 A の行。", "", "    コード A の中", "  二字下げ B の行", "        八字下げ C", "```", "~~~", "    ```",
    "```text", "- 項目 D の行", "1. 手順 E", "   続き F の行", "> 引用 G の行", ">     引用コード H", "> ```",
    "## 見出し I", "<div>", "</div>", "<!-- 注 J -->", "`x` と Y の値", "| 表 K | L 列 |", "\t タブ M の行",
    "---", "* 星 N",
]

MD = MarkdownIt("commonmark")


def codes(text: str) -> list[str]:
    out = []
    for token in MD.parse(text):
        if token.type in ("code_block", "fence"):
            out.append(token.content)
        out += [c.content for c in token.children or [] if c.type == "code_inline"]
    return out


def main() -> int:
    rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    changed = 0
    for _ in range(count):
        text = "\n".join(rng.choice(FRAGMENTS) for _ in range(rng.randint(2, 8))) + "\n"
        if text.startswith("---"):
            continue
        if codes(lint.fix_spaces(text)[0]) != codes(text):
            changed += 1
            if changed <= 3:
                print(repr(text))
    print(f"コードの中身が変わった文書: {changed} / {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
