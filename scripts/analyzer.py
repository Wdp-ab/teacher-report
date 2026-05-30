"""
analyzer.py — Heuristic analysis of a parsed transcript.

Public entry: analyze(parsed: dict) -> dict

Returns analysis sections used by report_writer.py to fill the template.
No external LLM calls — rules are local and deterministic.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

# --- 1. user message tagging ---------------------------------------------

_TAG_RULES: list[tuple[str, re.Pattern]] = [
    ("paste_error", re.compile(
        r"(Traceback|Error:|Exception|at\s+\w+\(.*\)|undefined\s+is\s+not|"
        r"SyntaxError|TypeError|NameError|ModuleNotFoundError|"
        r"line\s+\d+|stack\s+trace|cannot\s+find|failed\s+to\s+\w+|报错|异常)",
        re.IGNORECASE,
    )),
    ("ask_why", re.compile(
        r"(为什么|为啥|怎么会|why\b|how\s+come|是不是因为|原理是)",
        re.IGNORECASE,
    )),
    ("change_requirement", re.compile(
        r"(算了|改成|换成|换一种|不要这样|重新|那现在|改个思路|reset)",
        re.IGNORECASE,
    )),
    ("retry_prompt", re.compile(
        r"(再试|不对|不是这个|不太对|不行|这样不行|还是不行)",
        re.IGNORECASE,
    )),
    ("approval", re.compile(
        r"^\s*(好|可以|ok\b|okay|继续|嗯|行|👍|approved?|continue|go ahead|"
        r"yes\b|sure)[\s\.,!。！]*$",
        re.IGNORECASE,
    )),
    ("ask_howto", re.compile(
        r"(怎么|如何|怎样|how\s+(do|to|can))",
        re.IGNORECASE,
    )),
]

_TAG_LABEL = {
    "paste_error": "复制粘贴报错",
    "ask_why": "追问 why",
    "change_requirement": "换需求/重启",
    "retry_prompt": "微调 prompt 重试",
    "approval": "直接接受",
    "ask_howto": "问 how-to",
    "other": "其他",
}


def _tag_user(text: str) -> str:
    for tag, pat in _TAG_RULES:
        if pat.search(text):
            return tag
    return "other"


# --- 2. stuck-loop detection ---------------------------------------------

_ERROR_KEYWORDS = re.compile(
    r"(Error|Exception|Traceback|undefined|cannot|failed|报错|异常|null)",
    re.IGNORECASE,
)


def _extract_error_signature(text: str) -> str | None:
    """Pull a short stable signature from any error-like fragment."""
    m = _ERROR_KEYWORDS.search(text)
    if not m:
        return None
    start = max(0, m.start() - 20)
    end = min(len(text), m.end() + 60)
    sig = re.sub(r"\s+", " ", text[start:end]).strip().lower()
    sig = re.sub(r"[\d:/\\]+", "", sig)
    return sig[:80]


def _jaccard(a: str, b: str) -> float:
    sa = set(re.findall(r"\w+", a.lower()))
    sb = set(re.findall(r"\w+", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _detect_stuck_loops(turns: list[dict]) -> list[dict]:
    """Find spans where the user posts the same error signature ≥3 times in a
    row, OR where consecutive user prompts are >0.6 Jaccard-similar ≥3 times."""
    user_turns = [(i, t) for i, t in enumerate(turns) if t["role"] == "user"]
    out: list[dict] = []

    # error-signature streaks
    streak_sig = None
    streak_start = -1
    streak_len = 0
    for idx, t in user_turns:
        sig = _extract_error_signature(t["text"])
        if sig and sig == streak_sig:
            streak_len += 1
        else:
            if streak_sig and streak_len >= 3:
                out.append({
                    "kind": "repeat_error",
                    "signature": streak_sig,
                    "count": streak_len,
                    "start_ts": turns[streak_start]["ts"],
                })
            streak_sig = sig
            streak_start = idx
            streak_len = 1 if sig else 0
    if streak_sig and streak_len >= 3:
        out.append({
            "kind": "repeat_error",
            "signature": streak_sig,
            "count": streak_len,
            "start_ts": turns[streak_start]["ts"],
        })

    # near-duplicate prompt streaks
    sim_streak = 0
    sim_start = -1
    for k in range(1, len(user_turns)):
        prev_idx, prev = user_turns[k - 1]
        cur_idx, cur = user_turns[k]
        sim = _jaccard(prev["text"], cur["text"])
        if sim > 0.6 and len(cur["text"]) > 8:
            if sim_streak == 0:
                sim_start = prev_idx
            sim_streak += 1
        else:
            if sim_streak >= 2:
                out.append({
                    "kind": "near_duplicate_prompts",
                    "count": sim_streak + 1,
                    "start_ts": turns[sim_start]["ts"],
                })
            sim_streak = 0
    if sim_streak >= 2:
        out.append({
            "kind": "near_duplicate_prompts",
            "count": sim_streak + 1,
            "start_ts": turns[sim_start]["ts"],
        })

    return out


# --- 3. concept progression ----------------------------------------------

_TECH_TERM = re.compile(
    r"\b("
    r"function|class|method|module|package|import|async|await|promise|"
    r"closure|recursion|generator|decorator|inheritance|polymorphism|"
    r"interface|abstract|generic|cache|index|schema|migration|orm|"
    r"middleware|hook|callback|event\s+loop|thread|coroutine|"
    r"dependency\s+injection|mock|stub|fixture|coverage|"
    r"refactor|abstraction|pattern|architecture|"
    r"lambda|map|filter|reduce|comprehension|"
    r"git|branch|commit|rebase|merge|conflict|"
    r"dom|component|state|prop|hook|reducer|context"
    r")\b",
    re.IGNORECASE,
)


def _concept_timeline(turns: list[dict]) -> list[dict]:
    user_turns = [t for t in turns if t["role"] == "user"]
    if not user_turns:
        return []
    n = len(user_turns)
    third = max(1, n // 3)
    buckets = [user_turns[:third], user_turns[third:2 * third], user_turns[2 * third:]]
    out = []
    for label, bucket in zip(["前期", "中期", "后期"], buckets):
        terms = Counter()
        for t in bucket:
            for m in _TECH_TERM.findall(t["text"]):
                terms[m.lower()] += 1
        out.append({
            "phase": label,
            "turn_count": len(bucket),
            "top_terms": terms.most_common(8),
        })
    return out


# --- 4. AI output quality audit ------------------------------------------

_BAD_CODE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("bare_except", re.compile(r"except\s*:\s*\n\s*pass", re.MULTILINE)),
    ("hardcoded_secret", re.compile(
        r"(api[_-]?key|secret|password|token)\s*=\s*['\"][A-Za-z0-9_\-]{8,}['\"]",
        re.IGNORECASE,
    )),
    ("eval_use", re.compile(r"\beval\s*\(")),
    ("shell_inject", re.compile(r"shell\s*=\s*True")),
    ("disabled_ssl", re.compile(r"verify\s*=\s*False")),
]


def _audit_assistant_output(turns: list[dict]) -> dict:
    """Scan assistant turns for bad-code patterns and detect 'accepted without
    question' — where assistant emits substantial code and the very next user
    turn is a short approval."""
    suspect: list[dict] = []
    accepted_silently: list[dict] = []
    scope_creep: list[dict] = []

    for i, t in enumerate(turns):
        if t["role"] != "assistant":
            continue
        text = t["text"]
        for kind, pat in _BAD_CODE_PATTERNS:
            for m in pat.finditer(text):
                start = max(0, m.start() - 40)
                end = min(len(text), m.end() + 60)
                suspect.append({
                    "kind": kind,
                    "ts": t["ts"],
                    "snippet": text[start:end].strip(),
                })

        # accepted-silently: assistant gave substantial code + next user is approval
        code_size = sum(len(c.group(0)) for c in re.finditer(r"```[\s\S]+?```", text))
        if code_size > 200 and i + 1 < len(turns):
            nxt = turns[i + 1]
            if nxt["role"] == "user" and _tag_user(nxt["text"]) == "approval":
                accepted_silently.append({
                    "ts": t["ts"],
                    "preview": text[:200].replace("\n", " "),
                })

        # scope_creep: assistant turn mentions adding tests/refactors/extras while
        # the preceding user turn was narrow
        if i > 0 and turns[i - 1]["role"] == "user":
            prev_user = turns[i - 1]["text"]
            if (len(prev_user) < 80
                    and re.search(r"(顺便|另外|并且|same time|along with|also added)",
                                  text, re.IGNORECASE)
                    and re.search(r"(test|refactor|cleanup|重构|测试|顺手)",
                                  text, re.IGNORECASE)):
                scope_creep.append({
                    "ts": t["ts"],
                    "user_ask": prev_user.strip()[:120],
                    "assistant_preview": text[:200].replace("\n", " "),
                })

    return {
        "suspect_code": suspect,
        "accepted_silently": accepted_silently,
        "scope_creep": scope_creep,
    }


# --- 5. compose --------------------------------------------------------------

def _interaction_distribution(turns: list[dict]) -> list[tuple[str, int]]:
    counts: Counter = Counter()
    for t in turns:
        if t["role"] == "user":
            counts[_tag_user(t["text"])] += 1
    ordered = ["paste_error", "ask_why", "change_requirement",
               "retry_prompt", "approval", "ask_howto", "other"]
    return [(_TAG_LABEL[k], counts.get(k, 0)) for k in ordered if counts.get(k, 0) > 0]


def _build_suggestions(stuck: list[dict], audit: dict, dist: list[tuple[str, int]]) -> list[str]:
    out: list[str] = []
    if any(s["kind"] == "repeat_error" for s in stuck):
        sample = next(s for s in stuck if s["kind"] == "repeat_error")
        out.append(
            f"出现 ≥{sample['count']} 轮相同报错的卡点（关键词：『{sample['signature'][:40]}…』）。"
            "建议老师带学生过一遍报错读法和最小复现步骤，而不是再多换几个 prompt。"
        )
    if any(s["kind"] == "near_duplicate_prompts" for s in stuck):
        out.append(
            "学生出现连续相似 prompt 重试模式，反映对 Claude 反馈的解读不到位——"
            "建议训练学生在重试前先简述『上次错在哪一步』。"
        )
    if audit["accepted_silently"]:
        out.append(
            f"学生有 {len(audit['accepted_silently'])} 处对 Claude 大段代码直接说『好』就接受。"
            "建议老师挑 1–2 段问学生：『这里为什么这样写？换种写法行不行？』"
        )
    if audit["scope_creep"]:
        out.append(
            f"Claude 有 {len(audit['scope_creep'])} 次自行扩范围（学生没要求时加测试/重构）。"
            "建议老师让学生学会『约束 Claude 范围』的提示词写法。"
        )
    paste = next((c for label, c in dist if label == "复制粘贴报错"), 0)
    why = next((c for label, c in dist if label == "追问 why"), 0)
    if paste > 0 and why == 0:
        out.append(
            "学生只贴报错、从不追问 why，工具化使用 Claude 但缺少『理解』环节。"
            "建议老师布置任务：拿到一段 Claude 给的修复，不实现、先口述原理。"
        )
    if not out:
        out.append("本次会话未触发明显风险信号，可作为正面案例对比阅读。")
    return out[:5]


def analyze(parsed: dict) -> dict:
    turns = parsed.get("turns", [])
    user_turns = [t for t in turns if t["role"] == "user"]

    tagged = []
    for t in user_turns:
        tagged.append({
            "ts": t["ts"],
            "tag": _TAG_LABEL[_tag_user(t["text"])],
            "text": t["text"],
        })

    dist = _interaction_distribution(turns)
    stuck = _detect_stuck_loops(turns)
    timeline = _concept_timeline(turns)
    audit = _audit_assistant_output(turns)
    suggestions = _build_suggestions(stuck, audit, dist)

    return {
        "tagged_prompts": tagged,
        "distribution": dist,
        "stuck_loops": stuck,
        "concept_timeline": timeline,
        "audit": audit,
        "suggestions": suggestions,
    }


if __name__ == "__main__":
    import json, os, sys
    from transcript_parser import parse_transcript

    target = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    parsed = parse_transcript(target)
    if parsed["error"]:
        print("parse error:", parsed["error"]); sys.exit(1)
    out = analyze(parsed)
    summary = {
        "tagged_prompt_count": len(out["tagged_prompts"]),
        "distribution": out["distribution"],
        "stuck_loops": out["stuck_loops"],
        "audit_summary": {k: len(v) for k, v in out["audit"].items()},
        "suggestions": out["suggestions"],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
