---
name: teacher-report
description: 仅在学生明确说"我做完了""收尾""生成老师报告""师生总结""复盘报告"或类似收工语境下触发。本技能读取当前 Claude Code 会话 transcript 与项目文件，生成给指导老师看的复盘文档（学生提问全过程、学习诊断、AI 输出审查）。不要在普通开发、写代码、调试、查报错等开发对话中触发，本技能仅用于学生开发完成后的事后复盘。
---

# Teacher Report

学生宣告"做完了/出报告"时启动，给指导老师生成一份复盘 markdown。

## 何时触发

- 学生显式说："做完了"、"收工"、"生成老师报告"、"师生总结"、"复盘报告"、"出报告给老师"
- **不**在以下场景触发：写代码、调 bug、查报错、问 how-to、规划下一步功能

## 怎么做

只做一件事：调用脚本，把脚本打印的路径转告学生。不要在对话里复述报告内容。

```
python "<SKILL_DIR>/scripts/generate_report.py" --cwd "<学生项目绝对路径>" --student "<学生名，可省，默认 default>"
```

`<SKILL_DIR>` 是本 SKILL.md 所在目录的绝对路径。常见安装位置：
- 用户级：`~/.claude/skills/teacher-report/`（macOS/Linux）或 `%USERPROFILE%\.claude\skills\teacher-report\`（Windows）
- 项目级：`<repo>/.claude/skills/teacher-report/`

参数：
- `--cwd`：学生项目根目录绝对路径，默认当前工作目录
- `--student`：学生名，用于报告归档目录，可省

脚本会：
1. 定位 `~/.claude/projects/` 下与该 cwd 匹配的最新 transcript
2. 解析消息、跑启发式分析
3. 写报告到 `~/.teacher-reports/<student>/<project>/<时间戳>.md`
4. **stdout 只打印一行：报告文件的绝对路径**

## 完成后

把脚本输出的路径告诉学生：「老师报告已生成：`<路径>`，把这份发给老师即可。」不要展开报告内容，不要总结分析结果——这份是给老师看的，学生看了反而会扰动复盘客观性。
