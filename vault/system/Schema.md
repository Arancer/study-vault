# 数据规范与模板 v1

[项目说明](../../README.md) · [复习规则](Review-policy.md)

YAML 属性在 Markdown 文件顶部。稳定 ID 只能含字母、数字、下划线、连字符；题目和事件 ID 建议追加 UUID，避免跨会话碰撞。实际文件名使用真实 ID，不照抄模板示例当成已发生记录。

## 知识点

路径：`vault/knowledge/<subject>/<id>.md`。必需字段如下；review_* 由脚本生成，不手动维护。

```yaml
---
id: CHEM-EXAMPLE-001
type: knowledge
title: 一个可独立检验的知识点
subject: chemistry
status: draft
revision: 1
priority: 3
tags: [EJU, chemistry]
updated: '2026-11-02'
---
```

正文依次包含：一句话理解、必抄内容、适用条件、解题起手、易错辨析、日语术语、来源/校验说明、相关知识链接。status 为 active/draft/archived。暂时没有外部来源时明确写 AI 整理草稿，不伪造引用。

### 可选来源字段

```yaml
provenance: drafted
source_refs: []
provenance_note: "AI 整理起始卡；待补证据"
```

- `source_refs` 是相对于 `vault/` 的 raw 目录路径列表，缺省为 []。格式例子为 `raw/2026/11/12-example-a1b2c3d4`，不可把这个示例当成真实来源。所有引用必须指向真实、结构完整且 SHA256 校验通过的目录。
- `provenance` 缺省为 drafted，只能取 drafted/sourced/verified。drafted 是待补证据的整理；sourced 已关联原件；verified 已逐项核对原件支持知识内容。入库或摘要一致不会自动证明内容正确。
- sourced/verified 必须有非空 source_refs，并至少有一个未作废的有效来源。一般 status: active 也要求至少一个有效来源；缺来源的新 AI 卡使用 status: draft、provenance: drafted。
- 唯一历史兼容例外是 CHEM-MOL-001、CHEM-DENSITY-001、BIO-NA-001、BIO-DNA-002：可保持 active + drafted、source_refs 为空，但 provenance_note 必须注明“AI 整理起始卡”；迁移说明统一为“AI 整理起始卡；待补证据”。不扩大到新 ID。
- `provenance_note` 是可选字符串。本批只追加来源字段，保留原知识正文、来源段和 revision；后续实质修改知识内容时仍须 revision + 1。

### 原始来源目录

路径为 `vault/raw/<YYYY>/<MM>/<DD>-<slug>-<sha8>/`，按 Asia/Tokyo 的导入日期归档。每个来源目录只有原样保存的 `source.<ext>` 与 `meta.json`，不压缩、解压或转码。

meta.json 必需字段为 `url, author, published, fetched_at, sha256, license, origin, note`；未知 URL、作者、发布日期、许可使用 null。fetched_at 必须含时区偏移；sha256 是源文件原始字节的完整摘要，前 8 位与目录匹配。ingest 的 origin 为 local-file，note 保存原文件名；不推断网页抓取时间。

raw 只追加，不改、不删、不移动；唯一例外是 meta.json 追加 `voided: true` 与非空 `reason`，原 8 个字段及源文件不变。作废来源保留并继续检查摘要，但不算有效证据。完整格式、导入命令和检查边界见 [raw 规则](../raw/README.md)。

## 出题事件

```yaml
---
id: Q-example-unique
type: question
at: '2026-11-02T15:00:00+09:00'
session_id: S-example
knowledge_id: CHEM-MOL-001
knowledge_revision: 1
variant_id: mol-mass-to-particles-A
---
```

正文写 AI 自编/真题来源、日文题干、所有条件、评分依据与标准解答。先展示题目，再在用户要求的文末放答案。variant_id 由情境、考查方向和关键条件决定；仅换一个 UUID 不构成新变式。

## 批改事件

```yaml
---
id: R-example-unique
type: review
at: '2026-11-02T15:15:00+09:00'
question_id: Q-example-unique
result: correct
---
```

正文写用户实际作答摘要、关键推理、有无提示、判分理由、错因与对应知识链接。result 只能为 correct/wrong/assisted/skipped；尚未作答时不要生成 review。

## 更正事件

```yaml
---
id: V-example-unique
type: void
at: '2026-11-02T15:20:00+09:00'
target_id: R-example-unique
reason: 原批改误读了用户的单位，需要重新判定
---
```

新增 void 后，再用新 ID 写正确批改；不覆盖原文件。不支持作废 void，若需要恢复原事件，创建内容正确的新事件并说明关联。作废题目前必须先作废依赖它的批改，否则数据检查会报错。

## 考学资料

考学资料不放入 knowledge 目录，除非拆出可考查的知识点。至少记录：学校、学部/学科、入试方式、入学年度、申请者条件、官方 URL、资料页码、checked_at、截止时间时区、待核实问题。缺少关键信息时标记待核实，不自动补全推测。

## 执行约定

事件草稿先写到临时文件，再运行 `python tools/vault.py record <path>`。该命令验证后保存并重建计数；无本地执行环境时 AI 可以按相同格式写文件，但必须随后按规范重新核算并验证，不能声称运行了没有运行的命令。Git 一批提交包含事件、知识属性、看板、批次索引和当前状态。
