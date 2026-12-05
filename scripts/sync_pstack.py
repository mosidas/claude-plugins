"""上流の pstack(cursor/plugins の `pstack/`)の指定のコミットを `plugins/dev-skills/pstack/` に同期する。

`KEEP` の項目から `SKIP` を除いて取り出し、`scripts/pstack-patches/` のパッチを当て、モデルの置き換えと dive への付け替えをし、
unslop を名指すファイルの先頭に英語の散文に限る段落を挿入し、Cursor 固有の語が残っていないことを確かめてから、書き出し先を丸ごと入れ替える。
どこかで失敗したら書き出し先に触れずに 1 で終わる。

使い方: python3 scripts/sync_pstack.py <40 桁のコミット> [--upstream <URL か clone のパス>]

Python 3 標準ライブラリのみを使用する。
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PATCHES = REPO_ROOT / "scripts" / "pstack-patches"
TARGET = REPO_ROOT / "plugins" / "dev-skills" / "pstack"
DEFAULT_UPSTREAM = "https://github.com/cursor/plugins.git"

KEEP = ("skills", "agents", "LICENSE")
SKIP = (
    "skills/create-verification-skill",
    "skills/maintain-verification-skill",
    "skills/create-formal-verification-skill",
    "skills/maintain-formal-verification-skill",
    "skills/automate-me",
    "skills/reflect",
    "skills/make-bot-ui",
    "skills/setup-pstack",
    "skills/poteto-help",
)
MODEL_MAP = {
    "claude-opus-5-5-xhigh-fast": "opus xhigh",
    "claude-opus-5-5-high-fast": "sonnet high",
    "claude-opus-5-5-medium-fast": "sonnet medium",
    "claude-fable-5-2-high": "opus high",
}
TERMS = (
    "generalPurpose",
    "readonly:",
    "AskQuestion",
    "mode: true",
    "reminder:",
    ".cursor",
    "grok-",
    "gpt-",
    "cursor-team-kit",
)
RESIDUE = (
    re.compile(r"claude-(?:opus|fable|sonnet|haiku)-\d[\w.-]*"),
    re.compile(r"gemini-\d[\w.-]*"),
    re.compile(r"pstack-models\.mdc"),
    re.compile(r"is_background"),
    re.compile(r'environment: "cloud"'),
)
DIVE_COMMAND = re.compile(r"(?<![\w./-])/poteto-mode(?![\w/-])")
DIVE_NAME = re.compile(r"(?<![\w-])poteto-mode(?![\w-])")
UNSLOP = re.compile(r"(?<![\w-])unslop(?![\w-])")
UNSLOP_EXEMPT = ("skills/dive/", "skills/unslop/")
ENGLISH_ONLY = (
    "Every **unslop** step in this file covers English prose only. A Japanese reply follows the `respond:respond` skill, "
    "and Japanese docs, PR descriptions, and commit messages follow the `doc` plugin's skills."
)


def git(env: dict[str, str], *args: str) -> bytes:
    return subprocess.run(["git", *args], env=env, capture_output=True, check=True).stdout


def fetch(commit: str, upstream: str, work: Path, env: dict[str, str]) -> Path:
    """上流の `pstack/` のうち `KEEP` の項目から `SKIP` を除いて work に展開し、その根を返す。"""
    repo = str(work / "upstream.git")
    git(env, "init", "-q", "--bare", repo)
    git(env, "--git-dir", repo, "fetch", "-q", "--depth", "1", upstream, commit)
    paths = [*(f"pstack/{name}" for name in KEEP), *(f":(exclude)pstack/{name}" for name in SKIP)]
    archive = git(env, "--git-dir", repo, "archive", "FETCH_HEAD", *paths)
    tree = work / "tree"
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        # tarfile の展開の filter は 3.9.6 に無く、3.12 以降は指定しないと警告する。
        tar.extractall(tree, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    return tree / "pstack"


def apply_patches(root: Path, patches: Path, env: dict[str, str]) -> list[Path]:
    """パッチを名前の順に当て、当たらなかったパッチを返す(空なら全件が当たった)。"""
    failed = []
    for patch in sorted(patches.rglob("*.patch")):
        proc = subprocess.run(["git", "apply", "-p1", str(patch)], cwd=root, env=env, capture_output=True)
        if proc.returncode != 0:
            failed.append(patch)
    return failed


def adapt(root: Path) -> None:
    """MODEL_MAP の置き換えと、poteto-mode から dive への付け替えをする。"""
    (root / "skills" / "poteto-mode").rename(root / "skills" / "dive")
    for path in root.rglob("*.md"):
        text = original = path.read_bytes().decode("utf-8")
        for slug, replacement in MODEL_MAP.items():
            text = text.replace(slug, replacement)
        text = DIVE_NAME.sub("dive", DIVE_COMMAND.sub("/dev-skills:dive", text))
        if text != original:
            path.write_bytes(text.encode("utf-8"))


def limit_unslop(root: Path) -> None:
    """unslop を名指すファイルの本文の先頭(frontmatter と H1 の後)に、ENGLISH_ONLY を 1 段落として入れる。"""
    for path in root.rglob("*.md"):
        rel = path.relative_to(root).as_posix()
        text = path.read_bytes().decode("utf-8")
        if rel.startswith(UNSLOP_EXEMPT) or not UNSLOP.search(text):
            continue
        lines = text.split("\n")
        at = next((i + 1 for i in range(1, len(lines)) if lines[i] == "---"), 0) if lines[0] == "---" else 0
        first = next((i for i in range(at, len(lines)) if lines[i].strip()), at)
        if first < len(lines) and lines[first].startswith("# "):
            at = first + 1
        block = ([""] if at else []) + [ENGLISH_ONLY] + ([""] if at < len(lines) and lines[at] else [])
        path.write_bytes("\n".join(lines[:at] + block + lines[at:]).encode("utf-8"))


def residue(root: Path) -> list[str]:
    """`skills/`・`agents/` の UTF-8 の文書に残る Cursor 固有の語を `<相対パス>:<行>: <語>` で返す。"""
    found = []
    for path in sorted(p for d in ("skills", "agents") for p in (root / d).rglob("*") if p.is_file()):
        try:
            lines = path.read_bytes().decode("utf-8").split("\n")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(root).as_posix()
        for number, line in enumerate(lines, 1):
            hits = [term for term in TERMS if term in line]
            hits += [m.group(0) for pattern in RESIDUE for m in pattern.finditer(line)]
            found += [f"{rel}:{number}: {hit}" for hit in dict.fromkeys(hits)]
    return found


def replace_target(staged: Path) -> None:
    new = TARGET.parent / ".pstack-new"
    shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(staged, new, symlinks=True)
    shutil.rmtree(TARGET, ignore_errors=True)
    new.rename(TARGET)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="上流の pstack の指定のコミットを plugins/dev-skills/pstack/ に同期する。")
    parser.add_argument("commit", help="取り込むコミット(40 桁の 16 進)")
    parser.add_argument("--upstream", default=DEFAULT_UPSTREAM, help="上流の URL か clone のパス")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        print(f"コミットは 40 桁の小文字の 16 進で指定する: {args.commit}", file=sys.stderr)
        return 1

    local = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True)
    env = {key: value for key, value in os.environ.items() if key not in local.stdout.split()}

    with tempfile.TemporaryDirectory() as tmp:
        try:
            root = fetch(args.commit, args.upstream, Path(tmp), env)
        except subprocess.CalledProcessError as error:
            print(f"上流を取得できない: {args.upstream} {args.commit}", file=sys.stderr)
            print(error.stderr.decode("utf-8", "replace"), file=sys.stderr, end="")
            return 1

        failed = apply_patches(root, PATCHES, env)
        for patch in failed:
            print(f"パッチが当たらない: {patch.relative_to(REPO_ROOT).as_posix()}", file=sys.stderr)
        if failed:
            return 1

        adapt(root)
        limit_unslop(root)
        found = residue(root)
        for hit in found:
            print(f"Cursor 固有の語が残っている: {hit}", file=sys.stderr)
        if found:
            return 1

        (root / "UPSTREAM").write_text(args.commit + "\n", encoding="utf-8")
        replace_target(root)

    count = sum(1 for p in TARGET.rglob("*") if p.is_file())
    print(f"pstack を同期した: {args.commit}({count} ファイル)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
