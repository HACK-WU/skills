# worktree-workspace 参考

SKILL.md 的细则外置。编号与 SKILL.md 引用一致。

## §0 物料清单格式（`.worktree-materials.md`，仓库根，**入库**）

```text
# 物料清单（worktree-workspace）——每行：路径 <TAB> 处置 <TAB> 备注
# 处置 ∈ readonly|task|env|secret|skip；tracked 项无需列出（checkout 自带 HEAD 基线）
AGENTS.md	readonly	# 项目记忆，宿主跟随 symlink（实测；须已被 .gitignore 忽略）
.web-index	readonly	# 树内只消费禁重建；.gitignore 规则写 .web-index（无尾斜杠）
.plans	task	# 任务态，树内新建
.env	secret	# 显式点名才 copy
```

- 判定脚本按**第一列精确匹配**覆盖内置分类；未列出的条目走 §1 默认规则。
- 清单本身必须 tracked——`new` **只读 `$TREE/.worktree-materials.md`（树 checkout 出的已入库版本）**，不读主区工作区副本；主区只有未提交草稿时忽略草稿并在输出告警。首次仍靠 `plan --save` 在主区生成草稿，人工确认提交后生效。
- `skip`：确认与任何工作无关、既不接也不建的条目（如 `textureAtlas.png` 这类来源不明产物）。

## §1 四类处置判定细则

| 类 | 判定信号 | 接法 | 回流方式 |
|---|---|---|---|
| ① 只读上下文 | 有读方无写方（或写方仅人类手工）；重建成本高 | **先跑 `git -C <tree> check-ignore -q -- <name>`**；退 0 才 `ln -s 主区/路径 树/路径`，否则跳过并记入自述提醒补 `.gitignore` | 无需回流（单一真源） |
| ② 任务态可变 | 本任务会写它；跨任务共享会互相污染 | 树内 `mkdir -p` 新建空目录 | 收口时人工挑有价值的并回主区 |
| ③ 环境产物 | 构建/安装生成，可再生 | 默认不接入、优先树内重建；若 symlink 也须已被 `.gitignore` 忽略，否则 `check [1]` 拦截 | 不回流，随树删除 |
| ④ 机密配置 | `.env`、密钥、凭据 | 默认不带；点名 copy 且落清理清单 | 不回流，删树前确认副本处置 |

**`.gitignore` 尾斜杠陷阱（2026-12-23 事故复盘）**：`CodeWikiHub/`、`dist/` 这类带尾斜杠的模式只匹配目录，**不匹配指向目录的 symlink**（对尚不存在的树内目标，`git check-ignore` 也不会按目录放行）。因此物料软链对应的忽略条目必须写无尾斜杠形式（如 `CodeWikiHub`、`dist`），本 skill 直接用 `git check-ignore` 结果把关，不自行猜测模式语义。也不把豁免写进 `.git/info/exclude`——实测 linked worktree 的 `git rev-parse --git-path info/exclude` 指向全仓共享的 `<主区>/.git/info/exclude`，写进去会把主区同名文件也一起隐藏。

**`AGENTS.md` 归①但写入走分层**：它是跨线共享的可变记忆（`rules/agents-memory.md` 为 `alwaysApply`，多个会话的 AI 都会主动写）。symlink 保持**读**接续；**写**落树内 `.plans/<slug>/agents-append.md`，收口并回主区——避免两个会话并发覆写同一文件。基线 symlink + 增量 append，两头都占。

**本仓（/root/skills）实测 13 项未入库物料的落位**（`plan` 输出，2026-12-17；忽略口径按 2026-12-23 新规注释）：

| 物料 | 入库态 | 类 | 备注 |
|---|---|---|---|
| `AGENTS.md` | ignored | ① | 宿主跟随 symlink 已实测（§8）；须保持忽略规则生效才接 |
| `.web-index/` | ignored | ① | `web-index` 消费/建造分档；若忽略规则是 `.web-index/` 尾斜杠形式，`new` 会跳过软链并提示改为无尾斜杠 |
| `ui-tools/` | untracked | ① | 全仓无写入方证据，按只读；未进 `.gitignore` 时 `new` 不建 symlink（记入自述未接入原因） |
| `.plans/` `.debug/` `.ui-review/` `.codebuddy/` | untracked | ② | 台账/取证/评审/会话数据 |
| `demo/` `downloads/` `exports/` `outdir/` `textureAtlas.png` | untracked | ②→默认 | 产出方未确认（REQ §5 Q4 默认"任务态·可丢弃"），不 symlink、清理时只列出不删 |
| `.pytest_cache/` | ignored | ③ | 可再生 |

## §2 脚本子命令与退出码

`scripts/worktree.sh <子命令>`，零依赖（git + coreutils，bash ≥ 4）。

| 子命令 | 作用 | 关键行为 |
|---|---|---|
| `list` | 列本仓全部工作树 | 即 `git worktree list` |
| `plan [--main DIR] [--save]` | 顶层物料扫描：tracked/ignored/untracked × 四类 | `--save` 写 `.worktree-materials.md` 草稿（不提交不生效） |
| `new <slug> [...]` | 建树 + 接物料 + 在私有 gitdir 写 `WORKTREE.md` | 预检三查（分支/目录/基线）；`add` 失败自动 `prune`；软链先过 `check-ignore`；`--detach` 建探针树；`--req` 写进自述；结尾输出自述绝对路径 |
| `status <tree>` | 双侧回显 + 自述路径 | 本树分支/基线/未提交 + 自述文件路径（`find_worktree_md` 新位置优先、兼容旧树根）+ 主区状态（标注"别动它"） |
| `check <tree>` | 收口体检五项（含分支误入库审计） | 判据见 §5；不过退 `1`；审计拦截时不输出 `merge` 命令 |
| `clean <tree> [--force] [--delete-branch]` | 体检通过才 remove + prune | `--force` 跳过体检（须用户点头，仅清树不代表分支可合流）；分支未合流时 `branch -d` 被 git 拒、保留分支不 `-D` |

退出码：`0` 成功 / `1` 拒绝（预检、体检、冲突）/ `2` 用法或环境错误。**`2` 不得当作通过**。

## §3 WORKTREE.md 模板要点

`new` 自动生成到 `$(git -C <tree> rev-parse --git-dir)/WORKTREE.md`（linked worktree 下即 `<主区>/.git/worktrees/<id>/WORKTREE.md`），**不在工作区**，`git status` 与 `git add -A` 都碰不到它，删树时随 `.git/worktrees/<id>` 由 git 一并清除。内容五块（模板即脚本 `emit_worktree_md` 的 heredoc，勿另存副本防漂移）：

1. **身份表**：树路径、自述路径、分支、基线 commit + 标题、主区路径（标注"脏是常态，不要动"）、关联 REQ-ID、建树日期。
2. **物料接续状态表**：本次实际接了什么（symlink 项 / 新建目录 / 未接入及原因），tracked 目录标注"与主区未提交改动不同步"。
3. **硬约束七条**：锚定、交付回显、`req` 只读、不代提交且禁 `git add -A`（只按具体业务文件暂存）、只读禁重建、记忆分层、清理前体检。
4. **回流与清理命令**：代码块只放 `check`、回流说明、清理命令；**不预印静态可执行 `merge` 行**（自检后分支新产生的污染不会改写旧自述），merge 命令只以最近一次 `check` 在「误入库审计已过」分支下打印的行为准（打印时用 `%q` 做 shell 转义，`--branch` 亦限字母数字与 `._/-`）。
5. **悬空链接告警**：`ENOENT ≠ 没有该物料`，先与用户确认主区。

新会话/中断恢复时的启动顺序：**先跑 `worktree.sh status <tree>` 取「自述文件」路径，显式读取该 `WORKTREE.md` 再按其复述开工**。2026-12-17 旧版把 `WORKTREE.md` 放树根时宿主会主动读取（§8），但代价是它能被 `git add` 误提交（`c3458661`）；移入私有 gitdir 后由脚本输出与 `status` 显式告知路径，不再依赖宿主自动发现。脚本启动即 `unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE`，防外部 hook/IDE 注入这些变量导致 `git -C` 落到主区 `.git`、自述写进共享 gitdir 并破坏 `clean` 身份判定。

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
| 1 | 树内未提交/未忽略项 | 先捕获 `git -C <tree> status --porcelain` 退出码（**非零立即 fail-closed，不走空输出假绿**），**仅豁免 `??` 未跟踪**的任务态目录 `.plans/`、`.debug/`、`temp/`、`.ui-review/`、`.codebuddy/`、`.delivery/`；**软链不豁免、已跟踪修改（含任务态目录内 tracked 文件）不豁免、根 `WORKTREE.md` 不豁免** | 点名逐项处置：业务改动按文件显式暂存后交用户提交，或确认丢弃；多余未忽略软链移除或补无尾斜杠忽略规则；旧树根遗留的合法 `WORKTREE.md` 由 `clean` 自动迁入私有 gitdir（不要手动删） |
| 2 | 悬空 symlink | 树根 `find -maxdepth 1 -type l` 逐个 `-e` 判 | 与用户确认主区改名/删除，重接或删链接 |
| 3 | 记忆未回流 | `.plans/**/agents-append.md` 非空存在 | 并回主区 `AGENTS.md` 后重跑 |
| 4 | 分支未合流 + 误入库审计 | `rev-list --count`、`git cherry`、分支 `diff` 返回非零或计数非数字一律 fail-closed 退 1（不被管道或空值兜底吞掉）；`ahead>0` 且 `git cherry` 成功时用 `git cherry` 看补丁等价（全等价则提示无需 merge 且本项通过）；未等价则单次 `git diff --raw -z --no-renames <merge-base> <branch>` 审计：新增根 `WORKTREE.md`（`oldmode=000000`）或新增 `120000`（`oldmode≠120000`，含目录名 `WORKTREE.md/` 不会误伤、特殊字符文件名按 NUL 原样取）；求不出 merge-base 或 diff 失败也退 1 | **未误入库且确有未合流提交**：输出经 `%q` 转义的 `merge` 命令交用户执行，check 退 1 待合流后清理；**检出误入库**：不输出 `merge` 命令，点名污染路径，交用户确认后从分支移除/修正提交再重跑 `check`（确属业务交付软链须由用户核查后自行合流） |
| 5 | 主区状态 | 仅信息位 | 不阻塞，提醒别代处理另一条线 |

五项通过（第 [4] 项含「补丁已等价进入主区」态）才允许不带 `--force` 的 `clean`。`clean` 身份校验要求自述为**非软链普通文件**且含固定标题与 `| 本树路径 |` 标记；旧树根合法自述会先 `mv` 到私有 gitdir 再跑 `check`。`clean --force` 只跳过清树前体检、直接调 `git worktree remove --force`（只删树目录内未跟踪残留，**不跟随软链删主区目标**，已实测），但**不会把被污染分支变成可合流分支**，也不替用户执行 merge。

## §6 负向场景与处置

| # | 场景 | 处置 |
|---|---|---|
| N1 | 建树中途失败（分支存在/目录非空/基线不存在） | 预检在先；`add` 失败即 `prune` 回滚报告。不自动改名、不加 `-f` |
| N2 | 只读物料在主区被改名/删除 → 树内悬空 | 体检 [2] 点名；`ENOENT` 时禁止判定"项目没这物料"，先问用户 |
| N3 | 树内误跑索引重建写共享目录 | 红线 5 预防；一旦发生 → 立即停止写入方命令，与用户确认主区资产是否被半成品覆盖 |
| N4 | 两会话并发写主区 `AGENTS.md` | append 分层预防；收口并回时若主区已有新条目 → 语义合并而非整段粘贴 |
| N5 | 树内跑 `req create/update` | 本 skill 显式拒绝并提示回主区注册（红线 3）；收口对账兜底 |
| N6 | 用户手工 `rm -rf` 掉树 | 主区 `worktree list` 出 stale 条目 → `git worktree prune` 补救，不得当"已清理" |
| N7 | 用户已手工 merge/cherry-pick 后又让 AI 收口 | 体检 [4] 以双侧 git 取数判定；cherry-pick/squash 产生的同补丁不同 SHA 由 `git cherry` 识别为等价已合入，提示无需 merge |
| N8 | 两树同跑测试（`__pycache__`、临时端口、`.pytest_cache`） | 属③环境产物本就不接续；端口冲突沿用 `delivery-slicing` 环境隔离要求 |
| N9 | 物料只被 `dist/`、`CodeWikiHub/` 尾斜杠规则忽略，或根本未忽略 | `new` 跳过该软链并在自述注明原因；手工放入的未忽略软链由体检 [1] 拦下，不再报"假干净" |
| N10 | 树内误把 `dist` 软链、根 `WORKTREE.md` 等提交进分支 | 体检 [4] 与 `merge-base` 对比识别新增物料/软链，拒绝输出 `merge` 命令并给出清理指引，防止合流后 checkout 覆盖主区实体目录成自指软链 |

## §7 术语

- **主区 / 树**：主工作区（会话原 workspace 根）/ 本 skill 建的隔离工作树。
- **物料**：主区顶层、新树默认拿不到的东西（ tracked 的除外）。
- **接续**：让树里读到主区物料（已过 `check-ignore` 的 symlink 或树内新建），≠ 同步副本。
- **回流**：把树内任务态产物（append 记忆、台账、需求文档）挑有价值的并回主区。
- **合流**：树分支进主区分支，只能由用户执行（gpgsign），且必须先过体检 [4] 误入库审计。
- 勿混：**handoff** 是 `delivery-slicing` 的砖头启动词；`WORKTREE.md` 是树自述（存本树私有 gitdir）。

## §8 实测记录

| 日期 | 环境 | 内容 | 结果 |
|---|---|---|---|
| 2026-12-23 | `/tmp` 临时仓库复现（knowledge-indexer `c3458661` 事故链） | 修复前原版 `worktree.sh` 在 `dist/`、`CodeWikiHub/` 尾斜杠忽略下：`new` 产未忽略软链 → `check` 假绿 → `git add -A` 入库（120000）→ merge 后主区实体目录变自指软链 | 完整复现，确认为 skill 设计缺陷而非单点操作失误 |
| 2026-12-23 | `tests/worktree_workspace`（沙盒夹具） | 防污染加固与 T3 复审回归：私有 gitdir 自述（工作区不可见、随 clean 删除）、尾斜杠未忽略物料跳过软链、软链/已跟踪改动豁免取消、已提交污染拦截 merge 输出、特殊字符文件名与 `WORKTREE.md/` 目录不误伤、未提交清单草稿/改脏告警、旧树根自述自动迁移、`clean --force` 不跟软链删主区实测、任务态目录 tracked 改动防强删、无静态 merge 与 `--branch` 注入拦截、`GIT_DIR` 环境隔离、cherry-pick 补丁等价识别、`git cherry`/`diff` 非零 fail-closed、损坏 index 致 `git status` 非零时不假绿强删未跟踪文件 | 34 用例全绿（`python3 -m pytest tests/worktree_workspace`）；500 个新增软链审计单次 diff 实测 **0.230s**、500 条全拦 |
| 2026-12-17 | /root/skills（274 文件，541 KiB pack） | `worktree add --detach` 建探针树 | 5.8M / 秒级 |
| 2026-12-17 | 同上 | 探针树 `AGENTS.md` symlink + 新会话实开 | 宿主**跟随 symlink 读根记忆**成立；当时树根 `WORKTREE.md` 会被会话主动读取（2026-12-23 起移至私有 gitdir，改由 `status`/`new` 显式给路径） |
| 2026-12-17 | 同上 | `worktree.sh` plan/new/status/check/clean 全链 + N1/N2/N5 负向 | 通过（symlink 3 项、新建目录 9 项、体检五项判定与拒绝路径符合预期） |
| 2026-12-17 | 沙盒夹具（$TMPDIR） | auto-review T2 两轮审查后的修复复验：主区 detached 拦截、`->` 文件名、跨仓/不存在路径拒绝、无 WORKTREE.md 他人树拒删、空格路径命令可照抄 | 21 用例全绿（`tests/worktree_workspace`） |

未实测：Windows/WSL 互操作下 symlink 行为（本 skill 面向 POSIX）；gitnexus per-branch 索引槽多树并存（REQ-20261217-002 §5 Q6，不成立则树内降级 grep）。
