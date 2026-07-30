# Lesson Brief 契约

`LessonBrief` 是一次备课任务的唯一共享状态。路由器、教材分析、LO Registry、教案、课件、逐字稿、练习和审查模块都读取同一个对象，不重复猜测或询问已经记录的信息。

Schema：`../schemas/lesson-brief.schema.json`

## 何时创建或更新

- 接到新的小学英语任务时，先识别 `mode`，再创建 Lesson Brief。
- 用户补充教材、学情、课时或交付物时，只更新相应字段。
- 用户改变任务模式时，重新计算 `deliverables`、`assumptions`、`open_questions` 和 `status`。
- 不得因为进入新模块而清空已有字段；不确定的信息使用 `null`、`unknown` 或空数组。

## 模式映射

| 用户意图 | `mode` | 默认交付物 |
|---|---|---|
| 完整备课、全套、从头备课 | `full` | `teaching_pack` |
| 快速、先给初稿、大概出一下 | `quick` | `lesson_plan`, `slide_plan` |
| 只要教案、逐字稿、作业等 | `single` | 按用户明确要求填写 |
| 基于上传材料修改 | `adapt` | 按用户明确要求填写 |
| 检查、审阅、找问题 | `review` | `review_report` |

## 内容策略

`content_policy` 让验证器知道当前交付物依赖哪类证据：

| 值 | 用途 | `ready` 的最低证据 |
|---|---|---|
| `textbook_aligned` | 生成教材对齐的教案、课件、逐字稿、练习 | A/B 级 `textbook_content` |
| `generic_framework` | 教材内容未核实时生成通用结构初稿 | 不能标记为 `ready`，保持 `draft` |
| `source_bound` | 只修改用户上传的现有材料 | A 级 `existing_artifact` |
| `review_only` | 只审查用户上传的现有材料 | A 级 `existing_artifact` |

用户消息中的年级、版本、单元名可作为 A 级 `task_metadata`，但不能代替 A/B 级 `textbook_content`。

## 默认值

默认值必须写入 `assumptions`，不能静默使用。

| 字段 | 默认值 | 使用条件 |
|---|---|---|
| `duration_minutes` | `40` | 用户未给课时时长 |
| `lesson_type` | `unknown` | 不从单元标题猜课型 |
| `class_profile.source` | `default` | 快速模式或用户跳过学情 |
| `class_profile.level` | `intermediate` | 用户未提供基础水平 |
| `class_profile.class_tone` | `unknown` | 用户未说明课堂氛围 |
| `equipment` | `[]` | 不假设一定有投影、白板或打印条件 |
| `teacher_context` | `unknown` | 用户未说明新手、熟练或公开课场景 |

默认学情不等于捏造学生人数。`support_needs`、`extension_needs` 和 `weaknesses` 没有证据时保持空数组。

## 状态规则

### `draft`

可以交付安全初稿，但仍有显式假设或未核对项。例如快速模式只有教材版本和单元名，可先生成不依赖具体课文事实的结构框架。

### `ready`

生成指定交付物所需的关键字段已经齐全，并满足 `content_policy` 的最低证据要求。A 级 `task_metadata` 只能证明年级、版本、册别和单元名称，不能让教材对齐内容进入 `ready`。

### `blocked`

用户要求的交付物依赖具体教材事实，但当前只有 C/D 证据，而且用户没有接受通用框架。此时：

1. `open_questions` 至少包含一个可直接回答的问题；
2. 不生成具体课文、词汇、句型、人物或课时断言；
3. 提供三种继续方式：上传教材、授权搜索权威来源、接受通用框架。

## 证据写法

一条证据只声明自己覆盖的范围，不把“用户给了单元名”等同于“课文内容已核实”。

```json
{
  "level": "A",
  "source_type": "user_material",
  "scope_type": "task_metadata",
  "scope": "教材版本、年级、单元名称",
  "citation": "用户消息",
  "verified": true
}
```

如果用户只给出“PEP 三上 Unit 4”，需要再登记一条教材内容证据：

```json
{
  "level": "D",
  "source_type": "unverified",
  "scope_type": "textbook_content",
  "scope": "具体课文、词汇、句型和课时结构",
  "citation": null,
  "verified": false
}
```

## 对用户的展示

默认只展示摘要，不把完整 JSON 倾倒给老师：

```markdown
### Lesson Brief
- 模式：快速备课
- 范围：PEP 三年级上册 Unit 4
- 时长：40 分钟（默认）
- 学情：中等水平（默认）
- 交付：教案 + 课件大纲
- 教材证据：单元信息 A；具体教材内容 D
- 状态：draft
- 待确认：上传教材原文，或接受不依赖具体课文事实的通用框架
```

用户要求调试、导出状态或跨模块交接时，再输出完整 JSON。

## 禁止项

- 不重复询问 Lesson Brief 已记录的信息。
- 不把默认值伪装成用户提供的信息。
- 不用空字符串代替未知值。
- 不因为“快速模式”把 `status` 强行设为 `ready`。
- 不把 C/D 证据升级成 A/B。
- 不用 A 级 `task_metadata` 冒充 A/B 级 `textbook_content`。
- 不把 `generic_framework`、未核实的二手资料或缺失的上传文件标为 `ready`。
- 不在没有明确交付物时擅自追加 PPTX、说课稿或整套资源下载。
