---
name: worktree-workspace
description: 主区正忙时接新需求的隔离工作树流程：git worktree 建独立副本 + 不入库物料（AGENTS.md、各索引、台账）接续 + 工作区锚定纪律 + 收口体检与清理，两条工作线互不牵连。触发："另开一个树做"、"主区还在忙"、"工作树"、"隔离开发"、"并行开新需求"。
---

# 工作树隔离工作区（Worktree Workspace）

## 概述

**目的**：仓库主工作区（下称**主区**）正被一条工作线占用（未提交改动多、脏），此时来了新需求——直接改主区会把两处半成品卷在一起。本 skill 用 `git worktree` 给新需求开一棵独立工作树（下称**树**），并把主区里**不入库的物料**（项目记忆、索引、台账、取证目录）接续进树，让干活时上下文不缺。

**功能**：① 场景识别与建树闸门；② 物料清单（manifest）与四类处置；③ 本树私有 git 目录内的自述文件 `WORKTREE.md`（不进工作区）；④ **工作区锚定纪律**（本 skill 的承重墙）；⑤ 收口双侧体检与误入库审计、清理。

**使用场景**：新需求到来且主区有未完成工作；用户明说"另开一个树/工作区做"；长周期并行两条以上工作线。

## 运行契约

- **WHEN**：接新需求时主区 `git status` 有该需求无关的未提交改动，且预计本次工作 ≥ 数文件或要跑较久。
- **SEE**：主区顶层物料扫描结果（`worktree.sh plan`）、既有工作树清单（识别"别人的树"）。
- **DO**：建树 → 接物料 → 按脚本输出读取私有 git 目录里的 `WORKTREE.md` → **在当前窗口内**对树干活 → 收口体检与误入库审计 → 输出合流/清理命令交用户。
- **CHECK**：`status` / `check` 子命令的双侧回显；收口以 `git -C <tree> log <base>..<branch>`、`merge-base` 后 diff 审计与主区 `status` 取数，不靠记忆。
- **STOP**：分支已存在、目标目录非空、体检未过（含检出分支误入库软链/根 `WORKTREE.md`）——一律停下来报告，**不覆盖、不硬闯合流、不静默降级**。

## 〇、红线

1. **改动只落树**：建树后一切写操作指向树；主区的未提交改动属另一条线，**不得要求用户先提交/stash**，也不得代其处理。
2. **不代为提交/合并，禁止 `git add -A` / `git add .`**：本机 `commit.gpgsign=true` 时非交互提交必失败；合流与提交**输出命令交用户执行**，禁止 `--no-gpg-sign` 硬闯。暂存只按具体业务文件 `git add <路径>`，全量 add 会把任何漏网软链卷进提交。
3. **`req` 写只在主区**：`.requirements/meta.json.lock` 锁的是路径、不跨树互斥，树内跑 `req create/update` 会静默丢主区未提交的注册。树内只读（`req list --json`）。
4. **清理必先体检**：`clean` 内置 `check`；不过即拒绝（例外仅 `--force`，须用户明确点头；`--force` 只放行清树，**不代表分支可合流**）。私有 gitdir 与旧树根均无 `WORKTREE.md` 视为**非本 skill 创建的树**（如既有演示树），`clean` 直接拒绝。
5. **只读物料树内禁止重建，软链只接已被忽略的**：symlink 接续的索引类物料，重建/建造命令回主区跑，否则两树互踩同一份共享资产；未被 `.gitignore` 忽略的物料**不建软链**（`dir/` 尾斜杠规则不忽略同名软链）。

## 一、触发与确认闸门

| 情形 | 动作 |
|---|---|
| 命中"主区忙 + 新需求" | **提议**建树，说清两件事：主区脏不影响建树；主区未提交改动**不会**出现在树里（基线 = HEAD） |
| 用户同意 / 明说"另开树做" | 显式指令即授权，直接执行 `new` |
| 用户拒绝 | 退回常规流程（切分支/直接改），在台账记一行"已提示隔离，用户选原地" |
| 主区干净（无未提交改动） | 不必建树——原地切分支即可，说明理由后直接做 |

预检失败（N1）：分支已存在 / 目标目录非空 / 基线不存在 → 拒绝并说明，不留半棵树（`worktree add` 失败自动 `prune` 回滚）。

## 二、主链五步

```text
① plan    扫主区顶层物料 → tracked 自带 / 未入库按四类处置（细节见 reference §1）
② new     git worktree add -b feat/<slug> <父目录>/<仓名>-wt/<slug> HEAD
          + 已过 check-ignore 的软链物化 + 树内建任务态目录 + 私有 gitdir 写 WORKTREE.md
③ 锚定    本会话此后一切操作指向树（§四纪律），读 status 给出的自述路径并复述树路径与基线
④ 干活    正常开发/写文档；新增项目记忆写 .plans/<slug>/agents-append.md，不就地改主区 AGENTS.md
⑤ 收口    check（双侧体检 + 分支误入库审计）→ 回流 append 与需求登记 → 输出 merge 命令交用户 → clean
```

脚本入口（`{skill-dir}` 为本技能安装目录）：

```bash
bash {skill-dir}/scripts/worktree.sh plan --main <主区> [--save]
bash {skill-dir}/scripts/worktree.sh new <slug> [--base HEAD] [--branch feat/x] [--path DIR] [--req REQ-ID] [--detach]
bash {skill-dir}/scripts/worktree.sh status <tree>
bash {skill-dir}/scripts/worktree.sh check <tree>
bash {skill-dir}/scripts/worktree.sh clean <tree> [--force] [--delete-branch]
```

退出码：`0` 成功 / `1` 拒绝（预检或体检不过）/ `2` 用法或环境错误。**`2` 不等于通过**。

## 三、物料四类处置（SSOT 见 [reference.md](reference.md) §1）

| 类 | 例 | 处置 |
|---|---|---|
| ① 只读上下文 | `AGENTS.md`、`.web-index`、`.fe-index`、各索引目录 | **先过 `git check-ignore`**：已被忽略才 symlink 回主区（单一真源，树内禁重建）；未忽略则跳过并提示在 `.gitignore` 补无尾斜杠条目 |
| ② 任务态可变 | `.plans/`、`.debug/`、`temp/`、`.ui-review/` | 树内新建，禁止 symlink（否则隔离失效） |
| ③ 环境产物 | `node_modules`、`dist`、`build` | 默认不接入，优先按 `delivery-slicing` 清单在树内重建；若 symlink 主区，同样须先被无尾斜杠 `.gitignore` 规则忽略，否则 `check` 拦截 |
| ④ 机密配置 | `.env`、`*.pem`、credentials | 默认不带，显式点名才 copy，记进清理清单 |

**为什么强调无尾斜杠**：Git 的 `dist/`、`CodeWikiHub/` 只忽略目录，**不忽略指向目录的软链**；一旦软链被 `git add` 提交成 mode `120000`，合流后主区 checkout 会用这条软链覆盖原实体目录，形成「软链指向自身」的循环（`c3458661` 事故）。

**特殊例外**：`.requirements/` 是 tracked，树里自带 HEAD 基线——但主区未提交的注册改动看不到，故**树内只读、写回主区**（红线 3）。

物料清单落在仓库根 `.worktree-materials.md`（**须入库**）。首次进某仓库：`plan --save` 生成草稿 → 逐条与用户确认 → 提交入库 → 后续 `new` 读取**树内 checkout 出的已入库版本**；主区未提交草稿一律忽略并告警。

## 四、工作区锚定纪律（承重墙）

建树后本会话的 **cwd 与 git 上下文仍停在主区**——这是本 skill 最危险的失败模式：*以为在改树，实际改了主区*，而主区正被另一条线写着。因此：

1. **命令形态**：git 一律 `git -C <tree> …`；文件读写一律树内绝对路径。裸 `git status`、裸相对路径禁止。
2. **开工回显与读自述**：建树后 `new` 输出会给出「📄 开工先读自述」路径；恢复会话时先跑 `worktree.sh status <tree>`（树 + 主区双侧 + 自述路径），**显式读取该 `WORKTREE.md`** 并确认基线与分支（文件在私有 gitdir，宿主不会自动从树根加载它）。
3. **每次交付回显**：报告"改了什么"时附本树路径 + `git -C <tree> log --oneline -1` + `status --short` 摘要，证明改动确实在树里。
4. **禁止** `cd <tree>` 后跑裸命令（宿主工具 cwd 不一定跟随，行为不可预期）。

## 五、收口

1. `check <tree>` 体检五项（判据见 [reference.md](reference.md) §5）：树内未提交非忽略项（软链与已跟踪改动不豁免）/ 悬空 symlink / `agents-append.md` 未回流 / 分支未合流与误入库审计 / 主区状态（信息位）。
2. 回流：append 记忆并回主区 `AGENTS.md`；需求文档与台账归位主区；主区跑 `req update` 补状态与分支映射。树内提交只按业务文件清单显式 `git add <文件>`，**禁 `git add -A`**。
3. **合流命令只取最近一次 `check` 的输出**（仅「误入库审计已过」时给出经 shell 转义的 merge 命令；自述模板**不预印静态 merge 命令**，不要凭旧文本或记忆执行 merge）。等用户确认已合；若审计报新增 `WORKTREE.md` 或新增软链，先按提示清理误入库提交。若提交已被 cherry-pick/等价合入，`check` 会提示无需 merge。
4. `clean <tree> --delete-branch`（内置体检；旧树根合法 `WORKTREE.md` 会先自动迁入私有 gitdir 再体检），`worktree list` 复核只剩主区。`git worktree remove` 不跟随软链删主区目标，但 `--force` 会强删**本树内**未跟踪残留（未回流文档须先归位）。

## 六、与既有 skill 的分工

| skill | 关系 |
|---|---|
| `delivery-slicing` / `integration-merge` | 它们管"一个需求切成 N 片跨窗口并行"（handoff 契约归它们）；本 skill 管"一条新需求整块挪到隔离树"（会话内串行，树当工作目录用）。环境前提清单复用前者，不重述 |
| `plan-track` | 台账落 `.plans/<slug>/` 在树内；**建档前先查主区同名台账**，避免平行台账 |
| `module-teach` | 其"干净闸门"针对同树串行场景，本 skill 不改变其语义 |
| `gitnexus-index` | per-branch 索引槽能否多树并存未实测——树内代码索引不可用时降级 grep，不重建索引（红线 5） |

## 七、降级

- **无 git**（`plan`/`new` 报环境错误）→ 告知用户，退回"约定先提交主区半成品再原地切分支"。
- **磁盘紧张**（仓库 pack 很大）→ `new` 前用 `git count-objects -vH` 提示树大小量级，让用户决定是否改用 `--detach` 探针式短用。
- **主区有未提交的物料清单变更** → `plan` 照常跑（读文件系统不读 index）；草稿须提交入库后才会被后续 `new` 采用，未提交草稿不生效并告警。

## 约束

- 本 skill 只写三处：新树目录（`new`/`clean` 管辖）、新树私有 gitdir 下的 `WORKTREE.md`、主区 `.worktree-materials.md` 草稿（仅 `plan --save`）。**不碰主区其他文件**，也不写共享的 `.git/info/exclude` 豁免。
- 命名：树目录默认 `<主区父目录>/<主区名>-wt/<slug>`；分支默认 `feat/<slug>`；与既有树冲突时显式报错，不自作改名。
- `WORKTREE.md` 位于 `$(git -C <tree> rev-parse --git-dir)/WORKTREE.md`（物理不入工作区、随 `worktree remove` 自动删除）；`.worktree-materials.md` 入库（跨树共享）。

## 反模式

1. 用 `git stash` + 切分支冒充隔离——两处半成品卷在同一工作目录，正是本 skill 要防的事。
2. 在主窗口"顺手"直接编辑树内文件却不带树路径——cwd 还在主区，写错对象且无回显可查。
3. 树内跑 `req` 写操作 / 索引重建 / 代为 `git commit` / `git add -A`——全量暂存会把未忽略软链和自述卷进提交。
4. 把 `WORKTREE.md` 当 handoff——handoff 是 `delivery-slicing` 的砖头启动词，语义不同。
5. 清理时 `rm -rf` 树目录——留下 stale 条目且跳过体检；尤其**严禁对软链带尾斜杠 `rm -rf link/`**（实测会跟进软链删光主区目标目录里的文件而软链还在，不带斜杠的 `rm -rf link` 才只删链接本身）；用 `clean`，误删后用 `git worktree prune` 补救。
6. 绕过 `check-ignore` 手动在树内 `ln -s` 未忽略物料，或把 `WORKTREE.md` 放回工作区根目录——都会重新制造可误提交污染源。

## 更多资源

- [reference.md](reference.md)：物料清单格式、四类判定细则、体检逐项判据、负向场景 10 条、术语表、实测记录。
