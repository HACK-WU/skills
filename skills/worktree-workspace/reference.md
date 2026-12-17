# worktree-workspace 参考

SKILL.md 的细则外置。编号与 SKILL.md 引用一致。

## §0 物料清单格式（`.worktree-materials.md`，仓库根，**入库**）

```text
# 物料清单（worktree-workspace）——每行：路径 <TAB> 处置 <TAB> 备注
# 处置 ∈ readonly|task|env|secret|skip；tracked 项无需列出（checkout 自带 HEAD 基线）
AGENTS.md	readonly	# 项目记忆，宿主跟随 symlink（实测）
.web-index	readonly	# 树内只消费禁重建
.plans	task	# 任务态，树内新建
.env	secret	# 显式点名才 copy
```

- 判定脚本按**第一列精确匹配**覆盖内置分类；未列出的条目走 §1 默认规则。
- 清单本身必须 tracked——否则新树里读不到，接续逻辑失效（鸡生蛋，首次靠主区生成草稿）。
- `skip`：确认与任何工作无关、既不接也不建的条目（如 `textureAtlas.png` 这类来源不明产物）。

## §1 四类处置判定细则

| 类 | 判定信号 | 接法 | 回流方式 |
|---|---|---|---|
| ① 只读上下文 | 有读方无写方（或写方仅人类手工）；重建成本高 | `ln -s 主区/路径 树/路径` | 无需回流（单一真源） |
| ② 任务态可变 | 本任务会写它；跨任务共享会互相污染 | 树内 `mkdir -p` 新建空目录 | 收口时人工挑有价值的并回主区 |
| ③ 环境产物 | 构建/安装生成，可再生 | symlink 只读复用或树内重建 | 不回流，随树删除 |
| ④ 机密配置 | `.env`、密钥、凭据 | 默认不带；点名 copy 且落清理清单 | 不回流，删树前确认副本处置 |

**`AGENTS.md` 归①但写入走分层**：它是跨线共享的可变记忆（`rules/agents-memory.md` 为 `alwaysApply`，多个会话的 AI 都会主动写）。symlink 保持**读**接续；**写**落树内 `.plans/<slug>/agents-append.md`，收口并回主区——避免两个会话并发覆写同一文件。基线 symlink + 增量 append，两头都占。

**本仓（/root/skills）实测 13 项未入库物料的落位**（`plan` 输出，2026-12-17）：

| 物料 | 入库态 | 类 | 备注 |
|---|---|---|---|
| `AGENTS.md` | ignored | ① | 宿主跟随 symlink 已实测（§8） |
| `.web-index/` | ignored | ① | `web-index` 消费/建造分档 |
| `ui-tools/` | untracked | ① | 全仓无写入方证据，按只读 |
| `.plans/` `.debug/` `.ui-review/` `.codebuddy/` | untracked | ② | 台账/取证/评审/会话数据 |
| `demo/` `downloads/` `exports/` `outdir/` `textureAtlas.png` | untracked | ②→默认 | 产出方未确认（REQ §5 Q4 默认"任务态·可丢弃"），不 symlink、清理时只列出不删 |
| `.pytest_cache/` | ignored | ③ | 可再生 |

## §2 脚本子命令与退出码

`scripts/worktree.sh <子命令>`，零依赖（git + coreutils，bash ≥ 4）。

| 子命令 | 作用 | 关键行为 |
|---|---|---|
| `list` | 列本仓全部工作树 | 即 `git worktree list` |
| `plan [--main DIR] [--save]` | 顶层物料扫描：tracked/ignored/untracked × 四类 | `--save` 写 `.worktree-materials.md` 草稿（不提交） |
| `new <slug> [...]` | 建树 + 接物料 + 写 `WORKTREE.md` | 预检三查（分支/目录/基线）；`add` 失败自动 `prune`；`--detach` 建探针树；`--req` 写进自述 |
| `status <tree>` | 双侧回显 | 本树分支/基线/未提交 + 主区状态（标注"别动它"） |
| `check <tree>` | 收口体检五项 | 判据见 §5；不过退 `1` |
| `clean <tree> [--force] [--delete-branch]` | 体检通过才 remove + prune | `--force` 跳过体检（须用户点头）；分支未合流时 `branch -d` 被 git 拒、保留分支不 `-D` |

退出码：`0` 成功 / `1` 拒绝（预检、体检、冲突）/ `2` 用法或环境错误。**`2` 不得当作通过**。

## §3 WORKTREE.md 模板要点

`new` 自动生成，内容五块（模板即脚本 `emit_worktree_md` 的 heredoc，勿另存副本防漂移）：

1. **身份表**：树路径、分支、基线 commit + 标题、主区路径（标注"脏是常态，不要动"）、关联 REQ-ID、建树日期。
2. **物料接续状态表**：本次实际接了什么（symlink 项 / 新建目录 / 未接入项），tracked 目录标注"与主区未提交改动不同步"。
3. **硬约束七条**：锚定、交付回显、`req` 只读、不代提交、只读禁重建、记忆分层、清理前体检。
4. **回流与清理命令**：check → 回流 → `merge`（交用户）→ clean，具体路径已填好。
5. **悬空链接告警**：`ENOENT ≠ 没有该物料`，先与用户确认主区。

新会话/中断恢复时的启动顺序：**先读树根 `WORKTREE.md`**，再按其复述开工（实测宿主会话会主动读取，§8）。

## §4 交付回显格式

每次向用户报告树内工作时附三件（防"以为在改树实际改了主区"）：

```text
🌳 /root/skills-wt/<slug>（feat/<slug> @ 9757722 → 现 HEAD abc1234）
改动: skills/foo/SKILL.md (+12 -3)
树内 status: 2 项未提交
```

取数命令即 `worktree.sh status <tree>`，不许凭记忆写。

## §5 收口体检判据（check 五项）

| # | 检查 | 判据 | 不过时 |
|---|---|---|---|
| 1 | 树内未提交 | `git -C <tree> status --porcelain`，排除预期产物（`WORKTREE.md`、`.plans/`、`.debug/`、`temp/`、`.ui-review/`、`.codebuddy/`、`.delivery/`、各类 symlink） | 点名逐项处置：提交（交用户）或确认丢弃 |
| 2 | 悬空 symlink | 树根 `find -maxdepth 1 -type l` 逐个 `-e` 判 | 与用户确认主区改名/删除，重接或删链接 |
| 3 | 记忆未回流 | `.plans/**/agents-append.md` 非空存在 | 并回主区 `AGENTS.md` 后重跑 |
| 4 | 分支未合流 | `git -C <主区> rev-list --count <主区分支>..<树分支>` > 0 | 输出 `merge` 命令交用户执行（gpgsign 红线） |
| 5 | 主区状态 | 仅信息位 | 不阻塞，提醒别代处理另一条线 |

全部 ✅ 才允许 `clean`。`check` 不过时 `clean` 自带拒绝。

## §6 负向场景与处置

| # | 场景 | 处置 |
|---|---|---|
| N1 | 建树中途失败（分支存在/目录非空/基线不存在） | 预检在先；`add` 失败即 `prune` 回滚报告。不自动改名、不加 `-f` |
| N2 | 只读物料在主区被改名/删除 → 树内悬空 | 体检 [2] 点名；`ENOENT` 时禁止判定"项目没这物料"，先问用户 |
| N3 | 树内误跑索引重建写共享目录 | 红线 5 预防；一旦发生 → 立即停止写入方命令，与用户确认主区资产是否被半成品覆盖 |
| N4 | 两会话并发写主区 `AGENTS.md` | append 分层预防；收口并回时若主区已有新条目 → 语义合并而非整段粘贴 |
| N5 | 树内跑 `req create/update` | 本 skill 显式拒绝并提示回主区注册（红线 3）；收口对账兜底 |
| N6 | 用户手工 `rm -rf` 掉树 | 主区 `worktree list` 出 stale 条目 → `git worktree prune` 补救，不得当"已清理" |
| N7 | 用户已手工 merge/cherry-pick 后又让 AI 收口 | 体检 [4] 以双侧 git 取数判定，不靠对话记忆 |
| N8 | 两树同跑测试（`__pycache__`、临时端口、`.pytest_cache`） | 属③环境产物本就不接续；端口冲突沿用 `delivery-slicing` 环境隔离要求 |

## §7 术语

- **主区 / 树**：主工作区（会话原 workspace 根）/ 本 skill 建的隔离工作树。
- **物料**：主区顶层、新树默认拿不到的东西（ tracked 的除外）。
- **接续**：让树里读到主区物料（symlink 或新建），≠ 同步副本。
- **回流**：把树内任务态产物（append 记忆、台账、需求文档）挑有价值的并回主区。
- **合流**：树分支进主区分支，只能由用户执行（gpgsign）。
- 勿混：**handoff** 是 `delivery-slicing` 的砖头启动词；`WORKTREE.md` 是树自述。

## §8 实测记录

| 日期 | 环境 | 内容 | 结果 |
|---|---|---|---|
| 2026-12-17 | /root/skills（274 文件，541 KiB pack） | `worktree add --detach` 建探针树 | 5.8M / 秒级 |
| 2026-12-17 | 同上 | 探针树 `AGENTS.md` symlink + 新会话实开 | 宿主**跟随 symlink 读根记忆**成立；会话主动读 `WORKTREE.md` 并复述全部硬约束 |
| 2026-12-17 | 同上 | `worktree.sh` plan/new/status/check/clean 全链 + N1/N2/N5 负向 | 通过（symlink 3 项、新建目录 9 项、体检五项判定与拒绝路径符合预期） |
| 2026-12-17 | 沙盒夹具（$TMPDIR） | auto-review T2 两轮审查后的修复复验：主区 detached 拦截、`->` 文件名、跨仓/不存在路径拒绝、无 WORKTREE.md 他人树拒删、空格路径命令可照抄 | 21 用例全绿（`tests/worktree_workspace`） |

未实测：Windows/WSL 互操作下 symlink 行为（本 skill 面向 POSIX）；gitnexus per-branch 索引槽多树并存（REQ-20261217-002 §5 Q6，不成立则树内降级 grep）。
