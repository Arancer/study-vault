# Study Vault · 学习与考学知识库

把聊天中的理解变成可复用的知识，把每次练习变成可追溯的学习证据。由 AI 整理、关联、出题、批改和维护；用户主要负责学习、手写作答和提供反馈。

**入口：[全库地图](vault/_atlas.md) · [知识库首页](vault/Home.md) · [复习看板](vault/Review.md) · [当前讨论](chat/current.md) · [AI 维护规范](AGENTS.md)**

## 三层记忆

| 层 | 保存什么 | 如何使用 |
|---|---|---|
| Chat 工作记忆 | 当前目标、讨论进度、待答题号、下一步 | 当前对话负责推理；`chat/current.md` 保存精简交接状态，不复制整段聊天 |
| Vault 长期知识 | 原子知识点、机制、易错点、日语术语、考学资料、练习证据 | Markdown 是内容的唯一事实来源，按目录、索引和链接检索 |
| Git 历史记忆 | 内容和判断为什么被修改、何时修改 | 每批学习成果提交一次，必要时查看差异、还原或纠正 |

`git` 是版本管理层，不必创建名为 `git/` 的目录。克隆仓库后 Git 自动维护 `.git/`。

## 你怎样使用

直接对有本仓库读写权限的 AI 说：

- **整理：**“阅读 Arancer/study-vault 的 AGENTS.md，把这批错题整理进知识库；合并重复知识，保留来源。”
- **出题：**“从知识库抽取 6 个化学知识点，优先薄弱和到期内容；日文题干，答案最后统一放。”
- **批改：**“这是 Q-… 的手写答案。逐题说明错因，记录真实结果，更新复习安排并提交 Git。”
- **继续：**“按 README → chat/current.md → vault/_atlas.md 定位，继续上次学习。”
- **补库：**“执行 study，从 gaps 的 P0 中补一个节点；先查重，留原件、自检通过再启用，不改变我的掌握度。”
- **考学：**“核对某学校某年度的官方募集要项，更新资料并保留检查日期和旧版本。”

AI 必须实际读取、修改并提交文件，才能说“已保存”。GitHub 连接不会让所有新对话自动加载整个仓库；新对话先给仓库名或链接，让 AI 读入口文件。只读连接可以分析和出题，但不能声称已经持久化计数。

### 在 Obsidian 中查看

1. 把仓库克隆到自己的电脑；已有 GitHub Desktop 时可使用它克隆。
2. 在 Obsidian 选择“打开本地仓库 / Open folder as vault”，打开 **study-vault 仓库根目录**，而不只是里面的 `vault/`。
3. 打开 `vault/Home.md`。知识点之间用 Markdown 相对链接；Obsidian 会提供反向链接，GitHub 网页也能正常跳转。

本项目不依赖 Obsidian 社区插件。Obsidian 用于阅读和浏览；AI 可以直接维护 GitHub 文件。下载 ZIP 是静态快照，不能代替 Git 同步；两端都修改时，先拉取最新内容，再提交，避免覆盖。

## 文件组织

| 路径 | 用途 |
|---|---|
| `README.md`、`AGENTS.md` | 用户入口与 AI 执行规则 |
| `chat/current.md` | 精简工作状态和待处理事项 |
| `vault/_atlas.md` | 自动生成的全库地图：知识状态、复习安排与一句话摘要；先看地图，再定点打开 |
| `vault/Home.md`、`vault/Review.md` | 总索引和自动重建的复习看板 |
| `vault/inbox/` | 尚未核实、尚未归类的材料 |
| `vault/raw/` | [原始证据层](vault/raw/README.md)：外部材料先按原始字节入库，再由 source_refs 引用 |
| `vault/raw/<YYYY>/<MM>/<DD>-<slug>-<sha8>/meta.json` | 来源、取得时间、SHA256 与许可；未知信息写 null |
| `vault/knowledge/` | 化学、生物、数学、英语、日语等可出题知识 |
| `vault/exams/` | 带年度、来源、核验日期的考学资料 |
| `vault/practice/events/` | 出题、批改、作废记录；每条记录一个 Markdown 文件 |
| `vault/system/` | 数据规范、复习算法、模板与学习偏好 |
| `vault/system/Syllabus.md` | 人类所有、AI 只读的 EJU 大纲；化学和生物各 16 个粗节点 |
| `vault/system/gaps.md` | 自动生成的节点覆盖、优先级、无大纲归属知识与 AI 自检线索 |
| `tools/vault.py`、`tests/` | 计数重建、加权抽取、数据检查及测试 |
| `.github/workflows/vault.yml` | main 推送、PR 和手动触发的 CI；检查提交中的数据、派生文件和测试 |

每个知识点具有不随文件改名变化的 `id`。一个知识点围绕一个可独立检验的能力，不把一章内容塞进一张卡。需要共同理解的知识通过链接相连。

外部材料作为知识依据时必须先落 raw。`source_refs` 相对于 `vault/`；`provenance` 默认 drafted，sourced/verified 及一般 active 卡要求至少一个真实、校验通过且未作废的来源。新 AI 草稿使用 draft + drafted。
仅现有 CHEM-MOL-001、CHEM-DENSITY-001、BIO-NA-001、BIO-DNA-002 保留 active + drafted 的无来源例外，并用 provenance_note 注明“AI 整理起始卡；待补证据”；不扩大到新卡。
raw 的原件与原始元数据只追加、不覆盖；作废仅向 meta.json 追加 voided: true 和 reason。完整规则见 [数据规范](vault/system/Schema.md)；SHA256 一致不等于知识内容已核验。

## 怎样降低已掌握知识的出题率

**计数和掌握度分开。**记录出题数、独立正确数、错误数、提示或猜测数、待答数；只有有依据的独立答对才增加独立正确数。看过答案再重做、提示后完成、猜中但说不出依据，记作 `assisted`。

复习阶段为 0～6，默认间隔是 **1、3、7、14、30、60 天**。首次独立正确可以晋级；以后只有达到复测日期、距上次有效成功至少 24 小时、换了题目变式的正确，才继续晋级。同一天做对三题会如实计数，但不会连升三级。错误回到阶段 0；提示后完成降一级并安排次日复测。

随机抽取会同时考虑：知识重要性、复习阶段、是否到期、最近错误。阶段越高，抽中权重越低；逾期或再次出错，权重回升。已掌握内容仍保留小概率抽检。待答题涉及的知识暂不重复抽取，先回答或明确跳过。

这是一套透明、可调整的起始规则，**不是 FSRS、不是能力分数，也不把正确率换算为 EJU 正式分数**。详细公式和判定见 [复习规则](vault/system/Review-policy.md)。

题目由 AI 根据知识点动态生成；脚本负责抽取和记账，不负责自动批改或调用模型。每题默认只指定一个主要考点；综合题必须拆分可判断的子问，不能因为整题答对就给所有相关知识一起加分。

## AI 的标准工作流程

1. 按 `README.md` → `chat/current.md` → `vault/_atlas.md` 读取入口，遵守 `AGENTS.md` 维护规则。地图命中后只打开目标卡；未列出或定位不到时再查 `vault/knowledge/Index.md` 与具体卡片，避免每次读取全库。
2. 收集材料，核实内容，更新或新增原子知识，添加来源和相关链接。
3. 抽取目标，生成日文题干和明确评分依据；题目实际发给用户时才写出题事件。
4. 用户回答后，先判断关键思路，再写批改事件；没有回答就不计正确。
5. 从事件重建计数与看板，再生成 atlas 与 gaps；更新 `chat/current.md`，运行只读 `check` 与 unittest 检查链接和数据。
6. 把本批相关变更作为一次提交保存；向用户简述新增知识、错因和下次复测。

默认只保存学习需要的信息，不迁入无关聊天。既有错题统计没有逐题证据时保留为背景，不伪造历史事件。初始知识卡是内容起点，**所有练习计数均从 0 开始**。

## 维护命令（由 AI 执行）

需要 Python 3.10+ 与 PyYAML；用户不必为了日常学习手动运行。

```bash
python -m pip install -r requirements.txt
python tools/vault.py ingest --file /absolute/path/to/source.pdf --slug source-name
python tools/vault.py draw --subject chemistry --count 6
python tools/vault.py record /absolute/path/to/event.md
python tools/vault.py rebuild
python tools/vault.py atlas
python tools/vault.py gap
python tools/vault.py validate
python tools/vault.py check
python -m unittest discover -s tests -v
```

`check` 是 `validate` 的只读超集，不重建、不写文件。除原有校验外，还检查 Markdown 相对链接（含图片、引用式链接；跳过外链、纯锚点、代码及 raw 原件）、知识卡与事件的文件名/id 一致、知识卡 subject 与目录一致，并用 rebuild 共用的渲染函数逐字节核对 `vault/Review.md`。错误以 `error:` 开头并以非零状态退出。

未被任何 `Index.md` 或 atlas 引用的知识卡只输出 `warning:`。`chat/current.md` 的更新日期以东京日期计算：超过 14 天且 HEAD 提交的东京日期晚于该日期时警告；没有可用 Git 历史则明确提示未验证，不推测新提交。只有 warning 时退出状态仍为 0。

[Vault CI](.github/workflows/vault.yml) 使用 Python 3.12，先对提交状态运行 check，再执行 rebuild → validate → atlas → gap → 派生差异检查 → unittest。atlas 重放文件中记录的显式日期；差异检查覆盖地图、看板、缺口报告及知识卡派生属性，失败时把 diff 写入 job summary。即使前置检查失败，后续诊断仍会在依赖安装成功时执行，不会掩盖先前的失败。

CI 失败会显示红色检查，但真正阻止合入还需将 `vault-check` 设为 main 的 required status check；工作流文件本身不提供分支保护。2026-11-13 核验时 main 未受保护，私有仓库规则接口提示需升级 GitHub Pro 或公开仓库；本批不更改套餐、可见性或保护设置。

`draw` 只选知识，不增加出题数。`record` 写入一条事件并重建计数；重复相同事件 ID 与内容不重复计数，改写同一 ID 则拒绝。错误批改通过新增 `void` 记录作废，再追加正确记录。新事件格式见 [数据规范与模板](vault/system/Schema.md)。

atlas 和 gaps 是派生物，可随时重建，不要手改。它们不回写知识卡或复习计数；`record`、`rebuild` 后另运行 `atlas`、`gap`。`validate` 只读重算并逐字节比较，缺失或不一致时提示运行对应命令。

地图日期优先取 `python tools/vault.py atlas --date YYYY-MM-DD` 的显式参数，否则取全部历史事件中最新时间对应的 Asia/Tokyo 日期；无事件且未指定日期时显示“未指定（无事件）”，不使用系统时钟。地图注释保留日期参数，供 validate 原样重放；不传 `--date` 重新生成时恢复事件日期模式。同一数据与参数生成相同字节。

地图包含 active/draft/archived 全部知识，按 subject 分节，ID 链接到原卡。事件总数包含 question/review/void/selfcheck 及作废历史；AI 自检另外列数，待答数只来自真实 question。一句话取正文首个 `##` 段落第一句，最多 60 个字符；无可用内容显示“—”。阶段和下次复测按现有算法只读重算，不能视为新学习证据。

地图最多 400 行、UTF-8 60,000 字节，表头与末尾提示也计入。超限时先按 priority 降序、stage 升序、next_review 升序取可容纳的前缀，再按学科分组；未设置复测日期的排在有日期项之前，同值按 ID 排序。末尾注明未列出数量及完整索引入口，未列出不代表未学。

对同一仓库实行单写入者。Git 推送使用正常快进更新或基于已读提交的条件更新；出现远端变更就重新读取并合并，不强制覆盖。恢复旧知识时保留后来的真实练习记录，随后重建统计。

## 边界与后续扩展

### 覆盖驱动的 study

[Syllabus](vault/system/Syllabus.md) 由用户所有，AI 不自行改大纲或重要度。卡片用 `syllabus: [CH-01, CH-05]` 多对多关联，缺省为 `[]`。`gap` 只生成 [gaps](vault/system/gaps.md)：无卡且重要度≥4 为 P0，仅 draft 为 P1，有 active 但所有 active 的 stage<2 为 P2；存在 active 且 stage≥2 则单独标明。archived 不算覆盖，比例按节点去重，不表示整章内容齐全或掌握。

study 按 P0 → 库内同义查重 → 检索资料 → 原件入 raw → draft 卡 → 2–5 题闭卷 AI 自答 → selfcheck → 达 2/3 且来源有效才 active → 重建地图/缺口 → 验收后一次提交。详见 [AI 作业规范](AGENTS.md)。无 P0 则报告；这不是后台任务。

selfcheck 与用户练习隔离，不创建普通 question/review，不修改任何 review_*、stage 或复测日期。题目、独立自答、评分和错因保存在 SC 事件正文；仅采用当前 revision 最新、未作废的自检。失败不能用旧成功掩盖，实质改正文后必须为新版本重新自检。四张起始 active 卡只保留原版本和连续 active 历史的迁移兼容，没有伪造历史自检。

`validate/check` 拒绝无有效自检的新 active 卡，并只读检查 gaps 是否过期；`draw/gap` 也校验自检准入。CI 的前置 check 保留，后续生成 gaps、检查差异并在失败摘要中展示。运行维护命令的顺序为 rebuild → atlas → gap → check（含 validate）→ unittest。

- **学习维护按请求执行。**没有后台 AI、定时出题或自动同步；只有 CI 在推送、PR 或手动触发时检查规范，不会代替 AI 更新学习记录。
- **考学资料会过期。**报名日期、材料和成绩要求必须写明适用年度、官方链接、核验日期；临近使用时再次核对。
- **先保证数据可靠。**知识积累后再按实际需要增加附件、全文检索或更复杂的记忆模型。换算法不必丢失事件历史。
- **连接权限独立于仓库存在。**新建私有仓库后，若 GitHub 插件看不到它，需要在插件的 GitHub 仓库授权中纳入 `study-vault`；不需要把仓库改为公开。

设计参考：[Obsidian 链接说明](https://obsidian.md/help/links)、[Obsidian 属性说明](https://obsidian.md/help/properties)。
