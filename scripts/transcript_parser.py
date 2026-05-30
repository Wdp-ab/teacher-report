"""
transcript_parser.py — Locate the Claude Code session transcript for a given
project cwd and extract user/assistant turns plus tool-use events.

Public entry: parse_transcript(cwd: str) -> dict
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


def _hash_cwd(cwd: str) -> str:
    """Mirror Claude Code's project-folder naming.

    Each non-alphanumeric path char (`:`, `\\`, `/`) becomes a single `-`.
    Example: `E:\\project\\skills` -> `E--project-skills` (because `:` and the
    following `\\` each contribute one hyphen).
    """
    return cwd.replace(":", "-").replace("\\", "-").replace("/", "-")


def _candidate_project_dirs(cwd: str) -> list[Path]:
    """Find plausible project dirs. Returns possibly-empty list, ordered by
    preference (exact hash first, then any dir whose any contained jsonl has
    a matching cwd field)."""
    base = Path.home() / ".claude" / "projects"
    if not base.is_dir():
        return []

    expected = _hash_cwd(cwd)
    exact = base / expected
    out: list[Path] = []
    if exact.is_dir():
        out.append(exact)

    # Fallback: scan all project dirs and find any whose latest jsonl has a
    # matching cwd field. This covers Claude Code naming-rule changes.
    norm_target = os.path.normcase(os.path.normpath(cwd))
    for child in base.iterdir():
        if not child.is_dir() or child in out:
            continue
        for jsonl in child.glob("*.jsonl"):
            try:
                with jsonl.open("r", encoding="utf-8") as f:
                    first = f.readline()
                if not first.strip():
                    continue
                obj = json.loads(first)
                cand = obj.get("cwd")
                if cand and os.path.normcase(os.path.normpath(cand)) == norm_target:
                    out.append(child)
                    break
            except (OSError, json.JSONDecodeError):
                continue
    return out


def _pick_latest_jsonl(project_dir: Path, cwd: str) -> Path | None:
    """Return the most recently modified jsonl whose cwd field matches."""
    norm_target = os.path.normcase(os.path.normpath(cwd))
    candidates: list[tuple[float, Path]] = []
    for jsonl in project_dir.glob("*.jsonl"):
        try:
            mtime = jsonl.stat().st_mtime
            with jsonl.open("r", encoding="utf-8") as f:
                first = f.readline()
            if not first.strip():
                continue
            obj = json.loads(first)
            cand = obj.get("cwd")
            if cand and os.path.normcase(os.path.normpath(cand)) == norm_target:
                candidates.append((mtime, jsonl))
        except (OSError, json.JSONDecodeError):
            continue
    if not candidates:
        # No cwd-matching file; fall back to plain newest jsonl in the dir.
        plain = sorted(
            project_dir.glob("*.jsonl"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return plain[0] if plain else None
    candidates.sort(reverse=True)
    return candidates[0][1]


def _is_real_user_message(content: Any) -> bool:
    """Distinguish a genuine user-typed prompt from a tool_result wrapper.

    In Claude Code transcripts, real user messages have a string `content`,
    while tool results come back as a list of dicts whose only `type` is
    `tool_result`. We treat anything containing only tool_result blocks (or
    no text-bearing blocks) as not a real prompt.
    """
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                if str(block.get("text", "")).strip():
                    return True
        return False
    return False


_INJECTION_PATTERNS = [
    re.compile(r"<system-reminder>[\s\S]*?</system-reminder>", re.IGNORECASE),
    re.compile(r"<command-name>[\s\S]*?</command-name>", re.IGNORECASE),
    re.compile(r"<command-message>[\s\S]*?</command-message>", re.IGNORECASE),
    re.compile(r"<command-args>[\s\S]*?</command-args>", re.IGNORECASE),
    re.compile(r"<local-command-stdout>[\s\S]*?</local-command-stdout>", re.IGNORECASE),
    re.compile(r"<user-prompt-submit-hook>[\s\S]*?</user-prompt-submit-hook>", re.IGNORECASE),
]


def _strip_injections(text: str) -> str:
    for pat in _INJECTION_PATTERNS:
        text = pat.sub("", text)
    return text.strip()


def _content_to_text(content: Any) -> str:
    """Flatten Claude Code message content (string or list of blocks) to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                parts.append(str(block.get("text", "")))
            elif btype == "tool_use":
                # represented compactly; full record is in tool_uses[]
                parts.append(f"[tool_use:{block.get('name', '?')}]")
            elif btype == "tool_result":
                inner = block.get("content")
                if isinstance(inner, str):
                    parts.append(inner)
                elif isinstance(inner, list):
                    parts.append(_content_to_text(inner))
            elif btype == "thinking":
                # skip — not user-visible
                pass
        return "\n".join(p for p in parts if p)
    return ""


def _extract_tool_uses(content: Any) -> list[dict]:
    if not isinstance(content, list):
        return []
    out = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            out.append(
                {
                    "name": block.get("name"),
                    "input": block.get("input", {}),
                    "id": block.get("id"),
                }
            )
    return out


def parse_transcript(cwd: str) -> dict:
    """Read the latest matching transcript and return a structured summary.

    Returns dict with keys:
      - jsonl_path: str | None
      - turns: list[dict]  (each: role, ts, text, tool_uses)
      - meta: dict (start_ts, end_ts, turn_count, user_count, assistant_count)
      - error: str | None
    """
    result: dict[str, Any] = {
        "jsonl_path": None,
        "turns": [],
        "meta": {},
        "error": None,
    }

    project_dirs = _candidate_project_dirs(cwd)
    if not project_dirs:
        result["error"] = (
            f"No project transcript dir found for cwd={cwd!r} under "
            f"~/.claude/projects/"
        )
        return result

    jsonl: Path | None = None
    for pd in project_dirs:
        jsonl = _pick_latest_jsonl(pd, cwd)
        if jsonl:
            break
    if not jsonl:
        result["error"] = f"No .jsonl files in {project_dirs[0]}"
        return result
    result["jsonl_path"] = str(jsonl)

    turns: list[dict] = []
    with jsonl.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = obj.get("type")
            if t not in ("user", "assistant"):
                continue
            msg = obj.get("message") or {}
            role = msg.get("role") or t
            content = msg.get("content")

            if t == "user" and not _is_real_user_message(content):
                continue

            text = _content_to_text(content)
            if t == "user":
                text = _strip_injections(text)
                if not text:
                    continue
            turns.append(
                {
                    "role": role,
                    "ts": obj.get("timestamp"),
                    "text": text,
                    "tool_uses": _extract_tool_uses(content) if t == "assistant" else [],
                    "uuid": obj.get("uuid"),
                    "parent": obj.get("parentUuid"),
                }
            )

    user_count = sum(1 for x in turns if x["role"] == "user")
    asst_count = sum(1 for x in turns if x["role"] == "assistant")
    result["turns"] = turns
    result["meta"] = {
        "start_ts": turns[0]["ts"] if turns else None,
        "end_ts": turns[-1]["ts"] if turns else None,
        "turn_count": len(turns),
        "user_count": user_count,
        "assistant_count": asst_count,
    }
    return result


if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    out = parse_transcript(target)
    print(json.dumps(out["meta"], indent=2, ensure_ascii=False))
    print("jsonl:", out["jsonl_path"])
    print("error:", out["error"])
