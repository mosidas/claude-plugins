"""日本語 Markdown 検査 hook の共通処理。

`inspect_write.py`(PostToolUse)と `inspect_stop.py`(Stop)が共有する、設定の読み込み・
検査対象の判定・lint.py の実行・検出の絞り込み・警告文の組み立て・セッション状態の
記録をまとめる。検査の実体はプラグイン同梱の write スキルの
`skills/write/scripts/lint.py` であり、本ライブラリは検出器を持たない。

hook 自身は Python 3 標準ライブラリのみで動作する。lint.py の実行だけは uv に委ねる
(sudachipy 依存のため)。uv・lint.py・規則の一覧・設定のいずれかが欠けている場合は検査を諦めて
許可側に倒す(hook 自身の不具合や環境差で書き込み・完了を止めない)。
"""

from __future__ import annotations

import errno
import fnmatch
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import BinaryIO, NamedTuple

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
PATH_KEYS = ("file_path", "notebook_path", "path")
MARKDOWN_SUFFIXES = {".md", ".markdown"}
SEVERITY_ORDER = {"info": 0, "warn": 1, "critical": 2}
# プラグインルート相対のパス。検査の実体とカタログはプラグインに同梱されており、
# 利用側プロジェクトの内容には依存しない。
LINT_REL = "skills/write/scripts/lint.py"
# NG/OK カタログ(語ごとの言い換え例と例外)。正本は write のスクリプトと同じ場所にある。
PHRASE_CATALOG_REL = "skills/write/scripts/forbidden_phrases.json"
# 規則の一覧。指針(rewrite_guides.json)の「規則 <番号>」はこの一覧の番号を指す。
# 読めなければ警告の番号をたどれないので、検査を諦める。
RULES_REL = "skills/write/references/rules.md"
# プラグインルート(hooks/ の親)。Claude Code が渡す環境変数があればそれを優先する。
PLUGIN_ROOT_ENV = "CLAUDE_PLUGIN_ROOT"
DEFAULT_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
GENRES = {"essay", "tech", "business"}
# テストと利用側での差し替え用。設定するとコマンド(shlex 分割)が
# ["uv", "run", <lint.py>] の代わりに使われる。
LINT_CMD_ENV = "WRITING_INSPECTION_LINT_CMD"
# 利用側の上書き設定。新しい名前のファイルが無いときだけ旧名のファイルを読む。
OVERRIDE_REL = ".claude/doc-inspection.json"
LEGACY_OVERRIDE_REL = ".claude/write-doc-inspection.json"
STATE_DIR_NAME = "claude-doc-inspection"
# 状態ファイルの読みの上限。1 件 200 バイトのパスで約 5,000 件分あり、1 セッションで書く文書の数を十分に超える。
STATE_LIMIT = 1024 * 1024

_JAPANESE_RE = re.compile(r"[぀-ヿ㐀-鿿]")

DEFAULT_CONFIG: dict = {
    "min_japanese_chars": 30,
    "exclude": [],
    "lint_timeout_seconds": 120,
    "stop_max_blocks": 3,
    "max_findings_in_warning": 10,
    "blocking": [],
    "doctypes": [],
    "default_doctype": {"genre": None, "disabled_categories": [], "inspect": True},
}


# ---------------------------------------------------------------------------
# 設定
# ---------------------------------------------------------------------------


def _load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def plugin_root() -> Path:
    """プラグインのルートディレクトリ。環境変数を第一、ファイル位置を第二とする。"""
    env = os.environ.get(PLUGIN_ROOT_ENV)
    return Path(env) if env else DEFAULT_PLUGIN_ROOT


def load_config(hook_dir: Path, project_dir: Path | None) -> dict:
    """プラグイン同梱の設定に、利用側の上書き設定を浅いマージで重ねて返す。

    上書き設定(`.claude/doc-inspection.json`)は利用側プロジェクトの資産であり、
    プラグインの更新で消えない場所に置く。このファイルがあれば、中身が空でも JSON として
    読めなくても、このファイルだけを読む。無ければ旧名の `.claude/write-doc-inspection.json` を読む。
    2 つの値は混ぜない。
    """
    config = dict(DEFAULT_CONFIG)
    config.update(_load_json(hook_dir / "inspection.config.json"))
    if project_dir is not None:
        override = project_dir / OVERRIDE_REL
        # os.path.isfile は権限の不足などの OSError を False として返す(Path.is_file は版により送出する)。
        if not os.path.isfile(override):
            override = project_dir / LEGACY_OVERRIDE_REL
        config.update(_load_json(override))
    return config


def stop_max_blocks(config: dict) -> int:
    """Stop が完了を差し戻す回数の上限。Stop の判定と、警告・差し戻しの文に示す回数がこの値を使う。"""
    return int(config.get("stop_max_blocks", DEFAULT_CONFIG["stop_max_blocks"]))


def project_dir(payload: dict) -> Path | None:
    """hook の実行対象プロジェクトのルート。環境変数を第一、入力の cwd を第二とする。"""
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    cwd = payload.get("cwd")
    return Path(cwd) if isinstance(cwd, str) and cwd else None


# ---------------------------------------------------------------------------
# 検査対象の判定
# ---------------------------------------------------------------------------


def target_path(tool_input: dict, cwd: str | None) -> Path | None:
    """書き込み先のパス(絶対化済み)。取れなければ None。"""
    for key in PATH_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            path = Path(value)
            if not path.is_absolute() and cwd:
                path = Path(cwd) / path
            return path
    return None


def relative_to_project(path: Path, project: Path | None) -> str:
    """判定に使うプロジェクト相対パス(POSIX 形式)。外側のファイルは絶対パスのまま。"""
    if project is not None:
        try:
            return path.resolve().relative_to(project.resolve()).as_posix()
        except (OSError, ValueError):
            pass
    return path.as_posix()


def matches_any(rel: str, patterns: list) -> bool:
    return any(
        isinstance(pat, str) and fnmatch.fnmatch(rel, pat) for pat in patterns
    )


def japanese_char_count(text: str) -> int:
    return len(_JAPANESE_RE.findall(text))


def resolve_doctype(rel: str, config: dict) -> dict:
    """相対パスに最初に一致した文書種別を返す(一致しなければ default_doctype)。"""
    for doctype in config.get("doctypes", []):
        if isinstance(doctype, dict) and matches_any(rel, doctype.get("paths", [])):
            return doctype
    default = config.get("default_doctype")
    return default if isinstance(default, dict) else dict(DEFAULT_CONFIG["default_doctype"])


def should_inspect(path: Path, config: dict, project: Path | None) -> tuple[bool, dict]:
    """検査するかどうかと、適用する文書種別を返す。

    判定の順序: Markdown 拡張子 → 除外パターン → 文書種別の inspect フラグ →
    日本語文字数のしきい値。読めないファイル(未作成・バイナリ等)は検査しない。
    """
    no = (False, {})
    if path.suffix.lower() not in MARKDOWN_SUFFIXES:
        return no
    rel = relative_to_project(path, project)
    if matches_any(rel, config.get("exclude", [])):
        return no
    doctype = resolve_doctype(rel, config)
    if not doctype.get("inspect", True):
        return no
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return no
    if japanese_char_count(text) < int(config.get("min_japanese_chars", 30)):
        return no
    return True, doctype


# ---------------------------------------------------------------------------
# lint.py の実行
# ---------------------------------------------------------------------------


def lint_command() -> list[str] | None:
    """lint.py を実行するコマンド。環境変数の差し替えを優先し、無ければ uv run とする。"""
    override = os.environ.get(LINT_CMD_ENV)
    if override:
        try:
            return shlex.split(override)
        except ValueError:
            return None
    lint_py = plugin_root() / LINT_REL
    if not lint_py.is_file():
        return None
    return ["uv", "run", str(lint_py)]


def rules_path() -> Path:
    return plugin_root() / RULES_REL


def rules_hint() -> str:
    """警告の末尾に添える、規則の一覧の場所の案内。"""
    return f"規則は {rules_path()} にある(指針の括弧の「規則 <番号>」はこの一覧の番号)。"


class LintResult(NamedTuple):
    findings: list[dict]
    notice: str | None


def run_lint(path: Path, genre: str | None, config: dict) -> LintResult | None:
    """lint.py を `--json` で実行して検出と分担の通知を返す。実行できなければ None(検査を諦める)。

    notice は lint.py が見出しの多い文書に出す工程の指示であり、出さなければ None である。
    子には PYTHONIOENCODING=utf-8 を渡して UTF-8 の出力を求め、UTF-8 として読む。hook の環境の
    符号化(ASCII など)を受け継ぐと、子が日本語を含む JSON を書けずに失敗するためである。
    UTF-8 として読めない出力は検査を諦める側に倒す。標準エラーは読まずに捨てる。
    規則の一覧が読めないときも、警告の番号をたどれないので検査を諦める。
    """
    cmd = lint_command()
    if cmd is None or not rules_path().is_file():
        return None
    args = list(cmd) + [str(path), "--json"]
    if genre in GENRES:
        args += ["--genre", genre]
    try:
        proc = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            timeout=float(config.get("lint_timeout_seconds", 120)),
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if proc.returncode != 0:
        return None
    try:
        output = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    findings = output.get("findings")
    if not isinstance(findings, list):
        return None
    notice = output.get("notice")
    return LintResult(
        [f for f in findings if isinstance(f, dict)],
        notice if isinstance(notice, str) and notice else None,
    )


def filter_findings(findings: list[dict], doctype: dict) -> list[dict]:
    """文書種別で無効化されたカテゴリを取り除く。"""
    disabled = set(doctype.get("disabled_categories", []))
    return [f for f in findings if f.get("category") not in disabled]


def blocking_findings(findings: list[dict], config: dict) -> list[dict]:
    """重大カテゴリの宣言(config の blocking)に該当する検出だけを返す。"""
    rules = {}
    for rule in config.get("blocking", []):
        if isinstance(rule, dict) and isinstance(rule.get("category"), str):
            rules[rule["category"]] = SEVERITY_ORDER.get(rule.get("min_severity", "warn"), 1)
    matched = []
    for f in findings:
        threshold = rules.get(f.get("category"))
        if threshold is None:
            continue
        if SEVERITY_ORDER.get(f.get("severity", "info"), 0) >= threshold:
            matched.append(f)
    return matched


# ---------------------------------------------------------------------------
# 警告文の組み立て
# ---------------------------------------------------------------------------


def load_guides(hook_dir: Path) -> dict:
    guides = _load_json(hook_dir / "rewrite_guides.json")
    return guides if isinstance(guides, dict) else {}


# 検出の detail から語を取り出すパターン(lint.py の「NG/OK カタログの語ヒット: 「…」」形式)。
# 最初の「」は当たった形なので、活用形で当たった検出は「辞書形「…」」の語でカタログを引く。
_DETAIL_PHRASE_RE = re.compile(r"「(.+?)」")
_DETAIL_DICT_FORM_RE = re.compile(r"辞書形「(.+?)」")


class PhraseHint(NamedTuple):
    """NG/OK カタログの語ごとに警告の行へ添える OK 例と例外(note)。"""

    okays: list[str]
    note: str | None


def load_phrase_hints() -> dict[str, PhraseHint]:
    """NG/OK カタログから「語 → OK 例と例外」の対応を読む(読めなければ空)。"""
    catalog = _load_json(plugin_root() / PHRASE_CATALOG_REL)
    hints: dict[str, PhraseHint] = {}
    for entry in catalog.get("phrases", []):
        if not isinstance(entry, dict) or not isinstance(entry.get("ng"), str):
            continue
        ok, note = entry.get("ok"), entry.get("note")
        hints[entry["ng"]] = PhraseHint(
            [o for o in ok if isinstance(o, str)] if isinstance(ok, list) else [],
            note if isinstance(note, str) and note else None,
        )
    return hints


def _phrase_hint(f: dict, phrase_hints: dict[str, PhraseHint]) -> PhraseHint | None:
    """検出に対応する語の OK 例と例外を返す(語を特定できなければ None)。"""
    detail = str(f.get("detail", ""))
    m = _DETAIL_DICT_FORM_RE.search(detail) or _DETAIL_PHRASE_RE.search(detail)
    return phrase_hints.get(m.group(1)) if m else None


def sort_findings(findings: list[dict]) -> list[dict]:
    return sorted(
        findings,
        key=lambda f: (
            -SEVERITY_ORDER.get(f.get("severity", "info"), 0),
            f.get("line", 0),
        ),
    )


def _finding_line(f: dict, phrase_hints: dict[str, PhraseHint] | None = None) -> str:
    """検出 1 件の行。カタログの語なら OK 例と例外を「→ OK: a / b。例外: …」の形で添える。"""
    severity = f.get("severity", "info")
    excerpt = str(f.get("excerpt", "")).strip()
    line = f"- L{f.get('line', '?')} [{severity}] {f.get('category', '?')}: {excerpt}"
    hint = _phrase_hint(f, phrase_hints or {})
    if hint is not None:
        parts = [f"OK: {' / '.join(hint.okays)}"] if hint.okays else []
        if hint.note:
            parts.append(f"例外: {hint.note}")
        if parts:
            line += " → " + "。".join(parts)
    return line


def _guide_lines(categories: list[str], guides: dict) -> list[str]:
    lines = []
    for cat in categories:
        guide = guides.get(cat)
        if not isinstance(guide, dict):
            continue
        line = f"- {cat}: {guide.get('instruction', '')}"
        example = guide.get("example")
        if isinstance(example, dict) and example.get("before"):
            line += f" 例:「{example['before']}」→「{example['after']}」"
        lines.append(line)
    return lines


def format_warning(
    path: Path,
    findings: list[dict],
    config: dict,
    guides: dict,
    blocking: list[dict],
    phrase_hints: dict[str, PhraseHint] | None = None,
    notice: str | None = None,
) -> str:
    """PostToolUse でエージェントへ返す警告文。

    検出箇所を含む文をカテゴリ別の指針に従って直すか、直さない理由を台帳に残すよう求め
    (語の置換では済ませない。指針が残すとする文は残す)、カテゴリごとの指針を同梱する。
    機械検出に出ない不自然さの判定(LLM 判定)もここで指示する。
    notice(lint.py の分担の通知)があれば先頭の行の次に置く。検出が無ければ通知だけを返す。
    """
    lines = [f"doc 検査: {path} に {len(findings)} 件の検出。"]
    if notice is not None:
        lines += ["", f"分担: {notice}"]
    if not findings:
        return "\n".join([*lines, "", rules_hint()])
    if notice is not None:
        lines.append("")
    ordered = sort_findings(findings)
    limit = int(config.get("max_findings_in_warning", 10))
    shown = ordered[:limit]
    lines += [
        "検出箇所を含む文は、カテゴリ別の指針に従って直すか、直さない理由を台帳に残す(規則 901・916)。"
        "指摘された語だけを類語に置き換えて済ませず、OK 例が中身(誰が・何が・いくつ)を求めるときは文ごと組み替える。"
        "指針が残すとする文は残す。",
        "",
        "検出:",
    ]
    lines += [_finding_line(f, phrase_hints) for f in shown]
    if len(ordered) > limit:
        lines.append(f"- ほか {len(ordered) - limit} 件(全件は lint.py の再実行で確認する)")
    categories = list(dict.fromkeys(f.get("category", "") for f in shown))
    guide_lines = _guide_lines(categories, guides)
    if guide_lines:
        lines += ["", "書き直しの指針(カテゴリ別):"]
        lines += guide_lines
    lines += [
        "",
        "機械検出は表層しか見ない。書き直しの際は該当段落を読み直し、検出に出ない不自然さ"
        "(文脈のねじれ・冗長・常体と敬体の混在・意味の薄い強調)も自分で判定して直すこと。"
        + rules_hint(),
    ]
    if blocking:
        lines.append(
            f"このうち {len(blocking)} 件は重大カテゴリであり、残っていると完了時の検査が完了を差し戻す"
            f"(最大 {stop_max_blocks(config)} 回)。"
        )
    return "\n".join(lines)


def format_stop_reason(
    remaining: dict[str, list[dict]],
    max_blocks: int,
    guides: dict,
    phrase_hints: dict[str, PhraseHint] | None = None,
) -> str:
    """Stop でエージェントへ返すブロック理由。ファイルごとの重大検出を列挙する。

    max_blocks は Stop が判定に使った上限(stop_max_blocks)で、文に示す回数と判定の回数を同じ値にする。
    """
    lines = [
        "doc 検査: 重大カテゴリの検出が残っている。各箇所をカテゴリ別の指針に従って直す。"
        "字義どおりの用法など直さない箇所は、理由を台帳に「残す(理由)」で記録する(規則 916)。"
        f"この検査は台帳を読まないため、検出が残るあいだ、この差し戻しは最大 {max_blocks} 回まで繰り返される。"
        "記録した箇所は、差し戻されても書き直さない。",
        "",
    ]
    categories: list[str] = []
    for file, findings in remaining.items():
        lines.append(f"{file}:")
        lines += [_finding_line(f, phrase_hints) for f in sort_findings(findings)]
        for f in findings:
            cat = f.get("category", "")
            if cat not in categories:
                categories.append(cat)
    guide_lines = _guide_lines(categories, guides)
    if guide_lines:
        lines += ["", "書き直しの指針(カテゴリ別):"]
        lines += guide_lines
    lines += ["", rules_hint()]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# セッション状態(Stop での再検査対象)
# ---------------------------------------------------------------------------


def state_path(project: Path | None, session_id: str) -> Path:
    """セッションごとの状態ファイル。プロジェクトとセッション ID の組で分ける。

    置き場所は一時ディレクトリの中の利用者ごとのディレクトリ(`claude-doc-inspection-<uid>`)で、
    ディレクトリは 0o700、ファイルは 0o600 で作る。状態はシンボリックリンクをたどらずに読み書きする
    (共有の一時ディレクトリで、他人が置いたリンクの先を読んだり上書きしたりしない)。
    ディレクトリがリンクか他人の所有なら状態を使わない。読みは空の状態とみなし、書きは標準エラーへ
    1 行の警告を出して諦める。このとき書き込み時の警告は返すが、完了時の再検査は行わない。
    """
    digest = hashlib.sha1(str(project or "").encode("utf-8")).hexdigest()[:12]
    safe_session = re.sub(r"[^A-Za-z0-9_-]", "_", session_id or "unknown")
    state_dir = Path(tempfile.gettempdir()) / f"{STATE_DIR_NAME}-{os.getuid()}"
    return state_dir / f"{digest}-{safe_session}.json"


def _str_list(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _owned_dir(path: Path) -> bool:
    """path がリンクでない実際のディレクトリで、この利用者が所有するときだけ True。"""
    st = os.lstat(path)
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()


def load_state(path: Path) -> dict:
    """状態を読む。無い・リンク・読めない・壊れているときは空の状態を返す。"""
    state: object = {}
    try:
        if _owned_dir(path.parent):
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                data = f.read(STATE_LIMIT + 1)
            if len(data) <= STATE_LIMIT:
                state = json.loads(data.decode("utf-8"))
    except (OSError, ValueError):
        pass
    if not isinstance(state, dict):
        state = {}
    return {
        "files": _str_list(state.get("files")),
        "notified": _str_list(state.get("notified")),
        "stop_blocks": int(state.get("stop_blocks", 0) or 0),
    }


def save_state(path: Path, state: dict) -> None:
    """状態を ASCII の JSON で書く。書けなければ標準エラーへ error.type 付きの 1 行を出して諦める。"""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not _owned_dir(path.parent):
            _warn_state_unsaved("state_dir_not_owned")
            return
        data = (json.dumps(state, indent=2) + "\n").encode("ascii")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        _warn_state_unsaved(errno.errorcode.get(e.errno, type(e).__name__))


def _warn_state_unsaved(error_type: str) -> None:
    warn(f"doc 検査: 状態を保存できないため、完了時の再検査を行わない(error.type={error_type})")


def record_inspected(path: Path, project: Path | None, session_id: str, notify: bool) -> bool:
    """検査したファイルを記録する。notify なら分担の通知を出したことも同じ更新で記録する。

    この起動で通知を出すか(notify で、このファイルへ未通知だったか)を返す。
    状態を使えないとき(os.getuid・os.O_NOFOLLOW の無い Windows・状態のディレクトリが所有でない・
    保存の OSError)は、標準エラーへ error.type 付きの 1 行を出し、notify をそのまま返す。
    通知は書き込みのたびに出る。
    """
    try:
        state_file = state_path(project, session_id)
        state = load_state(state_file)
        abs_path = str(path.resolve())
        added = abs_path not in state["files"]
        if added:
            state["files"].append(abs_path)
        first_notice = notify and abs_path not in state["notified"]
        if first_notice:
            state["notified"].append(abs_path)
        if added or first_notice:
            save_state(state_file, state)
    except AttributeError as e:
        _warn_state_unsaved(type(e).__name__)
        return notify
    return first_notice


def read_payload(stdin: BinaryIO) -> dict | None:
    """UTF-8 のバイト列の JSON を dict で返す。読めないか dict でなければ None。"""
    try:
        payload = json.loads(stdin.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def emit(decision: dict) -> None:
    """hook の JSON 出力(decision: block / reason)を ASCII の JSON で書き出す。

    非 ASCII の文字は \\uXXXX で表すので、標準出力の符号化(PYTHONIOENCODING など)に依らず書ける。
    """
    json.dump(decision, sys.stdout)


def warn(message: str) -> None:
    """標準エラーへ 1 行を UTF-8 で書く。標準エラーの符号化に依らず日本語を書ける。"""
    sys.stderr.buffer.write((message + "\n").encode("utf-8", "backslashreplace"))
    sys.stderr.flush()
