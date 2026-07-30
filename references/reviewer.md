# 独立 Reviewer 与修复门

Reviewer 只检查候选备课包，不承担首次创作。它必须读取同一份 `LessonBrief`、LO Registry 和候选交付物，并输出符合 `schemas/quality-report.schema.json` 的 `QualityReport`。

生成器与 Reviewer 必须采用两个清晰分离的工作阶段：

```text
Generator → Candidate Pack → Reviewer → QualityReport
                                      ├─ pass → Export
                                      ├─ fail → Minimal Repair → Reviewer
                                      └─ blocked → Ask User
```

## 输入

- 当前 `LessonBrief`
- LO Registry
- 本轮要求的所有候选交付物
- 上一次 QualityReport（仅修复循环时）
- 用户是否明确授权自动修复；没有授权时设置 `repair_authorized=false`

Reviewer 不得读取生成器的“自我评价”，也不得因为内容看起来丰富就判定通过。

## 八类质量门

| 类别 | 硬检查 | 失败级别 |
|---|---|---|
| `evidence` | 具体教材事实是否被 A/B `textbook_content` 覆盖；D 级是否只生成通用框架 | critical |
| `duration` | 教案各环节时间之和是否等于 Lesson Brief 时长 | high |
| `lo_alignment` | 引用的 LO 是否存在；每个 LO 是否进入教学过程 | high |
| `assessment_alignment` | 要求练习/作业时，每个 LO 是否有可观察证据 | high |
| `class_profile` | 学情弱项是否有支架；拓展需求是否有挑战任务 | medium |
| `executability` | 教师指令、学生动作、材料、时间和备选方案是否具体 | medium |
| `deliverable_completeness` | Lesson Brief 要求的交付物是否全部存在 | high |
| `factual_consistency` | 教案、课件、逐字稿、练习中的词汇、句型和人物是否一致 | critical |

每类至少产生一条 check；确实不适用时使用 `not_applicable`，不能直接省略。

## 硬性判定

### `pass`

- 所有适用 check 都是 `pass`
- evidence、duration、LO、交付完整性和事实一致性不得标为 `not_applicable`
- 要求评价时 assessment_alignment 不得标为 `not_applicable`
- 包含课堂交付物时 class_profile 与 executability 不得标为 `not_applicable`
- 计划时长等于目标时长
- `missing_in_lesson_plan` 和 `unknown_references` 为空
- 要求练习或作业时，`missing_in_assessment` 为空
- `repair.action=none`

### `fail`

- 至少一条 check 为 `fail`
- 用户已授权修复：`repair_authorized=true`、`repair.required=true`、`repair.action=auto_repair`
- 用户只要求检查或明确“不要重写”：`repair_authorized=false`、`repair.required=false`、`repair.action=report_only`
- `repair.scope` 必须精确等于全部失败 check 的 `id` 集合，不允许写位置描述或“重写全部”
- 只有获得修复授权且 `attempt < max_attempts` 时才允许自动修复
- 当 `attempt = max_attempts` 时强制切换为 `report_only`，停止自动修改

### `blocked`

- Lesson Brief 本身为 `blocked`，或修复需要用户补教材、课时、学情等事实
- 必须存在失败的 `evidence` 或 `deliverable_completeness` check
- `repair.required=false`
- `repair.action=user_input`
- 不得用模型猜测替代用户输入

## Check 写法

失败项必须可定位、可复现、可修复：

```json
{
  "id": "QR-DURATION-001",
  "category": "duration",
  "severity": "high",
  "status": "fail",
  "location": "教案-教学过程",
  "rule": "各环节时间之和必须等于 LessonBrief.duration_minutes",
  "evidence": "5+10+12+10+5=42，目标为40",
  "suggested_fix": "将Production从10分钟压缩为8分钟"
}
```

禁止写成：

```json
{
  "evidence": "时间可能不太合理",
  "suggested_fix": "建议适当优化"
}
```

通过项的 `suggested_fix` 必须是 `null`；失败项必须给出非空修复动作。

## LO 覆盖规则

设：

- `registry`：LO Registry 中的全部 ID
- `in_lesson_plan`：教案实际引用的 LO
- `in_assessment`：练习、作业或评价实际引用的 LO

必须满足：

```text
missing_in_lesson_plan = registry - in_lesson_plan
unknown_references = (in_lesson_plan ∪ in_assessment) - registry
missing_in_assessment = registry - in_assessment  # assessment_required=true 时
```

数组必须与上述集合运算结果完全一致，不能由 Reviewer 手填“看起来没问题”。

## 最小修复循环

1. 冻结 Candidate Pack。
2. Reviewer 生成 QualityReport。
3. `pass`：允许进入导出。
4. `fail` 且已授权且未达到上限：Repair 只修改 `repair.scope` 中失败 check 对应的位置。
5. `fail` 且未授权：只展示报告，等待用户明确要求修复。
6. 用修改后的候选包重新运行完整 Reviewer，不能只复查原失败项。
7. 两轮后仍失败：停止自动修复，向用户交付剩余问题。
8. `blocked`：等待用户补充，不计入自动修复次数。

## 对用户的展示

默认展示简版：

```markdown
## 质量审查
- 结果：FAIL
- 通过：6/8
- 阻塞问题：1
- 需修复：教学过程时间、LO-3评价证据
- 下一步：执行最小修复后重新审查
```

完整 JSON 保存在内部状态；用户要求查看审查明细时再展开。

## 验证命令

```bash
# 回归验证：正例、派生正例与反例
python -B scripts/validate_quality_report.py

# 验证一次真实 QualityReport
python -B scripts/validate_quality_report.py path/to/quality-report.json
```

## 禁止项

- Reviewer 不得一边检查一边静默改稿。
- 不得把 medium/low 失败隐藏成“建议”后仍判 pass。
- 不得删除难以修复的 LO 来让覆盖率变绿。
- 不得修改 Lesson Brief 中的用户事实。
- 不得在 `blocked` 状态继续生成教材具体内容。
- 不得用“整体不错”“基本合理”等主观评价替代证据。
