#!/usr/bin/env bash
# worktree.sh — 隔离工作树：建树 / 接物料 / 状态回显 / 收口体检 / 干净清理
# 零依赖：git + coreutils（bash ≥ 4）。
# 退出码：0 成功 / 1 拒绝（预检或体检不过）/ 2 用法或环境错误
set -euo pipefail
# 防外部 hook/IDE 注入 GIT_DIR 等变量劫持 git -C 的真实仓库（曾导致自述写进主区 .git、身份闸门误判）
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE

VERSION="2026-12-23.2"

die() { echo "error: $*" >&2; exit 2; }
bad() { echo "reject: $*" >&2; exit 1; }

usage() {
  cat <<'EOF'
用法: worktree.sh <子命令> [参数]                （零依赖：git + coreutils）

  list                                列本仓全部工作树
  plan   [--main DIR] [--save]        扫描主区顶层物料，按四类处置分类
                                       --save 把未入库项写成清单草稿 .worktree-materials.md（交人确认入库后才生效）
  new    <slug> [opts]                建隔离树 + 接物料 + 生成 WORKTREE.md（存本树私有 git 目录，不进工作区）
        --main DIR     主区路径（默认：当前 git 顶层）
        --base REF     基线（默认 HEAD；主区脏时主区未提交改动不会进树）
        --branch NAME  新分支（默认 feat/<slug>；已存在即拒绝，不覆盖不加 -f）
        --detach       不建分支（探针树）
        --path DIR     树路径（默认 <主区父目录>/<主区名>-wt/<slug>）
        --req ID       关联需求号，写进 WORKTREE.md
  status <tree>                       双侧回显 + 自述文件路径：本树 + 主区（分支/基线/未提交数）
  check  <tree>                       收口体检五项（未提交非忽略项 / 悬空 / 未回流 / 未合流与误入库审计 / 主区信息位），不过退 1
  clean  <tree> [--force] [--delete-branch]
                                      体检通过才 remove + prune；--force 跳过体检（须用户明确确认）

约定：本脚本只写"新树目录"与本树私有 gitdir（自述）；主区仅 plan --save 时写清单草稿。
AI 不代为 commit/merge（本机 commit.gpgsign=true），提交禁 git add -A、只按具体文件暂存，收口命令交用户执行。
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

# 自述存于本树私有 gitdir（linked worktree 下为 <主区>/.git/worktrees/<id>/），不进入工作区，杜绝被 git add 误提交
worktree_git_dir() { # $1=tree → 本树绝对 gitdir
  local gd
  gd="$(git -C "$1" rev-parse --path-format=absolute --git-dir 2>/dev/null)" \
    || gd="$(cd "$1" && cd "$(git rev-parse --git-dir)" && pwd -P)"
  printf '%s' "$gd"
}

worktree_md_meta_path() { # $1=tree → 新版自述完整路径
  printf '%s/WORKTREE.md' "$(worktree_git_dir "$1")"
}

is_skill_md() { # $1=文件 → 本 skill 自述（普通文件非软链，含标题与身份表标记）
  local f="$1"
  [ -f "$f" ] && [ ! -L "$f" ] \
    && grep -qF '# WORKTREE.md（工作树自述）' "$f" \
    && grep -qF '| 本树路径 |' "$f"
}

find_worktree_md() { # $1=tree → 已存在的自述路径（新位置优先，兼容旧树根位置），无则退 1
  local tree="$1" meta
  meta="$(worktree_md_meta_path "$tree" 2>/dev/null || true)"
  if [ -n "$meta" ] && is_skill_md "$meta"; then printf '%s' "$meta"; return 0; fi
  if is_skill_md "$tree/WORKTREE.md"; then printf '%s' "$tree/WORKTREE.md"; return 0; fi
  return 1
}

merge_cmd_str() { # $1=main $2=branch → 可安全照抄进 shell 的 merge 命令（元字符转义）
  local qm qb
  printf -v qm '%q' "$1"
  printf -v qb '%q' "$2"
  printf 'git -C %s merge %s' "$qm" "$qb"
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
  echo "-- 未入库（新树缺失）$n 项：readonly→symlink（仅限已被 .gitignore 忽略者）；task→树内新建；env→优先树内重建；secret→显式点名才带"
  if [ "$SAVE" -eq 1 ]; then
    {
      echo "# 物料清单（worktree-workspace）——每行：路径 <TAB> 处置 <TAB> 备注"
      echo "# 处置 ∈ readonly|task|env|secret|skip；tracked 项无需列出（checkout 自带 HEAD 基线）"
      echo "# 本文件须入库，new 只读树内已入库版本；生成草稿后请人工核对再提交。"
      printf '%s\n' "$rows" | awk -F'\t' '$2!="tracked" {printf "%s\t%s\t# %s\n", $1, $3, $2}'
    } > "$MAIN/.worktree-materials.md"
    echo "草稿已写: $MAIN/.worktree-materials.md（未提交不生效，人工确认并提交入库后 new 才采用）"
  fi
}

emit_worktree_md() { # $1=tree $2=main $3=branch显示 $4=base短哈希 $5=base标题 $6=symlink清单 $7=mkdir清单 $8=提醒清单
  local tree="$1" main="$2" branchline="$3" basec="$4" subject="$5" links="$6" dirs="$7" notes="$8"
  local reqline="—"
  [ -n "$REQ" ] && reqline="$REQ"
  local self mdpath
  self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  mdpath="$(worktree_md_meta_path "$tree")"
  cat > "$mdpath" <<EOF
# WORKTREE.md（工作树自述）

> 本文件位于本树私有 git 目录（\`$mdpath\`），**不进入工作区、不会被 git add 收走**，只属于这一棵树。
> **先读完本文件再动手**——它是本树全部启动上下文。干活形态：建树、改代码、收口都在**当前这个会话窗口**内完成，改动只落本树。

## 身份

| 项 | 值 |
|---|---|
| 本树路径 | \`$tree\` |
| 自述路径 | \`$mdpath\` |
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
4. **不代为提交、禁止 \`git add -A\` / \`git add .\`**：提交只显式 \`git add <具体业务文件>\`；
   \`commit.gpgsign=true\` 非交互提交必失败，提交/合并命令输出交用户执行，禁止 \`--no-gpg-sign\`。
5. **只读物料禁止重建**：symlink 进来的索引类物料（.web-index/ 等）在本树只消费，
   重建/建造命令回主区跑，否则两树互踩同一份共享资产。
6. **项目记忆分层写**：主区 \`AGENTS.md\` 经 symlink 只读接续（另一条线也在写它）；本任务新增
   结论写 \`.plans/$SLUG_OF_MD/agents-append.md\`，收口时并回主区。
7. **清理前先体检**：删本树前跑 \`worktree.sh check\`，不得 \`rm -rf\` 了事。

## 回流与清理

\`\`\`bash
# 1) 体检（含未提交/未忽略检查与分支误入库审计；未合流时退出码 1 属预期，会给出安全 merge 命令）
bash "$self" check "$tree"
# 2) 回流：agents-append.md 并回主区 AGENTS.md；需求文档/台账归位主区
# 3) 合流（探针树 detached 无需合流）——这里不预印静态 merge 命令，禁止凭记忆或旧文本执行 merge：
#    只执行最近一次 worktree.sh check 输出中标注「误入库审计已过」时给出的那条 git -C ... merge ... 命令；
#    check 报「已拦截合流命令」或未给出该命令时，一律禁止 merge。
# 4) 用户确认已合流后清理：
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
  [ -n "$TREE" ] || TREE="$(dirname "$MAIN")/$(basename "$MAIN")-wt/$SLUG"
  [ -n "$BRANCH" ] || BRANCH="feat/$SLUG"
  if [ "$DETACH" -eq 0 ]; then
    printf '%s' "$BRANCH" | grep -Eq '^[a-zA-Z0-9][a-zA-Z0-9._/-]*$' \
      || die "--branch 只允许字母数字与 . _ / -（首字符须为字母数字，防命令注入）：$BRANCH"
  fi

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

  # 清单只读树内 checkout 出的已入库版本；主区未提交改动/草稿只告警、不生效
  MANIFEST="$TREE/.worktree-materials.md"
  if [ -f "$MAIN/.worktree-materials.md" ]; then
    if [ -n "$(git -C "$MAIN" status --porcelain -- .worktree-materials.md)" ]; then
      if [ -f "$MANIFEST" ]; then
        echo "⚠️ 主区 .worktree-materials.md 有未提交修改，本次仅采用树内基线的已入库版本"
      else
        echo "⚠️ 主区 .worktree-materials.md 未入库或不在所选基线（--base）中，本次忽略该草稿并回退默认分类"
      fi
    elif [ ! -f "$MANIFEST" ]; then
      echo "⚠️ 所选基线（--base）不含 .worktree-materials.md，本树清单不生效，回退默认分类"
    fi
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
        elif ! git -C "$TREE" check-ignore -q -- "$name"; then
          notes+="| \`$name\` | 只读物料，但未被树内 .gitignore 忽略 | ⏭ 已跳过 symlink（防 git add -A 误提交软链；\`dir/\` 尾斜杠规则不忽略同名软链）。请主区 .gitignore 加无尾斜杠条目 \`$name\` 后重接 |"$'\n'
        else
          ln -s "$MAIN/$name" "$TREE/$name"
          links+="| \`$name\` | 只读 symlink → 主区单一真源（已过 check-ignore） | ✅ 已接 |"$'\n'
        fi
        ;;
      task)
        if [ -L "$MAIN/$name" ]; then
          notes+="| \`$name\` | 主区条目本身是 symlink | ⚠️ 未自动处置，请确认接续方式（禁把未忽略软链留给 git add） |"$'\n'
        elif [ -d "$MAIN/$name" ]; then
          mkdir -p "$TREE/$name"
          dirs+="| \`$name\` | 任务态 → 树内新建（禁止 symlink 主区） | ✅ 空目录 |"$'\n'
        else
          notes+="| \`$name\` | 任务态文件，未接入 | ⏸ 留在主区，需要时手动点名 copy |"$'\n'
        fi
        ;;
      env)
        notes+="| \`$name\` | 环境产物 | ⏸ 不接入；优先按 delivery-slicing 清单在树内重建。若需 symlink 主区，须先确认已被 .gitignore 忽略（无尾斜杠条目），否则 check 会拦截 |"$'\n'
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

  local basec subject mdpath
  basec="$(git -C "$TREE" rev-parse --short HEAD)"
  subject="$(git -C "$TREE" log -1 --format=%s)"
  SLUG_OF_MD="$SLUG"
  emit_worktree_md "$TREE" "$MAIN" "$BRANCH" "$basec" "$subject" "${links:-（无）}" "${dirs:-（无）}" "${notes:-（无）}"
  mdpath="$(worktree_md_meta_path "$TREE")"

  echo "✅ 树已建: $TREE"
  echo "   分支: $BRANCH   基线: $basec（$subject）   主区: $MAIN"
  echo "📄 开工先读自述（不在工作区，防自动读取漏掉须显式读）: $mdpath"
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
  local mdpath st
  mdpath="$(find_worktree_md "$TREE" 2>/dev/null || true)"
  echo "   自述文件（开工先读）: ${mdpath:-（无——非本 skill 树或已丢失）}"
  st="$(git -C "$TREE" -c core.quotePath=false status --porcelain || true)"
  n="$(printf '%s' "$st" | grep -c . || true)"; echo "   未提交: $n 项"
  printf '%s\n' "$st" | head -n 20 || true
  br="$(git -C "$MAIN" symbolic-ref -q --short HEAD || echo "(detached)")"
  n="$(git -C "$MAIN" status --porcelain | wc -l)"
  echo "── 主区 $MAIN ──  $br @ $(git -C "$MAIN" rev-parse --short HEAD)   未提交: $n 项（**别动它**）"
}

audit_branch_pollution() { # $1=tree $2=merge_base $3=branch → 打印污染项；0=审计成功（含无结果），2=执行失败；子壳 EXIT trap 必清临时文件
  (
    local tmp meta m oldmode newmode p1
    tmp="$(mktemp "${TMPDIR:-/tmp}/wt-check-diff.XXXXXX")" || exit 2
    trap 'rm -f -- "$tmp"' EXIT
    git -C "$1" diff --raw -z --no-renames "$2" "$3" > "$tmp" || exit 2
    while IFS= read -r -d '' meta && IFS= read -r -d '' p1; do
      m="${meta#:}"; oldmode="${m%% *}"; newmode="${m#* }"; newmode="${newmode%% *}"
      if [ "$p1" = "WORKTREE.md" ] && [ "$oldmode" = "000000" ]; then
        printf '     %s\n' 'WORKTREE.md（分支新增根目录自述文件）'
      fi
      if [ "$newmode" = "120000" ] && [ "$oldmode" != "120000" ]; then
        printf '     %s\n' "$p1（分支新增 symlink，mode 120000，须确认非物料接续混入）"
      fi
    done < "$tmp"
    exit 0
  )
}

run_check() { # $1=tree $2=main → 0 通过 / 1 不过
  local tree="$1" main="$2" fail=0 line p out=""
  # 入口硬校验：两侧必须是有效工作树，且属于同一仓库（防"路径打错→空转假绿"）
  git -C "$tree" rev-parse --git-dir >/dev/null 2>&1 || die "不是有效工作树: $tree"
  git -C "$main" rev-parse --git-dir >/dev/null 2>&1 || die "不是有效 git 仓库: $main"
  local tc mc
  tc="$(git -C "$tree" rev-parse --path-format=absolute --git-common-dir 2>/dev/null \
        || (cd "$tree" && d="$(git rev-parse --git-common-dir)" && cd "$d" && pwd -P))"
  mc="$(git -C "$main" rev-parse --path-format=absolute --git-common-dir 2>/dev/null \
        || (cd "$main" && d="$(git rev-parse --git-common-dir)" && cd "$d" && pwd -P))"
  [ "$tc" = "$mc" ] || die "TREE 与主区不属同一仓库（$tree ↔ $main）——拒绝跨仓体检"
  echo "== 收口体检: $tree =="
  # 1) 树内未提交/未跟踪/未忽略：软链不豁免；任务态目录只豁免未跟踪（??）项，已跟踪改动必须拦（防强删丢改动）
  #    先落变量检查 git status 退出码（进程替换会吞退出码，索引损坏时曾因此假绿强删未跟踪文件）
  local status_out st_ok=0
  if ! status_out="$(git -C "$tree" -c core.quotePath=false status --porcelain 2>/dev/null)"; then
    echo "⚠️ [1] git status 执行失败（索引损坏或仓库异常），fail-closed 拒绝体检通过与非 force 清理"
    fail=1
  else
    st_ok=1
    while IFS= read -r line; do
      [ -z "$line" ] && continue
      p="${line:3}"
      case "${line:0:1}" in
        R|C) p="${p#* -> }" ;;  # 仅重命名/复制行含 " -> "，取首个分隔符右侧目标路径
      esac
      p="${p%\"}"; p="${p#\"}"
      if [ "${line:0:2}" = "??" ]; then
        case "$p" in
          .plans/|.plans/*|.debug/|.debug/*|temp/|temp/*|.ui-review/|.ui-review/*|.codebuddy/|.codebuddy/*|.delivery/|.delivery/*) continue ;;
        esac
      fi
      out+="$line"$'\n'
    done <<< "$status_out"
  fi
  if [ "$st_ok" -eq 1 ]; then
    if [ -n "$out" ]; then
      echo "⚠️ [1] 树内有未提交或未忽略的改动/文件（含软链与任务态目录内已跟踪改动）:"; printf '%s' "$out" | sed 's/^/     /'
      if [ -f "$tree/WORKTREE.md" ]; then
        echo "     提示：旧版树根 WORKTREE.md 在执行 clean 时会自动迁入私有 git 目录（勿手动删除，手动删会丢本 skill 树身份凭据）。"
      fi
      fail=1
    else
      echo "✅ [1] 树内无未提交的非忽略改动（仅豁免未跟踪任务态目录；软链与已跟踪改动不豁免）"
    fi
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
  # 4) 分支合流检查：未合流计数（fail-closed）+ 补丁等价识别 + 单次 diff 误入库审计（拦截根 WORKTREE.md / 新增软链）
  local branch mainbr ahead
  if branch="$(git -C "$tree" symbolic-ref -q --short HEAD)"; then
    mainbr="$(git -C "$main" symbolic-ref -q --short HEAD || echo '')"
    if [ -z "$mainbr" ]; then
      echo "⚠️ [4] 主区处于 detached HEAD（cherry-pick/bisect 中途？），无法确定合流目标——先与用户确认主区状态，禁止盲目清理"
      fail=1
    elif ! ahead="$(git -C "$main" rev-list --count "$mainbr..$branch" 2>/dev/null)" || [[ ! "$ahead" =~ ^[0-9]+$ ]]; then
      echo "⚠️ [4] 无法统计 $mainbr..$branch 未合流提交数（rev-list 失败），拒绝盲发合流命令或假报已合流"
      fail=1
    elif [ "$ahead" -gt 0 ]; then
      local unp cherry_out
      if ! cherry_out="$(git -C "$main" cherry "$mainbr" "$branch" 2>/dev/null)"; then
        echo "⚠️ [4] 无法执行 git cherry 计算补丁等价提交（git 返回非零），fail-closed 拒绝盲判已合入或盲发 merge"
        fail=1
      else
        unp="$(printf '%s\n' "$cherry_out" | grep -c '^+ ' || true)"
        if [ "$unp" = "0" ]; then
          echo "ℹ️ [4] 分支 $branch 的 $ahead 个提交补丁已等价进入 $mainbr（cherry-pick/squash），无需 merge；分支引用清理交用户确认"
        else
          local merge_base polluted
          merge_base="$(git -C "$tree" merge-base "$mainbr" "$branch" 2>/dev/null || true)"
          if [ -z "$merge_base" ]; then
            echo "⚠️ [4] 无法计算 $mainbr 与 $branch 的共同祖先（merge-base），拒绝盲发合流命令"
            fail=1
          elif ! polluted="$(audit_branch_pollution "$tree" "$merge_base" "$branch")"; then
            echo "⚠️ [4] 分支 diff 误入库审计执行失败，fail-closed 拒绝盲发合流命令"
            fail=1
          elif [ -n "$polluted" ]; then
            echo "⚠️ [4] 分支 $branch 检出疑似误入库的工作树物料/新增软链（$ahead 个提交未进 $mainbr，已拦截合流命令）:"
            printf '%s\n' "$polluted"
            echo "        处置：先与用户确认；误入库则从分支移除（如 git rm --cached <路径> 并修正提交）后重跑 check；确属业务交付软链则由用户核查后自行合流。"
            fail=1
          else
            echo "⚠️ [4] 分支 $branch 有 $ahead 个提交未进 $mainbr（误入库审计已过），合流命令（交用户执行，勿代提交）:"
            printf '        %s\n' "$(merge_cmd_str "$main" "$branch")"
            fail=1
          fi
        fi
      fi
    else
      echo "✅ [4] 分支 $branch 已合流入 $mainbr"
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
  run_check "$TREE" "$MAIN" || bad "体检未过——按上述逐项处置后重跑；确认无风险才可 clean --force（需用户点头，且不会放行合流）"
  echo "🟢 体检通过，可清理。"
}

cmd_clean() {
  [ $# -ge 1 ] || die "clean 需要 <tree>"
  TREE="$1"; shift
  if [ $# -gt 0 ]; then parse_common "$@"; fi
  MAIN="${MAIN:-$(main_of_tree "$TREE")}"
  [ "$(git -C "$TREE" rev-parse --show-toplevel 2>/dev/null)" = "$(git -C "$MAIN" rev-parse --show-toplevel)" ] \
    && die "$TREE 就是主区本身——clean 只作用于隔离树，拒绝操作主区"
  # 旧版树根 WORKTREE.md 自动迁入私有 gitdir（保留身份凭据、消除未跟踪阻塞），不手动删也无需写 info/exclude
  local meta_md=""
  meta_md="$(worktree_md_meta_path "$TREE" 2>/dev/null || true)"
  if [ -n "$meta_md" ] && [ ! -e "$meta_md" ] && is_skill_md "$TREE/WORKTREE.md"; then
    mv -- "$TREE/WORKTREE.md" "$meta_md"
    echo "ℹ️ 已将旧版树根 WORKTREE.md 迁入本树私有 git 目录：$meta_md"
  fi
  # 红线 4 兜底：无有效本 skill 自述（含内容标记且非软链）≈ 非本 skill 创建的树，拒绝清理
  if ! find_worktree_md "$TREE" >/dev/null; then
    bad "$TREE 无有效 WORKTREE.md（私有 gitdir 与树根均无合法自述）——非本 skill 创建的树，拒绝清理（确属可删请用户亲自执行 git worktree remove）"
  fi
  local branch=""
  branch="$(git -C "$TREE" symbolic-ref -q --short HEAD || true)"
  if [ "$FORCE" -eq 1 ]; then
    echo "⚠️ --force：跳过体检（按约定须已向用户确认无未回流物料；仅用于清树，不代表分支可合流）"
  else
    run_check "$TREE" "$MAIN" \
      || bad "体检未过，拒绝清理。先回流/合流，或经用户确认后 --force"
  fi
  # git worktree remove 不跟随软链删主区目标（仅删树目录）；但 --force 会删本树未跟踪残留，故非 force 必须先过上方 run_check
  # 新自述在私有 gitdir 内随 remove 一并删除；已跟踪改动/污染分支由 run_check 拦截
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
