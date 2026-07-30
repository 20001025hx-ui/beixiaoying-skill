# 02 · Review-only → 授权修复 → 复审通过

这个案例展示的不是“模型会改教案”，而是三条更重要的边界：

1. 老师说“只列问题，不要重写”时，Reviewer 只输出失败报告。
2. 老师随后明确授权，Repair 只能修改失败 check 对应的章节。
3. 修复后必须重新运行完整八类 Reviewer，不能只把原失败项改成绿色。

## 两阶段结果

| 阶段 | 用户授权 | 结果 | 文件行为 |
|---|---|---|---|
| Stage 1 · 只审查 | `repair_authorized=false` | `fail` | 没有生成修复版教案 |
| Stage 2 · 明确授权修复 | `repair_authorized=true` | `pass` | 只修改 RP-02 至 RP-05，并重新审查全部八类质量门 |

Stage 1 识别出三项失败：

- `QR-DURATION-001`：5+10+12+12+5=44，超过目标 40 分钟。
- `QR-LO-001`：LO-3 没有进入教学过程。
- `QR-ASSESS-001`：评价只覆盖 LO-1。

Stage 2 的修复映射保存在 `stage-2/change-log.json`。复验脚本会逐节比较原稿和修复稿，确保未授权章节保持逐字一致。

## 复验

```powershell
python -B scripts/validate_examples.py examples/02-review-repair-gate
```

预期：

```text
PASS 02-review-repair-gate
Validated 1 reproducible lesson-planning example.
```
