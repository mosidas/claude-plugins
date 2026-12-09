# /// script
# requires-python = ">=3.10"
# dependencies = ["markdown-it-py[linkify]==4.3.0"]
# ///
"""lint.py の --fix がコードとリンクを書き換えないかを確かめ、直さずに残す行がどれだけ出るかを数える。

Markdown の断片を無作為に組み合わせた文書に fix_spaces を当て、2 つを数える。

- コードかリンクが変わった文書: markdown-it-py の gfm-like(表と自動リンクを読む)で読んだコード・HTML・
  リンクと画像の宛先と、描画した HTML のコードの要素(code・kbd・pre など)の中身が、前後で変わった文書。fix_spaces が守りに使う lint.structure()と
  別の物差し(自動リンクを linkify-it-py で読む)で確かめる。0 件になるはずである。
- 直さずに残した行を持つ文書: 検出の伏せる範囲の判定が CommonMark と食い違い、fix_spaces が直さなかった頻度。

使い方: uv run plugins/doc/evals/fix/fuzz.py [シード] [文書の数]
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

from markdown_it import MarkdownIt

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "write" / "scripts"))
import lint  # noqa: E402

FRAGMENTS = [
    "本文 A の行。", "", "    コード A の中", "  二字下げ B の行", "        八字下げ C", "```", "~~~", "    ```",
    "```text", "- 項目 D の行", "1. 手順 E", "   続き F の行", "> 引用 G の行", ">     引用コード H", "> ```",
    "## 見出し I", "<div>", "</div>", "<!-- 注 J -->", "`x` と Y の値", "| 表 K | L 列 |", "| - | - |",
    "\t タブ M の行", "---", "* 星 N", "- ~~~", "1.     code O の行", "``` `bad`", "<pre>", "</pre>",
    "[リンク P](https://x.test/a) と Q", "https://x.test/ページ R の説明", "**強調** の S", "www.example.com/ページ U の説明", "詳細は www.example.com を見る", "[参照 V]: /v \"題 W の\"", "<code>git X の</code> と Y", "<kbd>Ctrl Z 押下</kbd>",
]
GFM = MarkdownIt("gfm-like")
_CODE_ELEMENT = re.compile(r"<(code|kbd|pre|samp|tt|var)\b[^>]*>(.*?)</\1>", re.DOTALL | re.IGNORECASE)
_BLOCK_TAG = re.compile(r"</?(?:p|blockquote|ul|ol|li|h[1-6]|table|div)\b", re.IGNORECASE)
GITHUB_AUTOLINK = ("http://", "https://", "www.")  # GitHub が自動リンクにするのは、これで始まるものだけ


def codes(text: str) -> list[str]:
    out = []
    for token in GFM.parse(text):
        if token.type in ("fence", "code_block", "html_block"):
            out.append(token.content)
        children = token.children or []
        for i, child in enumerate(children):
            if child.type in ("code_inline", "html_inline"):
                out.append(child.content)
            if child.type == "link_open" and child.markup == "linkify" and not children[i + 1].content.lower().startswith(GITHUB_AUTOLINK):
                continue  # linkify-it-py は AGENTS.md も自動リンクにするが、GitHub はしない
            out += [str(child.attrs[key]) for key in ("href", "src") if key in child.attrs]
    for m in _CODE_ELEMENT.finditer(GFM.render(text)):  # 描画した HTML のコードの要素の中身
        if not _BLOCK_TAG.search(m.group(2)):  # 閉じていない生の <pre> から段落をまたいだ一致は数えない
            out.append(m.group(2))
    return out


def main() -> int:
    rng = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
    changed = kept = 0
    for _ in range(count):
        text = "\n".join(rng.choice(FRAGMENTS) for _ in range(rng.randint(2, 8))) + "\n"
        fixed, _count, kept_lines = lint.fix_spaces(text)
        kept += bool(kept_lines)
        if codes(fixed) != codes(text):
            changed += 1
            if changed <= 3:
                print(repr(text))
    print(f"コードかリンクが変わった文書: {changed} / {count}")
    print(f"直さずに残した行を持つ文書: {kept} / {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
