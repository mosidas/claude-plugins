"""AI slop の検出器を、slop 側と clean 側のコーパスに当てて比べる値を出す。

検出器は REGISTRY に名前で登録する。1 つの検出器は、1 ファイルに対するコマンドを作る関数・
出力を Finding の一覧にする関数・成功とみなす終了コードの組である。

使い方:
    python3 score.py --detector doc-lint --slop corpus/slop --clean corpus/clean [--json]

Python 3 の標準ライブラリだけを使う。
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Callable

LINT_PY = Path(__file__).resolve().parents[2] / "skills" / "write" / "scripts" / "lint.py"
RUN_TIMEOUT_S = 300
SIDES = ("slop", "clean")
LABELS = ("slop", "not")


@dataclasses.dataclass(frozen=True)
class Finding:
    file: str
    line: int
    category: str
    excerpt: str


@dataclasses.dataclass(frozen=True)
class Detector:
    command: Callable[[Path], list[str]]
    # (標準出力, 対象のパス, 対象の本文) → 検出。形が想定外なら ValueError・KeyError・TypeError・IndexError を投げる。
    parse: Callable[[str, Path, str], list[Finding]]
    ok_exit: frozenset[int]


def parse_doc_lint(stdout: str, path: Path, text: str) -> list[Finding]:
    data = json.loads(stdout)
    return [Finding(str(path), int(f["line"]), str(f["category"]), str(f["excerpt"])) for f in data["findings"]]


def parse_textlint(stdout: str, path: Path, text: str) -> list[Finding]:
    # textlint の range は JavaScript の文字列の位置(UTF-16 の単位)なので、UTF-16 で切り出す。
    units = text.encode("utf-16-le")
    findings = []
    for result in json.loads(stdout):
        for m in result["messages"]:
            start, end = m["range"]
            excerpt = units[2 * start : 2 * end].decode("utf-16-le", errors="replace")
            findings.append(Finding(str(path), int(m["line"]), str(m["ruleId"]), excerpt))
    return findings


REGISTRY: dict[str, Detector] = {
    # lint.py は検出の有無に依らず 0 で終わり、読めないファイルなどの失敗で 2 で終わる。
    "doc-lint": Detector(
        command=lambda path: ["python3", str(LINT_PY), "--json", str(path)],
        parse=parse_doc_lint,
        ok_exit=frozenset({0}),
    ),
    # textlint は検出が無ければ 0、検出があれば 1、実行できなければ 2 で終わる。
    "textlint-ai": Detector(
        command=lambda path: [
            "npx", "-y", "-p", "textlint@16.1.4", "-p", "textlint-rule-preset-ai-writing@1.1.0",
            "textlint", "--no-textlintrc", "--preset", "ai-writing", "--format", "json", str(path),
        ],
        parse=parse_textlint,
        ok_exit=frozenset({0, 1}),
    ),
}


# 箇条の下に字下げしたフェンスもコードブロックとして扱う。
_FENCE_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_FENCE_CLOSE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
_INLINE_CODE = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")
# URL に使える ASCII の文字だけを URL とみなし、続く日本語と全角の記号を URL に含めない。
_URL = re.compile(r"https?://[A-Za-z0-9\-._~:/?#@!$&'*+,;=%]+")


def body_chars(text: str) -> int:
    """フェンスのコードブロック・インラインコード・URL を除き、空白と改行を除いた文字の数。"""
    kept = []
    fence = None
    for line in text.splitlines():
        if fence is not None:
            m = _FENCE_CLOSE.match(line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        m = _FENCE_OPEN.match(line)
        if m:
            fence = m.group(1)
            continue
        kept.append(line)
    rest = _URL.sub("", _INLINE_CODE.sub("", "\n".join(kept)))
    return sum(1 for c in rest if not c.isspace())


@dataclasses.dataclass
class FileResult:
    side: str
    path: Path
    lines: list[str]
    chars: int
    findings: list[Finding]
    times: list[float]
    error: str | None


def run_file(detector: Detector, side: str, path: Path, repeat: int, cwd: str, excluded: set[str]) -> FileResult:
    """検出器を repeat 回実行する。検出は 1 回目の結果を使い、どれか 1 回でも失敗すればファイルを失敗にする。"""
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return FileResult(side, path, [], 0, [], [], f"読めない: {type(exc).__name__}")
    result = FileResult(side, path, text.splitlines(), body_chars(text), [], [], None)
    for i in range(repeat):
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                detector.command(path), capture_output=True, encoding="utf-8",
                errors="replace", cwd=cwd, timeout=RUN_TIMEOUT_S,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            result.error = f"実行できない: {type(exc).__name__}"
            return result
        result.times.append(time.perf_counter() - start)
        if proc.returncode not in detector.ok_exit:
            tail = (proc.stderr.strip().splitlines() or [""])[-1]
            result.error = f"終了コード {proc.returncode}: {tail[:200]}"
            return result
        if i > 0:
            continue
        try:
            findings = detector.parse(proc.stdout, path, text)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            result.error = f"出力を読めない: {type(exc).__name__}"
            return result
        result.findings = [f for f in findings if f.category not in excluded]
    return result


def side_stats(results: list[FileResult]) -> dict:
    """失敗したファイルは文字数・検出数・割合の分母に入れない。"""
    ok = [r for r in results if r.error is None]
    chars = sum(r.chars for r in ok)
    count = sum(len(r.findings) for r in ok)
    return {
        "files": len(results),
        "failed": len(results) - len(ok),
        "chars": chars,
        "findings": count,
        "per_1000_chars": count / chars * 1000 if chars else None,
        "files_with_findings_ratio": sum(1 for r in ok if r.findings) / len(ok) if ok else None,
        "categories": dict(sorted(Counter(f.category for r in ok for f in r.findings).items())),
    }


def timing_stats(results: list[FileResult]) -> dict:
    """成功したファイルのすべての実行の、1 ファイル 1 回あたりの壁時計の時間。"""
    times = [t for r in results if r.error is None for t in r.times]
    if not times:
        return {"runs": 0, "median_s": None, "min_s": None, "max_s": None}
    return {"runs": len(times), "median_s": statistics.median(times), "min_s": min(times), "max_s": max(times)}


def sample_findings(name: str, results: list[FileResult], n: int, seed: int) -> list[dict]:
    population = sorted(
        ((r, f) for r in results if r.error is None for f in r.findings),
        key=lambda rf: (SIDES.index(rf[0].side), rf[1].file, rf[1].line, rf[1].category, rf[1].excerpt),
    )
    picked = random.Random(seed).sample(population, min(n, len(population)))
    return [
        {
            "id": f"{name}-{i:04d}",
            "detector": name,
            "side": r.side,
            "file": f.file,
            "line": f.line,
            "category": f.category,
            "excerpt": f.excerpt,
            "line_text": r.lines[f.line - 1] if 1 <= f.line <= len(r.lines) else "",
        }
        for i, (r, f) in enumerate(picked, start=1)
    ]


def read_labels(path: Path) -> dict:
    """id と label の JSONL を読み、適合率を返す。形が想定外なら ValueError。"""
    labels: dict[str, str] = {}
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
            key, label = row["id"], row["label"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{path}:{no}: id と label を持つ JSON の行でない") from exc
        if label not in LABELS:
            raise ValueError(f"{path}:{no}: label は slop か not: {label!r}")
        if key in labels:
            raise ValueError(f"{path}:{no}: id が重複している: {key!r}")
        labels[key] = label
    if not labels:
        raise ValueError(f"{path}: ラベルが 1 件も無い")
    slop = sum(1 for v in labels.values() if v == "slop")
    return {"labels": len(labels), "slop": slop, "precision": slop / len(labels)}


def _fmt(value: float | None, digits: int = 2) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def render_table(report: dict) -> str:
    s, c = report["sides"]["slop"], report["sides"]["clean"]
    rows = [
        ("ファイル数", s["files"], c["files"]),
        ("失敗したファイル数", s["failed"], c["failed"]),
        ("本文の文字数", s["chars"], c["chars"]),
        ("検出数", s["findings"], c["findings"]),
        ("1,000 文字あたりの検出数", _fmt(s["per_1000_chars"]), _fmt(c["per_1000_chars"])),
        ("検出のあったファイルの割合", _fmt(s["files_with_findings_ratio"]), _fmt(c["files_with_findings_ratio"])),
    ]
    for cat in sorted(set(s["categories"]) | set(c["categories"])):
        rows.append((f"`{cat}`", s["categories"].get(cat, 0), c["categories"].get(cat, 0)))
    out = [f"検出器: {report['detector']}", "", "| 項目 | slop | clean |", "| :-- | --: | --: |"]
    out += [f"| {a} | {b} | {d} |" for a, b, d in rows]
    t = report["timing"]
    out += ["", f"実行時間(1 ファイル 1 回あたり、秒): 中央値 {_fmt(t['median_s'], 3)}・最小 {_fmt(t['min_s'], 3)}・最大 {_fmt(t['max_s'], 3)}({t['runs']} 回)"]
    for f in report["failures"]:
        out.append(f"失敗: {f['side']} {f['file']}: {f['reason']}")
    if "precision" in report:
        p = report["precision"]
        out.append(f"適合率: {_fmt(p['precision'], 3)}(slop {p['slop']} / ラベル {p['labels']})")
    if "sample" in report:
        out.append(f"抜き出し: {report['sample']['count']} 件 → {report['sample']['path']}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="slop の検出器を slop 側と clean 側のコーパスに当てて比べる")
    parser.add_argument("--detector", required=True, choices=sorted(REGISTRY))
    parser.add_argument("--slop", required=True, type=Path, help="slop 側のディレクトリ(*.md を再帰的に読む)")
    parser.add_argument("--clean", required=True, type=Path, action="append", help="clean 側のディレクトリ(複数可)")
    parser.add_argument("--exclude-category", action="append", default=[], help="数えないカテゴリ(複数可)")
    parser.add_argument("--repeat", type=int, default=1, help="各ファイルの実行の回数(時間の計測用)")
    parser.add_argument("--sample", type=int, help="全検出から無作為に抜く件数")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--sample-out", type=Path)
    parser.add_argument("--labels", type=Path, help="id と label(slop か not)の JSONL")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.repeat < 1:
        parser.error("--repeat は 1 以上")
    if args.sample is not None and (args.sample < 1 or args.seed is None or args.sample_out is None):
        parser.error("--sample は 1 以上で、--seed と --sample-out を伴う")
    for d in [args.slop, *args.clean]:
        if not d.is_dir():
            parser.error(f"ディレクトリが無い: {d}")
    precision = None
    if args.labels is not None:
        try:
            precision = read_labels(args.labels)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))

    detector = REGISTRY[args.detector]
    excluded = set(args.exclude_category)
    targets = [("slop", p) for p in sorted(args.slop.rglob("*.md"))]
    targets += [("clean", p) for d in args.clean for p in sorted(d.rglob("*.md"))]
    with tempfile.TemporaryDirectory() as cwd:  # 対象の近くの設定と node_modules を読ませない
        if targets:  # npx のキャッシュの準備を、測る時間に入れない。失敗は run_file が報告する
            try:
                subprocess.run(detector.command(targets[0][1].resolve()), cwd=cwd, capture_output=True, timeout=RUN_TIMEOUT_S)
            except (OSError, subprocess.TimeoutExpired):
                pass
        results = [run_file(detector, side, p.resolve(), args.repeat, cwd, excluded) for side, p in targets]

    report: dict = {
        "detector": args.detector,
        "sides": {side: side_stats([r for r in results if r.side == side]) for side in SIDES},
        "timing": timing_stats(results),
        "failures": [{"side": r.side, "file": str(r.path), "reason": r.error} for r in results if r.error],
    }
    if args.sample is not None:
        rows = sample_findings(args.detector, results, args.sample, args.seed)
        with args.sample_out.open("w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        report["sample"] = {"path": str(args.sample_out), "count": len(rows)}
    if precision is not None:
        report["precision"] = precision

    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render_table(report))
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
