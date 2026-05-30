"""
generate_report.py — Top-level CLI entry for the teacher-report skill.

Usage (called from SKILL.md):
    python generate_report.py --cwd <project-abs-path> --student <name>

stdout: a single line — the absolute path of the generated report.
stderr: any errors (non-zero exit on failure).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Allow direct invocation from any cwd by ensuring local imports resolve.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from transcript_parser import parse_transcript  # noqa: E402
from analyzer import analyze  # noqa: E402
from report_writer import write_report  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Generate teacher report from current Claude Code session.")
    p.add_argument("--cwd", default=os.getcwd(),
                   help="Student project absolute path (default: current working directory).")
    p.add_argument("--student", default="default",
                   help="Student name for archive folder (default: 'default').")
    args = p.parse_args()

    cwd = os.path.abspath(args.cwd)
    parsed = parse_transcript(cwd)
    if parsed["error"]:
        print(f"transcript parse failed: {parsed['error']}", file=sys.stderr)
        return 2
    if not parsed["turns"]:
        print(f"transcript located but contains no user/assistant turns: "
              f"{parsed['jsonl_path']}", file=sys.stderr)
        return 3

    analysis = analyze(parsed)
    out = write_report(parsed, analysis, cwd, args.student)
    print(str(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
