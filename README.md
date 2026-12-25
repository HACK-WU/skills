<div align="center">

# Skills

一套面向软件工程全流程的 AI Agent 技能集。从需求挖掘到技术设计，从代码评审到交互设计，覆盖"想清楚 → 设计好 → 写对代码"的完整链路。

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE) [![Skills](https://img.shields.io/badge/skills-69-4fc3f7)](./skills) [![Rules](https://img.shields.io/badge/rules-9-9575cd)](./rules) [![req CLI](https://img.shields.io/badge/req%20CLI-0.2.0--beta-81c784)](./scripts)

</div>

---

## 📑 目录

- [🚀 快速开始](#quickstart)
- [✨ 特性](#features)
- [🔄 设计流程](#workflow)
- [🧩 技能一览](#skills-index)
- [📜 规则](#rules)
- [📦 需求管理 CLI](#req-cli)
- [🗂️ 项目结构](#structure)
- [📚 文档导航](#docs)
- [🌟 其他优秀项目](#projects)
- [🤝 贡献](#contributing)
- [📄 许可证](#license)

---

<a id="quickstart"></a>
## 🚀 快速开始

一条命令将全部技能安装到目标项目（Linux / macOS）：

```bash
curl -fsSL https://raw.githubusercontent.com/HACK-WU/skills/master/scripts/skill-install.sh | \
  bash -s -- -t /path/to/your-project
```

也可以指定安装源，安装其他项目的 skill：

```bash
bash skill-install.sh install --repo anthropics/skills -t /path/to/your-project
# → 只把 anthropics/skills 的技能装到目标；多个 --repo 共享同一管理源（默认 HACK-WU/skills），
#    同步范围 = 本次指定的仓库，不会把管理源里其他仓库的 skill 带过去
```

### 管理已装技能

安装器用子命令管理已装技能（管理源 `~/.hackwu-skills/`，多目标同步）：

| 命令 | 作用 |
|------|------|
| `install`（默认） | 安装/更新 skill 到目标目录 |
| `update` | 更新管理源已装 skill 的最新版本并同步目标 |
| `remove <names>` | 从管理源删除 skill 并同步删除所有目标 |
| `prune` | 清理目标中不属于其来源的 skill（默认预演，`-y` 执行） |
| `self-update` | 更新**脚本自身**到最新版本（默认每次运行已自检，发现新版只提示） |
| `list` | 查看已装 skill（含来源仓库），支持 `--repo` 过滤 |

> **脚本自更新**：每次运行自检一次（24h 节流），发现新版本**只提示不覆盖**（提示里给出更新命令）；要更新执行 `self-update`。管道执行（`curl | bash`）与 git 工作树内的副本不检查也不覆盖。

```bash
# 安装（默认命令，可省略 install）
bash skill-install.sh install -t ~/project-a            # 安装默认仓库全部技能到目标
bash skill-install.sh install -n code-review -t ~/app   # 只装指定 skill

# 更新：只更新已装的，不追加新 skill（同步范围 = 各目标自己的来源记录）
bash skill-install.sh update                             # 更新并同步所有已记录目标
bash skill-install.sh update -n code-review -t ~/app     # 限定 skill 与目标
bash skill-install.sh update --repo anthropics/skills    # 只更新指定仓库

# 查看：先列仓库来源，再按仓库分组列 skill
bash skill-install.sh list
bash skill-install.sh list --repo anthropics/skills      # 只显示该仓库的 skill

# 删除：管理源 + 所有目标同步删除
bash skill-install.sh remove code-review,design-craft

# 清理：删除目标中"装过但不属于其来源"的 skill（预演 → -y 执行）
bash skill-install.sh prune
bash skill-install.sh prune -t ~/app -y
bash skill-install.sh prune -t ~/app --repo HACK-WU/skills -y   # 显式指定期望来源并纠正记录
```

> 参数：`-t <path>` 目标目录（可多次）；`-n <names>` 指定 skill（逗号分隔）；`--repo <owner/repo>` 安装源 / 同步范围 / 过滤仓库（默认 `HACK-WU/skills`）；`--no-record` 临时安装（仅 `install`；隔离安装，不进共享池、不写 skill 记录）；`-y` 让 `prune` 真正执行删除。Windows PowerShell 用 `-Target` / `-NameFilter` / `-Repo` / `-NoRecord` / `-Yes`。完整参数见[安装指南](./docs/installation.md)。

也可以直接使用 [`npx skills`](https://skills.sh/) 安装（无需本仓库脚本）：

```bash
# 安装全部技能到当前目录的 skills/
npx skills add HACK-WU/skills --agent openclaw -y

# 只安装指定技能
npx skills add HACK-WU/skills --skill code-review design-craft --agent openclaw -y
```

> `--agent openclaw` 将技能写入当前目录 `skills/`。直接使用 `npx skills` 不生成管理源，无法用本仓库脚本的 `update` / `remove` / `list` 持续跟踪——如需后续管理，请用上方 `skill-install.sh`。

安装后即可在对话中触发技能，无需其他配置：

- "帮我分析这个需求" → `requirement-mining`
- "review 这个提交" → `code-review`
- "排查这个 bug" → `debug`

> Windows / PowerShell 及完整参数说明见[安装指南](./docs/installation.md)。

<a id="features"></a>
## ✨ 特性

- **覆盖全流程**：需求挖掘 → 技术设计 → 代码骨架 → 编码实现 → 质量保障 → 实现总结，一条链路打穿
- **可串联使用**：技能按下方设计流程图组合成完整流水线，支持"返回修改"回环与随时查阅的模块知识资产
- **可并行交付**：需求较大时走 `delivery-slicing` 路线——先由架构阶段交付**骨架**（接口桩 + 语义契约 + 挂载点 + 清单/模型定稿 + mock），再切成**目录互斥**的砖头包，即可分到多个对话窗 / 多个 IDE 手工并行实现（各窗口只填实现体、契约只读、越界即停），最后由 `integration-merge` 统一拼接（拒收门 → 合流 → 装配验证 → 语义验收 → 逐片回滚）
- **需求可管理**：内置 `req` CLI，以编程方式管理需求元数据（增删改查、归档、依赖追踪）
- **规则与技能互补**：附带 AI 协作规则（GitNexus 强制规则、自动审查闭环、任务分级委派）

<a id="workflow"></a>
## 🔄 设计流程

这些技能可以串联使用，自上而下形成完整的设计-开发流程（实线为主链路，虚线为"返回修改"回环；中部"模块知识资产"随时可查、可建）：

```mermaid
flowchart TD
    subgraph PRE["🔍 设计前置"]
        direction LR
        RM["requirement-mining<br/>理解需求"] --> DD["dependency-docs<br/>整理第三方依赖"] --> CS["code-survey<br/>代码现状调研"] --> DV["demo-verify<br/>验证风险点原型"]
    end

    subgraph DESIGN["✏️ 设计阶段"]
        direction LR
        ID["interaction-design<br/>设计交互层"] --> UID["ui-designer<br/>UI 视觉设计"] --> WB["work-breakdown<br/>拆成独立切片"] --> DFM["data-flow-model<br/>数据建模 + 流图"] --> DB["design-brief<br/>总体方案（可选）"] --> DC["design-craft<br/>技术设计"]
    end

    SR["🎭 场景推演 · scenario-rehearsal<br/>模拟真实场景验证可行性"]
    DR["🔎 设计评审 · design-review<br/>评审设计文档"]
    D2C["🏗️ 骨架生成 · design-to-code<br/>代码骨架 + 契约级注释（task-dispatch 并行）"]
    DS["🧱 交付切片 · delivery-slicing<br/>砖头包 + 批次（跨会话 / 跨 IDE 并行路线）"]
    CI["⌨️ 系统化编码 · code-implement<br/>批量编码 + 契约验证（含并行窗口模式）"]
    IM["🔗 集成合流 · integration-merge<br/>拒收门 + 合流 + 装配验证 + 语义验收"]

    subgraph QA["🧪 质量阶段"]
        direction LR
        CRV["code-review<br/>代码审查内核<br/>（定档与接力由 auto-review 编排）"] --> CH["challenger<br/>二次质疑"] --> TP["test-planner<br/>测试验证"] --> AV["acceptance-verify<br/>功能/模块验收"]
    end

    IR["📊 实现总结 · implementation-report<br/>记录最终效果与偏差"]

    subgraph EXPERT["📚 模块知识资产（随时可查 / 可建）"]
        direction LR
        EL["expert-lookup<br/>查现成专家"] -. 没有则新建 .-> ET["expert-team<br/>并行深挖模块"] --> EA["expert-audit<br/>使用者视角验收"]
        EA -. 沉淀可复用 .-> EL
    end

    PRE --> EXPERT --> DESIGN --> SR
    SR -. 返回修改 .-> DESIGN
    SR --> DR
    DR -. 返回修改 .-> DESIGN
    DR --> D2C --> DS --> CI --> IM --> QA --> IR

    classDef pre fill:#e3f2fd,stroke:#1976d2,color:#0d47a1
    classDef design fill:#f3e5f5,stroke:#7b1fa2,color:#4a148c
    classDef verify fill:#fff3e0,stroke:#ef6c00,color:#e65100
    classDef code fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef qa fill:#ffebee,stroke:#c62828,color:#b71c1c
    classDef report fill:#eceff1,stroke:#546e7a,color:#263238
    classDef expert fill:#e0f2f1,stroke:#00897b,color:#004d40

    class RM,DD,CS,DV pre
    class ID,UID,WB,DFM,DC design
    class SR,DR verify
    class D2C,DS,CI,IM code
    class CRV,CH,TP qa
    class IR report
    class EL,ET,EA expert
```

<a id="skills-index"></a>
## 🧩 技能一览

69 个技能按用途分为 4 类。每个技能触发方式见对应 SKILL.md 的 frontmatter description。

### 需求与设计

| 技能 | 作用 | 触发词 |
|------|------|--------|
| **[product-manager](./skills/product-manager/SKILL.md)** | 站在产品经理视角的四模式能力：M1 需求定义（编排 `requirement-mining` + `negative-requirement`，**先出「产品预期」经用户确认再做细致分析**——轻量调研后 ≤25 行讲清理解 / 行为 / 取舍 / 成功标准 / 待拍板项，涉及交互 · 数据流 · 复杂逻辑时配流程图 / 数据流图 / 状态图；确认后才做**需求缺口六维回扫**并出需求报告）、M2 已实现产品的体验走查（六维 + Kano/价值×成本排优先级）、M3 从代码推演缺失功能（证据三级制防臆造）、M4 前端界面视觉走查（能力探测自动降级：自动截图 / 请用户上传 / 静态推演）；发现属其他 skill 职责的问题时**主动接力**（UI 方案 → `ui-designer`、Bug → `debug` 定位，改码前停）；界面类结论**必附基本 UI ASCII 图**（`ui-to-ascii`），关系表达善用文字树；最终结论必附**实施可行性 + 复杂度**（可实施/有条件/待验证/阻塞 四档；复杂度四维取最高 + 主导维度，不参与优先级公式） | "站在产品角度看看"、"体验一下这个产品"、"还能优化什么"、"还缺什么功能"、"看看这个页面怎么样" |
| **[requirement-mining](./skills/requirement-mining/SKILL.md)** | 深度挖掘真实需求，打穿表象找根因，转译为技术需求清单；分析阶段即给出「现状 → 预期」图示（Mermaid/ASCII）呈现流程、数据流、UI 变化；集成 CRUD 脚本持久化；快速实现路径默认交接 `plan-track` 建档 | "我想做一个xxx"、"帮我分析需求"、"这个流程改动前后是啥样" |
| **[interaction-design](./skills/interaction-design/SKILL.md)** | 设计人机交互层——谁在用、怎么操作、看到什么、出错怎么办 | "设计一下怎么用"、"交互怎么设计" |
| **[ui-designer](./skills/ui-designer/SKILL.md)** | 设计界面视觉方案（页面结构、布局栅格、组件状态、配色、字体、响应式），先出 **ASCII 布局图定稿（demo 前置闸门）**，可按场景加载外部风格工具库（taste-skill / anthropics/skills），并编写零构建可运行的 HTML demo；可复用项目级视觉参考库（`ui-tools/design-reference/`），优先用已有组件库 + 主题 token，按参考重实现而非复制；**demo 确认后归档到需求目录 `demo/ui/{slug}/` 并登记确认版本、转为实施期只读基线**；**把 demo 落地到前端时只改前端代码、按项目栈重实现（不照搬 demo）、优先复用既有组件、数据一律 mock 不调真实接口** | "设计这个界面"、"页面怎么布局"、"写个 HTML demo"、"把 demo 应用到前端" |
| **[work-breakdown](./skills/work-breakdown/SKILL.md)** | 将需求拆分为完全独立的垂直切片工作项，每个切片贯穿所有层 | "拆成独立任务"、"怎么并行开发" |
| **[data-flow-model](./skills/data-flow-model/SKILL.md)** | 构建 ER 图和数据流图，支持并发/分布式/实时流/批处理等场景分析 | "画 ER 图"、"数据怎么流"、"设计数据模型" |
| **[design-brief](./skills/design-brief/SKILL.md)** | 产出**给人看的总体方案**（单份、选型级 + 关键机制级、≤2 次停顿）：背景目标、协作一览图 + **端到端执行流（AS-IS 问题标注 🔴瓶颈/🐛缺陷 + TO-BE 回标消除项）**、**关键代码设计（伪代码 ≤5 块）**、关键选型与理由、分期、风险，供产品 / 其他开发者拍板方向并让技术评审者验证机制成立性；确认后可接力 design-craft 做契约级详细设计（作为其阶段 0 成熟度输入） | "出个总体方案"、"先给大家看一版方案"、"方案评审前的方案" |
| **[design-craft](./skills/design-craft/SKILL.md)** | 将需求描述转化为面向技术评审的设计文档，默认多文档结构；按**停顿三档**（快速 / 标准 / 严谨）决定问用户几次，不再逐阶段强制确认；涉及页面样式 / 布局时**先出 ASCII 布局图并经用户确认**（阶段 2.4）；落盘后跑 `designgate.py` **机械门禁**并把**语义评审交接给编排层**（不再自带"评审→自动改文档→再审"3 轮循环）；需求较大时按阶段 5.5 / 6 交付**模块划分 + 11 项骨架清单 + 实施计划**（细则拆到 `DELIVERY_PLAN.md`） | "写设计文档"、"帮我设计"、"dd" |
| **[negative-requirement](./skills/negative-requirement/SKILL.md)** | 从正向需求出发分析负向场景，设计程序的检测、恢复和引导策略 | "错误处理"、"异常场景"、"边界情况" |
| **[api-design](./skills/api-design/SKILL.md)** | 基于设计文档生成详细的 API 设计文档，含完整接口契约和错误码定义 | "设计 API"、"接口设计"、"api design" |
| **[frontend-api-guide](./skills/frontend-api-guide/SKILL.md)** | 将 API 设计转化为前端可直接编码的调用流程文档，含 UI 映射和错误处理速查 | "生成前端 API 文档"、"API 调用流程" |
| **[demo-verify](./skills/demo-verify/SKILL.md)** | 针对设计中的风险点构建验证原型，确认可行后再投入开发（复杂需求自动触发） | "先做个 demo 验证"、"试试看" |
| **[reframe](./skills/reframe/SKILL.md)** | 反锚定的方案重生成：把现有实现从思考输入中剥离，按透镜清单（删除层/原生层/数据侧/时机/问题重框/推翻重来）强制发散 ≥3 条结构异质路线，再拉回真实约束（可行性四档+复杂度四维+影响面）评估换路值不值，输出新路线 vs 维持修补对照表。debug/perf 方案同质或根因在结构层时自动转接（介入信号 SSOT 在本 skill）；只出方案不改码 | "另辟蹊径"、"换个思路"、"跳出框框重新想"、"重新设计会怎么做" |
| **[design-review](./skills/design-review/SKILL.md)** | 设计文档评审的**语义内核**：结构齐备 / 命名 / 接口名交叉引用（存在性，不比对签名文本）/ DAG 成环 / 链接可达等机械项交 `scripts/designgate.py`（基线运行时解析 `design-craft/SUB_TEMPLATE.md`，不再手工同步快照），LLM 只管信息密度、技术挑战、体验与跨文档一致性；分**被编排 / 独立**两种形态，不再自动改文档 | "评审设计"、"review 设计文档" |
| **[scenario-rehearsal](./skills/scenario-rehearsal/SKILL.md)** | 模拟真实使用场景推演，支持设计文档（验证设计点可行性）、需求文档（验证需求完整性/一致性/验收可达）与 Skill（验证触发准确性等质量维度）三种模式 | "推演一下这个设计"、"推演一下这个需求"、"推演一下这个 skill" |
| **[request-guard](./skills/request-guard/SKILL.md)** | 在用户突然提出修改请求时快速检查合理性，防止被突发奇想带着跑 | "改一下"、"改成"、"优化一下" |
| **[implementation-report](./skills/implementation-report/SKILL.md)** | 需求完成后生成实现总结报告，记录最终实现效果和偏差 | "生成实现报告"、"记录完成情况" |
| **[dependency-docs](./skills/dependency-docs/SKILL.md)** | 设计前识别并整理第三方依赖文档，每个依赖独立成文，≥2 个时 task-dispatch 并行收集 | "整理第三方依赖"、"收集 API 文档" |
| **[code-survey](./skills/code-survey/SKILL.md)** | 设计前对代码库按需调研 13 个维度，ki 优先，≥2 个维度时 task-dispatch 并行搜索；**复杂需求强制调研并落盘**（设计前置硬门，不以"上下文成熟 / 用户熟悉代码"豁免；判定口径单源于该 skill） | "代码调研"、"了解现有代码" |
| **[design-to-code](./skills/design-to-code/SKILL.md)** | 从设计文档生成代码骨架+契约级注释，同批顺序无关时 task-dispatch 并行加速；**前端页面骨架（壳）分支**：按归档 demo 铺生产栈静态页面（结构 + 样式 + 数据接入点），只等接口契约定稿、不等后端实现，可与后端骨架并行 | "生成代码骨架"、"搭骨架"、"铺前端壳" |
| **[code-implement](./skills/code-implement/SKILL.md)** | 系统化地从骨架填充实现，参考 code-survey + dependency-docs，分批编码 + 契约验证；含**并行窗口模式**（只填实现体、契约只读、越界即停）；**前端壳只填「数据接入点」**，不重排结构 / 不重调样式 | "编码实施"、"填充骨架"、"实现代码" |
| **[delivery-slicing](./skills/delivery-slicing/SKILL.md)** | 把交付拆成**目录互斥**的砖头包并定批次；**判据层（依赖分级 / mock 可行性 / 互斥 / 批次）串行与并行共用**，并行专属细则（骨架核验与预演、六件套、调度与环境隔离）拆到 `PARALLEL_PACKAGING.md` 按需加载；准入门=1 条硬门（独立工作副本）+ 4 条成本提示 | "切成可并行的砖头"、"拆给多个窗口并行做" |
| **[integration-merge](./skills/integration-merge/SKILL.md)** | 把并行产出的 N 个砖头**合流成可交付版本**：前置校验 → **片级验收**（独立验收方逐片核验验收项，只判定不修改）→ 6 项机械拒收门（越界 / 契约未改 / 依赖方向 / mock 残留 / 契约基线 / **桩残留**）→ 按 DAG 分批合流（主干常绿）→ 装配验证（契约测试**对真实实现**重跑 + 挂载点测试）→ 语义验收（契约 10 项 + 数据守恒 + 负向场景 + 关键路径 e2e）→ 逐片回滚（含重做闭环） | "拼接"、"合并各窗口产出"、"集成合流" |
| **[module-teach](./skills/module-teach/SKILL.md)** | 系统讲解代码，两类对象——**模块讲解**（能力大纲→代码 wiki→功能推演→数据流）与**变更讲解**（commit / PR / 任意 diff 范围：变更大纲→逐处解读→影响面→意图与权衡）。设正确性核对质量闸门与 course-reviewer 双视角评审，产出 Markdown 学习材料（Mermaid 内嵌 + 复杂图 SVG 独立文件） | "讲讲这个模块"、"学习代码"、"帮我搞懂这块代码"、"讲讲这个 commit/PR 做了什么"、"这个改动是什么意思" |
| **[project-atlas](./skills/project-atlas/SKILL.md)** | 把项目的架构、核心链路、后台进程、配置与指定模块数据流，做成**配置驱动的可切换视图知识地图**：框架 `framework/index.html` 自带内置示例（双击即有效果页），放一份 `atlas.config.json` 即按配置渲染——**换 JSON 刷新即生效，不改一行代码**；图源由 `archify` 产出并导 SVG，节点可点开对应源码片段（脚本采集 + nav/pages/SVG/snippets 三方对齐校验）。**不画图**（图源交 `archify`），产物不入 git，需要分发时可导单文件 | "项目知识地图"、"架构图集"、"模块数据流"、"atlas" |

### 代码质量

| 技能 | 作用 | 触发词 |
|------|------|--------|
| **[code-review](./skills/code-review/SKILL.md)** | **代码审查内核**：以语义一致性（意图 vs 实现，0.1~0.10）与问题归属判定（`阻塞 = 归属 ∈ {🟥,🟧} 且 🔴`）为核心；**审查深度由调用方档位决定，本 skill 不维护第二套阈值**；动态验证落 `$TMPDIR`、**工作树零写入**；报告「过程在前、结论在后」，只出可复核的分级问题清单。独立调用时自带最小闭环（全绿才质疑 / 修复清单 / 前端走查交接单） | "review 这个提交"、"code review" |
| **[ocr-review](./skills/ocr-review/SKILL.md)** | 面向复杂改动的 OCR 补充审查编排：复杂度门禁（非复杂停下告知，不产生 OCR 调用）；按规模分档设置 token 硬预算、`effort`、`max-tools` 并按需开启 `--analysis`；复用 `open-code-review` 执行，不使用 `--preview`；对 OCR 评论逐条 challenge 核验（确认/不确定/误报）后按 `code-review` 格式输出，附原始结果路径与用量 | "ocr review"、"OCR 复审"、"复杂改动 review" |
| **[debug](./skills/debug/SKILL.md)** | 系统化排错，运行时证据驱动的复现→假设→验证→定位→**方案**闭环；**默认不改代码**，产出根因 + 可执行解决方案（五要素）+ 多 Bug 分批实施建议（独立 commit + 独立验证判据），仅用户明确要求或低风险自决时落地；本地无法复现的线上 Bug 支持人工代执行的只读取证、证据固定（`.debug/`）与可选排查报告，并提供只读自查脚本；方案可交 code-change-impact 评影响面 | "排查这个 bug"、"debug 一下"、"线上 Bug 本地复现不了"、"给我修复方案先别改" |
| **[challenger](./skills/challenger/SKILL.md)** | 质疑者，对代码变更/设计文档/分析报告进行二次质疑，代码支持三种策略、设计文档与报告复用设计质疑策略 | "质疑这个修复"、"质疑这个设计"、"二次审查" |
| **[auto-review](./skills/auto-review/SKILL.md)** | 按风险买证据的审查闭环：T0 机械门禁（`scripts/mdgate.py`；设计文档另加 `design-review/scripts/designgate.py`，均 0 LLM）每次写入即跑；语义审查在交付边界触发，按「错误代价 × 可逆性」定档 T1–T3 —— 独立视角取代自我续轮、全绿结论才 challenger、收敛判据定停 | "审一下这次改动"、`--review-now` |
| **[test-planner](./skills/test-planner/SKILL.md)** | 自动生成结构化测试计划，支持需求文档/设计文档/API 设计三种来源模式 | "生成测试计划"、"从设计生成测试"、"API 契约测试" |
| **[code-change-impact](./skills/code-change-impact/SKILL.md)** | 代码修改影响分析（通用），双模式：**事前评估**（改码/设计之前划影响面 + **复用盘点** + 公共件**接入节点图**，防止重复造轮子与漏改接入方）与**事后分析**（改动已存在时判意图是否达成、牵连哪些调用方、回归风险与测试建议）；按改动性质分流五类策略（缺陷修复/行为等价优化/能力新增/契约变更/数据与状态变更） | "分析 bug 影响"、"这次改动会影响谁"、"评估修复风险"、"改之前先看影响"、"改了这里要连带改什么" |
| **[performance-analysis](./skills/performance-analysis/SKILL.md)** | 接口/请求链路性能专项分析：盘点现有证据（火焰图/APM/压测/慢查询）与代码，八层定位瓶颈；支持**双样本差分**（一快一慢两份数据，先变量对齐再 Δ 分解），量化收益上限与推荐指数；性能不佳时输出两条路建议（技术优化 + 产品侧调整：**退让型**牺牲部分功能换性能 / **改进型**修原设计缺陷实现体验与性能双升，均交 product-manager 分析），产出带目录索引、只画「卡在哪」的图（含 **gantt 关键路径**）、**第四/五章用文字树**（调用链 / 改前改后）表达、决策路径与优化建议不画图、每条建议带**推荐指数与预期效果**的面向开发/产品的报告 + 验证计划 | "性能分析"、"为什么这么慢"、"接口 RT 高"、"性能优化"、"出份性能报告"、"容量评估"、"两份数据对比"、"优化前后对比" |
| **[api-testing](./skills/api-testing/SKILL.md)** | 基于 httpflex-py 的 HTTP API 自主测试，自动解析接口描述、生成客户端、设计用例矩阵并断言 | "测试 API"、"自动化接口测试"、"验证接口" |
| **[e2e-testing](./skills/e2e-testing/SKILL.md)** | 对真实运行系统执行端到端验证，按业务旅程编排多类型步骤，验证跨组件终态 | "端到端验证"、"真实链路测试"、"跑一遍完整流程" |
| **[acceptance-verify](./skills/acceptance-verify/SKILL.md)** | 功能/模块级交付前验收：指标清单驱动逐条核验，三层证据（已有套件为基础 + 临时场景测试与 e2e 为重点），只判定不修改代码，产出锚定 commit 的验收报告并支持二次验收。**含「片级验收模式」**（被测对象为一个砖头包，由 `integration-merge` 阶段 0.5 调用；不起容器、不进 L3）。**默认模式低频，仅显式调用**（不参与自动技能匹配，须人工发起） | "验收这个功能"、"验收一下这个模块"、"复验"、"acceptance test"、"acceptance verify" |
| **[online-verify](./skills/online-verify/SKILL.md)** | 上线前用**线上只读数据**验证改动依赖的前提是否成立：把改动拆成逐条可判定的验证项（存量兼容 / 新旧结果一致 / 异常分布 / 边界），生成只读执行包并复用 `debug` 的只读安全模型与 `check_readonly.py` 安检（`BLOCK` 不发；`debug` 未安装时降级只出离线验证项清单）；默认用户在自己已登录线上会话代执行并原样回传，按 marker → 环境/版本 → 结构 → 语义 → 完整性 → 前后一致 对账（不符判无效轮，连续 2 轮停）；逐条给 `✅ 通过 / ❌ 不通过 / ❌ 证据无效 / ⚪ 未验证` + 证据台账（`.verify/`）；只判定不改码、不写数据、不查根因（交 `debug`）、不做性能压测（交 `performance-analysis`） | "线上数据验证"、"只读验证改动"、"上线前查线上数据"、"本地测不了验线上" |
| **[frontend-walkthrough](./skills/frontend-walkthrough/SKILL.md)** | 对已有前端页面做**真实操作走查 + 隐藏缺陷推演**：A/B/C 取证档位自适应（浏览器实操 / 用户提供画面 / 纯静态）并如实降级声明；先读代码穷举入口与八态状态矩阵（白盒规划），再用两条腿挖隐藏缺陷——**A 腿「异步态 × 动作」矩阵**（接口未返回/失败/乱序时继续操作、重复提交、竞态覆盖、状态串台）+ **B 腿十类缺陷族**（状态一致性 / 生命周期副作用 / 表单输入 / 边界计算展示 / 权限安全 / 路由导航 / 集成发版白屏 / 环境兼容 / 错误兜底），每条假设回实操定向复现（时序类推演 🟡、复现才 🟢，写法缺失类代码即 🟢）；**支持定向模式**——接手 `code-review` 交接单，只走改动面 + 一步下游，按改动性质裁维度（纯交互逻辑跳过布局样式，裁掉的维度必须写理由）；**走查前先出「功能回归清单」**（改动 → 受影响功能：调用方/数据消费方/共享能力/页面入口，≤12 项、用户语言），走完逐项闭环（✅ 须附证据 / ❌ 转发现 / ⚠️ 写原因，留空即未完成）；加载性能做到体检级（深入交 `performance-analysis`），五类发现合并为一张带证据清单，按用户视角 + PM 视角（Kano/价值×成本）排序；有 `ui-tools/design-reference/` 时以其为视觉基线（只读，漂移按有意偏离/实现误差/参考过时分类） | "前端走查"、"体验一下这个页面"、"点一遍看看"、"前端页面有什么问题"、"找出这个页面的隐藏 bug"、"接口慢或挂了会怎样"、"前端还有哪些常见坑"、"这次改动的前端部分验一下" |
| **ki-memories**（仓外 skill：`/root/knowledge-indexer/skills/ki-memories/SKILL.md`） | ki 记忆**唯一入口**（原 `ki-search-first` / `ki-memory-lookup` / `ki-memory-write` / `ki-search` 合并而来）：§2 `ki_recall` 主路径（不知读哪篇）、§4 `ki_search` 四步走兜底、§5 目录直查（决策记录 / 待生效变更）、§6 写入（默认只读，需授权、`ki_sync_relation` 系）、§7 落点（专题记忆 / 接口信息 / 数据流 / 决策记录 / 错误库 / 待生效变更等） | "查记忆"、"当初为什么这么定"、"写 ki 记忆"、"遇事不决 ki-memories" |

### 质量与优化

评审、优化、专家资产与方案沉淀等质量治理能力：

| 技能 | 作用 | 触发词 |
|------|------|--------|
| **[review-panel](./skills/review-panel/SKILL.md)** | 启动多角色评审团进行方案评审 | "评审团评审"、"review panel" |
| **[content-simplifier](./skills/content-simplifier/SKILL.md)** | 精简 skill 和 rules 文件内容，识别冗余，优化决策流程清晰度 | "精简skill"、"优化rules"、"清理冗余" |
| **[skill-amplifier](./skills/skill-amplifier/SKILL.md)** | 执行模式增强器，将目标 skill 能力拆成多个评估维度交子 Agent 并行深调研，汇总后主 Agent 交叉复核再出结论 | "放大执行"、"拆维度并行审查"、"深度模式跑一遍" |
| **[code-optimizer](./skills/code-optimizer/SKILL.md)** | 对存量代码做优化空间扫描（重复冗余/结构抽象/可读性/健壮性模式），发现锚定「位置→现状→更好形态」，只产建议不改文件 | "优化这段代码"、"有什么优化空间"、"怎么改进这段逻辑" |
| **[harness-review](./skills/harness-review/SKILL.md)** | 对项目 AI 工作流配置做五维轻量体检，按证据状态阶梯评分（存在≠被用≠有效），零依赖纯 Markdown | "体检一下工作流"、"harness review"、"评估 AI 配置" |
| **[ecosystem-review](./skills/ecosystem-review/SKILL.md)** | 评审技能生态（skills/rules/memories/agents）的整体一致性、冗余健康度、资产定位与触发链闭环，甄别"有意冗余"（提注意力）vs"有害重复/冲突" | "评审技能生态"、"体检技能体系"、"ecosystem review"、"三层一致性检查" |
| **[expert-solution-workflow](./skills/expert-solution-workflow/SKILL.md)** | 资产复用工作流总门（前置路由）：区分「业务专家团」（领域地图，用时需读代码确认）与「解决方案」（场景菜谱，可直接照做）两类资产的本质差异；业务模块类问题 → expert-lookup，具体技术问题 → solution-lookup，沉淀时按可复现场景 → solution-capture、可复用模块 → expert-team 分流 | "有没有现成方案"、"查专家"、"沉淀一下"、"记录解决方案"、"建专家团" |
| **[expert-lookup](./skills/expert-lookup/SKILL.md)** | 查找并复用已沉淀的业务专家资产包，通过语义匹配定位可复用的分析框架 | "查找专家"、"复用分析框架"、"有类似分析吗" |
| **[expert-team](./skills/expert-team/SKILL.md)** | 派出多专家子 agent 并行深挖业务模块，各自独立分析后合并成完整画像 | "深挖模块"、"专家团队分析"、"并行分析" |
| **[expert-audit](./skills/expert-audit/SKILL.md)** | 站在零上下文使用者视角审查 expert-team 专家资产的可读性与格式合规（R1–R7/CR1–CR16/INDEX），格式问题自动修复 | "核对专家团"、"审查专家资产"、"expert audit" |
| **[loop-discovery](./skills/loop-discovery/SKILL.md)** | 沉淀路由门：新建 skill/rule/solution/memory 前先过证据门→覆盖阶梯→载体选择三步检查，避免重复建设与载体过重 | "要不要沉淀"、"建个 skill 吧"、"loop discovery" |
| **[solution-capture](./skills/solution-capture/SKILL.md)** | 将解决非平凡问题的过程沉淀为可复用的解决方案 skill，存入 .solutions/ | "记录这个方案"、"沉淀一下"、"保存解决方案" |
| **[solution-lookup](./skills/solution-lookup/SKILL.md)** | 查找并复用已沉淀的解决方案 skill，通过关键词匹配定位 .solutions/ 中的方案 | "有没有类似方案"、"之前怎么解决的"、"查找方案" |

### 开发与工具

文档生成、技能创建、记忆管理、任务调度等开发辅助能力：

| 技能 | 作用 | 触发词 |
|------|------|--------|
| **[document-writer](./skills/document-writer/SKILL.md)** | 为项目生成高质量 README 及子文档，根据项目类型自动选择策略 | "生成 README"、"写项目文档" |
| **[create-rules](./skills/create-rules/SKILL.md)** | 引导创建符合规范的 AI 规则文件 | "创建规则"、"写一个规则" |
| **[create-skill](./skills/create-skill/SKILL.md)** | 引导创建新的 Agent Skill | "创建 skill"、"写一个技能" |
| **[create-sub-agent](./skills/create-sub-agent/SKILL.md)** | 指导用户创建符合规范的自定义子 Agent（agent.md + rules/ + skills/） | "创建子agent"、"新建agent" |
| **[memory-creator](./skills/memory-creator/SKILL.md)** | 指导 AI 生成简洁的记忆内容描述 | "记住这个"、"创建记忆" |
| **[migrate-to-codehub](./skills/migrate-to-codehub/SKILL.md)** | 从其他项目提取优秀设计，迁移到 CodeHub | "迁移到 CodeHub" |
| **[requirement-doc-store](./skills/requirement-doc-store/SKILL.md)** | 需求相关文档通用存储规范，按文档类型自动决定存储路径 | 需求文档落盘时自动触发 |
| **[task-dispatch](./skills/task-dispatch/SKILL.md)** | 将编码任务拆分为子任务并行分配给子 agent，主 agent 合并集成 | "并行开发"、"拆分子任务并行执行" |
| **[plan-track](./skills/plan-track/SKILL.md)** | 复杂任务的执行台账：`.plans/` 下建 plan.md（目标/完成判据/**检查点**/工作项+证据/**决策记录**）与 checklist.md（自评审清单），执行中按证据更新、**到检查点先回看方向**、完成后逐条自评审；由 plan-track 规则识别场景后调用（也可用户直接要求，或由上游 skill 交接，如 requirement-mining 快速实现路径），纯文件操作、零外部依赖、不绑定上下游 | "列个计划"、"创建计划文档"、"跟踪进度"、"做完自检" |
| **[topic-teach](./skills/topic-teach/SKILL.md)** | 教学通用知识主题（k8s/docker/Python 等技术与投资/理财等非技术领域），产出含类比、Mermaid 图与 SVG（含数据流全链路图）的学习材料，支持课程制/速览双模式、大纲教学效果推演、环境准备课、课级应用实战（按需配套、第四幕渐进演进、每步一张分步设计图）、多角色主题拆子教程、结课综合实战项目、实战经验与排障速查手册、场景解法库（设计题独立成册：多解法 + 代码 + 替代路线 + 结构变化必配设计图）、源码解析（按需配套 · 独立成册：读真实库源码 + 至少 1 张图）、双段质量闸门 + 源码探索（文档不足时下沉源码求证 · 求证 + 使用扩展） | "教我k8s"、"讲讲Python装饰器"、"什么是ETF"、"给我个项目练手" |
| **[ui-to-ascii](./skills/ui-to-ascii/SKILL.md)** | 把 UI 设计稿/截图转成纯文本 ASCII 框线布局图+标注存入 md（供无视觉模型查阅、可 diff），也支持按文字描述直接生成 ASCII 草图；**界面确认闸门**：页面样式 / 布局的任何编写与修改都必须先出 ASCII 图并经用户确认才可实施 | "ui to ascii"、"ui-ascii"、"把设计图转成文本"、"画个界面草图"、"改页面前先出图" |
| **[web-index](./skills/web-index/SKILL.md)** | 给需要反复查阅的网站/文档站建本地网页索引：抓 `llms.txt` / `sitemap.xml` / 导航，产出「我要做什么 → 去哪一页（含锚点）」的路由表落到 `.web-index/{site}/`（INDEX.md 登记表 + index.md 总表 + topics/ 分区）。双模式：已索引站点查表即走（消费模式，不重跑脚本），未索引站点才采集建库（建造模式）。只索引链接与用途、不镜像正文，一次性快照，配套抓取脚本 | "给这个网站建个索引"、"整理一下这个文档的链接"、"网页索引"、"web index"、"这个站后面要反复参考"、"查一下网页索引" |
| **[frontend-index](./skills/frontend-index/SKILL.md)** | 给**本地前端项目**建「页面 ↔ 接口」双向索引：扫源码提取路由（页面）→ 接口调用 → 定义处（含 file:line），产出 **`{项目根}/.fe-index/{slug}/`**（INDEX.md 登记表 + index.md + pages/ + apis/ + meta.json），支持「改接口前查影响哪些页面」与「接页面任务查用到哪些接口/组件」。核心设计：**深度即置信度**（🟢 页面自身调用 / 🟡 直接依赖 / 🔵 间接候选）、**新鲜度闸门**（记录 commit，`--check` 比对，过期先重建）、**一键重建**（零依赖脚本，AI 只补语义）、约定探测 + `.fe-index/config.json` 声明兜底。已实测 Vue2+TSX 微前端与 Angular 两个真实工程 | "前端索引"、"页面接口映射"、"改这个接口影响哪些页面"、"哪个页面调了这个接口" |
| **[backend-index](./skills/backend-index/SKILL.md)** | 给**本地后端项目**建「模块 ↔ 目录/入口/依赖/数据表」索引：扫源码提取模块（NestJS `@Module` / Django app）→ 挂载前缀 + 接口数 + **依赖与被依赖**（穷举反查）+ **表双向**（模块→表 / 表→模块）+ 非 HTTP 入口（MQ/CQRS/定时任务）+ 专家资产探测，产出 **`{项目根}/.fe-index/{slug}/`**（index.md + modules/*.md + tables.md + meta.json），`--emit-tree` 一条命令落盘、`--check` 新鲜度闸门。**刻意只做接口级之上一层**：接口清单与契约交给 `expert-team`（Step 8.3 写 ki `tags=api`）与 `05-接口.md`，不重复建设；落地为专家团的发现入口。已实测 NestJS（3183 TS 文件 / 0.5s / 125 模块 / 806 接口）与 Django（5530 PY 文件 / 1.3s / 22 模块 / 310 表）两个真实工程 | "后端索引"、"模块索引"、"后端模块地图"、"改这个模块影响谁"、"改这张表影响哪些模块" |
| **[index-lookup](./skills/index-lookup/SKILL.md)** | 代码索引（`.fe-index/`）的**统一查询入口**：按代码路径**自动判定该查前端页面索引还是后端模块索引**（登记表 `INDEX.md` 是唯一事实源，最长前缀匹配，不猜），输出 `kind`/`slug` + 新鲜度粗判 + provider 的 `--check` 校验命令 + 按 kind 的查询入口（前端 `apis/`、后端 `tables.md`）；无登记表/未命中/ git 不可用 → **明确降级**（grep），不阻塞。消费侧门面：**纯文档 skill（无脚本）**——读 `INDEX.md` → 路径最长前缀匹配 → 按类型查表；查询口径一律引用两个 provider，不复制 | "查索引"、"这段代码有索引吗"、"改这个要查哪个索引"、"index lookup" |
| **[browser-evidence](./skills/browser-evidence/SKILL.md)** | 浏览器取证能力的**统一入口**：三步探测（判平台 → 试后端 → 选型声明），后端顺序 ego-browser（**仅 macOS / Windows**）→ agent-browser（全平台、零配置、自动复用已有 Chrome/Playwright 浏览器）→ Playwright（要脚本/CI/断言时）；统一截图与录屏产物契约（文件名 + `meta.json`）与 A/B1/B2/C 档位映射（对应 walkthrough A/B/C、PM L0–L3）；探测不到即降级（用户供图 → 纯静态），**绝不自行安装/升级/下载** | "能不能截图走查"、"用哪个浏览器跑"、"取证档位怎么定"、"browser evidence" |
| **[gitnexus-index](./skills/gitnexus-index/SKILL.md)** | 管理 GitNexus 代码索引——创建（analyze 建索引）、增量更新（status 检测过期）、强制重建与修复（--force/--repair-fts/--embeddings） | "创建代码索引"、"更新代码索引"、"修复索引" |
| **[worktree-workspace](./skills/worktree-workspace/SKILL.md)** | 主区正忙时接新需求的**隔离工作树**流程：`git worktree` 建独立副本 + 不入库物料接续（`AGENTS.md`/索引 symlink 只读接续、任务态目录树内新建、环境产物按 delivery-slicing 清单）+ 本树私有 git 目录 `WORKTREE.md` 自述（不进工作区）+ **工作区锚定纪律**（`git -C`/绝对路径/每次交付回显，防"以为改树实际改了主区"）+ 收口双侧体检（未提交非忽略项/悬空 symlink/记忆未回流/分支未合流与误入库软链审计，软链须过 check-ignore 才接）→ 合流命令交用户执行（gpgsign 不代提交），体检通过才清理 | "另开一个树做"、"主区还在忙"、"工作树"、"隔离开发"、"并行开新需求" |

### 可选技能（依赖第三方）

`skills-optional/` 存放**依赖第三方 skill 或模块**才能工作的技能：技能本身由本仓库维护，但离开外部依赖就没有意义，因此单独安装，不混在主技能里分发。

与 `skills/` 的区别：

| 目录 | 外部依赖 | 默认安装 | 触发方式 |
|---|---|---|---|
| `skills/` | 无（自包含） | ✅ | 按 description 自动触发 |
| `skills-optional/` | 依赖第三方 skill / 模块 | ❌ 用 `--optional` 单独安装 | 建议仅显式调用 |

**入驻约定**：

1. 必须声明依赖哪个第三方 skill / 模块、缺失时如何提示用户
2. 缺失依赖时优雅降级，不得静默失败；**提示用户自行安装，不自动安装**
3. 建议仅显式调用——第三方 skill 的 description 常含同类关键词，自动触发易撞车
4. 一个技能一个目录，目录名 = 技能名

**安装**（`--optional` 是 `--repo https://github.com/HACK-WU/skills/tree/master/skills-optional` 的别名；PowerShell 用 `-Optional`）：

```bash
bash scripts/skill-install.sh install --optional -t /path/to/project
```

**已知限制**：不带参数的默认安装仍指向仓库根 `HACK-WU/skills`，会连本目录一起装上。要真正排除，需把默认源改为 `.../tree/master/skills`（尚未改动）。

| 技能 | 第三方依赖 | 作用 |
|------|-----------|------|
| **[archify-svg-export](./skills-optional/archify-svg-export/SKILL.md)** | [archify](https://github.com/tt-a1i/archify) + 本地 Chrome/Chromium | 把 archify 生成的图表 HTML 无头导出为 SVG，复用其内置的官方导出代码。**不自动触发**，仅显式调用 |

安装依赖示例（archify，需用户自行执行）：

```bash
curl -fsSL https://raw.githubusercontent.com/HACK-WU/skills/master/scripts/skill-install.sh | \
  bash -s -- --repo tt-a1i/archify
```

<a id="rules"></a>
## 📜 规则

> **记忆前置已无独立规则文件**：原 `rules/ki-search-first.md`（项目记忆优先）随 `ki-search-first` / `ki-memory-lookup` / `ki-memory-write` 一并下线，要求改由 `use_skill("ki-memories")` 承载（§2 主路径 / §4 兜底 / §5 目录直查），各 skill 已内联该前置步骤；常驻层面仍由 `expert-solution-workflow.md` 规则第 1 步与 `agents-memory.md` 规则兜住「先查记忆 / 主动沉淀」。

| 规则 | 作用 | 适用场景 |
|------|------|----------|
| **[gitnexus-mcp-rules](./rules/gitnexus-mcp-rules.md)** | GitNexus MCP 强制规则，指导工具选择和使用方式 | 使用 GitNexus MCP 时 |
| **[writing-pipeline](./rules/writing-pipeline.md)** | 两层触发：写入后跑 T0 机械门禁（脚本），交付边界调 auto-review 做语义审查（定档 → 独立视角 → 修复 → 复验 → 收敛判据） | 文件写入后 / 交付收尾前 |
| **[expert-solution-workflow](./rules/expert-solution-workflow.md)** | 资产复用工作流，区分"业务专家团（expert-lookup/team）"与"解决方案（solution-lookup/capture）"两类资产的本质区别与调用场景 | 遇到业务模块任务 / 具体技术问题时 |
| **[proactive-extension](./rules/proactive-extension.md)** | 解决小问题后主动联想关联功能，主动补充优化而非等用户逐个提出 | 解决小问题/小需求后 |
| **[temp-and-timeout](./rules/temp-and-timeout.md)** | 调试/验证用临时文件统一建在 workspace temp 目录且只增不删；耗时命令加 timeout 防挂起 | 调试/验证涉及临时文件、执行耗时命令时 |
| **[plan-track](./rules/plan-track.md)** | **plan 模式的场景识别与触发**：七类场景（多文件 / 多模块 / 多阶段 / 跨轮续做 / 需中途可见进度 / 前置文档落地 / 上游 skill 交接）识别到即调用 plan-track skill；并定义进入后的节奏与五条不可妥协，执行细则以 skill 为准 | 复杂任务开始前、执行中、完成后 |
| **[ui-ascii-gate](./rules/ui-ascii-gate.md)** | **界面改动先出图确认**：页面样式 / 布局的新增、修改、重设计、缺陷修复，动手前必须先调 `ui-to-ascii` 出 ASCII 图并与用户确认（常驻规则，覆盖不经过 skill 的直接命令） | 任何涉及页面样式 / 布局的编写与修改 |
| **[reuse-and-impact-gate](./rules/reuse-and-impact-gate.md)** | **复用与影响闸门**：设计 / 开发开始前必须先过「复用盘点（四选一：复用 / 扩展 / 抽象共用 / 确属新增）+ 影响范围评估（三级：豁免 / 轻量 / 完整）」；公共组件与跨模块契约的新增/变更**必须出接入节点图**；完成设计或开发后按价值门槛把决策 / 算法 / 注意点 / 影响范围 / 已知坑沉淀进 ki。常驻规则，覆盖不经 skill 的直接命令 | 任何开发 / 设计开始前、公共件变更、任务收尾 |
| **[task-delegation](./agents/sub-agent/rules/task-delegation.md)** | 任务分级委派，低认知密度任务默认委派子 Agent，主 Agent 聚焦核心决策与核心代码 | 默认生效 |
| **[disable-task-delegation](./agents/sub-agent/rules/disable-task-delegation.md)** | 关闭任务分级委派，主 Agent 退回全包模式 | 需停用委派机制时 |

> **安装约定**：`task-delegation` 与 `disable-task-delegation` 互斥，不应同时部署到同一工作区。默认只装前者；需关闭时用后者覆盖。

<a id="req-cli"></a>
## 📦 需求管理 CLI

项目内置 Python CRUD 脚本，通过 `req` CLI 统一入口，以编程方式管理需求元数据：

```bash
curl -fsSL https://raw.githubusercontent.com/HACK-WU/skills/master/scripts/install-latest.sh | bash
# → 安装 requirement-mgr 最新版本（req --version 验证）
```

| 命令 | 功能 |
|------|------|
| `req list` | 查询需求列表，支持按状态/标签/依赖筛选，表格或 JSON 输出 |
| `req create` | 新建需求，自动生成 REQ-NNN 全局 ID，原子写入 meta.json |
| `req update` | 修改需求元数据（状态/标签/依赖/提交/变更记录），版本号自增 |
| `req delete` | 安全删除需求，反向依赖检查，级联清理引用，支持 dry-run |
| `req archive` | 归档需求或单个文档到 archive/，支持 dry-run 和 --force |

<a id="structure"></a>
## 🗂️ 项目结构

```
skills/           # AI 技能定义（技能一览见上）
skills-optional/  # 依赖第三方的可选技能（不默认安装，见"可选技能"节）
rules/        # 通用 AI 规则（详见"规则"节）
agents/       # 子 Agent 提示词与专属规则
scripts/      # 一键安装器 + 需求管理 CLI（req）
docs/         # 文档（安装指南 / req CLI / 需求文档）
tests/        # skills/ 下脚本的单元测试（一脚本一子目录；python3 -m pytest tests -q，约定见 tests/README.md）
```

<a id="docs"></a>
## 📚 文档导航

| 文档 | 内容 |
|------|------|
| [安装指南](./docs/installation.md) | 跨平台安装、参数说明、目标目录配置、req CLI 安装 |
| [req 快速开始](./docs/README.md) | req 安装、配置、核心命令速览 |
| [req 命令参考](./docs/command-reference.md) | 所有命令及其参数和输出示例 |
| [req 配置指南](./docs/configuration.md) | 配置文件格式、配置项详解和约束规则 |
| [req 架构文档](./docs/requirement-mgr-guide.md) | 系统架构、技术实现细节、数据模型 |
| [req 故障排查](./docs/troubleshooting.md) | 常见问题及解决方案 |

<a id="projects"></a>
## 🌟 其他优秀项目

社区中还有不少优秀的 Agent Skill 项目，一并推荐供参考：

| 项目 | 简介 |
|------|------|
| [mattpocock/skills](https://github.com/mattpocock/skills) | 面向真实工程的技能集，涵盖 TDD、调试、架构改进、需求对齐 |
| [anthropics/skills](https://github.com/anthropics/skills) | Anthropic 官方 Agent Skills 示例集，附带 Agent Skills 规范 |
| [obra/superpowers](https://github.com/obra/superpowers) | Claude Code 增强技能集 |
| [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) | 专为 AI 代理设计的前端框架技能集合，提升 AI 生成界面的设计质量 |
| [QoderAI/better-harness](https://github.com/QoderAI/better-harness) | 审查与改进 AI 编码工作流的工具，本项目的 loop-discovery / harness-review 及证据状态纪律借鉴自此 |
| [zhaoxuya520/reverse-skill](https://github.com/zhaoxuya520/reverse-skill) | 网络安全技能路由包，AI 自动路由 APK/二进制/前端 JS/CTF/渗透等约 25 种逆向与安全场景，按需自举工具链（jadx/Frida/IDA/BurpSuite）并沉淀实战经验库，内置授权范围确认机制，仅用于授权渗透测试与安全研究 |
| [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) | 面向科研的即用型 Agent Skills 库（163+ 技能），覆盖生物信息/基因组、化学与药物发现、蛋白质组、临床证据、神经科学、机器学习、材料/物理、工程仿真、数据分析可视化、实验室自动化、多组学、蛋白质工程、科学交流、科学数据库（100+ 库）、基础设施、研究方法与规划、法规标准等；兼容 Cursor/Claude Code/Codex/Antigravity 等开放 Agent Skills 标准 |
| [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | "偷懒的资深开发者"提示词：先读懂改动范围，再按"是否必要 → 复用现有 → 标准库/平台 → 已有依赖 → 一行 → 最小实现"阶梯写出最小完整改动，且永不裁剪校验、错误处理、安全与无障碍；支持 lite/full/ultra 三档强度，附带 diff 审查、全仓审计、`shortcut:` 技术债清单与任务到 PR 命令，可通过插件或 `AGENTS.md` 接入 Claude Code / Codex / CodeBuddy 等 20+ 智能体 |

> 如果你有好的技能项目，欢迎提 PR 添加到这里。

<a id="contributing"></a>
## 🤝 贡献

1. Fork 本项目
2. 创建你的技能目录（参考 [create-skill](./skills/create-skill/SKILL.md)）
3. 提交 PR

<a id="license"></a>
## 📄 许可证

[MIT](./LICENSE)
