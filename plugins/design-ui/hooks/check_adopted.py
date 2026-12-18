#!/usr/bin/env python3
"""流行のスキル(design-ui・tooling)を読んだ後の応答で、`採用した道具と根拠:` の報告が決まりから外れていれば知らせるStop hook。

スキルのfrontmatterの `hooks` に登録し、スキルを読んだ後のStopだけで動く。design-uiとtoolingの `hooks/` に同じ
バイト列の写しを置き(`tests/test_shared_hooks.py`)、引数で自分のスキルの名前(`design-ui:design-ui`・`tooling:tooling`)
を受け取る。両方のスキルを読んだセッションでは、同じ指摘を2回出さないよう、design-uiの写しは何もせずtoolingの写しに任せる。

検出する型(どれも知らせるだけで止めない。報告か・スキルが当てはまるかは形で決まらないため):
  道具の行の形      見出しの下の行が `- <道具>: <根拠>` の形でない、見出しの下に行が無い(design-ui・tooling 1.の4.)
  主流の行の形      根拠が「主流は」で始まる行が `主流は <道具>(<URL>)。<理由>` の形でない(tooling 2.の4.)
  根拠の種類        根拠がURL・作業のディレクトリから見えるパス・決まった語のどれでもない(1.の4.・2.の5.と6.)
  開いていないURL   根拠のURLが、セッション(サブエージェントを含む)の成功した調べる呼び出しの入力にも結果にも無い(1.の4.)
  既存に従った文    根拠がリポジトリのファイルの行があるのに `既存の道具と書き方に従った` が無い(2.の3.)
  宣言の無い根拠    根拠のファイルに、行の道具の名前(英字の語)が1つも無い(2.の3.)
  調べられない文    調べる呼び出しをしてすべて失敗したのに `主流を調べられなかったため、既存の道具と書き方に従った` が無い、
                    調べる呼び出しが成功したのにその文がある(2.の5.と6.)
  写していない行    このターンに届いたサブエージェントの報告の見出しか決まった文が応答に無い(1.の4.・devのstandards 2.)
  書いていない報告  このターンでスキルを読み、ファイルを書いたのに、応答に見出しもスキルの名前(対象外とした理由)も無い
                    (1.の4.・devのstandards 1.)
  足した依存        セッションの調べる呼び出しがすべて失敗したのに、このターンで依存を足すコマンドを実行したか
                    依存の宣言のファイルを書いた(2.の5.と6.)

ターンは、会話の記録(`transcript_path`)の最後の本人の発言(またはサブエージェントの報告の通知)より後である。
サブエージェントが実行中(`background_tasks` に実行中のsubagentがある)なら、統括の報告はまだ先なので、写していない行と
書いていない報告は検査しない。

入出力の契約:
  引数      自分のスキルの名前(`design-ui:design-ui`・`tooling:tooling`)。ほかの値なら何もしない
  標準入力  UTF-8のStopのJSON(`stop_hook_active`・`last_assistant_message`・`transcript_path`・`cwd`・
            `background_tasks` を読む)
  exit 0    検査を終えたとき(検出したときもしないときも)
  exit 1    hook自身の想定外の例外。標準エラーに例外の型名だけを1行書く(応答の本文は書かない)
  標準出力  検出したときだけ `{"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": <指示>}}` の
            JSONをASCIIで1つ書く。検出しないときは何も書かない
  標準エラー exit 1のときだけ書く

`stop_hook_active` がtrueなら検査しない(1ターンに1回にする。respondのStop hookと同じ)。環境変数
`DEV_SKILLS_BUILD_ITERATION` が `1` のときも検査しない。読めない入力・文字列でない応答・読めない会話の記録は、
読めた範囲だけで検査するか何もしない(fail-open)。
"""

from __future__ import annotations

import enum
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

BUILD_ITERATION = "DEV_SKILLS_BUILD_ITERATION"
DESIGN_UI = "design-ui:design-ui"
TOOLING = "tooling:tooling"
# Skillの呼び出しの名前と、本人が打つコマンドの名前(プラグインの名前を省いた形も受ける)
SKILL_NAMES = {DESIGN_UI: {"design-ui:design-ui", "design-ui"}, TOOLING: {"tooling:tooling", "tooling"}}
HEADER = "採用した道具と根拠:"
EXISTING = "既存の道具と書き方に従った"
OFFLINE = "主流を調べられなかったため、既存の道具と書き方に従った"
FIXED_PHRASES = (HEADER, OFFLINE, EXISTING)
FIXED_EVIDENCE = ("プラットフォームの標準の要素", "標準ライブラリ", "公式の道具")

ITEM = re.compile(r"[ \t]*[-*][ \t]+(.+)$")
NAMED_ITEM = re.compile(r"[ \t]*[-*][ \t]+(.+?)[ \t]*(?::[ \t]|：)[ \t]*(\S.*)$")
MAINSTREAM = re.compile(r"主流は[ \t]*\S[^(（]*[(（][ \t]*(https?://[^\s)）]+)[ \t]*[)）][ \t]*。[ \t]*\S")
URL = re.compile(r"https?://[^\s<>()\[\]`*「」、。（）]+")
URL_TRAIL = ".,;:/"
# 道具の名前の英字の語。1字の語と、行の形の語(「v2」)は名前にしない
NAME_WORD = re.compile(r"[A-Za-z@][A-Za-z0-9@._/+-]*[A-Za-z0-9]")
NAME_FILE_MAX = 1_000_000
# 成功を数える調べる呼び出し。MCPのWebと公式の文書の道具と、Webを読むBashのコマンドも数える。MCPは道具の名前の
# 最後の区切り(`mcp__<サーバー>__<道具>` の `<道具>`)で決め、メール・ファイル・予定を探す道具(`search_threads`)は数えない
LOOKUP_TOOLS = {"WebSearch", "WebFetch"}
MCP_LOOKUP = re.compile(r"(?i)fetch|browse|navigate|page|web|docs?(?![a-z])|documentation")
NETWORK_COMMAND = re.compile(r"\b(?:curl|wget)\b|\bgh\s+(?:api|search|repo\s+view|release\s+view)\b")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
# 依存を足すコマンド。後ろに選択肢でない引数(パッケージの名前)が続くものに限る(`npm install` だけの復元と、
# `pip install -r requirements.txt` のような宣言のファイルからの復元を数えない)。道具の全体へのインストール
# (`npm i -g`・`--global`)はリポジトリの依存でないので、GLOBALで外す
FILE_OPTION = r"(?:-[rce]|--requirement|--constraint|--editable)"
DEPENDENCY_COMMAND = re.compile(
    r"\b(?:(?:npm|pnpm|bun)\s+(?:install|i|add)|yarn\s+add|go\s+get|pip3?\s+install|uv\s+(?:add|pip\s+install)"
    r"|poetry\s+add|cargo\s+add|bundle\s+add|composer\s+require|dotnet\s+add(?:\s+\S+)?\s+package"
    r"|swift\s+package\s+add-dependency)"
    r"(?:\s+" + FILE_OPTION + r"(?:=|\s+)\S+|\s+(?!" + FILE_OPTION + r"(?![\w-]))-{1,2}[A-Za-z][\w-]*(?:=\S+)?)*"
    r"\s+(?![-./~])[^\s;&|<>]+"
)
GLOBAL = re.compile(r"\s(?:-g|--global)(?=\s|$)")
DEPENDENCY_FILES = re.compile(
    r"(?:^|/)(?:package\.json|go\.mod|pyproject\.toml|requirements[\w.-]*\.txt|Pipfile|Cargo\.toml|Gemfile|composer\.json"
    r"|Package\.swift|build\.gradle(?:\.kts)?|pom\.xml|[^/]+\.csproj)$"
)
SKILL_CONTENT = "Base directory for this skill:"
COMMAND_NAME = re.compile(r"<command-name>/?([\w:-]+)</command-name>")


class Kind(enum.Enum):
    FORM = "form"
    MAINSTREAM = "mainstream"
    EVIDENCE = "evidence"
    UNSOURCED = "unsourced"
    EXISTING = "existing"
    UNDECLARED = "undeclared"
    OFFLINE_MISSING = "offline_missing"
    OFFLINE_WRONG = "offline_wrong"
    TRANSFER = "transfer"
    ABSENT = "absent"
    DEPENDENCY = "dependency"


@dataclass(frozen=True)
class Finding:
    kind: Kind
    text: str = ""


HEAD = "design-ui・toolingの報告の検査: `採用した道具と根拠:` の報告がスキルの決まりから外れている。"
# {words} に当たった語を「」で囲んで差し込む
GUIDE: dict[Kind, str] = {
    Kind.FORM: "`採用した道具と根拠:` の下の行({words})が `- <道具>: <根拠>` の形でない。採用した道具と書き方ごとに、この形の行を1行ずつ書く。",
    Kind.MAINSTREAM: "主流を書いた行({words})が `- <標準ライブラリ>: 主流は <道具>(<根拠の資料の URL>)。<採用しなかった理由>` の形でない。",
    Kind.EVIDENCE: "根拠({words})が、URL・作業のディレクトリから見えるファイルのパス・決まった語(`プラットフォームの標準の要素`・`標準ライブラリ`・`公式の道具`)のどれでもない。",
    Kind.UNSOURCED: "根拠のURL({words})が、このセッションで開いた資料(WebSearch・WebFetchなどの成功した呼び出し)に無い。記憶にあるURLを根拠に書かない。開いた資料のURLを書く。",
    Kind.EXISTING: "リポジトリのファイルを根拠にした行({words})があるのに `既存の道具と書き方に従った` の文が無い。既存の道具と書き方に従ったときは、この文を訳さず書く。",
    Kind.UNDECLARED: "根拠のファイルに道具の名前が無い({words})。その道具を宣言か定義しているファイルのパスを書く。",
    Kind.OFFLINE_MISSING: "調べる呼び出しがすべて失敗したのに `主流を調べられなかったため、既存の道具と書き方に従った` の文が無い。この文を訳さず書く。",
    Kind.OFFLINE_WRONG: "調べる呼び出しが成功しているのに `主流を調べられなかったため、既存の道具と書き方に従った` の文がある。調べて決めた道具は、開いた資料のURLを根拠に書く。",
    Kind.TRANSFER: "サブエージェントの報告にある {words} が、この応答に無い。統括は、サブエージェントが書いた行と文を本人への報告に写す。",
    Kind.ABSENT: "{words} を読んでファイルを書いたのに、応答に `採用した道具と根拠:` の行も、そのスキルを対象外とした理由も無い。道具か書き方を決めたなら行を書き、決めていなければスキルの名前と対象外とした理由を1文で書く。",
    Kind.DEPENDENCY: "主流を調べる呼び出しが1つも成功しなかった後に、依存を足した({words})。主流を調べられないときは、手元のキャッシュにあっても依存を新しく足さない。足した依存を外すか、主流を調べて根拠を書く。",
}
TAIL = (
    "前の応答の本文は繰り返さず、直した行と文だけを返す。ほかのhookも直しを求めていれば、それにも従う。"
    "当たった行が報告でない(スキルの説明・前の報告の引用)など直す点が無ければ、何も書かずに終える。"
)
WORDS_MAX = 3
WORD_MAX = 60


def read_payload() -> dict | None:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def read_jsonl(path: Path) -> list[dict]:
    """JSONLの行のうちdictとして読める行。読めないファイルは空。"""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    entries = []
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def content_of(entry: dict) -> str | list:
    message = entry.get("message")
    return message.get("content", "") if isinstance(message, dict) else ""


def text_of(content: object) -> str:
    """tool_resultとメッセージの中身を文字列にする。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(text_of(c.get("text", c.get("content", ""))) if isinstance(c, dict) else str(c) for c in content)
    return ""


def is_turn_start(entry: dict) -> bool:
    """本人の発言・コマンド・サブエージェントの報告の通知か。tool_resultとスキルの本文とシステムの注記は含めない。"""
    if entry.get("type") != "user" or entry.get("isSidechain"):
        return False
    content = content_of(entry)
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
        return False
    origin = entry.get("origin")
    if entry.get("isMeta") and not (isinstance(origin, dict) and origin.get("handback")):
        return False
    return not text_of(content).lstrip().startswith(SKILL_CONTENT)


def tool_uses(entries: list[dict]) -> list[dict]:
    return [
        c
        for e in entries
        if e.get("type") == "assistant"
        for c in (content_of(e) if isinstance(content_of(e), list) else [])
        if isinstance(c, dict) and c.get("type") == "tool_use"
    ]


def tool_results(entries: list[dict]) -> dict[str, dict]:
    return {
        c.get("tool_use_id"): c
        for e in entries
        if e.get("type") == "user"
        for c in (content_of(e) if isinstance(content_of(e), list) else [])
        if isinstance(c, dict) and c.get("type") == "tool_result"
    }


def skills_read(entries: list[dict]) -> set[str]:
    """Skillの呼び出しと本人のコマンドで読んだ流行のスキルの名前(`design-ui:design-ui` の形)。"""
    names = {str(u.get("input", {}).get("skill", "")) for u in tool_uses(entries) if u.get("name") == "Skill"}
    names |= {
        m.group(1)
        for e in entries
        if e.get("type") == "user"
        for m in COMMAND_NAME.finditer(text_of(content_of(e)))
    }
    return {skill for skill, aliases in SKILL_NAMES.items() if names & aliases}


@dataclass
class Session:
    """会話の記録から読んだ、検査に要る事実。"""

    turn: list[dict]
    lookups_tried: int = 0
    lookups_ok: int = 0
    seen: str = ""


def is_lookup(use: dict) -> bool:
    name = str(use.get("name", ""))
    if name in LOOKUP_TOOLS:
        return True
    if name.startswith("mcp__"):
        return bool(MCP_LOOKUP.search(name.rsplit("__", 1)[-1]))
    return name == "Bash" and bool(NETWORK_COMMAND.search(str(use.get("input", {}).get("command", ""))))


def lookups(paths: list[Path]) -> tuple[int, int, str]:
    """(調べる呼び出しの数, 成功した数, 成功した呼び出しの入力と結果を連ねた小文字の文字列)。"""
    tried = ok = 0
    seen: list[str] = []
    for path in paths:
        entries = read_jsonl(path)
        results = tool_results(entries)
        for use in tool_uses(entries):
            if not is_lookup(use):
                continue
            tried += 1
            result = results.get(use.get("id"))
            if result is None or result.get("is_error"):
                continue
            ok += 1
            seen.append(json.dumps(use.get("input", {}), ensure_ascii=False))
            seen.append(text_of(result.get("content", "")))
    return tried, ok, "\n".join(seen).lower()


def transcripts(transcript: Path) -> list[Path]:
    """親の会話の記録と、同じセッションのサブエージェントの記録。"""
    return [transcript, *sorted(transcript.with_suffix("").glob("subagents/*.jsonl"))]


def current_turn(entries: list[dict]) -> list[dict]:
    start = next((i for i in range(len(entries) - 1, -1, -1) if is_turn_start(entries[i])), -1)
    return entries[start:] if start >= 0 else entries


def evidence_items(message: str) -> list[str] | None:
    """見出しの行の下の箇条の行。見出しが無ければNone。箇条の前の空行とフェンスの行は飛ばす。"""
    lines = message.splitlines()
    start = next((i for i, line in enumerate(lines) if HEADER in line), None)
    if start is None:
        return None
    items: list[str] = []
    for line in lines[start + 1:]:
        if ITEM.match(line):
            items.append(line.strip())
        elif items or (line.strip() and not line.strip().startswith(("```", "~~~"))):
            break
    return items


def evidence_path(evidence: str, cwd: Path) -> Path | None:
    """根拠の先頭の語をパスとして読み、作業のディレクトリから見えるならそのパスを返す。"""
    word = evidence.split()[0].strip("`*_\"'").rstrip("、。,;)）")
    word = re.sub(r":[0-9]+(?:[-:][0-9]+)?$", "", word)
    if not word:
        return None
    path = Path(word).expanduser()
    path = path if path.is_absolute() else cwd / path
    try:
        return path if path.exists() else None
    except OSError:
        return None


def names_in(name: str, path: Path) -> bool | None:
    """道具の名前の英字の語のどれかがファイルにあるか。英字の語が無い名前とディレクトリはNone。"""
    words = [w.lower() for w in NAME_WORD.findall(name) if len(w) >= 2]
    if not words or not path.is_file():
        return None
    try:
        with path.open("rb") as f:
            text = f.read(NAME_FILE_MAX).decode("utf-8", errors="replace").lower()
    except OSError:
        return None
    return any(w in text for w in words)


def report_findings(message: str, items: list[str], cwd: Path, session: Session, own: str) -> list[Finding]:
    """見出しの下の行を検査する。主流の行の形(tooling 2.の4.)はtoolingの写しだけが見る。"""
    found: list[Finding] = []
    if not items:
        found.append(Finding(Kind.FORM, HEADER))
    urls: list[str] = []
    path_lines: list[str] = []
    for item in items:
        m = NAMED_ITEM.match(item)
        if not m:
            found.append(Finding(Kind.FORM, item))
            continue
        name, evidence = m.group(1), m.group(2).strip()
        bare = evidence.strip("`*_")
        if bare.startswith("主流は"):
            mainstream = MAINSTREAM.search(bare)
            if mainstream:
                urls.append(mainstream.group(1))
            elif own == TOOLING:
                found.append(Finding(Kind.MAINSTREAM, item))
            else:
                urls += URL.findall(bare)
            continue
        if URL.match(bare):
            urls += URL.findall(bare)
            continue
        if bare.startswith(FIXED_EVIDENCE):
            continue
        path = evidence_path(bare, cwd)
        if path is None:
            found.append(Finding(Kind.EVIDENCE, evidence))
            continue
        path_lines.append(item)
        if names_in(name, path) is False:
            found.append(Finding(Kind.UNDECLARED, item))
    unsourced = [u for u in urls if u.rstrip(URL_TRAIL).lower() not in session.seen]
    found += [Finding(Kind.UNSOURCED, u) for u in unsourced]
    if path_lines and EXISTING not in message:
        found.append(Finding(Kind.EXISTING, path_lines[0]))
    if session.lookups_tried and not session.lookups_ok and OFFLINE not in message:
        found.append(Finding(Kind.OFFLINE_MISSING))
    if session.lookups_ok and OFFLINE in message:
        found.append(Finding(Kind.OFFLINE_WRONG))
    return found


def incoming_reports(turn: list[dict]) -> str:
    """このターンに届いたサブエージェントの報告(Agentの結果・報告の通知)を連ねた文字列。"""
    agents = {u.get("id") for u in tool_uses(turn) if u.get("name") in ("Agent", "Task")}
    parts = [text_of(r.get("content", "")) for i, r in tool_results(turn).items() if i in agents]
    for e in turn:
        if e.get("type") != "user":
            continue
        origin = e.get("origin")
        text = text_of(content_of(e))
        if (isinstance(origin, dict) and origin.get("handback")) or "<task-notification>" in text:
            parts.append(text)
    return "\n".join(parts)


def subagents_running(payload: dict) -> bool:
    tasks = payload.get("background_tasks")
    return isinstance(tasks, list) and any(
        isinstance(t, dict) and t.get("type") == "subagent" and t.get("status") == "running" for t in tasks
    )


def added_dependencies(turn: list[dict]) -> list[str]:
    added = []
    for use in tool_uses(turn):
        tool_input = use.get("input", {}) if isinstance(use.get("input"), dict) else {}
        if use.get("name") == "Bash":
            command = str(tool_input.get("command", ""))
            added += [m.group(0) for m in DEPENDENCY_COMMAND.finditer(command) if not GLOBAL.search(m.group(0))]
        elif use.get("name") in WRITE_TOOLS:
            path = str(tool_input.get("file_path", tool_input.get("notebook_path", "")))
            if DEPENDENCY_FILES.search(path):
                added.append(Path(path).name)
    return added


def findings(payload: dict, own: str) -> list[Finding]:
    message = payload.get("last_assistant_message")
    if not isinstance(message, str):
        return []
    transcript_path = payload.get("transcript_path")
    transcript = Path(transcript_path) if isinstance(transcript_path, str) and transcript_path else None
    entries = read_jsonl(transcript) if transcript else []
    if own == DESIGN_UI and TOOLING in skills_read(entries):
        return []
    cwd_value = payload.get("cwd")
    cwd = Path(cwd_value) if isinstance(cwd_value, str) and cwd_value else Path.cwd()
    session = Session(turn=current_turn(entries))
    items = evidence_items(message)
    dependencies = added_dependencies(session.turn)
    if transcript and (items is not None or dependencies):
        session.lookups_tried, session.lookups_ok, session.seen = lookups(transcripts(transcript))

    found: list[Finding] = []
    if items is not None:
        found += report_findings(message, items, cwd, session, own)
    if not subagents_running(payload):
        incoming = incoming_reports(session.turn)
        found += [Finding(Kind.TRANSFER, p) for p in FIXED_PHRASES if p in incoming and p not in message]
        wrote = any(u.get("name") in WRITE_TOOLS for u in tool_uses(session.turn))
        if items is None and wrote:
            for skill in sorted(skills_read(session.turn)):
                if skill.split(":")[0] not in message:
                    found.append(Finding(Kind.ABSENT, skill))
    # 調べる呼び出しをしてすべて失敗したとき(2.の5.と6.)だけ見る。調べずに既存や本人の名指しに従う作業は数えない
    if dependencies and session.lookups_tried and not session.lookups_ok:
        found += [Finding(Kind.DEPENDENCY, d) for d in dependencies]
    # 見出しと決まった文は短い語のほうに含まれるので、長い語を写していなければ短い語の指摘は省く
    if any(f.kind is Kind.TRANSFER and f.text == OFFLINE for f in found):
        found = [f for f in found if not (f.kind is Kind.TRANSFER and f.text == EXISTING)]
    return found


def shown(text: str) -> str:
    return text if len(text) <= WORD_MAX else text[:WORD_MAX] + "…"


def feedback(found: list[Finding]) -> str:
    parts = [HEAD]
    for kind, guide in GUIDE.items():
        words = list(dict.fromkeys(shown(f.text) for f in found if f.kind is kind))[:WORDS_MAX]
        if any(f.kind is kind for f in found):
            parts.append(guide.format(words="・".join(f"「{w}」" for w in words if w)))
    parts.append(TAIL)
    return "".join(parts)


def main(argv: list[str]) -> int:
    own = argv[1] if len(argv) > 1 else ""
    if own not in SKILL_NAMES:
        return 0
    payload = read_payload()
    if payload is None or payload.get("stop_hook_active") or os.environ.get(BUILD_ITERATION) == "1":
        return 0
    found = findings(payload, own)
    if found:
        json.dump({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": feedback(found)}}, sys.stdout)
    return 0


if __name__ == "__main__":
    try:
        code = main(sys.argv)
    except Exception as e:  # noqa: BLE001  hook自身の不具合で応答に続きを付けない(fail-open)。本文は書かない
        print(f"check_adopted: 内部エラー {type(e).__name__}", file=sys.stderr)
        code = 1
    sys.exit(code)
