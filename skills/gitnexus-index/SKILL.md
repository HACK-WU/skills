---
name: gitnexus-index
description: 管理 GitNexus 代码索引：创建（首次 analyze）、增量更新（status 检测过期后自动更新）、强制重建与修复（--force / --repair-fts / --embeddings）。也用于任务中途发现索引过期/查询结果与代码不符时自动刷新。触发："创建代码索引"、"更新代码索引"、"索引过期了"、"重新建索引"、"修复索引"、"gitnexus 索引"，以及 GitNexus 查询结果缺新文件、与 diff 不符、明显漏边时。
---

# GitNexus 代码索引管理

## 概述

**目的**：让 AI 能快速、可靠地为代码仓库创建或更新 GitNexus 代码索引，消除"不知道索引怎么建、过期了怎么更新、坏了怎么修"的运维盲区。

**功能**：环境检测（CLI 是否可用、仓库是否已索引）→ 状态判定（增量更新 or 全量重建 or 修复）→ 执行 `gitnexus analyze` → 校验索引新鲜度 → 故障排查兜底。

**使用场景**：
- AI 首次接手一个新仓库，需要用 GitNexus 查询前，先建立索引
- 任务中途用 MCP 查询发现索引过期或结果与代码不符，需要自动刷新（被动入口）
- 索引损坏（查询不全、向量维度不匹配、全文搜索失效）需要修复

## 定位

```
索引请求 / 任务中途发现过期 → gitnexus-index（本 skill）→ 创建/更新/修复 → gitnexus status 校验
```

- **输入**：目标仓库路径（默认当前工作目录）+（可选）操作意图（创建/更新/修复）
- **输出**：索引操作结果 + 索引新鲜度确认
- **边界**：本 skill **生产/管理**索引（建、更新、修），不**消费**索引做规划/审查/执行。与 GitNexus MCP 使用规则（rules/gitnexus-mcp-rules.md）互补：本 skill 保证 MCP 能查到新鲜数据；消费侧发现过期的处置口径（判据、runner 限制、副作用护栏、失败降级）单源在本 skill Step 1「被动入口」与 Step 4。
- **worktree/多树场景**：per-branch 索引槽（`--branch`）能否多树并存未实测——工作树内索引不可用时降级 grep，**不在树内重建索引**（与 `worktree-workspace` 红线一致）。

## 核心原则

1. **先检测后动手**：执行 `analyze` 前必须先确认仓库是否已索引、索引是否过期，避免盲目全量重建浪费算力
2. **增量优先，全量兜底**：默认 `analyze`（增量更新）；只有索引异常或用户明确要求时才 `--force` 全量重建
3. **以 status 为证据**：索引新鲜度只以 `gitnexus status` 输出为准（判据见 Step 1），不凭猜测下结论
4. **结果可校验**：每次操作后用 `status` 确认索引确实新鲜；`list` 只核对注册/别名
5. **环境不可用要降级**：CLI 缺失、npx 不可用、非 Git 仓库时，明确告知并给替代方案，不伪造操作结果
6. **发现过期即刷新，不等用户点名**：检测到 stale 就按 Step 1「被动入口」处置（细则与命令口径单源在 Step 1/2，不在此复述）；被动刷新失败按 Step 4 降级，不阻塞原任务。增量 analyze 通常秒级；与 MCP 只读查询并发本机未见冲突（未做压力验证，若报 DB 打开/写入失败按刷新失败处理）。被动刷新仅限已索引仓库的增量——未索引仓不自动起首次建索引（首建是分钟级全量解析，见 Step 1 表）。

## 工作流

```
Step 0 环境检测 → Step 1 状态判定 → Step 2 创建/更新 → Step 3 修复 → Step 4 校验
```

### Step 0：环境检测

1. **解析 runner**（按顺序探测）：
   ```bash
   # 1) 项目自带 runner（上次 analyze 落在索引旁；全局 CLI 已装时会转发全局）
   test -f .gitnexus/run.cjs && echo "run.cjs 可用"
   # 2) 全局 CLI
   gitnexus --version
   # 3) npx 临时拉取（仅主动场景可用）
   npx --yes gitnexus --version
   ```
   - **主动场景**（用户点名建/更新/修复索引）：按 `node .gitnexus/run.cjs` → `gitnexus` → `npx gitnexus` 三级兜底取第一个可用的。run.cjs 的真实价值是全局未装时避免 `npx` 现拉版本与索引构建版本漂移，并非"总是优先于全局"。三者都不可用 → 告知用户需安装 `npm install -g gitnexus`，中止流程。
   - **被动场景**（任务中途发现过期，走 Step 1「被动入口」）：**只用已在场的 runner**（`.gitnexus/run.cjs` 或 PATH 里的 `gitnexus`），**禁止落 `npx` 现拉包**（网络装包是分钟级，与"不阻塞原任务"矛盾）；取不到 runner 即按被动刷新失败处理（Step 4 降级），不打断原任务。
   - 下文示例中的裸 `gitnexus ...` 均指"以 Step 0 解析出的 runner 为前缀"。
2. 确认目标仓库（默认当前目录）：`status` **不接受路径参数**，必须切到目标仓库内执行（子目录可，自动解析 git root）。非 Git 仓库：`analyze --skip-git` 可索引普通文件夹；否则提示需 Git 仓库。
3. 检查是否已有 `.gitnexusignore`：**仅当仓库含生成物/大型依赖（node_modules、dist、build、vendored 等）时建议配置**排除文件（语法同 `.gitignore`）；纯源码小仓库可跳过，避免过度配置。

### Step 1：状态判定

```bash
GITNEXUS_LANG=en gitnexus status   # 新鲜度唯一判据（判据匹配英文字面量，钉死语言）
gitnexus list                      # 仅辅助：确认仓库是否注册/别名，不作新鲜度依据
```

- **判据只作用于 `status` 输出**：`list` 读 registry，`status` 读索引 meta，两者可漂移（list 显示的 commit 可能不是当前索引内容）。
- `status` 退出码恒为 0（未索引、非 git 目录也一样），**不得据退出码判定**，只看输出文本。

**判据**（机械规则，命中第一条即定）：

- 输出含 `Repository not indexed` → **未索引**
- `Status:` 行含 `stale`，或 `Indexed commit` ≠ `Current commit` → **过期**。典型样例：

  ```text
  Indexed commit: 4f9b859
  Current commit: 2b83ddb
  Status: ⚠️ stale (re-run gitnexus analyze)
  ```

- 无上述信号 → **新鲜**。注意 `status` 只比对 commit：commit 相同但工作区有大量未提交改动时仍报新鲜，此时若 MCP 查询结果与实际代码不符（缺新文件/漏边），按过期处理（见被动入口）。

| 判定 | 动作 |
|------|------|
| 未索引 | **主动**请求 → 走 Step 2 首次 `analyze`（大仓先告知耗时，建议后台）；**被动入口 → 不自动建首索引**，声明一句"该仓库未建索引"后按降级（grep + 源码阅读）继续原任务 |
| 新鲜 | 无需操作；用户主动来更新时告知已是最新 |
| **过期** | **免确认自动更新**：走 Step 2 `analyze`（被动场景必带 `--index-only`）→ Step 4 校验 → 回到被打断的原任务，声明一句即可，不询问 |
| 查询异常/用户要求修复 | 走 Step 3 |

**被动入口**（任务中途，非用户点名）：用 GitNexus MCP 查询时发现结果缺新建文件、与当前 diff 不符、或调用边明显遗漏 → `status` 确认：**过期，或"新鲜但结果明显与代码不符"（未提交改动未反映）**→ 均按上一行自动增量刷新 → 校验通过后**先让 MCP server 重载索引**（调 `list_repos` 或读 `gitnexus://repo/{name}/context`，连接池按 `indexedAt` 变化重载，约 5s 节流，无需重启 server）→ **重跑原查询**；刷新后结果仍异常才转 Step 3。被动场景的 runner 限制见 Step 0（禁 npx），失败降级见 Step 4。

### Step 2：创建 / 增量更新

在仓库根目录执行：

```bash
gitnexus analyze
```

- 首次 = 创建索引；后续 = 增量更新（只解析变更部分，通常秒级）。
- 首次索引默认完成：结构遍历、Tree-sitter 解析、跨文件引用解析、社区聚类、执行流追踪、混合检索索引。
- **被动刷新一律 `gitnexus analyze --index-only`**：纯索引模式跳过全部 AI 上下文注入——既包括 AGENTS.md / CLAUDE.md 的 gitnexus 区块写入，也包括 `.claude/skills/gitnexus/` 的安装/生成（后者 `--skip-agents-md` **挡不住**，只受 `--skip-skills`/`--index-only` 控制）。静默改宿主项目文件在被动场景不可接受；用户主动建索引时保留默认注入（上下文对后续会话有益）并可先告知该副作用。
- **向量嵌入默认关闭**（analyze 没有"关嵌入"的开关，不主动加 `--embeddings` 即为关）；需要语义搜索再加 `--embeddings`。大型仓库提速靠 `.gitnexusignore` 收窄范围与 `GITNEXUS_WORKER_POOL_SIZE` 提并发；首次给大仓建索引预计数分钟，先告知耗时并建议后台执行。

**仓库别名**：两个仓库 basename 相同（如两个 `app/`）时用 `--name <alias>` 注册别名消歧。

### Step 3：修复

| 故障 | 命令 |
|------|------|
| 查询结果不完整、索引不一致 | `gitnexus analyze --force`（强制全量重建） |
| 仅全文搜索异常 | `gitnexus analyze --repair-fts` |
| 向量维度不匹配/需重建向量 | `gitnexus analyze --embeddings --drop-embeddings`（清旧向量重建） |
| 非 Git 目录误判 | `gitnexus analyze --skip-git` |

### Step 4：校验

操作后必须确认索引就绪：

```bash
gitnexus status   # 新鲜度唯一依据：不再报 stale / commit 已对齐
gitnexus list     # 仅确认仓库已注册、别名正确（registry 数据，勿作新鲜度证据）
```

校验不通过 → 回到 Step 3 按故障类型修复；两次修复仍失败 → 停止并报告，不无限重试。

**被动刷新失败不阻塞原任务**：任务中途自动刷新若失败（analyze 报错/超时/报 DB 打开或写入失败——可能被 MCP 长驻进程占用），声明「索引过期且刷新失败，本次降级 grep + 源码阅读继续」，按 rules/gitnexus-mcp-rules.md「MCP 不可用时」口径执行：变更动作强制触发表对应查询改为 grep + 源码阅读必查、强制性不变；只陈述失败事实，不展开运维修复建议，不在原任务里继续排查索引。

## 配置 .gitnexusignore

大型仓库或需排除生成物时，在仓库根目录创建 `.gitnexusignore`（语法同 `.gitignore`）：

```bash
node_modules/
dist/
build/
*.min.js
```

始终生效，不受环境变量控制。支持 `.gitignore` 式取反（如 `!__tests__/` 强制收录被默认过滤的目录）。

## 环境变量调优

| 变量 | 作用 | 默认 |
|------|------|------|
| `GITNEXUS_MAX_FILE_SIZE` | 大文件跳过阈值（KB） | 512 |
| `GITNEXUS_WORKER_POOL_SIZE` | 解析 worker 数 | 内核数-1（≤16） |
| `GITNEXUS_NO_GITIGNORE=1` | 跳过 `.gitignore` 解析（仍读 `.gitnexusignore`） | - |
| `GITNEXUS_EMBEDDING_DIMS` | 向量维度（需与索引构建一致） | - |
| `GITNEXUS_LANG` | CLI 输出语言（脚本化判据时钉 `en`，避免中文 locale 下英文字面量匹配失败） | 跟随系统 locale |

## 索引就绪后

索引建好后，AI 即可用 GitNexus MCP（`context`/`impact`/`query`/`trace` 等）查询。若 MCP 尚未配置，可运行 `gitnexus setup` 配置到编辑器。

## 故障排查速查

| 现象 | 排查 |
|------|------|
| "command not found: gitnexus" | 未安装 CLI；主动场景可临时 `npx gitnexus`，被动刷新失败直接降级 grep |
| 查询结果不完整 | `gitnexus status` 判 stale → 过期则按 Step 1 被动入口自动增量刷新 |
| 索引仍不完整 | `gitnexus analyze --force` 全量重建 |
| 仅搜索异常 | `gitnexus analyze --repair-fts` |
| 向量维度不匹配 | 设 `GITNEXUS_EMBEDDING_DIMS` 或 `analyze --embeddings --drop-embeddings` |
| 索引超时/太慢 | 不开 `--embeddings`（默认即关）、配 `.gitnexusignore`、调 `GITNEXUS_WORKER_POOL_SIZE` / `GITNEXUS_MAX_FILE_SIZE` |
| 误索引非 Git 目录 | `analyze --skip-git` |

## 更多资源

- 完整命令选项与环境变量清单，参见 [reference.md](reference.md)
- GitNexus MCP 使用规则，参见 `rules/gitnexus-mcp-rules.md`
