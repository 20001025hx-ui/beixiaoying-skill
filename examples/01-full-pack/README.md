# 01 · A Helpful Saturday 完整备课包

## 老师提出什么

一位五年级英语老师提供了自编对话和真实班级约束，希望获得一节 40 分钟完整备课，包括教案、课件大纲、练习、分层支持、分层作业和逐字稿。

## 备小英交付什么

| 层级 | 产物 | 可核对点 |
|---|---|---|
| 任务状态 | `lesson-brief.json` | 完整备课、40 分钟、A 级用户材料证据 |
| 目标中枢 | `lo-registry.json` | 3 个可观察、可评价的 LO |
| 课堂设计 | `lesson-plan.md` | 六个环节合计 40 分钟 |
| 教师支持 | `slides-outline.md`、`teacher-script.md` | 指令、过渡语和课堂材料一致 |
| 学习评价 | `worksheet.md`、`homework.md` | LO-1 至 LO-3 均有证据 |
| 学情适配 | `differentiation.md` | 安静学生支架和提前完成者拓展 |
| 独立验收 | `quality-report.json` | 八类质量门全部通过 |

## 一眼看懂这条证据链

```text
自编演示文本 + 班级画像
          ↓
LessonBrief（证据 A，ready）
          ↓
LO-1 / LO-2 / LO-3
          ↓
40 分钟教案 → 课件 → 练习 → 分层作业 → 逐字稿
          ↓
QualityReport（8/8 PASS）
```

## 复验

在 Skill 根目录运行：

```powershell
python -B scripts/validate_examples.py examples/01-full-pack
```

预期输出：

```text
PASS 01-full-pack
Validated 1 reproducible lesson-planning example.
```

## 版权说明

`input/source-material.md` 是为本仓库编写的演示文本，非任何真实教材内容。这个样例只证明工作流能力，不宣称与特定出版社教材对齐。
