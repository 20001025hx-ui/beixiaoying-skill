# 备小英可复验样例

这里不是“优秀教案作文集”，而是可以逐项对账的运行样例。

每个样例同时保存：

- 用户原始请求与公开输入材料
- 路由后的 `LessonBrief`
- LO Registry 与所有候选交付物
- 独立 Reviewer 输出的 `QualityReport`
- 机器可读的验收断言

## 当前样例

| 样例 | 模式 | 结果 | 证明什么 |
|---|---|---|---|
| [`01-full-pack`](01-full-pack/README.md) | 完整备课 | `pass` | 从证据、目标、40 分钟教学过程到评价与逐字稿能够闭环 |
| [`02-review-repair-gate`](02-review-repair-gate/README.md) | 只审查 → 授权修复 | `fail → pass` | 未授权不改稿；授权后只修改失败范围并完整复审 |
| [`03-quick-safe-draft`](03-quick-safe-draft/README.md) | 快速备课 | `draft + fail` | 不追问、不搜索、不猜教材；槽位未填时阻止正式导出 |

## 一键复验

在 Skill 根目录运行：

```powershell
python -B scripts/validate_examples.py
```

验证器检查的是稳定的不变量，而不是要求模型逐字复现同一篇文章：Schema、证据边界、课时合计、LO 覆盖、交付物完整性、关键语言一致性及 QualityReport 状态。

## 材料边界

样例中的教学文本均为仓库自编演示材料，非真实教材。样例不包含出版社教材扫描件、私人路径、账号信息或联网依赖。
