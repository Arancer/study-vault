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
