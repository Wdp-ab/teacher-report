# Analysis Rubric — 启发式参考

本文件供脚本和将来手工调整 analyzer.py 时对齐口径。**不被 Claude 加载**，
仅在脚本和老师/作者之间共享。

## 学生提问标签

| 标签 | 触发线索 | 关注点 |
|---|---|---|
| 复制粘贴报错 | Traceback / Error / 报错 / 异常 / line N | 学生是否只把 Claude 当报错搜索引擎 |
| 追问 why | 为什么 / 怎么会 / why / 原理 | 是否在尝试建立心智模型 |
| 换需求/重启 | 算了 / 改成 / 那现在 / reset | 是否过早放弃当前路径 |
| 微调 prompt 重试 | 不对 / 还是不行 / 再试 | 是否盲目重试不分析失败原因 |
| 直接接受 | 短回复"好/可以/继续" | 是否对 Claude 输出无审视 |
| 问 how-to | 怎么 / 如何 / how to | 流程性提问 |

## 卡点判定

- **重复报错**：连续 ≥3 轮 user 消息含相同错误签名（前后 80 字归一化）
- **近似 prompt**：连续 ≥3 轮 user 消息两两 Jaccard 相似度 > 0.6 且文本 > 8 字符

## AI 输出可疑模式

- `bare_except`: `except: pass` 模式
- `hardcoded_secret`: api_key/secret/password/token 形如 `= "xxxxx"`
- `eval_use`: 直接 eval 调用
- `shell_inject`: subprocess 中 `shell=True`
- `disabled_ssl`: `verify=False`

## 范围越界判定

学生 prompt 短（< 80 字符）+ Claude 回复中出现连接词（顺便/另外/also/along with）
+ 涉及测试/重构/cleanup/重构 ⇒ 标记为 scope_creep。

## 沉默接受判定

Claude 回复包含 ≥200 字符的代码块（```...```）+ 紧邻的下一条 user 消息
被打成 `approval` 标签 ⇒ 标记 accepted_silently。
