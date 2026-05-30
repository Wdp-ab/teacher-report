"""
report_writer.py — Render the analyzed transcript into a teacher-facing
markdown report and write it under ~/.teacher-reports/<student>/<project>/.

Public entry: write_report(parsed, analysis, cwd, student) -> Path
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
_TEMPLATE_PATH = _HERE.parent / "references" / "report_template.md"


def _safe_segment(name: str) -> str:
    """Sanitize a path segment so it's safe to use as a directory name."""
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(". _")
    return cleaned or "default"


def _project_name(cwd: str) -> str:
    p = Path(cwd).resolve()
    return _safe_segment(p.name or p.anchor.replace(":", "").replace("\\", ""))


def _truncate(text: str, n: int) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= n else text[: n - 1] + "…"


def _format_distribution(dist: list[tuple[str, int]]) -> str:
    if not dist:
        return "_无数据_"
    total = sum(c for _, c in dist) or 1
    lines = []
    for label, count in dist:
        pct = round(100 * count / total)
        bar = "█" * max(1, round(count * 20 / total))
        lines.append(f"- **{label}**：{count} 次（{pct}%） {bar}")
    return "\n".join(lines)


def _format_prompt_list(tagged: list[dict]) -> str:
    if not tagged:
        return "_无 user 消息_"
    lines = []
    for i, t in enumerate(tagged, 1):
        ts = t.get("ts") or "?"
        tag = t.get("tag") or "?"
        lines.append(f"{i}. `{ts}` **[{tag}]** {_truncate(t['text'], 200)}")
    return "\n".join(lines)


def _format_stuck(stuck: list[dict]) -> str:
    if not stuck:
        return "_未检测到明显卡点循环。_"
    lines = []
    for s in stuck:
        if s["kind"] == "repeat_error":
            lines.append(
                f"- **重复报错**：连续 {s['count']} 轮出现相同错误签名"
                f"（关键词片段：『{_truncate(s['signature'], 80)}』），"
                f"起始 `{s['start_ts']}`"
            )
        elif s["kind"] == "near_duplicate_prompts":
            lines.append(
                f"- **相似 prompt 重试**：连续 {s['count']} 轮 user 消息高度相似，"
                f"起始 `{s['start_ts']}`"
            )
    return "\n".join(lines)


def _format_timeline(timeline: list[dict]) -> str:
    if not timeline:
        return "_数据不足。_"
    lines = []
    for t in timeline:
        if not t["top_terms"]:
            terms = "_未识别到明显技术术语_"
        else:
            terms = "、".join(f"`{w}`×{c}" for w, c in t["top_terms"])
        lines.append(f"- **{t['phase']}**（{t['turn_count']} 轮）：{terms}")
    return "\n".join(lines)


def _format_suggestions(s: list[str]) -> str:
    if not s:
        return "_无建议。_"
    return "\n".join(f"{i}. {x}" for i, x in enumerate(s, 1))


def _format_suspect(items: list[dict]) -> str:
    if not items:
        return "_未发现可疑代码模式。_"
    lines = []
    for it in items:
        lines.append(
            f"- `{it['ts']}` **[{it['kind']}]**\n  ```\n  {_truncate(it['snippet'], 240)}\n  ```"
        )
    return "\n".join(lines)


def _format_scope_creep(items: list[dict]) -> str:
    if not items:
        return "_未发现明显的范围越界。_"
    lines = []
    for it in items:
        lines.append(
            f"- `{it['ts']}`\n  - 学生原本只问：{_truncate(it['user_ask'], 120)}\n"
            f"  - Claude 扩展为：{_truncate(it['assistant_preview'], 200)}"
        )
    return "\n".join(lines)


def _format_accepted(items: list[dict]) -> str:
    if not items:
        return "_未发现明显的『沉默接受』模式。_"
    lines = []
    for it in items:
        lines.append(
            f"- `{it['ts']}` Claude 给出大段代码后学生直接接受。"
            f"\n  片段：{_truncate(it['preview'], 200)}"
        )
    return "\n".join(lines)


def write_report(parsed: dict, analysis: dict, cwd: str, student: str) -> Path:
    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    meta = parsed.get("meta", {}) or {}

    filled = template.format(
        student=_safe_segment(student),
        project_path=cwd,
        start_ts=meta.get("start_ts") or "?",
        end_ts=meta.get("end_ts") or "?",
        turn_count=meta.get("turn_count", 0),
        user_count=meta.get("user_count", 0),
        assistant_count=meta.get("assistant_count", 0),
        jsonl_path=parsed.get("jsonl_path") or "?",
        distribution_block=_format_distribution(analysis.get("distribution", [])),
        prompt_list_block=_format_prompt_list(analysis.get("tagged_prompts", [])),
        stuck_block=_format_stuck(analysis.get("stuck_loops", [])),
        timeline_block=_format_timeline(analysis.get("concept_timeline", [])),
        suggestions_block=_format_suggestions(analysis.get("suggestions", [])),
        suspect_block=_format_suspect(analysis.get("audit", {}).get("suspect_code", [])),
        scope_creep_block=_format_scope_creep(analysis.get("audit", {}).get("scope_creep", [])),
        accepted_silently_block=_format_accepted(analysis.get("audit", {}).get("accepted_silently", [])),
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )

    out_dir = Path.home() / ".teacher-reports" / _safe_segment(student) / _project_name(cwd)
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = datetime.now().strftime("%Y%m%d-%H%M") + ".md"
    out_path = out_dir / fname
    out_path.write_text(filled, encoding="utf-8")
    return out_path


if __name__ == "__main__":
    import sys
    from transcript_parser import parse_transcript
    from analyzer import analyze

    target = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    student = sys.argv[2] if len(sys.argv) > 2 else "default"
    parsed = parse_transcript(target)
    if parsed["error"]:
        print("parse error:", parsed["error"]); sys.exit(1)
    out = write_report(parsed, analyze(parsed), target, student)
    print(out)
