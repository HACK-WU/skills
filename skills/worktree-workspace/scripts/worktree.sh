#!/usr/bin/env bash
# worktree.sh — 隔离工作树：建树 / 接物料 / 状态回显 / 收口体检 / 干净清理
# 零依赖：git + coreutils（bash ≥ 4）。
# 退出码：0 成功 / 1 拒绝（预检或体检不过）/ 2 用法或环境错误
set -euo pipefail

VERSION="2026-12-17.1"

die() { echo "error: $*" >&2; exit 2; }
bad() { echo "reject: $*" >&2; exit 1; }

usage() {
  cat <<'EOF'
用法: worktree.sh <子命令> [参数]                （零依赖：git + coreutils）

  list                                列本仓全部工作树
  plan   [--main DIR] [--save]        扫描主区顶层物料，按四类处置分类
                                       --save 把未入库项写成清单草稿 .worktree-materials.md（交人确认后入库）
  new    <slug> [opts]                建隔离树 + 接物料 + 生成 WORKTREE.md
        --main DIR     主区路径（默认：当前 git 顶层）
        --base REF     基线（默认 HEAD；主区脏时主区未提交改动不会进树）
        --branch NAME  新分支（默认 feat/<slug>；已存在即拒绝，不覆盖不加 -f）
        --detach       不建分支（探针树）
        --path DIR     树路径（默认 <主区父目录>/<主区名>-wt/<slug>）
        --req ID       关联需求号，写进 WORKTREE.md
  status <tree>                       双侧回显：本树 + 主区（分支/基线/未提交数）
  check  <tree>                       收口体检五项（未提交 / 悬空 / 未回流 / 未合流 / 主区信息位），不过退 1
  clean  <tree> [--force] [--delete-branch]
                                      体检通过才 remove + prune；--force 跳过体检（须用户明确确认）

约定：本脚本只写"新树目录"；主区仅 plan --save 时写清单草稿。
AI 不代为 commit/merge（本机 commit.gpgsign=true），收口一律输出命令交用户执行。
EOF
}

# ---------- 参数 ----------
CMD="${1:-}"; [ -n "$CMD" ] || { usage >&2; exit 2; }
shift

MAIN="" BASE="HEAD" BRANCH="" TREE="" REQ="" SLUG=""
DETACH=0 SAVE=0 FORCE=0 DELETE_BRANCH=0

parse_common() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --main)          [ $# -ge 2 ] || die "--main 需要参数"; MAIN="$2"; shift 2 ;;
      --base)          [ $# -ge 2 ] || die "--base 需要参数"; BASE="$2"; shift 2 ;;
      --branch)        [ $# -ge 2 ] || die "--branch 需要参数"; BRANCH="$2"; shift 2 ;;
      --path)          [ $# -ge 2 ] || die "--path 需要参数"; TREE="$2"; shift 2 ;;
      --req)           [ $# -ge 2 ] || die "--req 需要参数"; REQ="$2"; shift 2 ;;
      --detach)        DETACH=1; shift ;;
      --save)          SAVE=1; shift ;;
      --force)         FORCE=1; shift ;;
      --delete-branch) DELETE_BRANCH=1; shift ;;
      *) die "未知参数: $1" ;;
    esac
  done
}

resolve_main() {
  if [ -z "$MAIN" ]; then
    MAIN="$(git rev-parse --show-toplevel 2>/dev/null)" || die "不在 git 仓库内，且未给 --main"
  fi
  git -C "$MAIN" rev-parse --git-dir >/dev/null 2>&1 || die "主区不是 git 仓库: $MAIN"
  MAIN="$(git -C "$MAIN" rev-parse --show-toplevel)"
}

# 从任意一棵树反推主区（linked worktree 的 common-dir 指向主区 .git）
main_of_tree() {
  local common
  common="$(git -C "$1" rev-parse --git-common-dir)" || die "不是有效工作树: $1"
  case "$common" in /*) ;; *) common="$1/$common" ;; esac
  dirname "$common"
}

# ---------- 物料分类 ----------
MANIFEST=""

classify() { # $1=顶层条目名 → readonly|task|env|secret|skip
  local name="$1" m
  if [ -n "$MANIFEST" ] && [ -f "$MANIFEST" ]; then
    m="$(awk -F'\t' -v n="$name" '$1==n {print $2; exit}' "$MANIFEST")"
    case "$m" in readonly|task|env|secret|skip) echo "$m"; return ;; esac
  fi
  case "$name" in
    AGENTS.md|CLAUDE.md|.web-index|.fe-index|.module-experts|.solutions|ui-tools)
      echo readonly ;;
    node_modules|.venv|venv|dist|build|__pycache__|.pytest_cache|.mypy_cache|.next|target)
      echo env ;;
    .env|.env.*|*.pem|*.key|credentials|credentials.*)
      echo secret ;;
    *) echo task ;;
  esac
}

entry_state() { # $1=name → tracked|ignored|untracked（tracked = 该条目下有入库文件）
  local f
  f="$(git -C "$MAIN" ls-files -- "$1")"
  if [ -n "$f" ]; then echo tracked
  elif git -C "$MAIN" check-ignore -q -- "$1"; then echo ignored
  else echo untracked
  fi
}

scan_entries() { # 输出 name<TAB>state<TAB>class
  local name state cls
  while IFS= read -r name; do
    [ "$name" = ".git" ] && continue
    state="$(entry_state "$name")"
    if [ "$state" = tracked ]; then
      printf '%s\t%s\t%s\n' "$name" "$state" "-"
    else
      cls="$(classify "$name")"
      printf '%s\t%s\t%s\n' "$name" "$state" "$cls"
    fi
  done < <(ls -A "$MAIN")
}

# ---------- 子命令 ----------

cmd_list() {
  resolve_main
  git -C "$MAIN" worktree list
}

cmd_plan() {
  parse_common "$@"
  resolve_main
  MANIFEST="$MAIN/.worktree-materials.md"
  echo "== 主区物料分类（$MAIN）=="
  echo "路径	入库态	处置"
  local rows; rows="$(scan_entries)"
  echo "$rows" | awk -F'\t' '{printf "%-28s %-10s %s\n", $1, $2, $3}'
  local n; n="$(printf '%s\n' "$rows" | awk -F'\t' '$2!="tracked"' | wc -l)"
  echo "-- 未入库（新树缺失）$n 项：readonly→symlink 接续；task→树内新建；env→按 delivery-slicing 清单重建；secret→显式点名才带"
  if [ "$SAVE" -eq 1 ]; then
    {
      echo "# 物料清单（worktree-workspace）——每行：路径 <TAB> 处置 <TAB> 备注"
      echo "# 处置 ∈ readonly|task|env|secret|skip；tracked 项无需列出（checkout 自带 HEAD 基线）"
      echo "# 本文件须入库，新树才读得到。生成草稿后请人工核对再提交。"
      printf '%s\n' "$rows" | awk -F'\t' '$2!="tracked" {printf "%s\t%s\t# %s\n", $1, $3, $2}'
    } > "$MAIN/.worktree-materials.md"
    echo "草稿已写: $MAIN/.worktree-materials.md（未提交，待人工确认后入库）"
  fi
}

emit_worktree_md() { # $1=tree $2=main $3=branch显示 $4=base短哈希 $5=base标题 $6=symlink清单 $7=mkdir清单 $8=提醒清单
  local tree="$1" main="$2" branchline="$3" basec="$4" subject="$5" links="$6" dirs="$7" notes="$8"
  local reqline="—"
  [ -n "$REQ" ] && reqline="$REQ"
  local mergeline="（探针树 detached，无需合流）"
  [ "$branchline" != "(detached)" ] && mergeline="git -C \"$main\" merge $branchline"
  local self
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  cat > "$tree/WORKTREE.md" <<EOF
# WORKTREE.md（工作树自述）

> 本文件不入库，只属于这一棵树。**先读完本文件再动手**——它是本树全部启动上下文。
> 干活形态：建树、改代码、收口都在**当前这个会话窗口**内完成，改动只落本树。

## 身份

| 项 | 值 |
|---|---|
| 本树路径 | \`$tree\` |
| 分支 | $branchline |
| 基线 commit | \`$basec\`（$subject） |
| 主工作区 | \`$main\`（可能正被另一条线占用，**脏是常态，不要动它**） |
| 关联需求 | $reqline |
| 建树日期 | $(date +%F) |

## 物料接续状态

| 物料 | 处置 | 本树状态 |
|---|---|---|
$links
$dirs
$notes

## 硬约束（在本树里必须遵守）

1. **工作区锚定**：本会话的默认 cwd 与 git 上下文仍在主区。此后每条命令必须显式指向本树——
   \`git -C "$tree" …\`、读写一律用树内绝对路径；**禁止裸 \`git status\` / 裸相对路径**，
   否则会出现最坏失败：以为在改树，实际改了主区（主区正被另一条线写着）。
2. **每次交付回显**：报告改了什么时，附本树路径 + \`git -C "$tree" log --oneline -1\` 基线行 +
   \`git -C "$tree" status --short\` 摘要，证明改动确实在树里。
3. **\`req\` 写只在主区**：跨树 \`meta.json.lock\` 不互斥（锁的是路径），树内跑
   \`req create/update\` 会静默丢主区未提交的注册。树内只读（\`req list --json\`）。
4. **不代为提交**：本机 \`commit.gpgsign=true\`，非交互提交必失败；需要提交/合并时输出命令
   交用户执行，禁止 \`--no-gpg-sign\` 硬闯。
5. **只读物料禁止重建**：symlink 进来的索引类物料（.web-index/ 等）在本树只消费，
   重建/建造命令回主区跑，否则两树互踩同一份共享资产。
6. **项目记忆分层写**：主区 \`AGENTS.md\` 经 symlink 只读接续（另一条线也在写它）；本任务新增
   结论写 \`.plans/$SLUG_OF_MD/agents-append.md\`，收口时并回主区。
7. **清理前先体检**：删本树前跑 \`worktree.sh check\`，不得 \`rm -rf\` 了事。

## 回流与清理

\`\`\`bash
# 1) 体检（不过即拒绝清理）
bash "$self" check "$tree"
# 2) 回流：agents-append.md 并回主区 AGENTS.md；需求文档/台账归位主区
# 3) 合流由用户执行（gpgsign）：
$mergeline
# 4) 合流确认后清理：
bash "$self" clean "$tree"
\`\`\`

## 悬空链接告警

symlink 目标被主区改名/删除时，\`head\` 报 \`No such file or directory\`——**这不是"项目没这物料"**，
向用户确认主区状态，不得据此判定基线不存在。
EOF
}

cmd_new() {
  [ $# -ge 1 ] || die "new 需要 <slug>"
  SLUG="$1"; shift
  if [ $# -gt 0 ]; then parse_common "$@"; fi
  printf '%s' "$SLUG" | grep -Eq '^[a-z0-9][a-z0-9._-]*$' || die "slug 只允许小写字母数字与 . _ -：$SLUG"
  resolve_main
  MANIFEST="$MAIN/.worktree-materials.md"
  [ -n "$TREE" ] || TREE="$(dirname "$MAIN")/$(basename "$MAIN")-wt/$SLUG"
  [ -n "$BRANCH" ] || BRANCH="feat/$SLUG"

  # 预检（先检后写，失败不留半棵树）
  if [ "$DETACH" -eq 0 ]; then
    git -C "$MAIN" show-ref --verify --quiet "refs/heads/$BRANCH" \
      && bad "分支已存在: $BRANCH（不覆盖、不加 -f；换 slug，或确认无用后由用户在主区 git branch -d $BRANCH）"
  fi
  if [ -e "$TREE" ] && [ -n "$(ls -A "$TREE" 2>/dev/null)" ]; then
    bad "目标目录非空: $TREE"
  fi
  git -C "$MAIN" rev-parse --verify --quiet "$BASE" >/dev/null || die "基线不存在: $BASE"

  # 建树；失败 prune 回滚
  if [ "$DETACH" -eq 1 ]; then
    git -C "$MAIN" worktree add --detach "$TREE" "$BASE" >/dev/null 2>&1 \
      || { git -C "$MAIN" worktree prune; bad "worktree add 失败（已 prune 回滚）"; }
    BRANCH="(detached)"
  else
    # 预检已保证分支不存在 → add 失败时若留下 refs 必为本次所建，删掉才算"不留半棵树"
    git -C "$MAIN" worktree add -b "$BRANCH" "$TREE" "$BASE" >/dev/null 2>&1 \
      || { git -C "$MAIN" worktree prune; git -C "$MAIN" branch -D "$BRANCH" >/dev/null 2>&1 || true; bad "worktree add 失败（已 prune 回滚，不留孤儿分支）"; }
  fi

  # 接物料
  local links="" dirs="" notes="" name state cls
  local rows; rows="$(scan_entries)"
  while IFS="$(printf '\t')" read -r name state cls; do
    case "$state" in
      tracked)
        [ "$name" = ".requirements" ] \
          && notes+="| \`$name\` | tracked（checkout 自带 HEAD 基线） | ⚠️ 树内只读，写回主区（lock 不跨树互斥） |"$'\n' \
          || notes+="| \`$name\` | tracked | ✅ 在树里（**与主区未提交改动不同步**） |"$'\n'
        continue ;;
    esac
    case "$cls" in
      readonly)
        if [ -e "$TREE/$name" ] || [ -L "$TREE/$name" ]; then
          notes+="| \`$name\` | 清单标 readonly 但树内已有同名条目（tracked？） | ⚠️ 跳过 symlink，请核对清单 |"$'\n'
        else
          ln -s "$MAIN/$name" "$TREE/$name"
          links+="| \`$name\` | 只读 symlink → 主区单一真源 | ✅ 已接 |"$'\n'
        fi
        ;;
      task)
        if [ -L "$MAIN/$name" ]; then
          notes+="| \`$name\` | 主区条目本身是 symlink | ⚠️ 未自动处置，请确认接续方式 |"$'\n'
        elif [ -d "$MAIN/$name" ]; then
          mkdir -p "$TREE/$name"
          dirs+="| \`$name\` | 任务态 → 树内新建（禁止 symlink 主区） | ✅ 空目录 |"$'\n'
        else
          notes+="| \`$name\` | 任务态文件，未接入 | ⏸ 留在主区，需要时手动点名 copy |"$'\n'
        fi
        ;;
      env)
        notes+="| \`$name\` | 环境产物 | ⏸ 不接入；按 delivery-slicing 环境前提清单 symlink 只读或重建 |"$'\n'
        ;;
      secret)
        notes+="| \`$name\` | 机密配置 | ⏸ 默认不带；显式点名才 copy 并记进清理清单 |"$'\n'
        ;;
      *) if [ "$cls" = skip ]; then
           notes+="| \`$name\` | 清单标 skip | ⏸ 已确认不接入 |"$'\n'
         fi ;;
    esac
  done <<< "$rows"
  mkdir -p "$TREE/.plans/$SLUG"
  dirs+="| \`.plans/$SLUG/\` | 本次任务台账 + agents-append.md 落点 | ✅ 已建 |"$'\n'

  local basec subject
  basec="$(git -C "$TREE" rev-parse --short HEAD)"
  subject="$(git -C "$TREE" log -1 --format=%s)"
  SLUG_OF_MD="$SLUG"
  emit_worktree_md "$TREE" "$MAIN" "$BRANCH" "$basec" "$subject" "${links:-（无）}" "${dirs:-（无）}" "${notes:-（无）}"

  echo "✅ 树已建: $TREE"
  echo "   分支: $BRANCH   基线: $basec（$subject）   主区: $MAIN"
  echo "   已接物料：symlink $(printf '%s' "$links" | grep -c '^|' || true) 项，新建目录 $(printf '%s' "$dirs" | grep -c '^|' || true) 项"
  echo "⚓ 锚定：此后本会话一切操作指向 $TREE —— git -C $TREE、树内绝对路径；禁止裸相对路径与裸 git 命令"
  echo "   若主区该 slug 已有同名台账（$MAIN/.plans/$SLUG），先对照再开工（plan-track 查重含主区）。"
  [ -n "$REQ" ] && echo "   提醒：在主区执行 req update --id $REQ --branch $BRANCH（若 req 支持）回填分支映射。"
  return 0
}

cmd_status() {
  [ $# -ge 1 ] || die "status 需要 <tree>"
  TREE="$1"; shift
  if [ $# -gt 0 ]; then parse_common "$@"; fi
  [ -n "$TREE" ] && [ -d "$TREE" ] || die "树不存在: $TREE"
  git -C "$TREE" rev-parse --git-dir >/dev/null 2>&1 || die "不是有效工作树: $TREE"
  MAIN="${MAIN:-$(main_of_tree "$TREE")}"
  git -C "$MAIN" rev-parse --git-dir >/dev/null 2>&1 || die "不是有效 git 仓库: $MAIN"
  local tbr tb h br n
  tbr="$(git -C "$TREE" symbolic-ref -q --short HEAD || echo "(detached)")"
  tb="$(git -C "$TREE" rev-parse --short HEAD)"
  h="$(git -C "$TREE" log -1 --format=%s)"
  echo "── 本树 $TREE ──  $tbr @ $tb（$h）"
  local st
  st="$(git -C "$TREE" -c core.quotePath=false status --porcelain || true)"
  n="$(printf '%s' "$st" | grep -c . || true)"; echo "   未提交: $n 项"
  printf '%s\n' "$st" | head -n 20 || true
  br="$(git -C "$MAIN" symbolic-ref -q --short HEAD || echo "(detached)")"
  n="$(git -C "$MAIN" status --porcelain | wc -l)"
  echo "── 主区 $MAIN ──  $br @ $(git -C "$MAIN" rev-parse --short HEAD)   未提交: $n 项（**别动它**）"
}

run_check() { # $1=tree → 0 通过 / 1 不过
  local tree="$1" main="$2" fail=0 line p out=""
  # 入口硬校验：两侧必须是有效工作树，且属于同一仓库（防"路径打错→空转假绿"）
  git -C "$tree" rev-parse --git-dir >/dev/null 2>&1 || die "不是有效工作树: $tree"
  git -C "$main" rev-parse --git-dir >/dev/null 2>&1 || die "不是有效 git 仓库: $main"
  local tc mc
  tc="$(git -C "$tree" rev-parse --path-format=absolute --git-common-dir 2>/dev/null \
        || { cd "$tree" && dirname "$(git rev-parse --git-common-dir)"; })"
  mc="$(git -C "$main" rev-parse --path-format=absolute --git-common-dir 2>/dev/null \
        || { cd "$main" && dirname "$(git rev-parse --git-common-dir)"; })"
  [ "$tc" = "$mc" ] || die "TREE 与主区不属同一仓库（$tree ↔ $main）——拒绝跨仓体检"
  echo "== 收口体检: $tree =="
  # 1) 树内未提交/未跟踪（排除本 skill 的预期产物）
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    p="${line:3}"
    case "${line:0:1}" in
      R|C) p="${p##* -> }" ;;   # 仅重命名/复制行含 "old -> new"，普通文件名可能自带 ->
    esac
    p="${p%\"}"; p="${p#\"}"
    [ -L "$tree/$p" ] && continue
    case "$p" in
      WORKTREE.md|.plans/|.plans/*|.debug/|.debug/*|temp/|temp/*|.ui-review/|.ui-review/*|.codebuddy/|.codebuddy/*|.delivery/|.delivery/*) continue ;;
    esac
    out+="$line"$'\n'
  done < <(git -C "$tree" -c core.quotePath=false status --porcelain)
  if [ -n "$out" ]; then
    echo "⚠️ [1] 树内有未提交改动（回流/合流前先处理）:"; printf '%s' "$out" | sed 's/^/     /'
    fail=1
  else
    echo "✅ [1] 树内无未提交改动（已排除 WORKTREE.md/任务态目录/symlink）"
  fi
  # 2) 悬空 symlink
  local dangling=""
  while IFS= read -r p; do
    [ -e "$p" ] || dangling+="${p#"$tree"/}"$'\n'
  done < <(find "$tree" -maxdepth 1 -type l)
  if [ -n "$dangling" ]; then
    echo "⚠️ [2] 悬空 symlink（主区把目标改名/删了，先与用户确认）:"; printf '%s' "$dangling" | sed 's/^/     /'
    fail=1
  else
    echo "✅ [2] 无悬空 symlink"
  fi
  # 3) 记忆 append 未回流
  local app
  app="$(find "$tree/.plans" -name agents-append.md -size +0c 2>/dev/null || true)"
  if [ -n "$app" ]; then
    echo "⚠️ [3] 有新增项目记忆未并回主区 AGENTS.md: $app"
    fail=1
  else
    echo "✅ [3] 无未回流记忆（agents-append.md）"
  fi
  # 4) 分支未合流
  local branch mainbr ahead
  if branch="$(git -C "$tree" symbolic-ref -q --short HEAD)"; then
    mainbr="$(git -C "$main" symbolic-ref -q --short HEAD || echo '')"
    if [ -z "$mainbr" ]; then
      echo "⚠️ [4] 主区处于 detached HEAD（cherry-pick/bisect 中途？），无法确定合流目标——先与用户确认主区状态，禁止盲目清理"
      fail=1
    else
      ahead="$(git -C "$main" rev-list --count "$mainbr..$branch" 2>/dev/null || echo 0)"
      if [ "$ahead" -gt 0 ]; then
        echo "⚠️ [4] 分支 $branch 有 $ahead 个提交未进 $mainbr，合流命令（交用户执行，勿代提交）:"
        echo "        git -C \"$main\" merge $branch"
        fail=1
      else
        echo "✅ [4] 分支 $branch 已合流入 $mainbr"
      fi
    fi
  else
    echo "ℹ️ [4] detached（探针树），跳过合流检查"
  fi
  # 5) 主区信息位
  echo "ℹ️ [5] 主区 $main 未提交 $(git -C "$main" status --porcelain | wc -l) 项（属另一条线，勿代处理）"
  return "$fail"
}

cmd_check() {
  [ $# -ge 1 ] || die "check 需要 <tree>"
  TREE="$1"; shift
  if [ $# -gt 0 ]; then parse_common "$@"; fi
  MAIN="${MAIN:-$(main_of_tree "$TREE")}"
  [ "$(git -C "$TREE" rev-parse --show-toplevel 2>/dev/null)" = "$(git -C "$MAIN" rev-parse --show-toplevel)" ] \
    && die "$TREE 就是主区本身——check/clean 只作用于隔离树，拒绝操作主区"
  run_check "$TREE" "$MAIN" || bad "体检未过——按上述逐项处置后重跑；确认无风险才可 clean --force（需用户点头）"
  echo "🟢 体检通过，可清理。"
}

cmd_clean() {
  [ $# -ge 1 ] || die "clean 需要 <tree>"
  TREE="$1"; shift
  if [ $# -gt 0 ]; then parse_common "$@"; fi
  MAIN="${MAIN:-$(main_of_tree "$TREE")}"
  [ "$(git -C "$TREE" rev-parse --show-toplevel 2>/dev/null)" = "$(git -C "$MAIN" rev-parse --show-toplevel)" ] \
    && die "$TREE 就是主区本身——clean 只作用于隔离树，拒绝操作主区"
  # 红线 4 兜底：无 WORKTREE.md ≈ 非本 skill 创建的树（别人的演示树/手工树），拒绝清理
  if [ ! -f "$TREE/WORKTREE.md" ]; then
    bad "$TREE 无 WORKTREE.md——非本 skill 创建的树，拒绝清理（确属可删请用户亲自执行 git worktree remove）"
  fi
  local branch=""
  branch="$(git -C "$TREE" symbolic-ref -q --short HEAD || true)"
  if [ "$FORCE" -eq 1 ]; then
    echo "⚠️ --force：跳过体检（按约定须已向用户确认无未回流物料）"
  else
    run_check "$TREE" "$MAIN" \
      || bad "体检未过，拒绝清理。先回流/合流，或经用户确认后 --force"
  fi
  # 预期产物（WORKTREE.md、symlink）对 git 仍是脏，remove 必带 --force——
  # 安全性由上一步 run_check 兜底，此处不对"未预期脏"放行
  git -C "$MAIN" worktree remove --force "$TREE"
  git -C "$MAIN" worktree prune
  echo "✅ 已移除: $TREE"
  if [ "$DELETE_BRANCH" -eq 1 ] && [ -n "$branch" ]; then
    git -C "$MAIN" branch -d "$branch" \
      && echo "✅ 已删分支: $branch" \
      || echo "⚠️ 分支 $branch 未完全合流，git 拒绝删除（保留，不 -D）"
  fi
  git -C "$MAIN" worktree list
}

# ---------- 分发 ----------
case "$CMD" in
  list)   cmd_list "$@" ;;
  plan)   cmd_plan "$@" ;;
  new)    cmd_new "$@" ;;
  status) cmd_status "$@" ;;
  check)  cmd_check "$@" ;;
  clean)  cmd_clean "$@" ;;
  -h|--help|help) usage ;;
  *) die "未知子命令: $CMD" ;;
esac
