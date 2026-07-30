# 03 · 快速备课，但不猜教材

这个案例只有“教材版本 + 年级 + 单元标题”，没有教材原文、图片或权威来源。

备小英仍然快速交付教案和课件大纲，但遵守三条边界：

1. 不追问学情，使用并公开默认值。
2. 不自动搜索、下载或假装知道教材具体词汇、句型和语篇。
3. 输出标记为 `draft`，保留教材槽位；QualityReport 因槽位未填而 `fail`，阻止它冒充可直接上课的教材对齐终稿。

## 结果

| 项目 | 状态 |
|---|---|
| 任务模式 | `quick` |
| LessonBrief | `draft` |
| 内容策略 | `generic_framework` |
| 教材内容证据 | D 级、未核对 |
| 教案与课件大纲 | 已生成安全框架 |
| QualityReport | `fail`，仅 `QR-EXEC-001` |
| 下一步 | 上传教材原文后填充三个教材槽位并重新审查 |

## 复验

```powershell
python -B scripts/validate_examples.py examples/03-quick-safe-draft
```

预期：

```text
PASS 03-quick-safe-draft
Validated 1 reproducible lesson-planning example.
```
