# 当前工作记忆

[项目入口](../README.md) · [全库地图](../vault/_atlas.md) · [长期知识](../vault/Home.md)

- 更新日期：2026-11-13（Asia/Tokyo）。
- 当前阶段：用户已完成本次 EJU。本批记录考后反馈，后续重点排查化学计算的速度与熟练度；长期知识库继续服务英语、日语、数学与后续考学。
- 用户考后反馈：已尽力作答，化学计算的反应速度和熟练度不足。来源为本对话用户“考完了，尽力写了……”的自述，作为后续训练需求。
- 学习偏好：简洁、高信息量、容易理解；纸笔手写；一轮尽量给足讲解、变式、易错辨析和统一答案。
- 训练流程：错题按共同缺口归类 → 必要基础 → 原题 → 独立变式 → 间隔复测。
- 本轮进度：按用户确认的大纲与清单新增 [Syllabus](../vault/system/Syllabus.md)、[gaps](../vault/system/gaps.md)、selfcheck 及 study 作业。Syllabus 人类所有、AI 只读；化学和生物各 16 节点。4 张卡只追加 syllabus：CHEM-MOL-001→CH-01，CHEM-DENSITY-001→CH-02，BIO-NA-001/BIO-DNA-002→BIO-03。
- 覆盖结果：化学 2/16、生物 1/16，总体有卡及 active 覆盖 3/32（9.38%），有 active 且 stage≥2 为 0/32；P0 27、P1 0、P2 3；无大纲归属卡为 0。覆盖不代表整章齐全或真实掌握。
- 自检边界：当前版本最新未作废 selfcheck ≥2/3 且来源有效才可 active；自检不产生用户 question/review，不计入任何 review_*，不改变 stage/next_review。四张现有 active 卡只保留原内容及连续 active 历史的迁移兼容，没有补造自检；正式事件仍为 0。
- 新对话入口：README → chat/current.md → vault/_atlas.md；地图命中后定点打开目标卡，未列出或定位不到再查知识索引。地图和 gaps 不可手改，维护后依次运行 rebuild → atlas → gap → check（含 validate）→ unittest。用户要求 study 时依 AGENTS 固定顺序从 P0 查重、取证、draft、自检、准入，再一次提交；本批仅建设机制，没有执行补卡作业。
- 地图日期：默认取最新历史事件的东京日期；当前无事件，显示“未指定（无事件）”。显式日期可用 `atlas --date YYYY-MM-DD`；validate 重放该参数，不依赖当前时间。
- 证据状态：4 张起始卡仍为 drafted，注明“AI 整理起始卡；待补证据”，卡片本身尚无外部内容原件。raw 新增两份实际取得的 JASSO 2026 版大纲 HTML 与元数据，仅作为 Syllabus 范围依据；不把范围大纲当作知识卡内容证据。新 AI 草稿仍从 draft 开始。
- 本批本地验收：Python 3.12.14；rebuild、atlas、gap、validate、check 通过，check 为 0 error、0 warning；unittest 37/37 通过（原有 34 项保留并适配新自检准入，新增覆盖率、自检隔离、active 准入 3 项）。workflow YAML、9 段 Shell 与 2 段嵌入 Python 语法通过。4 张卡除 syllabus 外全部原属性与正文保持一致，Review.md 字节不变，正式事件目录仍无事件；selfcheck 用例仅为临时测试数据。
- CI 状态边界：本记录在提交前写入；本地验证通过，远端 Actions 结果须以本次 commit 的实际检查为准。工作流已加入 gap 生成、差异检查及失败 diff 摘要。main 的保护与套餐设置本批不变更。
- 仓库待答题：无已记录的待答题。旧聊天的逐题材料尚未逐项对照导入，作答表现以可定位的题目与用户答案为依据。
- 待核实：本次 EJU 的正式成绩与逐题结果、化学计算的具体卡点和用时。用户总体反馈不足以生成某知识点的 wrong 或 correct 事件。
- 后续训练建议：同类计算先独立做对，再逐步限时，记录读题、反应关系、单位换算和算术各环节的卡点。具体题量和每日时长待按后续学习任务确定。
- 下次 1：复测 [CHEM-MOL-001](../vault/knowledge/chemistry/CHEM-MOL-001.md)，记录质量、物质的量与粒子数换算的过程及用时。
- 下次 2：复测 [CHEM-DENSITY-001](../vault/knowledge/chemistry/CHEM-DENSITY-001.md)，检查溶液质量、溶质质量和体积单位。
- 下次 3：用户要求 study 时从 gaps 的 P0 开始（当前首项 BIO-01），先搜库内同义卡再取证补卡；BIO-NA-001、BIO-DNA-002 仍待补内容原件，复测与 AI 自检分别记录。
