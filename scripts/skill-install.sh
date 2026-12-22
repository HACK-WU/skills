#!/usr/bin/env bash
# ============================================================
# Skills 安装器 — 基于 npx skills 管理本仓库的 AI Skills
#
# 管理目录: ~/.hackwu-skills/
#   ├── skills/              # 管理源读取位置（同步唯一来源；历史 = npx openclaw 落点）
#   ├── .agents/skills/      # npx skills >= 1.10 的 openclaw 落点（映射从 "skills" 改为 ".agents/skills"）
#   │                        #   落点漂移曾致 update 拉到新内容却同步旧快照（2026-12-22 事故），
#   │                        #   现由 reconcile_manage_skills_dir 在每次 npx 写入后收敛对齐
#   ├── skills-lock.json     # npx 生成的跟踪文件（update/remove/list 依据）
#   └── targets.list         # 目标目录记录: <目标目录>[\t<仓库1> <仓库2> ...]
#                            #   仓库列 = 该目标的来源意图（install 写入/合并），
#                            #   update/prune 据此圈定范围；老记录（无仓库列）
#                            #   首次使用时按目标现有 skill 反查来源并写回
#
# 同步范围: 管理源是多仓库共享池（--repo 只往池里追加），同步到目标时按
#           "本次操作的仓库"圈定范围，不会把其他仓库的 skill 带到目标。
#           （install 未指定 --repo 时 = 默认仓库 HACK-WU/skills；
#             update 未指定 --repo/-n 时 = 各目标自己的来源记录）
#
# 临时安装: 仅 install 支持 --no-record：在临时目录隔离安装后复制到 -t 目标，
#           不写入共享管理源 / skills-lock.json / targets.list。
#           因此全量 update/prune 不会包含该目标，update -t 也无法反查来源；
#           升级需用相同命令重装，删除需手动删目标下的 skill 目录。
#
# 脚本自更新: 每次运行自检一次（24h 节流）；发现新版只提示不覆盖，
#             要更新执行 self-update 子命令（自检恒定开启，无开关可关）。
#             管道执行（curl | bash）与 git 工作树内的副本不检查/不覆盖（后者用 git pull）。
#
# 参数容错: 子命令接受 -- 前缀（--self-update 等价 self-update）；
#           未知参数一律报错拒绝，绝不静默降级为 install —— 拼错的单词 /
#           加错前缀的输入不会被当成目标目录新建（历史事故：
#           .\skill-install.ps1 --self-update 静默执行 install 并建出同名目录）。
#
# 用法:
#   bash skill-install.sh install -t /path/to/target     # 安装（默认）
#   bash skill-install.sh install -n <names> --no-record -t <path>  # 临时安装（隔离，不留记录）
#   bash skill-install.sh update [-t ...] [-n names] [--repo ...]  # 更新并同步
#   bash skill-install.sh update --prune-missing [-t ...] [--repo ...]
#                                                         # 更新 + 清除上游已删除的 skill
#   bash skill-install.sh remove <names>                  # 删除 + 同步
#   bash skill-install.sh prune [-t ...] [-y]             # 清理目标中不属于其来源的 skill
#   bash skill-install.sh self-update                     # 更新脚本自身
#   bash skill-install.sh list [--repo ...]               # 列出已装 skill
#   bash skill-install.sh --help
#
# 兼容旧用法:
#   bash skill-install.sh -t /path/to/target
# ============================================================
set -euo pipefail

AGENT="openclaw"
REPOS=()

# 脚本自身版本（自更新比较用）。格式固定为 YYYY-MM-DD[.N]：
# 前缀定宽 → 字典序即版本序（LC_ALL=C 下比较，见 version_gt）
SCRIPT_VERSION="2026-12-22"

# 自更新来源（要指向内网镜像就改这两行常量：主源 + 兜底镜像）
SELF_URL_DEFAULT="https://raw.githubusercontent.com/HACK-WU/skills/master/scripts/skill-install.sh"
SELF_URL_MIRROR="https://cdn.jsdelivr.net/gh/HACK-WU/skills@master/scripts/skill-install.sh"
# 自检间隔（秒；0 = 每次都查）——脚本内常量，不做成环境变量
SELF_CHECK_TTL=86400

MANAGE_DIR="${HOME}/.hackwu-skills"
# 自检节流戳记（放在顶部：帮助文本会引用它，必须在 show_help 执行前已定义）
SELF_CHECK_FILE="${MANAGE_DIR}/.last-self-check"
MANAGE_SKILLS_DIR="${MANAGE_DIR}/skills"
LOCK_FILE="${MANAGE_DIR}/skills-lock.json"
TARGETS_FILE="${MANAGE_DIR}/targets.list"
DEFAULT_TARGETS_FILE="$HOME/.skill-targets"

# 可选技能目录：存放依赖第三方 skill/模块的技能（--optional 的别名目标）
OPTIONAL_REPO_URL="https://github.com/HACK-WU/skills/tree/master/skills-optional"

# 颜色
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1" >&2; exit 1; }

# ============================================================
# 参数解析
# ============================================================
ACTION=""
TARGETS=()
NAME_FILTER=""
CONFIG_FILE=""
POSITIONAL_TARGET=""
REPOS_SPECIFIED=0
PRUNE_APPLY=0
NO_RECORD=0       # --no-record：临时安装（隔离目录，不碰共享管理源与记录）
PRUNE_MISSING=0   # --prune-missing：update 时清掉上游仓库已删除的 skill
ISOLATED_TMP=""   # --no-record 的隔离目录（全局：EXIT trap 执行时局部变量已失效）
SELF_FORCE=0       # --force：self-update 时允许降级 / 覆盖 git 工作树内的副本

show_help() {
    cat << EOF
Skills 安装器 — 基于 npx skills 管理 AI Skills（脚本版本 ${SCRIPT_VERSION}）

用法:
  bash skill-install.sh <操作> [选项]
  操作:
    install      安装 skill 到目标目录（默认操作，可省略）
    update       更新管理源中已安装的 skill 并同步到目标目录
    remove       从管理源删除指定 skill 并同步删除所有目标
    prune        清理目标中"安装器装过但不属于该目标来源"的 skill（默认预演，-y 执行）
    self-update  更新脚本本身到最新版本（默认每次运行已自动自检，见下）
    list         列出管理源中已安装的 skill（含来源仓库）
    --help       显示此帮助
    --version    显示脚本版本

  说明:
    子命令也接受 -- 前缀（如 --self-update 等价 self-update）；
    未知参数一律报错拒绝，不会静默降级为 install（拼错的单词不会被当成目标目录）。

选项:
  -t <path>            目标目录（可多次使用，与 --file 互斥；update/prune 时限定处理的目标目录）
  -n <names>           指定 skill（逗号分隔，如 -n code-review,design-craft）
  --repo <owner/repo>  指定仓库（可多次使用；install/update 指定安装源，prune 指定期望来源，list 按来源过滤）
  --optional           别名，等价于 --repo $OPTIONAL_REPO_URL
                       （可选技能目录：依赖第三方 skill/模块的技能）
  --file <path>        从配置文件读取目标目录（与 -t 互斥）
  --no-record          临时安装（仅 install）：在临时目录隔离安装后复制到目标，
                       不写入共享管理源的 skills/ 与 skills-lock.json、targets.list；
                       全量 update/prune 不包含该目标，update -t 也反查不到来源
                       （升级用相同命令重装，删除手动移除目标下的 skill 目录）
  --prune-missing      仅 update：按仓库现状对齐——安装上游新增的 skill，并清理上游已删除的
                       （管理源 + lock + 所有目标；改过的会被 npx 保留并说明原因）；与 -n 互斥
  -y, --yes            prune 时真正执行删除（不加则只预演列出）
  --force              self-update 时允许降级 / 覆盖 git 工作树内的副本
  -h, --help           显示此帮助
  --version            显示脚本版本

同步范围:
  管理源是多仓库共享池，同步到目标时按"本次操作的仓库"圈定范围：
  指定 --repo 时只同步这些仓库的 skill（可再叠加 -n 收窄名称）；
  install 未指定 --repo 时 = 默认仓库 HACK-WU/skills；
  update 未指定 --repo / -n 时 = 各目标自己的来源记录
  （记录在 $MANAGE_DIR/targets.list 每行的仓库列；老记录（有路径无仓库列）
   首次使用时反查写回；完全没有记录行的目标不反查、update 也不新增记录
   （避免临时目标被转正）；判定不出则跳过，不做全量复制）。

脚本自更新:
  每次运行做一次自检（24h 一次），发现新版本只提示、不覆盖自身；
  要更新就执行 self-update 子命令（覆盖前留 <脚本>.bak）。
  管道执行（curl | bash）与 git 工作树内的副本不检查/不覆盖（后者请用 git pull）。
  自检恒定开启、没有关闭开关（只提示不覆盖 + 24h 节流，离线时几秒内快速失败）。
  --force              self-update 时允许降级 / 覆盖 git 工作树内的副本

默认配置文件（不指定 -t / --file 时读取）:
  $DEFAULT_TARGETS_FILE

管理目录:
  $MANAGE_DIR
  （npx skills 的安装/跟踪工作目录，update/remove/prune/list 基于此持续管理）

示例:
  bash skill-install.sh -t ~/projects/app
  bash skill-install.sh install -n code-review,design-craft -t ~/projects/app
  bash skill-install.sh install -n ui-ux-pro-max --no-record -t ~/app/ui-tools/vendor
                                                   # 临时安装：隔离安装，不进共享池/不写记录
  bash skill-install.sh install --optional -t ~/projects/app    # 只装可选技能
  bash skill-install.sh install --repo HACK-WU/skills --optional -t ~/app  # 主技能+可选技能
  bash skill-install.sh update -t ~/projects/app
  bash skill-install.sh update -n code-review --repo HACK-WU/skills
  bash skill-install.sh update --prune-missing     # 更新并清掉上游已删除的 skill
  bash skill-install.sh update --prune-missing --repo HACK-WU/skills -t ~/app
  bash skill-install.sh remove code-review
  bash skill-install.sh prune                      # 预演：列出各目标中外来的 skill
  bash skill-install.sh prune -t ~/app -y          # 执行清理指定目标
  bash skill-install.sh prune -t ~/app --repo HACK-WU/skills -y
                                                   # 以 --repo 为期望来源清理，并纠正该目标记录
  bash skill-install.sh list
  bash skill-install.sh list --repo anthropics/skills
  bash skill-install.sh self-update                # 手动检查并更新脚本自身
  bash skill-install.sh --version                  # 显示脚本版本

一键安装（默认安装 HACK-WU/skills）:
  curl -fsSL https://raw.githubusercontent.com/HACK-WU/skills/master/scripts/skill-install.sh | \\
    bash -s -- -t ~/projects/my-app
EOF
    exit 0
}

REMOVE_PENDING=0
while [ $# -gt 0 ]; do
    arg="$1"
    # 子命令容错：帮助里的 --help/--version 用了双横线，用户容易类推 --self-update；
    # 归一化后走既有子命令分支，避免落到 *) 被当成目标路径（历史事故：建出同名目录）
    case "$arg" in
        --install|--update|--remove|--prune|--self-update|--list) arg="${arg#--}" ;;
    esac
    case "$arg" in
        -h|--help) show_help ;;
        -t)
            shift
            [ $# -eq 0 ] && error "-t 需要参数"
            TARGETS+=("$1")
            ;;
        -n)
            shift
            [ $# -eq 0 ] && error "-n 需要参数"
            NAME_FILTER="${NAME_FILTER:+$NAME_FILTER,}$1"
            ;;
        --repo)
            shift
            [ $# -eq 0 ] && error "--repo 需要参数"
            REPOS+=("$1")
            REPOS_SPECIFIED=1
            ;;
        --repo=*) REPOS+=("${arg#*=}"); REPOS_SPECIFIED=1 ;;
        --optional)
            # 别名，等价于 --repo "$OPTIONAL_REPO_URL"
            REPOS+=("$OPTIONAL_REPO_URL")
            REPOS_SPECIFIED=1
            ;;
        --file)
            shift
            [ $# -eq 0 ] && error "--file 需要参数"
            CONFIG_FILE="$1"
            ;;
        --file=*) CONFIG_FILE="${arg#*=}" ;;
        --no-record) NO_RECORD=1 ;;
        --prune-missing) PRUNE_MISSING=1 ;;
        -y|--yes) PRUNE_APPLY=1 ;;
        --force) SELF_FORCE=1 ;;
        --version) echo "skill-install.sh $SCRIPT_VERSION"; exit 0 ;;
        install|update|remove|prune|self-update|list)
            [ -n "$ACTION" ] && error "已指定操作 ${ACTION}，不能同时指定 $arg"
            ACTION="$arg"
            if [ "$arg" = "remove" ]; then
                # remove 后第一个非选项参数是 skill 名称
                REMOVE_PENDING=1
            fi
            ;;
        -*) error "未知选项: ${arg}（使用 --help 查看帮助）" ;;
        *)
            if [ "$REMOVE_PENDING" = "1" ]; then
                NAME_FILTER="$arg"
                REMOVE_PENDING=0
            elif [ -z "$POSITIONAL_TARGET" ]; then
                # 兼容旧用法（当目标路径）之前，先拦"疑似拼错的子命令"：
                # 纯单词（无路径特征）且不是已存在目录 → 拒绝，绝不静默当目标新建
                case "$arg" in
                    */*|*\\*|*:*|*.*) POSITIONAL_TARGET="$arg" ;;
                    *)
                        if [ -d "$arg" ]; then
                            POSITIONAL_TARGET="$arg"
                        else
                            norm="${arg//-/}"
                            sug=""
                            for c in install update remove prune self-update list; do
                                if [ "${c//-/}" = "$norm" ]; then sug="$c"; break; fi
                            done
                            if [ -n "$sug" ]; then
                                error "无法识别的参数: ${arg}（是否想执行 '$sug'？）"
                            fi
                            error "无法识别的参数: ${arg}（不是已存在的目录；如要安装到新目录请用 -t <路径>）"
                        fi
                        ;;
                esac
            else
                error "无法识别的参数: $arg"
            fi
            ;;
    esac
    shift
done

# 默认操作：安装
[ -z "$ACTION" ] && ACTION="install"

# --no-record：仅 install 支持（隔离安装），且必须显式指定目标
if [ "$NO_RECORD" = "1" ]; then
    [ "$ACTION" = "install" ] || error "--no-record 仅适用于 install（update/remove/prune/list/self-update 不支持；升级请用相同 install 命令重装）"
    if [ ${#TARGETS[@]} -eq 0 ] && [ -z "$CONFIG_FILE" ] && [ -z "$POSITIONAL_TARGET" ]; then
        error "--no-record 需要显式目标：用 -t <path> / --file <path> / 位置参数指定，避免把默认目标变成未记录状态"
    fi
fi

# --prune-missing：仅 update 支持，且与 -n 互斥
if [ "$PRUNE_MISSING" = "1" ]; then
    [ "$ACTION" = "update" ] || error "--prune-missing 仅适用于 update（install/remove/prune/list/self-update 不支持）"
    [ -n "$NAME_FILTER" ] && error "--prune-missing 不能与 -n 同时使用（按整仓库/lock 名单比对，不接受名称收窄）"
fi

# 默认安装源：未指定 --repo 时使用 HACK-WU/skills
[ ${#REPOS[@]} -eq 0 ] && REPOS=("HACK-WU/skills")

# ============================================================
# 前置检查
# ============================================================
if ! command -v npx &>/dev/null; then
    error "未检测到 npx（本安装器基于 'npx skills' 管理技能，需 Node.js >= 22）。\n\n  请先安装 Node.js，任选其一：\n    1. 官方安装包: https://nodejs.org/ （选择 LTS 版本）\n    2. Linux (apt):  sudo apt install nodejs npm\n    3. Linux/macOS (nvm):  curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash\n    4. macOS (Homebrew):  brew install node\n\n  安装完成后重试本脚本。"
fi

# 检查 Node.js 版本（npx skills 依赖 Node >= 22）
if command -v node &>/dev/null; then
    NODE_MAJOR=$(node -v 2>/dev/null | sed 's/^v//;s/\..*$//')
    if [ -z "${NODE_MAJOR:-}" ] || [ "$NODE_MAJOR" -lt 22 ] 2>/dev/null; then
        error "Node.js 版本过低（当前 v${NODE_MAJOR:-未知}，需 >= 22）。\n\n  npx skills 依赖 Node >= 22，请升级 Node.js：\n    1. Linux/macOS (nvm):  nvm install 22 && nvm use 22\n    2. 官方安装包: https://nodejs.org/ （选择 LTS 版本）\n    3. macOS (Homebrew):  brew install node@22\n\n  升级后重试本脚本。"
    fi
fi

ensure_manage_dir() {
    mkdir -p "$MANAGE_DIR"
    [ -f "$TARGETS_FILE" ] || touch "$TARGETS_FILE"
}

# ============================================================
# 脚本自更新（self-update）
# ============================================================
# 原则：宁可不动，也不许把用户本地的东西搞坏。
#   ① 自检（每次运行）只提示、不覆盖：静默改写"用户正在用的脚本"超出预期
#      （内网 fork / 本地改动）；真要更新就显式执行 self-update
#   ② 管道执行（curl | bash，$0 不是文件）不检查也不提示（一键安装本身即最新）
#   ③ 脚本在 git 工作树内一律不覆盖，提示用 git pull（保护未提交改动）
#   ④ 下载物必须先过「哨兵 + bash -n 语法校验」才允许落盘（防 HTML 错误页/半截文件）
#   ⑤ 禁止降级：远端版本 ≤ 本地不覆盖（--force 才强制）
#   ⑥ 无任何开关（环境变量 / 命令行）：自检恒定开启（self-update 自身除外）；节流为 SELF_CHECK_TTL 常量
# 落盘用「同目录 mv 原子替换」：运行中的 bash 读的是启动时打开的 fd（旧 inode），
# 换目录项不会写坏正在执行的脚本 —— 因此绝不用 > "$0" 覆写。
# （SELF_CHECK_FILE 定义在文件顶部：帮助文本要引用它）

# 脚本自身的绝对路径；非文件（管道执行等）输出空
self_path() {
    local p="$0" t
    [ -f "$p" ] || return 0
    case "$p" in
        /*) ;;
        *) p="$PWD/$p" ;;
    esac
    if [ -L "$p" ]; then
        t="$(readlink "$p" 2>/dev/null || true)"
        if [ -n "$t" ]; then
            case "$t" in
                /*) p="$t" ;;
                *) p="$(dirname "$p")/$t" ;;
            esac
        fi
    fi
    printf '%s' "$p"
}

# 脚本文件里的 SCRIPT_VERSION 值
script_version_of() {
    sed -n 's/^SCRIPT_VERSION="\([^"]*\)".*/\1/p' "$1" 2>/dev/null | head -1
}

# 下载远程脚本（curl 优先，wget 兜底）；超时可调：
# 自检（courtesy）用短超时快速失败，显式 self-update 才容忍慢链路
fetch_script() {
    local url="$1" out="$2" ct="${3:-5}" mt="${4:-20}"
    if command -v curl &>/dev/null; then
        curl -fsSL --connect-timeout "$ct" --max-time "$mt" "$url" -o "$out" 2>/dev/null
    elif command -v wget &>/dev/null; then
        wget -q -T "$mt" -O "$out" "$url" 2>/dev/null
    else
        return 1
    fi
}

# 下载物校验：非空 + 含版本哨兵 + bash 语法通过
validate_script() {
    local f="$1"
    [ -s "$f" ] || return 1
    grep -q '^SCRIPT_VERSION="' "$f" 2>/dev/null || return 1
    bash -n "$f" 2>/dev/null || return 1
}

# 版本比较：$1 > $2 返回 0（定宽日期前缀 → LC_ALL=C 字典序即版本序）
version_gt() {
    [ "$1" = "$2" ] && return 1
    [ "$(printf '%s\n%s\n' "$1" "$2" | LC_ALL=C sort | tail -1)" = "$1" ]
}

# 脚本是否位于 git 工作树内（是 → 不自动覆盖，提示 git pull）
in_git_worktree() {
    local dir="$1"
    command -v git &>/dev/null || return 1
    [ "$(git -C "$dir" rev-parse --is-inside-work-tree 2>/dev/null)" = "true" ]
}

# 落地新版本：备份 + 同目录随机名替换
# 随机名（mktemp）而非 PID 可预测名：脚本目录若可被他人写（如 /tmp），
# 可预测名会被预置符号链接劫持（跨权限边界的写入）；同目录才能保证 mv 是原子的
apply_self_update() {
    local src="$1" dst="$2" dir tmp
    dir="$(dirname "$dst")"
    if [ ! -w "$dst" ] || [ ! -w "$dir" ]; then
        return 1
    fi
    tmp="$(mktemp "$dir/.skill-install.XXXXXX" 2>/dev/null)" || return 1
    if ! cp "$src" "$tmp" 2>/dev/null; then
        rm -f "$tmp" 2>/dev/null || true
        return 1
    fi
    [ -x "$dst" ] && chmod +x "$tmp" 2>/dev/null
    cp "$dst" "${dst}.bak" 2>/dev/null || true
    mv -f "$tmp" "$dst"
}

# 自更新主流程（只有两条路，没有环境变量开关）
#   notify —— 每次运行的自检（受 SELF_CHECK_TTL 节流）：有新版本只提示，绝不覆盖
#   apply  —— self-update 子命令：真的覆盖（$2=1 即 --force，允许降级 / 覆盖 git 工作树内副本）
self_update() {
    local mode="$1" force="${2:-0}"
    local path url tmp rver lver urls FETCH_CT FETCH_MT
    path="$(self_path)"

    # 管道执行（curl | bash）拿不到自身文件：一键安装拿到的本来就是最新版，无需提示
    if [ -z "$path" ]; then
        if [ "$mode" = "apply" ]; then
            warn "当前脚本不是文件（可能通过 curl | bash 管道执行），无法自更新"
            info "请重新执行一键安装命令获取最新版，或先下载脚本再执行"
            return 1
        fi
        return 0
    fi

    # 自检节流：TTL 内不重复检查（apply 忽略）
    case "$SELF_CHECK_TTL" in ''|*[!0-9]*) SELF_CHECK_TTL=86400 ;; esac
    if [ "$mode" = "notify" ] && [ "$SELF_CHECK_TTL" -gt 0 ]; then
        local last now
        last="$(cat "$SELF_CHECK_FILE" 2>/dev/null || echo 0)"
        now="$(date +%s 2>/dev/null || echo 0)"
        case "$last" in ''|*[!0-9]*) last=0 ;; esac
        if [ "$last" -gt 0 ] && [ $((now - last)) -lt "$SELF_CHECK_TTL" ]; then
            return 0
        fi
    fi

    mkdir -p "$MANAGE_DIR" 2>/dev/null || true
    date +%s > "$SELF_CHECK_FILE" 2>/dev/null || true

    lver="$(script_version_of "$path")"
    # 本地没有版本号（更早的版本/被改过）→ 不猜，静默跳过（可用 self-update 手动确认）
    [ -n "$lver" ] || return 0

    urls="$SELF_URL_DEFAULT $SELF_URL_MIRROR"
    # 非 https 源（本地回环/测试除外）没有传输加密：明确提示，不静默
    for url in $urls; do
        case "$url" in
            https://*) ;;
            http://127.0.0.1*|http://localhost*|file://*) ;;
            *) warn "自更新源不是 https（${url}）：下载内容无传输加密保护" ;;
        esac
    done

    # 下载临时文件放系统临时目录 + 随机名（不放脚本目录：脚本目录可能被他人写）
    tmp="$(mktemp "${TMPDIR:-/tmp}/skill-install.dl.XXXXXX" 2>/dev/null || echo "${TMPDIR:-/tmp}/skill-install.dl.$$")"
    rver=""
    # 自检快失败：断网/被墙时不要让用户白等；显式 self-update 才容忍慢链路
    if [ "$mode" = "apply" ]; then
        FETCH_CT=5; FETCH_MT=20
    else
        FETCH_CT=3; FETCH_MT=8
    fi
    for url in $urls; do
        if fetch_script "$url" "$tmp" "$FETCH_CT" "$FETCH_MT" && validate_script "$tmp"; then
            rver="$(script_version_of "$tmp")"
            [ -n "$rver" ] && break
        fi
    done
    if [ -z "$rver" ]; then
        rm -f "$tmp" 2>/dev/null || true
        if [ "$mode" = "apply" ]; then
            warn "无法获取远端脚本（网络不可达，或源地址返回的内容未通过校验）"
            return 1
        fi
        return 0
    fi

    if [ "$rver" = "$lver" ]; then
        rm -f "$tmp" 2>/dev/null || true
        [ "$mode" = "apply" ] && info "已是最新版本（${lver}）"
        return 0
    fi

    if ! version_gt "$rver" "$lver"; then
        rm -f "$tmp" 2>/dev/null || true
        if [ "$mode" = "apply" ] && [ "$force" = "1" ]; then
            info "远端版本（${rver}）不高于本地（${lver}），--force 指定：仍按远端覆盖"
        elif [ "$mode" = "apply" ]; then
            warn "远端版本（${rver}）不高于本地（${lver}），未覆盖（确需强制加 --force）"
            return 1
        else
            return 0
        fi
    fi

    # ---- 到这里的语义：远端版本更高 ----
    # 自检只提示、绝不覆盖：静默改写"用户正在用的脚本"超出预期（内网 fork / 本地改动），
    # 要更新就显式执行 self-update。
    if [ "$mode" = "notify" ]; then
        rm -f "$tmp" 2>/dev/null || true
        if in_git_worktree "$(dirname "$path")"; then
            warn "脚本有新版本（$lver → ${rver}）：当前副本在 git 工作树内，请在该仓库执行 git pull 更新"
        else
            warn "脚本有新版本：$lver → ${rver}（本次仍按旧版本执行）"
            info "  更新: bash skill-install.sh self-update    （或重新执行一键安装命令）"
        fi
        return 0
    fi

    # git 工作树内的副本：不覆盖（保护未提交改动），提示 git pull；需 --force 才覆盖
    if in_git_worktree "$(dirname "$path")" && [ "$force" != "1" ]; then
        rm -f "$tmp" 2>/dev/null || true
        warn "脚本位于 git 工作树内（${path}），未覆盖：请用 git pull 更新；确需覆盖加 --force"
        return 1
    fi

    if ! apply_self_update "$tmp" "$path"; then
        rm -f "$tmp" 2>/dev/null || true
        warn "脚本无法自动更新（目录不可写，或系统缺少 mktemp）：$path"
        info "可换有写权限的账号，或重新执行一键安装命令"
        return 1
    fi
    rm -f "$tmp" 2>/dev/null || true
    info "脚本已更新：$lver → ${rver}（旧版备份 ${path}.bak）"
}

do_self_update() {
    echo "🔄 skill-install.sh self-update"
    echo "   当前版本: $SCRIPT_VERSION"
    echo "   脚本路径: $(self_path)"
    echo "   来源: $SELF_URL_DEFAULT (+ $SELF_URL_MIRROR)"
    echo ""
    self_update apply "$SELF_FORCE"
    echo ""
    info "当前版本: $SCRIPT_VERSION"
}

# ============================================================
# 目标目录解析
# ============================================================
resolve_targets() {
    if [ ${#TARGETS[@]} -gt 0 ] && [ -n "$CONFIG_FILE" ]; then
        error "-t 和 --file 不能同时使用"
    fi

    if [ ${#TARGETS[@]} -gt 0 ]; then
        return 0
    fi

    if [ -n "$CONFIG_FILE" ]; then
        [ ! -f "$CONFIG_FILE" ] && error "配置文件不存在: $CONFIG_FILE"
        while IFS= read -r line; do
            line="$(echo "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
            [ -z "$line" ] && continue
            [[ "$line" =~ ^# ]] && continue
            TARGETS+=("$line")
        done < "$CONFIG_FILE"
        return 0
    fi

    if [ -n "$POSITIONAL_TARGET" ]; then
        TARGETS+=("$POSITIONAL_TARGET")
        return 0
    fi

    # 默认配置文件
    if [ -f "$DEFAULT_TARGETS_FILE" ]; then
        while IFS= read -r line; do
            line="$(echo "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
            [ -z "$line" ] && continue
            [[ "$line" =~ ^# ]] && continue
            TARGETS+=("$line")
        done < "$DEFAULT_TARGETS_FILE"
    fi
}

# 目标目录 → 实际落盘目录（目标名以 skills 结尾时直接用，否则拼 /skills）
target_dest() {
    local t="$1" leaf="${t%/}"
    leaf="${leaf##*/}"
    if [ "$leaf" = "skills" ]; then
        printf '%s' "$t"
    else
        printf '%s/skills' "$t"
    fi
}

# ============================================================
# 目标记录（targets.list）
# 格式: <目标目录>[\t<仓库1> <仓库2> ...]
#   仓库列 = "这个目标要装哪些仓库"的意图记录（install 写入 / 合并），
#   也是 update / prune 圈定同步范围的依据 —— 管理源是多仓库共享池，
#   不按目标记来源就只能全量复制（会把其他仓库的 skill 带进目标）。
#   老记录（无 \t）视为来源未知：首次使用时按目标现有 skill 反查 lock
#   来源并写回（见 resolve_target_repos），判定不出则跳过同步。
# ============================================================
# 仓库列表并集（保持原顺序；仓库标识不含空格）
merge_repo_list() {
    local out="" w
    for w in $1 $2; do
        case " $out " in
            *" $w "*) ;;
            *) out="$out $w" ;;
        esac
    done
    printf '%s' "${out# }"
}

# 写入/更新某目标的仓库列：mode = merge（合并，记录意图）| set（覆盖，纠正记录）
# merge 且仓库无变化时不重写文件（少动状态文件，收敛并发写窗口）
_write_target_record() {
    local t="$1" mode="$2" add="$3"
    [ -f "$TARGETS_FILE" ] || touch "$TARGETS_FILE"

    # 已是目标值则直接返回（merge 模式下 add ⊆ 现有 也算已是）
    local cur
    cur="$(target_repos_from_file "$t")"
    if [ "$mode" = "set" ] && [ "$cur" = "$add" ]; then
        return 0
    fi
    if [ "$mode" = "merge" ] && [ "$(merge_repo_list "$cur" "$add")" = "$cur" ] && [ -n "$cur" ]; then
        return 0
    fi

    local tmp="${TARGETS_FILE}.tmp.$$"
    local found=0 p rest newv
    : > "$tmp"
    while IFS=$'\t' read -r p rest; do
        [ -z "$p" ] && continue
        if [ "$p" = "$t" ]; then
            found=1
            if [ "$mode" = "set" ]; then
                newv="$add"
            else
                newv="$(merge_repo_list "$rest" "$add")"
            fi
            if [ -n "$newv" ]; then
                printf '%s\t%s\n' "$p" "$newv" >> "$tmp"
            else
                printf '%s\n' "$p" >> "$tmp"
            fi
        elif [ -n "$rest" ]; then
            printf '%s\t%s\n' "$p" "$rest" >> "$tmp"
        else
            printf '%s\n' "$p" >> "$tmp"
        fi
    done < "$TARGETS_FILE"
    if [ "$found" = "0" ]; then
        if [ -n "$add" ]; then
            printf '%s\t%s\n' "$t" "$add" >> "$tmp"
        else
            printf '%s\n' "$t" >> "$tmp"
        fi
    fi
    mv "$tmp" "$TARGETS_FILE"
}

# 记录/合并目标及其仓库来源（去重，bash 3.2 兼容）
record_target() {
    local t="$1"
    shift
    _write_target_record "$t" merge "$*"
}

# 覆盖写入目标的仓库来源（prune --repo 纠正记录用）
set_target_repos() {
    local t="$1"
    shift
    _write_target_record "$t" set "$*"
}

# 输出所有已记录目标路径（每行一个，去掉仓库列）
get_recorded_targets() {
    [ ! -f "$TARGETS_FILE" ] && return 0
    local line p
    while IFS= read -r line; do
        [ -z "$line" ] && continue
        p="${line%%$'\t'*}"
        [ -n "$p" ] && echo "$p"
    done < "$TARGETS_FILE"
}

# 读某目标记录中的仓库列表
target_repos_from_file() {
    [ -f "$TARGETS_FILE" ] || return 0
    local want="$1" p rest
    while IFS=$'\t' read -r p rest; do
        if [ "$p" = "$want" ]; then
            printf '%s' "$rest"
            return 0
        fi
    done < "$TARGETS_FILE"
}

# 目标是否已有记录（含老格式无仓库列的情况）
target_is_recorded() {
    [ -f "$TARGETS_FILE" ] || return 1
    local want="$1" p rest
    while IFS=$'\t' read -r p rest; do
        [ "$p" = "$want" ] && return 0
    done < "$TARGETS_FILE"
    return 1
}

# lock 中所有 skill 的 "name<TAB>source" 清单（供来源反查 / prune 分类）
lock_name_sources() {
    [ ! -f "$LOCK_FILE" ] && return 0
    LOCK_FILE="$LOCK_FILE" node -e '
const fs=require("fs");
let d;
try{ d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8")); }catch(e){ process.exit(0); }
for(const name of Object.keys(d.skills||{}).sort()){
  console.log(name+"\t"+((d.skills[name]||{}).source||"unknown"));
}
'
}

# 反查：目标里已有哪些 skill → 它们在 lock 中的来源仓库（并集）
infer_target_repos() {
    local dest="$1"
    [ -d "$dest" ] || return 0
    local names map
    names="$(ls -1 "$dest" 2>/dev/null | tr '\n' ' ')"
    [ -n "$names" ] || return 0
    map="$(lock_name_sources)"
    [ -n "$map" ] || return 0
    local name n s out=""
    for name in $names; do
        [ -d "$dest/$name" ] || continue
        while IFS=$'\t' read -r n s; do
            if [ "$n" = "$name" ] && [ -n "$s" ]; then
                out="$(merge_repo_list "$out" "$s")"
                break
            fi
        done <<< "$map"
    done
    printf '%s' "$out"
}

# 解析目标的来源仓库：记录优先；老记录/无记录则反查并写回（自愈）
resolve_target_repos() {
    local t="$1" repos
    repos="$(target_repos_from_file "$t")"
    if [ -n "$repos" ]; then
        printf '%s' "$repos"
        return 0
    fi
    # 没有任何记录行的目标不反查：否则普通 update -t 会按 skill 名从共享 lock
    # 推出源并写回，把 --no-record 临时目标悄悄转正。老记录（有路径、无仓库列）仍自愈。
    target_is_recorded "$t" || return 0
    repos="$(infer_target_repos "$(target_dest "$t")")"
    if [ -n "$repos" ]; then
        record_target "$t" $repos
        warn "目标记录缺少来源仓库，已按目标现有 skill 反查并写回: $t → $repos"
    fi
    printf '%s' "$repos"
}

# ============================================================
# 同步范围（scope）：只同步来源匹配本次操作仓库的 skill
# ============================================================
# 管理源 ~/.hackwu-skills/skills/ 是多仓库共享池（--repo 只是往里追加），
# 所以同步前必须按来源仓库圈定范围，否则会把池里其他仓库的 skill 一并复制到目标。
SYNC_SCOPE_ACTIVE=0
SYNC_NAMES=""

# 计算范围内的 skill 名（每行一个）
# 依据 lock 的 source（来源仓库）与 skillPath（仓库内路径）过滤；参数 = 允许的仓库列表
compute_sync_names() {
    [ ! -f "$LOCK_FILE" ] && return 0
    LOCK_FILE="$LOCK_FILE" REPO_SPECS="$*" NAME_WANTED="${NAME_FILTER//,/ }" node -e '
const fs=require("fs");
let d;
try{ d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8")); }catch(e){ process.exit(0); }
const skills=d.skills||{};
// 归一化仓库标识：抹平协议前缀/git@/scp 形式/.git/尾斜杠差异，并拆出 tree 子路径
function norm(s){
  let v=String(s||"").trim();
  if(!v) return null;
  v=v.replace(/^[a-z][a-z0-9+.-]*:\/\//i,"").replace(/^git@/i,"");
  v=v.replace(/^([^/]+):(?!\/)/,"$1/");
  v=v.replace(/\/-\/tree\//,"/tree/");
  let sub="";
  const m=v.match(/\/tree\/([^/]+)(?:\/(.*))?$/);
  if(m){ sub=m[2]||""; v=v.slice(0,m.index); }
  v=v.replace(/\.git$/i,"").replace(/\/+$/,"");
  return {repo:v.toLowerCase(),sub:sub.replace(/^\/+|\/+$/g,"").toLowerCase()};
}
function sameRepo(a,b){ return a===b||a.endsWith("/"+b)||b.endsWith("/"+a); }
// 整仓库安装（未指定子路径）时 npx 只收录这些容器下的 skill，
// 如 skills-optional/ 下的 skill 不会被 "npx skills add owner/repo" 收录
const CONTAINERS=["skills","plugins"];
function inPlainLayout(p){
  const seg=p.split("/");
  if(seg.length<=2) return true;
  if(CONTAINERS.indexOf(seg[0])>=0) return true;
  return seg[0].charAt(0)==="."&&seg[1]==="skills";
}
const specs=String(process.env.REPO_SPECS||"").split(/\s+/).filter(Boolean).map(norm).filter(Boolean);
const wanted=(process.env.NAME_WANTED||"").split(/\s+/).filter(Boolean);
const wantSet=wanted.length?new Set(wanted):null;
const out=new Set();
for(const x of specs){
  const cand=[];
  for(const name of Object.keys(skills)){
    if(wantSet&&!wantSet.has(name)) continue;
    const e=skills[name]||{};
    const src=norm(e.source);
    if(!src||!sameRepo(src.repo,x.repo)) continue;
    const sp=String(e.skillPath||"").toLowerCase();
    if(x.sub){ if(sp.indexOf(x.sub+"/")===0) cand.push({name:name,plain:true}); }
    else cand.push({name:name,plain:inPlainLayout(sp)});
  }
  // 指定子路径的仓库：命中即为范围；整仓库：优先排除同仓库其他子目录的 skill，
  // 若据此筛空（第三方仓库的目录布局不在常见容器内）则退回该仓库全部命中，避免漏同步
  const pruned=cand.filter(function(c){ return c.plain; });
  for(const c of (pruned.length?pruned:cand)) out.add(c.name);
}
const names=[...out].sort();
process.stdout.write(names.length?names.join("\n")+"\n":"");
'
}

# 圈定同步范围（参数 = 本次操作的仓库列表；未指定 --repo 时传默认仓库）
set_sync_scope() {
    # 兜底 || true：解析失败时退化为空范围（下方会警告并跳过同步），而不是让整个脚本中断
    SYNC_NAMES="$(compute_sync_names "$@" | tr "\n" " " || true)"
    SYNC_NAMES="${SYNC_NAMES% }"
    SYNC_SCOPE_ACTIVE=1
}

# 范围内 skill 数量
scope_count() {
    local n=0 name
    for name in $SYNC_NAMES; do
        n=$((n + 1))
    done
    echo "$n"
}

# ============================================================
# 对齐管理源落点漂移：skills/ 必须能读到 npx 实际写入的内容
# 背景：npx skills >= 1.10 把 openclaw 的目录映射从 "skills" 改为
#   ".agents/skills"；脚本同步恒从 $MANAGE_SKILLS_DIR 读，落点漂移会让
#   update 拉到新内容却静默同步旧快照（2026-12-22 事故：design-brief
#   进了 .agents/skills/ 与 lock，三个目标却全部没装上）。
# 策略：以 .agents/skills/ 为 npx 写入侧，把 skills/ 对齐成可读它的镜像：
#   - 内容一致的实体目录不动（兼容旧版 npx 直接写 skills/ 的情况）
#   - 内容不一致 → 替换为符号链接 ../.agents/skills/<name>；但实体目录比
#     alt 更新时不删（可能是旧版 npx 刚写入），保留并警告「需拍板」
#   - 指向非规范路径的链接视为未对齐，重建
#   - 悬空链接（npx remove 后残留）清理掉；ln 不可用的环境复制兜底
# 每次 npx 写入（install/update/remove）后调用，同步前必须收敛。
# ============================================================
reconcile_manage_skills_dir() {
    local alt="$MANAGE_DIR/.agents/skills"
    local p name link_target want rc
    mkdir -p "$MANAGE_SKILLS_DIR"
    # 清理悬空符号链接
    for p in "$MANAGE_SKILLS_DIR"/*; do
        [ -L "$p" ] || continue
        [ -e "$p" ] || rm -f "$p"
    done
    [ -d "$alt" ] || return 0
    for p in "$alt"/*/; do
        [ -f "${p}SKILL.md" ] || continue
        name="${p%/}"; name="${name##*/}"
        if [ -L "$MANAGE_SKILLS_DIR/$name" ]; then
            # 链接解析到规范 alt 路径才算已对齐（按解析后的绝对路径比较，
            # 相对/绝对形态等价——bash 建相对、ps1 建绝对，字面比较会让
            # 两端互删对方合法链接反复重建）；悬空或指向别处 → 重建
            link_target="$(readlink -f "$MANAGE_SKILLS_DIR/$name" 2>/dev/null || true)"
            want="$(readlink -f "$alt/$name" 2>/dev/null || true)"
            if [ -n "$link_target" ] && [ "$link_target" = "$want" ]; then
                continue
            fi
            rm -f "$MANAGE_SKILLS_DIR/$name"
        elif [ -d "$MANAGE_SKILLS_DIR/$name" ]; then
            # 必须 `|| rc=$?` 捕获：set -e 下裸 `diff` 返回 1 会当场中断脚本，
            # rc 分支与改链逻辑全部变死代码（二审 🔴 实证）
            rc=0
            diff -rq "$p" "$MANAGE_SKILLS_DIR/$name" >/dev/null 2>&1 || rc=$?
            if [ "$rc" = "0" ]; then
                continue   # 内容一致，不强制改链
            elif [ "$rc" != "1" ]; then
                warn "reconcile：$name 无法比对（diff 退出码 $rc），保留实体目录不动"
                continue
            fi
            # 实体侧有**文件**比 alt 更新 → 可能是旧版 npx 刚写入的新内容，不删
            #（限 -type f：目录自身 mtime 恒新，会误判全部保留）
            if [ -n "$(find "$MANAGE_SKILLS_DIR/$name" -type f -newer "${p}SKILL.md" -print -quit 2>/dev/null)" ]; then
                warn "reconcile：$name 在 skills/ 下比 .agents/skills/ 更新（可能是旧版 npx 写入），保留实体目录，改链需拍板"
                continue
            fi
            warn "落点漂移：$name 在 skills/ 下是旧快照，npx 已写入 .agents/skills/，替换为链接"
            rm -rf "${MANAGE_SKILLS_DIR:?}/$name"
        fi
        if ! ln -sfn "../.agents/skills/$name" "$MANAGE_SKILLS_DIR/$name" 2>/dev/null; then
            # 无符号链接能力的环境（部分 Git Bash / 网络盘）→ 复制兜底
            warn "reconcile：$name 无法建链接，改用复制兜底"
            mkdir -p "$MANAGE_SKILLS_DIR/$name"
            cp -r "${p}." "$MANAGE_SKILLS_DIR/$name/" 2>/dev/null || warn "reconcile：$name 复制兜底失败"
        fi
    done
}

# ============================================================
# 同步：管理源 → 目标（增量同步，管理源是更新来源）
# 只覆盖更新同名文件，不删除目标中管理源没有的文件（保护本地手动修改）
# ============================================================
sync_to_target() {
    local target="$1"
    local dest
    dest="$(target_dest "$target")"

    mkdir -p "$dest"

    if [ ! -d "$MANAGE_SKILLS_DIR" ] || [ -z "$(ls -A "$MANAGE_SKILLS_DIR" 2>/dev/null)" ]; then
        # 管理源为空，跳过同步（不删除目标中已有文件）
        return 0
    fi

    # 优先 rsync（增量同步：覆盖更新，不删除多余文件）
    local has_rsync=0
    if command -v rsync &>/dev/null; then
        has_rsync=1
    fi

    if [ "$SYNC_SCOPE_ACTIVE" = "1" ]; then
        # 只同步范围内（本次操作仓库）的 skill：管理源是多仓库共享池，
        # 全量复制会把池里其他仓库的 skill 一并带到目标
        local name
        for name in $SYNC_NAMES; do
            [ -d "$MANAGE_SKILLS_DIR/$name" ] || continue
            if [ "$has_rsync" = "1" ]; then
                rsync -a "$MANAGE_SKILLS_DIR/$name/" "$dest/$name/"
            else
                mkdir -p "$dest/$name"
                cp -r "$MANAGE_SKILLS_DIR/$name/"* "$dest/$name/" 2>/dev/null || true
            fi
        done
        return 0
    fi

    if [ "$has_rsync" = "1" ]; then
        # -L：解引用符号链接（池对齐后 skills/ 多为 ../.agents/skills/* 链接，
        # 原样复制会让相对链接落进目标后悬空）
        rsync -aL "$MANAGE_SKILLS_DIR/" "$dest/"
    else
        # 降级 cp：直接覆盖复制（不先清空目标）；-rL 同样解引用
        cp -rL "$MANAGE_SKILLS_DIR/"* "$dest/" 2>/dev/null || true
    fi
}

# 按目标自己的来源记录圈定同步范围；返回 1 = 判定不出（调用方应跳过而非全量兜底）
scope_for_target() {
    local t="$1" repos
    repos="$(resolve_target_repos "$t")"
    [ -n "$repos" ] || return 1
    set_sync_scope $repos
    [ -n "$SYNC_NAMES" ] || return 1
    return 0
}

# 同步所有已记录目标
# 参数 "1" = 调用方已用 set_sync_scope 设定显式范围（--repo / -n），对所有目标适用；
# 否则按各目标自己的来源记录圈定范围（无记录则反查；判定不出则跳过，不做全量兜底）
sync_all_recorded() {
    local fixed="${1:-0}"
    local count=0 total=0
    while IFS= read -r t; do
        [ -z "$t" ] && continue
        total=$((total + 1))
        if [ ! -d "$t" ]; then
            warn "目标目录不存在，跳过: $t"
            continue
        fi
        if [ "$fixed" = "1" ]; then
            if [ -z "$SYNC_NAMES" ]; then
                warn "同步范围为 0，跳过: $t"
                continue
            fi
        elif ! scope_for_target "$t"; then
            warn "无法判定目标的来源仓库，跳过同步（避免把管理源全量复制）: $t"
            warn "  可用 'install --repo <repo> -t $t' 重建记录"
            continue
        fi
        sync_to_target "$t"
        count=$((count + 1))
        echo "  [SYNC] $t"
    done < <(get_recorded_targets)
    info "已同步 $count/$total 个目标目录"
}

# ============================================================
# 临时安装：在隔离目录装好后复制到目标，不碰共享管理源 / lock / targets.list
# ============================================================
do_install_isolated() {
    echo "🚀 skill-install.sh v$SCRIPT_VERSION（临时安装）"
    echo "   安装源: ${REPOS[*]}"
    echo "   目标数量: ${#TARGETS[@]}"
    [ -n "$NAME_FILTER" ] && echo "   名称过滤: $NAME_FILTER"
    echo ""

    local tmp src installed t dest name repo npx_args names
    ISOLATED_TMP="$(mktemp -d "${TMPDIR:-/tmp}/skill-install.XXXXXX" 2>/dev/null)" || error "无法创建临时目录（检查 TMPDIR）"
    tmp="$ISOLATED_TMP"
    # 单引号延迟展开：路径含空格/引号时也安全，且 EXIT 时全局变量仍有效
    trap 'rm -rf -- "$ISOLATED_TMP"' EXIT INT TERM

    info "隔离安装到临时目录（不写入 $MANAGE_DIR）: $tmp"
    for repo in "${REPOS[@]}"; do
        info "  安装源: $repo"
        npx_args=(add "$repo" --agent "$AGENT" -y)
        if [ -n "$NAME_FILTER" ]; then
            names="${NAME_FILTER//,/ }"
            npx_args+=(--skill $names)
        fi
        (cd "$tmp" && npx skills "${npx_args[@]}") </dev/null || error "npx skills add 失败: $repo"
    done

    # npx >= 1.10 的 openclaw 落点是 .agents/skills（旧版 = skills），两处都探
    src="$tmp/skills"
    [ -d "$src" ] || src="$tmp/.agents/skills"
    [ -d "$src" ] || error "隔离安装未产出 skills 目录（查 $tmp/skills 与 $tmp/.agents/skills）"
    installed="$(ls -1 "$src" 2>/dev/null)"
    [ -n "$installed" ] || error "隔离安装没有产出任何 skill（检查仓库与 -n 名称）"

    echo ""
    info "同步到目标目录（${#TARGETS[@]} 个目标）..."
    for t in "${TARGETS[@]}"; do
        if target_is_recorded "$t"; then
            warn "目标已有记录，临时安装不会修改该记录（全量 update/prune 仍会包含该目标；目标内同名 skill 文件会被本次内容覆盖）: $t"
        fi
        dest="$(target_dest "$t")"
        mkdir -p "$dest"
        while IFS= read -r name; do
            [ -n "$name" ] || continue
            [ -d "$src/$name" ] || continue
            mkdir -p "$dest/$name" || error "创建目标目录失败: $dest/$name"
            cp -R "$src/$name/." "$dest/$name/" || error "复制失败: $src/$name → $dest/$name"
        done <<< "$installed"
        echo "  [SYNC] $t（未记录）"
    done

    echo ""
    warn "临时安装：未写入共享管理源的 skills/ 与 skills-lock.json，也未写入 $TARGETS_FILE"
    warn "升级：用相同 install 命令重装；删除：手动删除 <目标>/skills/<skill> 目录"
}

# ============================================================
# 安装
# ============================================================
do_install() {
    resolve_targets
    if [ ${#TARGETS[@]} -eq 0 ]; then
        error "未指定目标目录。使用 -t <path>、--file <path>，或在 $DEFAULT_TARGETS_FILE 配置。"
    fi

    if [ "$NO_RECORD" = "1" ]; then
        do_install_isolated
        return
    fi

    ensure_manage_dir

    echo "🚀 skill-install.sh v$SCRIPT_VERSION"
    echo "   管理目录: $MANAGE_DIR"
    echo "   安装源: ${REPOS[*]}"
    echo "   目标数量: ${#TARGETS[@]}"
    [ -n "$NAME_FILTER" ] && echo "   名称过滤: $NAME_FILTER"
    echo ""

    info "通过 npx skills 安装到管理源..."
    for repo in "${REPOS[@]}"; do
        info "  安装源: $repo"
        local npx_args=(add "$repo" --agent "$AGENT" -y)
        if [ -n "$NAME_FILTER" ]; then
            # 逗号分隔转空格分隔，作为 --skill 的多值
            local names="${NAME_FILTER//,/ }"
            npx_args+=(--skill $names)
        fi

        (cd "$MANAGE_DIR" && npx skills "${npx_args[@]}") </dev/null || error "npx skills add 失败: $repo"
    done
    reconcile_manage_skills_dir

    echo ""
    # 圈定同步范围：只同步本次安装源（REPOS）的 skill
    set_sync_scope "${REPOS[@]}"
    if [ -z "$SYNC_NAMES" ]; then
        warn "同步范围为 0：管理源中没有匹配安装源（${REPOS[*]}）的 skill，已跳过同步"
        warn "  管理源是多仓库共享池，全量同步会把其他仓库的 skill 复制到目标；可用 'list --repo <repo>' 检查"
    else
        info "同步到目标目录（范围: $(scope_count) 个 skill · 来源 ${REPOS[*]}）..."
        for t in "${TARGETS[@]}"; do
            mkdir -p "$t"
            sync_to_target "$t"
            # 记录/合并该目标的来源仓库（供 update / prune 圈定范围）
            record_target "$t" "${REPOS[@]}"
            echo "  [SYNC] $t"
        done

        echo ""
        info "已安装并同步到 ${#TARGETS[@]} 个目标"
    fi
    info "管理命令: update（更新）/ remove <names>（删除）/ prune（清理）/ list（查看）"
}


# 从 lock 文件读取已安装 skill 的来源仓库（去重）
# 用 node 解析（node 是本安装器的既有依赖，无需 python3）
get_installed_repos() {
    [ ! -f "$LOCK_FILE" ] && return 0
    LOCK_FILE="$LOCK_FILE" node -e '
const fs=require("fs");
try{
  const d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8"));
  const r=new Set();
  for(const i of Object.values(d.skills||{})){ if(i.source) r.add(i.source); }
  console.log([...r].sort().join("\n"));
}catch(e){}
'
}

# 某仓库在 lock 中的 skill 名（每行一个；仓库标识按 source 归一化匹配）
lock_repo_names() {
    [ ! -f "$LOCK_FILE" ] && return 0
    LOCK_FILE="$LOCK_FILE" REPO_SPEC="$1" node -e '
const fs=require("fs");
let d;
try{ d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8")); }catch(e){ process.exit(0); }
function norm(s){
  let v=String(s||"").trim();
  if(!v) return null;
  v=v.replace(/^[a-z][a-z0-9+.-]*:\/\//i,"").replace(/^git@/i,"");
  v=v.replace(/^([^/]+):(?!\/)/,"$1/");
  v=v.replace(/\/-\/tree\//,"/tree/");
  let sub="";
  const m=v.match(/\/tree\/([^/]+)(?:\/(.*))?$/);
  if(m){ sub=m[2]||""; v=v.slice(0,m.index); }
  v=v.replace(/\.git$/i,"").replace(/\/+$/,"");
  return {repo:v.toLowerCase(),sub:sub.replace(/^\/+|\/+$/g,"").toLowerCase()};
}
function sameRepo(a,b){ return a===b||a.endsWith("/"+b)||b.endsWith("/"+a); }
const x=norm(process.env.REPO_SPEC);
if(!x) process.exit(0);
const out=[];
for(const[name,e]of Object.entries(d.skills||{})){
  const src=norm((e||{}).source);
  if(!src||!sameRepo(src.repo,x.repo)) continue;
  if(x.sub && String((e||{}).skillPath||"").toLowerCase().indexOf(x.sub+"/")!==0) continue;
  out.push(name);
}
out.sort().forEach(function(n){ console.log(n); });
'
}

# 某仓库在 lock 中的实际 source 字符串（传给 npx --source；取不到则回显入参）
lock_source_for() {
    local s=""
    if [ -f "$LOCK_FILE" ]; then
        s="$(LOCK_FILE="$LOCK_FILE" REPO_SPEC="$1" node -e '
const fs=require("fs");
let d;
try{ d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8")); }catch(e){ process.exit(0); }
function norm(s){
  let v=String(s||"").trim();
  if(!v) return null;
  v=v.replace(/^[a-z][a-z0-9+.-]*:\/\//i,"").replace(/^git@/i,"");
  v=v.replace(/^([^/]+):(?!\/)/,"$1/");
  v=v.replace(/\/-\/tree\//,"/tree/");
  let sub="";
  const m=v.match(/\/tree\/([^/]+)(?:\/(.*))?$/);
  if(m){ sub=m[2]||""; v=v.slice(0,m.index); }
  v=v.replace(/\.git$/i,"").replace(/\/+$/,"");
  return {repo:v.toLowerCase(),sub:sub.replace(/^\/+|\/+$/g,"").toLowerCase()};
}
function sameRepo(a,b){ return a===b||a.endsWith("/"+b)||b.endsWith("/"+a); }
const x=norm(process.env.REPO_SPEC);
if(!x) process.exit(0);
for(const e of Object.values(d.skills||{})){
  const src=norm((e||{}).source);
  if(src&&sameRepo(src.repo,x.repo)){ console.log((e||{}).source); break; }
}
' 2>/dev/null | head -1 || true)"
    fi
    # 未命中返回空：调用方据此判断"该仓库在 lock 里根本没装过"，而不是把入参丢给 npx
    printf '%s' "$s"
}

# ============================================================
# 更新：重新拉取已安装 skill 的最新版本并同步到目标
# ============================================================
do_update() {
    ensure_manage_dir
    [ ! -f "$LOCK_FILE" ] && error "管理源为空，无可更新项。请先 install。"
    if [ ! -s "$LOCK_FILE" ]; then
        error "管理源为空，无可更新项。请先 install。"
    fi

    # 更新范围：--repo 指定则用指定仓库，否则取管理源中已安装的所有仓库
    local repos=()
    if [ "$REPOS_SPECIFIED" = "1" ]; then
        repos=("${REPOS[@]}")
    else
        while IFS= read -r r; do
            [ -z "$r" ] && continue
            repos+=("$r")
        done < <(get_installed_repos)
        if [ ${#repos[@]} -eq 0 ]; then
            error "管理源中未找到已安装的仓库来源，无法更新。"
        fi
    fi

    echo "🚀 skill-install.sh update（v${SCRIPT_VERSION}）"
    echo "   管理目录: $MANAGE_DIR"
    echo "   更新仓库: ${repos[*]}"
    [ -n "$NAME_FILTER" ] && echo "   名称过滤: $NAME_FILTER"
    echo ""

    # 生成"按仓库分组"的 skill 清单：无 -n 时取管理源中已安装的全部 skill，
    # 有 -n 时只取指定的 skill；随后对每个仓库用 --skill 精确更新，
    # 避免 update 误把仓库全部 skill 全量重装进管理源。
    local wanted=""
    [ -n "$NAME_FILTER" ] && wanted="${NAME_FILTER//,/ }"
    local repo_scope="${repos[*]}"

    local pruned_names=""   # --prune-missing：上游已删除、需从目标清除的名字
    info "通过 npx skills 重新拉取最新版本..."
    local updated_any=0
    local name repo src old_all="" new_all="" added_names=""
    if [ "$PRUNE_MISSING" = "1" ]; then
        # 旧集合：lock 中属于本次仓库的 skill（prune 前的快照）
        for repo in "${repos[@]}"; do
            old_all="$old_all $(lock_repo_names "$repo" | tr '\n' ' ')"
        done
        # npx 原生 update --prune：更新版本，并移除上游已删除且内容未被修改的 skill；
        # 它同时清理管理源目录与 skills-lock.json（目标目录不归它管，下面单独删）
        local prune_log=""
        prune_log="$(mktemp "${TMPDIR:-/tmp}/skill-install.prune.XXXXXX" 2>/dev/null || echo "${TMPDIR:-/tmp}/skill-install.prune.$$")"
        : > "$prune_log"
        for repo in "${repos[@]}"; do
            src="$(lock_source_for "$repo")"
            if [ -z "$src" ]; then
                warn "  该仓库在 lock 中没有已安装的 skill，跳过上游清理: $repo"
                continue
            fi
            info "  更新并清理上游: $src"
            # 追加写入：多仓库时逐个累加，避免后一个仓库的日志覆盖前一个的删除警告
            # --discover：同时装上仓库新增的 skill，让 update 真正对齐仓库现状（删 + 增）
            if ! (cd "$MANAGE_DIR" && npx skills update -p -y --prune --discover --source "$src") </dev/null 2>&1 | tee -a "$prune_log"; then
                # 回退必须仍然"只更新已装的"，不能退化成整仓库 add（那会顺带装进仓库新增的 skill）
                warn "  npx skills update --prune 不可用或失败（需 npx skills >= 1.10），本次回退为按 lock 名单更新: $src（不会安装上游新增）"
                local fallback_names
                fallback_names="$(lock_repo_names "$repo" | tr '\n' ' ')"
                if [ -n "${fallback_names// /}" ]; then
                    (cd "$MANAGE_DIR" && npx skills add "$repo" --agent "$AGENT" -y --skill $fallback_names) </dev/null \
                        || error "npx skills add 失败: $repo"
                else
                    warn "  该仓库在 lock 中没有已安装的 skill，跳过回退更新: $repo"
                fi
            fi
            updated_any=1
        done
        # 新集合；差集即上游已删除（npx 已成功 prune 的部分）
        for repo in "${repos[@]}"; do
            new_all="$new_all $(lock_repo_names "$repo" | tr '\n' ' ')"
        done
        for name in $old_all; do
            case " $new_all " in
                *" $name "*) ;;
                *) pruned_names="$pruned_names $name" ;;
            esac
        done
        # 上游新增：new - old（--discover 装上来的）
        for name in $new_all; do
            case " $old_all " in
                *" $name "*) ;;
                *) added_names="$added_names $name" ;;
            esac
        done
        # npx 已判定"上游已删除"却拒绝删除的（内容被修改 / 无法校验）：名字仍留在 lock，
        # 从它的警告块取出，目标侧一并清除；管理源与 lock 保持 npx 的决定，不越权强删
        local npx_deleted=""
        npx_deleted="$(awk '
/appear to have been deleted upstream/ { flag=1; next }
flag && /^[[:space:]]+[^[:alnum:][:space:]]/ { sub(/^[[:space:]]+[^[:alnum:][:space:]]+[[:space:]]*/,""); print; next }
flag { flag=0 }
' "$prune_log" 2>/dev/null | tr "\n" " ")"
        for name in $npx_deleted; do
            case " $pruned_names " in
                *" $name "*) ;;
                *) pruned_names="$pruned_names $name" ;;
            esac
        done
        # 防御：名字只接受 [A-Za-z0-9._-]，避免把含路径/空白的字符串带进 rm -rf
        local safe_names=""
        for name in $pruned_names; do
            case "$name" in
                *[!A-Za-z0-9._-]*) warn "  忽略非法 skill 名（含路径或特殊字符）: $name" ;;
                *) safe_names="$safe_names $name" ;;
            esac
        done
        pruned_names="$safe_names"
        rm -f "$prune_log" 2>/dev/null || true
    else
        while IFS=$'\t' read -r repo skill_names; do
            [ -z "$repo" ] && continue
            info "  更新源: $repo → $skill_names"
            local npx_args=(add "$repo" --agent "$AGENT" -y)
            npx_args+=(--skill $skill_names)
            (cd "$MANAGE_DIR" && npx skills "${npx_args[@]}") </dev/null || error "npx skills add 失败: $repo"
            updated_any=1
        done < <(LOCK_FILE="$LOCK_FILE" NAME_WANTED="$wanted" REPO_SCOPE="$repo_scope" node -e '
const fs=require("fs");
const d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8"));
const wanted=(process.env.NAME_WANTED||"").split(" ").filter(Boolean);
const wantSet=wanted.length?new Set(wanted):null;
const scope=new Set((process.env.REPO_SCOPE||"").split(" "));
const out={};
for(const[name,i]of Object.entries(d.skills||{})){
  const s=i.source||"";
  if(!scope.has(s)) continue;
  if(wantSet&&!wantSet.has(name)) continue;
  (out[s]=out[s]||[]).push(name);
}
for(const s of Object.keys(out).sort()){
  console.log(s+"\t"+out[s].sort().join(" "));
}
')
    fi
    if [ "$updated_any" = "0" ]; then
        [ -n "$NAME_FILTER" ] && warn "未在管理源中找到匹配的 skill：${NAME_FILTER}（可能未安装）"
        warn "管理源中没有可更新的 skill。"
    fi
    reconcile_manage_skills_dir

    # 同步范围：
    #   显式指定 --repo / -n 时 = 该范围（对本次涉及的目标统一生效）
    #   否则 = 各目标自己的来源记录（无记录则反查自愈；判定不出则跳过，不做全量兜底）
    local explicit_scope=0
    if [ "$REPOS_SPECIFIED" = "1" ] || [ -n "$NAME_FILTER" ]; then
        explicit_scope=1
        set_sync_scope "${repos[@]}"
    fi

    echo ""
    info "同步到目标目录..."
    if [ ${#TARGETS[@]} -gt 0 ]; then
        # -t 指定了目标，只同步这些
        for t in "${TARGETS[@]}"; do
            mkdir -p "$t"
            if [ "$explicit_scope" = "0" ] && ! scope_for_target "$t"; then
                warn "无法判定目标的来源仓库，跳过同步（避免把管理源全量复制）: $t"
                warn "  可用 'install --repo <repo> -t $t' 重建记录"
                continue
            fi
            if [ -z "$SYNC_NAMES" ]; then
                warn "同步范围为 0：管理源中没有匹配（${repos[*]}${NAME_FILTER:+ · -n $NAME_FILTER}）的 skill，跳过: $t"
                continue
            fi
            sync_to_target "$t"
            if target_is_recorded "$t"; then
                record_target "$t"
            else
                warn "目标未记录，update 只同步不写记录（如需纳入管理请用 install 重建记录）: $t"
            fi
            echo "  [SYNC] $t"
        done
    else
        # 未指定 -t，同步所有已记录目标（显式范围统一适用，否则按各目标记录）
        sync_all_recorded "$explicit_scope"
    fi

    echo ""
    # --prune-missing：上游新增的（--discover 装上来的）先说明
    if [ "$PRUNE_MISSING" = "1" ] && [ -n "${added_names// /}" ]; then
        info "上游新增的 skill（--prune-missing --discover）:"
        local acnt=0
        for name in $added_names; do
            echo "  [ADD] $name"
            acnt=$((acnt + 1))
        done
        info "共安装 $acnt 个新增 skill，已同步到目标"
        echo ""
    fi
    # --prune-missing：上游已删除的 skill 需从目标显式移除
    # （npx --prune 只清管理源与 lock，目标目录不在它的管理路径内）
    if [ -n "${pruned_names// /}" ]; then
        local target_list=()
        if [ ${#TARGETS[@]} -gt 0 ]; then
            target_list=("${TARGETS[@]}")
        else
            while IFS= read -r t; do
                [ -n "$t" ] && target_list+=("$t")
            done < <(get_recorded_targets)
        fi

        info "上游已删除的 skill（--prune-missing）:"
        local cnt=0
        for name in $pruned_names; do
            echo "  [DEL] $name"
            cnt=$((cnt + 1))
        done

        local removed_targets=0
        for t in "${target_list[@]}"; do
            [ -d "$t" ] || continue
            local dest removed_list=""
            dest="$(target_dest "$t")"
            for name in $pruned_names; do
                if [ -d "$dest/$name" ]; then
                    rm -rf "${dest:?}/$name" 2>/dev/null || true
                    removed_list="$removed_list $name"
                fi
            done
            if [ -n "$removed_list" ]; then
                echo "  [SYNC] 已从目标移除: $t ←${removed_list}"
                removed_targets=$((removed_targets + 1))
            fi
        done
        info "共清理 $cnt 个 skill，涉及 $removed_targets 个目标目录"
        # npx 判定上游已删除、但因内容被修改/无法校验而保留在 lock 的：说明后续影响
        local kept=""
        for name in $pruned_names; do
            case " $new_all " in
                *" $name "*) kept="$kept $name" ;;
            esac
        done
        if [ -n "${kept// /}" ]; then
            warn "  以下 skill 被 npx 判定为上游已删除，但内容已修改或无法校验，npx 保留在管理源与 lock:$kept"
            warn "  本次仅从目标移除；需要彻底删除请执行: bash skill-install.sh remove$kept"
        fi
    elif [ "$PRUNE_MISSING" = "1" ]; then
        info "上游已删除的 skill：无（lock 与仓库一致）"
    fi

    echo ""
    info "更新完成"
}


# ============================================================
# 删除
# ============================================================
do_remove() {
    ensure_manage_dir
    [ ! -f "$LOCK_FILE" ] && error "管理源为空，无可删除项"
    [ -z "$NAME_FILTER" ] && error "remove 需要指定 skill 名称"

    info "从管理源删除: $NAME_FILTER"
    # 逗号分隔转空格分隔
    local names="${NAME_FILTER//,/ }"
    (cd "$MANAGE_DIR" && npx skills remove $names -y) || error "npx skills remove 失败"

    # 兜底：npx skills remove 在 lock 与内部集合漂移时可能静默失败（退出码仍为 0），
    # 需主动校验并清理 lock 中残留条目 + 管理源目录，避免 list 仍显示、update 复活。
    # node 退出码：0=有残留条目，1=lock 中已无该条目（视为干净）
    local stale=""
    for name in $names; do
        if LOCK_FILE="$LOCK_FILE" NAME="$name" node -e '
const fs=require("fs");
const d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8"));
process.exit(d.skills && d.skills[process.env.NAME] ? 0 : 1);
'; then
            stale="$stale $name"
        fi
    done
    if [ -n "$stale" ]; then
        warn "npx 未删除 lock 条目（状态漂移），手动兜底清理:$stale"
        LOCK_FILE="$LOCK_FILE" STALE_NAMES="${stale# }" node -e '
const fs=require("fs");
const f=process.env.LOCK_FILE;
const d=JSON.parse(fs.readFileSync(f,"utf8"));
for(const n of process.env.STALE_NAMES.split(" ")){ delete d.skills[n]; }
fs.writeFileSync(f, JSON.stringify(d, null, 2) + "\n");
'
        for name in $stale; do
            # 池已改为镜像形态：skills/ 下多为符号链接，rm -rf 只 unlink，
            # 必须连 alt 写入侧一起清，否则随后的 reconcile 会把链接重建回来
            rm -rf "${MANAGE_SKILLS_DIR:?}/$name" "${MANAGE_DIR:?}/.agents/skills/$name" 2>/dev/null || true
        done
    fi
    # npx remove 可能删的是 .agents/skills/ 侧，skills/ 下的链接会变悬空 → 收敛
    reconcile_manage_skills_dir

    echo ""
    info "同步删除到所有已记录目标..."
    # 因 sync_to_target 为增量同步（不删多余文件），此处显式删除目标中对应的 skill 目录
    while IFS= read -r t; do
        [ -z "$t" ] && continue
        [ ! -d "$t" ] && continue
        local dest
        dest="$(target_dest "$t")"
        for name in $names; do
            rm -rf "${dest:?}/$name" 2>/dev/null || true
        done
    done < <(get_recorded_targets)
    # 此处不再全量重同步：管理源是多仓库共享池，全量同步会把池里其他仓库的
    # skill 复制进这些目标（删除已在上面的循环中逐目标完成）
    echo ""
    info "删除完成"
}

# ============================================================
# 清理：删除目标中"安装器管理过、但不属于该目标来源范围"的 skill
# ============================================================
# 用于修复历史污染（早期版本按全量复制，目标里混进了其他仓库的 skill）。
# 只处理 lock 中登记过的 skill（＝安装器管理过的），手工新增目录一律保留；
# 默认预演只列出，加 -y 才真正删除；判定不出来源则拒绝执行（避免误删）。
do_prune() {
    ensure_manage_dir
    [ ! -f "$LOCK_FILE" ] && error "管理源为空，无判定依据。请先 install。"

    local targets=()
    resolve_targets
    if [ ${#TARGETS[@]} -gt 0 ]; then
        targets=("${TARGETS[@]}")
    else
        while IFS= read -r t; do
            [ -n "$t" ] && targets+=("$t")
        done < <(get_recorded_targets)
    fi
    [ ${#targets[@]} -eq 0 ] && error "未指定目标（-t <path>），且无已记录目标"

    echo "🧹 skill-install.sh prune（v${SCRIPT_VERSION}）"
    echo "   管理目录: $MANAGE_DIR"
    echo "   目标数量: ${#targets[@]}"
    echo "   模式: $([ "$PRUNE_APPLY" = "1" ] && echo "执行删除" || echo "预演（仅列出，加 -y 执行）")"
    echo ""

    # 期望来源：显式 --repo 时以它为准（可纠正老记录/被污染记录里的来源），
    # 否则按该目标自己的记录（无记录则反查自愈）
    local explicit=0
    if [ "$REPOS_SPECIFIED" = "1" ]; then
        explicit=1
    fi

    local map
    map="$(lock_name_sources)"

    local t dest repos name n s src kept
    local total_removed=0 total_targets=0
    for t in "${targets[@]}"; do
        dest="$(target_dest "$t")"
        if [ ! -d "$dest" ]; then
            warn "目标目录不存在，跳过: $t"
            continue
        fi
        if [ "$explicit" = "1" ]; then
            repos="${REPOS[*]}"
            set_sync_scope "${REPOS[@]}"
            if [ -z "$SYNC_NAMES" ]; then
                warn "指定的仓库（${repos}）在管理源中没有匹配的 skill，跳过: $t"
                continue
            fi
        else
            repos="$(resolve_target_repos "$t")"
            if [ -z "$repos" ]; then
                warn "无法判定目标的来源仓库，跳过（避免误删）: $t"
                warn "  可用 'prune -t <目标> --repo <期望仓库>' 指定期望来源后再清理"
                continue
            fi
            set_sync_scope $repos
        fi
        total_targets=$((total_targets + 1))
        local removed=0
        echo "  ${dest}（保留来源: ${repos}）"
        for name in $(ls -1 "$dest" 2>/dev/null); do
            [ -d "$dest/$name" ] || continue
            # 只清理 lock 中登记过的 skill（安装器管理过的），手工目录一律保留
            src=""
            while IFS=$'\t' read -r n s; do
                if [ "$n" = "$name" ]; then
                    src="$s"
                    break
                fi
            done <<< "$map"
            [ -n "$src" ] || continue
            # 属于该目标来源范围 → 保留
            case " $SYNC_NAMES " in
                *" $name "*) continue ;;
            esac
            if [ "$PRUNE_APPLY" = "1" ]; then
                rm -rf "${dest:?}/$name" 2>/dev/null || true
                echo "    [DEL]  $name  （来源: ${src}）"
            else
                echo "    [待删] $name  （来源: ${src}）"
            fi
            removed=$((removed + 1))
        done
        [ "$removed" = "0" ] && echo "    （无外来 skill）"
        total_removed=$((total_removed + removed))
        # 显式指定期望来源时同步纠正记录（预演阶段只提示，-y 才写）
        if [ "$explicit" = "1" ]; then
            if target_is_recorded "$t"; then
                if [ "$PRUNE_APPLY" = "1" ]; then
                    set_target_repos "$t" "${REPOS[@]}"
                    echo "    [记录] 该目标来源已更新为: $repos"
                else
                    echo "    [记录] 加 -y 时会把该目标来源更新为: $repos"
                fi
            else
                echo "    [记录] 目标未记录，prune 只清理不写记录（如需纳入管理请用 install）"
            fi
        fi
    done

    echo ""
    if [ "$PRUNE_APPLY" = "1" ]; then
        info "已从 $total_targets 个目标清理 $total_removed 个不属于其来源范围的 skill"
    else
        info "预演：$total_targets 个目标共 $total_removed 个外来 skill 待清理（确认后加 -y 执行）"
        if [ "$total_removed" = "0" ] && [ "$explicit" = "0" ]; then
            info "提示：若目标里混有历史污染、但反查把它算成了'目标自己的来源'，"
            info "  可用 'prune -t <目标> --repo <期望仓库> -y' 显式指定期望来源后再清理"
        fi
    fi
}

# ============================================================
# 列表
# ============================================================
do_list() {
    ensure_manage_dir
    if [ ! -f "$LOCK_FILE" ]; then
        warn "管理源为空，尚未安装任何 skill"
        warn "使用 install 安装"
        exit 0
    fi

    # 传递 --repo 过滤（仅当用户显式指定 --repo 时）
    local repo_filter=""
    if [ "$REPOS_SPECIFIED" = "1" ]; then
        repo_filter="${REPOS[*]}"
    fi

    LOCK_FILE="$LOCK_FILE" REPO_FILTER="$repo_filter" node -e '
const fs=require("fs");
const d=JSON.parse(fs.readFileSync(process.env.LOCK_FILE,"utf8"));
const skills=d.skills||{};
const rf=(process.env.REPO_FILTER||"").split(" ").filter(Boolean);
const repoFilter=rf.length?new Set(rf):null;
const items={};
for(const[name,i]of Object.entries(skills)){
  const src=i.source||"unknown";
  if(repoFilter&&!repoFilter.has(src)) continue;
  (items[src]=items[src]||[]).push(name);
}
console.log("管理源已安装的 skill:");
console.log("");
console.log("仓库来源:");
for(const src of Object.keys(items).sort()){
  console.log(`  ← ${src}  (${items[src].length} 个)`);
}
console.log("");
let total=0;
for(const src of Object.keys(items).sort()){
  console.log(`${src}:`);
  for(const name of items[src].sort()){
    console.log(`  ${name}`);
    total++;
  }
  console.log("");
}
if(total===0) console.log("  （无匹配的 skill）");
console.log(`  共 ${total} 个 skill`);
'

    echo ""
    if [ -f "$TARGETS_FILE" ]; then
        local tcount
        tcount=$(grep -c . "$TARGETS_FILE" 2>/dev/null || echo 0)
        info "已记录 $tcount 个目标目录（remove 时自动同步）"
    fi
}

# ============================================================
# 主流程
# ============================================================
# 脚本自检（恒定开启，TTL 节流；只提示不覆盖，见 self_update）
if [ "$ACTION" != "self-update" ]; then
    self_update notify || true
fi

case "$ACTION" in
    install)     do_install ;;
    update)      do_update ;;
    remove)      do_remove ;;
    prune)       do_prune ;;
    self-update) do_self_update ;;
    list)        do_list ;;
    *)           error "未知操作: $ACTION" ;;
esac

echo ""
echo "✅ 完成"