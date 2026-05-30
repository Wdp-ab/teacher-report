# teacher-report

A Claude Code skill that turns a student's session transcript into a debrief
report for the supervising teacher. Designed for teachers mentoring novices
who use Claude Code: the student works in their own session, and when the
work is done, this skill produces a markdown report covering how the student
asked questions, where they got stuck, and which Claude outputs deserve a
second look.

## Why this skill

When a beginner builds something with Claude Code, the final code rarely tells
the full story. The teacher needs to see the *process*: which prompts the
student wrote, where they hit walls, whether they accepted Claude's code
without questioning it, and where Claude itself did something the student
shouldn't have copy-pasted. This skill reads the local session transcript
that Claude Code already keeps on disk and distills it into one markdown.

## What the report contains

Three sections:

1. **学生提问与操作过程** — full timeline of student-typed prompts (tool
   results and system reminders are filtered out), tagged by interaction
   pattern (paste-error, ask-why, change-requirement, retry, silent
   approval, how-to).
2. **学习过程诊断** — stuck-loop detection (≥3 repeated error signatures or
   near-duplicate prompts), terminology progression across early/mid/late
   thirds of the session, and 3–5 auto-generated debrief recommendations.
3. **Claude 输出质量审查** — suspicious code patterns (`bare except`,
   hardcoded secrets, `eval`, `shell=True`, `verify=False`), scope creep
   (Claude doing more than asked), and silent-acceptance flags (student
   approves a large code block in one word).

All analysis runs in local Python — **no LLM calls, no network**.

## Design constraints

- **Does not pollute development context.** The skill only triggers when the
  student explicitly says things like "我做完了 / 收尾 / 生成老师报告 / 复盘报告".
  The `description` field tells Claude not to load it during normal coding
  conversations.
- **Minimal SKILL.md.** ~30 lines. All templates and heuristic rules live in
  `references/` and are read by the Python scripts, never loaded into Claude's
  context.
- **No hooks.** Nothing modifies `settings.json`. Pure on-demand skill.

## Install

Clone into Claude Code's skills directory:

```bash
# user-level (works for all sessions)
git clone https://github.com/<your-username>/teacher-report.git \
    ~/.claude/skills/teacher-report
```

Windows PowerShell:

```powershell
git clone https://github.com/<your-username>/teacher-report.git `
    "$env:USERPROFILE\.claude\skills\teacher-report"
```

That's it — Claude Code auto-discovers skills in `~/.claude/skills/`.

## Use

In a finished session, the student says one of:

- 我做完了
- 生成老师报告
- 收尾报告
- 师生总结
- 复盘报告

Claude triggers the skill, runs the script, and reports back a single path:

```
~/.teacher-reports/<student>/<project>/<YYYYMMDD-HHMM>.md
```

Send that file to the teacher.

## Manual run

If you want to generate a report without going through Claude Code:

```bash
python scripts/generate_report.py --cwd <project-abs-path> [--student <name>]
```

`--cwd` defaults to the current working directory. `--student` defaults to
`default`.

## How transcripts are located

Claude Code stores per-project session transcripts at
`~/.claude/projects/<sanitized-cwd>/<session-uuid>.jsonl`. The script:

1. Computes the expected directory name from the project path.
2. Falls back to scanning all subdirectories whose first transcript line has
   a matching `cwd` field — covers naming-rule changes across platforms.
3. Picks the most recently modified `.jsonl` in the matching directory.
4. Reads each line as JSON, filters `type=="user"` messages whose content is
   actually a string (not a `tool_result` wrapper), strips
   `<system-reminder>`-style injected blocks, and keeps the text.

## Limitations

- **Heuristic, not LLM-based.** The bad-code patterns and tag rules are
  regexes. They catch common cases but not nuanced ones; the report is a
  starting point for a teacher, not a verdict.
- **Privacy.** The report keeps prompts verbatim. If a student writes
  personal information into a prompt, it lands in the report. The current
  design assumes the teacher is the trusted reader.
- **Single transcript per run.** Picks the most recent matching `.jsonl`; if
  the student bounced across multiple sessions, run the script once per
  session.
- **Tested on Windows only.** Path detection should work cross-platform via
  the `cwd`-field fallback, but I haven't verified on macOS or Linux.

## File layout

```
teacher-report/
├── SKILL.md                          # entry, ~30 lines
├── README.md                         # this file
├── LICENSE
├── scripts/
│   ├── generate_report.py            # CLI entry
│   ├── transcript_parser.py          # locate jsonl, extract turns
│   ├── analyzer.py                   # heuristics
│   └── report_writer.py              # render markdown
└── references/
    ├── report_template.md            # skeleton, read by report_writer
    └── analysis_rubric.md            # heuristic spec
```

## License

MIT — see [LICENSE](LICENSE).
