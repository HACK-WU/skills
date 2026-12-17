#!/usr/bin/env python3
"""auto-review T0 机械门禁：0 LLM 的格式与静态校验。

用法：
    python3 mdgate.py --changed              # 校验工作区改动（git 跟踪的改动 + 未跟踪新文件）
    python3 mdgate.py path/a.md path/b.py    # 校验指定文件
    python3 mdgate.py --changed --strict     # 把警告也判为不通过
    python3 mdgate.py --changed --json       # 机器可读输出

退出码：0 全绿 / 1 存在 error（或 --strict 下存在 warning）/ 2 用法或环境错误（含"无可校验目标"）
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
from shutil import which

FENCE_RE = re.compile(r"^(\s{0,3})(`{3,}|~{3,})(.*)$")
DELIM_ROW_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
CONFLICT_RE = re.compile(r"^(<{7}|={7}|>{7})(\s|$)")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\(\s*(?:<([^>]*)>|([^()\s]*(?:\([^()\s]*\)[^()\s]*)*))(?:\s+[\"'][^\"']*[\"'])?\s*\)")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
FOLD_RE = re.compile(r"^(description|summary)\s*:\s*[|>][0-9]*[-+]?\s*$")
EMPTY_DESC_RE = re.compile(r"^(description|summary)\s*:\s*$")
IGNORE_RE = re.compile(r"<!--\s*mdgate:(ignore-file|ignore)\s+(.+?)\s*-->")
LINE_REF_RE = re.compile(r"第 (\d+) 行")
BOOL_RE = re.compile(r"^(true|false)$", re.I)

MD_EXT = {".md", ".mdc", ".markdown"}
CODE_LANGS = {
    ".py": "python", ".sh": "shell", ".bash": "shell", ".ps1": "powershell",
    ".js": "node", ".ts": "node", ".tsx": "node", ".jsx": "node", ".mjs": "node", ".cjs": "node",
}
DATA_LANGS = {".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tar",
            ".woff", ".woff2", ".ttf", ".mp4", ".webm", ".csv", ".tsv", ".txt", ".log",
            ".bak", ".svg", ".so", ".pyc", ".pkl", ".mod", ".sum", ".snap", ".lock", ".har"}
# 跳过清单仅作用于**自动发现**的目标（--changed / --from-file）；显式传入的文件一律校验
SKIP_DIRS_ROOTED = ("out/", "demo/", "downloads/", "ui-tools/", ".ui-review/")   # 相对仓库根的前缀
SKIP_DIRS_ANY = ("node_modules/", ".git/", "__pycache__/")                        # 任意层级

DESC_WARN, DESC_FAIL = 300, 1024


class Item:
    def __init__(self, path, level, check, msg):
        self.path, self.level, self.check, self.msg = path, level, check, msg

    def as_dict(self):
        return {"file": self.path, "level": self.level, "check": self.check, "msg": self.msg}


def read_text(path):
    """返回 (lines, 编码警告)。BOM 剥离；非 UTF-8 记 warning 后按 replace 继续。"""
    with open(path, "rb") as f:
        raw = f.read()
    warn = None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("utf-8", errors="replace")
        warn = "文件非 UTF-8 编码，内容校验可能不准（请按实际编码复核）"
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    return text.splitlines(), warn


def fence_scan(lines):
    """返回 (每行是否在围栏内, 未闭合起始行号 or None, 等长嵌套所在行号列表)。

    按 CommonMark 闭合规则：闭合围栏须同字符、长度 ≥ 开启长度、且无 info string。
    块内出现「同字符同长度且带 info」的围栏 → 它不会被渲染成代码块（外层块会被后续裸围栏提前断开），计为嵌套告警。
    """
    state = [False] * len(lines)
    stack = None  # (char, length, open_index)
    nesting_lines = []
    for i, line in enumerate(lines):
        m = FENCE_RE.match(line)
        if not m:
            state[i] = stack is not None
            continue
        marker, info = m.group(2), m.group(3).strip()
        if stack is None:
            stack = (marker[0], len(marker), i)
            state[i] = False
            continue
        ch, length, _ = stack
        if marker[0] == ch and len(marker) >= length and not info:
            stack = None
            state[i] = False
            continue
        state[i] = True
        if marker[0] == ch and len(marker) == length:
            nesting_lines.append(i + 1)
    unclosed = None if stack is None else stack[2] + 1
    return state, unclosed, nesting_lines


def split_row(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, buf, i = [], "", 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            buf += "|"
            i += 2
            continue
        if s[i] == "|":
            cells.append(buf.strip())
            buf = ""
        else:
            buf += s[i]
        i += 1
    cells.append(buf.strip())
    return cells


def strip_inline_code(line):
    return re.sub(r"`[^`\n]*`", "", line)


def is_table_row(line):
    stripped = line.strip()
    return stripped.startswith("|") and len(line) - len(line.lstrip()) <= 3


def check_table(block, add):
    if len(block) < 2:
        return
    header, delim = block[0][1], block[1][1]
    if not DELIM_ROW_RE.match(delim) or "-" not in delim:
        add("warning", "表格结构", f"第 {block[0][0]} 行表头下缺分隔行（{header.strip()[:40]}）")
        return
    width = len(split_row(header))
    for idx, line in block[1:]:
        cells = len(split_row(line))
        if cells != width:
            add("error", "表格列数", f"第 {idx} 行列数 {cells} 与表头 {width} 不一致（单元格内的 `|` 需写成 `\\|`）")


def check_link(line, i, path, add):
    for angle, plain in MD_LINK_RE.findall(strip_inline_code(line)):
        link = (angle or plain).strip()
        link = link.split("#")[0].strip()
        if not link or "{" in link or "}" in link or link.startswith(("#", "/", "mailto:", "data:")):
            continue
        if "://" in link:
            continue
        link = urllib.parse.unquote(link)
        resolved = os.path.normpath(os.path.join(os.path.dirname(path), link))
        if not os.path.exists(resolved):
            add("error", "链接存在性", f"第 {i} 行链接目标不存在：{link}")


def check_markdown(path, lines, add):
    state, unclosed, nesting_lines = fence_scan(lines)
    if unclosed is not None:
        add("error", "围栏配对", f"第 {unclosed} 行开启的代码围栏未闭合")
    for ln in nesting_lines:
        add("warning", "围栏嵌套",
            f"第 {ln} 行：块内又出现等长围栏（外层会被后续裸围栏提前断开；把外层改成 4 颗反引号即可）")

    block = []
    for i, line in enumerate(lines, 1):
        idx = i - 1
        if state[idx] or FENCE_RE.match(line):
            if block:
                check_table(block, add)
                block = []
            continue
        if is_table_row(line):
            block.append((i, line))
            check_link(line, i, path, add)
            continue
        if block:
            check_table(block, add)
            block = []
        check_link(line, i, path, add)
    if block:
        check_table(block, add)


def parse_frontmatter(block):
    """极简 YAML 解析：只取顶层标量与折叠块首行（门禁只关心少数字段，避免依赖 PyYAML）。"""
    data, key = {}, None
    for line in block:
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line[0] in " \t":
            if key is not None and data.get(key) in ("", "|", ">", ">-", "|-"):
                data[key] = line.strip()
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        data[key] = val.strip()
    return data


def split_frontmatter(lines):
    """返回 (data, 正文起始下标)。无 frontmatter 时 data=None、start=0。"""
    if not lines or lines[0].strip() != "---":
        return None, 0
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return parse_frontmatter(lines[1:i]), i + 1
    return None, 0


def is_skill_file(path):
    return os.path.basename(path) in ("SKILL.md", "SKILL.mdc")


def is_rule_file(path, data=None):
    norm = path.replace(os.sep, "/")
    if "/rules/" in norm or norm.startswith("rules/"):
        return True
    # 兜底：frontmatter 带 alwaysApply 即视为规则文件（在 rules/ 目录内以相对路径调用、或 .mdc 副本）
    return bool(data) and "alwaysApply" in data


def check_frontmatter(path, lines, add):
    data, start = split_frontmatter(lines)
    skill, rule = is_skill_file(path), is_rule_file(path, data)
    if not skill and not rule:
        return
    if data is None:
        add("error", "frontmatter", "缺少 YAML frontmatter（首行须为 ---）")
        return
    if skill:
        for field in ("name", "description"):
            if not data.get(field):
                add("error", "frontmatter", f"缺少字段 `{field}`")
        name = data.get("name", "")
        if name and not NAME_RE.match(name):
            add("error", "name 格式", f"`{name}` 须为小写字母 / 数字 / 连字符且 ≤64 字符")
    if rule:
        for field in ("description", "alwaysApply", "enabled", "updatedAt"):
            if field not in data:
                add("error", "frontmatter", f"缺少字段 `{field}`")
        for field in ("alwaysApply", "enabled"):
            val = data.get(field, "")
            if val and not BOOL_RE.match(val):
                add("error", "字段取值", f"`{field}: {val}` 必须是 true / false")
            if field == "alwaysApply" and val.lower() == "false":
                add("warning", "字段取值", "alwaysApply: false → 该规则不会自动应用，请确认是有意为之")
    fm_lines = lines[1:max(start - 1, 1)]
    for raw in fm_lines:
        if FOLD_RE.match(raw.strip()) or EMPTY_DESC_RE.match(raw.strip()):
            add("error", "description 格式", "`description:` 后必须紧跟内容（不能换行 / 折叠块）")
    desc = data.get("description", "")
    if len(desc) > DESC_FAIL:
        add("error", "description 长度", f"{len(desc)} 字符 > {DESC_FAIL}")
    elif len(desc) > DESC_WARN:
        add("warning", "description 长度", f"{len(desc)} 字符 > {DESC_WARN}（建议精简到两句内）")


def first_line(text):
    out = (text or "").strip().splitlines()
    return out[0] if out else ""


def clean_tool_msg(path, msg):
    msg = msg.replace(f"{path}:", "").strip()
    return msg[:200]


def run_cmd(argv, path, add, label):
    """返回 True 表示已执行且通过；False 表示未执行或失败（失败已记 error）。"""
    if not which(argv[0]):
        add("info", label, f"本机无 {argv[0]}，本文件未做可执行校验（结论为未校验，不得当作通过）")
        return True
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        add("warning", label, f"{argv[0]} 超时 60s，未得结论（按未校验处理）")
        return False
    except OSError as e:
        add("warning", label, f"{argv[0]} 启动失败：{type(e).__name__}")
        return False
    if p.returncode != 0:
        detail = first_line(p.stderr or p.stdout) or f"{argv[0]} 退出码 {p.returncode}"
        add("error", label, clean_tool_msg(path, detail))
        return False
    return True


def check_code(path, lines, add, lang):
    if lang == "python":
        src = "\n".join(lines) + "\n"
        try:
            compile(src, path, "exec")
        except SyntaxError as e:
            add("error", "语法编译", f"第 {e.lineno} 行 SyntaxError: {e.msg}")
        except ValueError as e:
            add("error", "语法编译", f"源码含空字节等无法解析：{e}")
    elif lang == "shell":
        run_cmd(["bash", "-n", path], path, add, "语法检查")
    elif lang == "node":
        if which("node"):
            run_cmd(["node", "--check", path], path, add, "语法检查")
        else:
            add("info", "语法检查", "本机无 node，未做可执行校验（结论为未校验）")
    elif lang == "powershell":
        if which("pwsh"):
            quoted = path.replace("'", "'\"'\"'")
            run_cmd(["pwsh", "-NoProfile", "-Command",
                     f"$null=[System.Management.Automation.Language.Parser]::ParseFile('{quoted}',[ref]$null,[ref]$null)"],
                    path, add, "语法检查")
        else:
            add("info", "语法检查", "本机无 pwsh，未做可执行校验（结论为未校验）")


def find_duplicate_json_keys(text):
    dups = set()

    def hook(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                dups.add(k)
            out[k] = v
        return out

    try:
        json.loads(text or "null", object_pairs_hook=hook)
    except Exception:  # noqa: BLE001 解析错误已在可解析性一项报出
        pass
    return sorted(dups)


def check_data(path, lines, add, lang):
    text = "\n".join(lines)
    try:
        if lang == "json":
            json.loads(text or "null")
        elif lang == "toml":
            try:
                import tomllib
            except ImportError:  # Python < 3.11 无 tomllib：按未校验处理，不得当成解析失败
                add("info", "可解析性", "本机无 tomllib，未做可解析校验（结论为未校验）")
                return
            tomllib.loads(text)
        elif lang == "yaml":
            try:
                import yaml
            except ImportError:
                add("info", "可解析性", "本机无 PyYAML，未做可解析校验（结论为未校验）")
                return
            yaml.safe_load(text)
    except Exception as e:  # noqa: BLE001 解析器报错原样透出
        add("error", "可解析性", f"{type(e).__name__}: {str(e).splitlines()[0][:180]}")
        return
    if lang == "json":
        for k in find_duplicate_json_keys(text):
            add("warning", "重复键", f"JSON 存在重复键：{k}（后者静默覆盖前者）")


def repo_root():
    """仓库根；git 缺失 / 非仓库时返回 None（显式传文件时不该依赖 git，更不该抛栈）。"""
    try:
        p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    except OSError:  # 本机没有 git：按"无根"处理，跳过清单退化为按路径片段判定
        return None
    return p.stdout.strip().replace(os.sep, "/") if p.returncode == 0 else None


def changed_files():
    """工作区改动集：git status --porcelain（含已暂存 / 未暂存 / 未跟踪，无 HEAD 时同样有效）。

    返回 None 表示 git 不可用 / 非仓库——调用方须按"用法错误"处理，**不得当作全绿**。
    """
    try:
        p = subprocess.run(["git", "-c", "core.quotePath=false", "status", "--porcelain=v1", "-uall", "-z"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode != 0:
        return None
    root = repo_root() or os.getcwd().replace(os.sep, "/")
    tokens = p.stdout.split("\0")
    out, i = [], 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if not tok.strip():
            continue
        status, rel = tok[:2], tok[3:].strip()
        if status.startswith(("R", "C")) and i < len(tokens):
            # -z 格式下重命名/复制条目是「新路径 NUL 原路径 NUL」：首段即新路径，
            # 下一段是原路径（文件已不在该路径上），只跳过、不得改用它当目标
            i += 1
        if not rel:
            continue
        full = (rel if os.path.isabs(rel) else os.path.join(root, rel)).replace(os.sep, "/")
        if os.path.isfile(full):
            out.append(full)
    return out


def should_skip(path, root):
    """自动发现目标（`--changed` / `--from-file`）的跳过清单；**显式传入的文件不走此判定**。

    目录前缀只在**相对仓库根**时生效，绝不做子串匹配——否则任何同名目录（测试夹具里的
    `skills/demo/`、临时目录里的 `downloads/`）都会被静默跳过，属门禁最危险的失效模式：漏检却报通过。
    """
    norm = path.replace(os.sep, "/")
    if os.path.basename(norm) == ".skill-lock.json":
        return True
    ext = os.path.splitext(norm)[1].lower()
    if ext in SKIP_EXT:
        return True
    if any(("/" + d) in f"/{norm}" or norm.startswith(d) for d in SKIP_DIRS_ANY):
        return True
    if root and norm.startswith(root):
        rel = norm[len(root):].lstrip("/")
    else:
        # 仓库根未知或路径在仓库外：以当前工作目录为基准换算相对路径
        rel = os.path.relpath(norm, root or os.getcwd()).replace(os.sep, "/")
    if rel.startswith(".."):
        return False
    return any(rel == d.rstrip("/") or rel.startswith(d) for d in SKIP_DIRS_ROOTED)


def dedupe(paths):
    """按真实路径去重，保留首次出现的写法与顺序。

    `--changed` 给出的是绝对路径，命令行常传相对路径（或 `./a.md` 与 `a.md`）；
    只按字符串去重会把同一文件校验两遍，findings 数与「N 个文件」随之翻倍。
    """
    seen, out = set(), []
    for p in paths:
        key = os.path.realpath(p)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def collect_ignores(lines):
    """解析 `<!-- mdgate:ignore 检查名 -->`（作用于下一非空行，同行有正文则作用于本行）
    与 `<!-- mdgate:ignore-file 检查名 -->`（整文件）。检查名写 `all` 表示全部。

    代码围栏内、或被行内代码包裹的写法视为「示例」，不注册为指令。
    """
    file_lvl, line_lvl, pending = set(), {}, None
    state, _, _ = fence_scan(lines)
    for i, line in enumerate(lines, 1):
        in_code = state[i - 1] or bool(FENCE_RE.match(line))
        m = None if in_code else IGNORE_RE.search(line)
        if m and IGNORE_RE.search(strip_inline_code(line)) is None:
            m = None
        if m:
            names = {n.strip() for n in re.split(r"[,/|、;；]+", m.group(2)) if n.strip()}
            if "all" in names:
                names = {"*"}
            if m.group(1) == "ignore-file":
                file_lvl |= names
            elif line[:m.start()].strip():
                line_lvl[i] = names
            else:
                pending = names
            continue
        if pending and line.strip():
            line_lvl[i] = pending
            pending = None
    return file_lvl, line_lvl


def apply_ignores(items, file_lvl, line_lvl):
    out = []
    for it in items:
        m = LINE_REF_RE.search(it.msg)
        ln = int(m.group(1)) if m else None
        names = set(file_lvl)
        if ln is not None:
            names |= line_lvl.get(ln, set())
        if "*" in names or it.check in names:
            continue
        out.append(it)
    return out


def check_file(path):
    items = []
    add = lambda *a: items.append(Item(path, *a))  # noqa: E731
    try:
        lines, enc_warn = read_text(path)
    except OSError as e:
        add("error", "可读性", str(e))
        return items
    file_lvl, line_lvl = collect_ignores(lines)
    if enc_warn:
        add("warning", "编码", f"第 1 行：{enc_warn}")
    for i, line in enumerate(lines, 1):
        if CONFLICT_RE.match(line):
            add("error", "冲突标记", f"第 {i} 行残留合并冲突标记")
    ext = os.path.splitext(path)[1].lower()
    if ext in MD_EXT:
        check_markdown(path, lines, add)
        check_frontmatter(path, lines, add)
    elif ext in CODE_LANGS:
        check_code(path, lines, add, CODE_LANGS[ext])
    elif ext in DATA_LANGS:
        check_data(path, lines, add, DATA_LANGS[ext])
    else:
        add("info", "路由", f"{ext or '无扩展名'} 无机械校验手段，交语义审查档位处理（本项不算已校验）")
    return apply_ignores(items, file_lvl, line_lvl)


def main():
    ap = argparse.ArgumentParser(description="auto-review T0 机械门禁")
    ap.add_argument("files", nargs="*")
    ap.add_argument("--changed", action="store_true", help="校验工作区改动文件")
    ap.add_argument("--from-file", metavar="PATH", help="从文件读目标路径（`-` 表示 stdin）；NUL 或换行分隔，建议配 `git ls-files -z`")
    ap.add_argument("--strict", action="store_true", help="warning 也判为不通过")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not args.files and not args.changed and not args.from_file:
        print("用法错误：未指定文件、未加 --changed / --from-file（拒绝在'没有目标'时给出通过结论）", file=sys.stderr)
        return 2

    listed = list(args.files)
    if args.from_file:
        try:
            data = sys.stdin.buffer.read() if args.from_file == "-" else open(args.from_file, "rb").read()
        except OSError as e:
            print(f"用法错误：--from-file 读取失败：{e}", file=sys.stderr)
            return 2
        parts = data.split(b"\0") if b"\0" in data else data.splitlines()
        listed += [p.decode("utf-8", "replace").strip() for p in parts if p.strip()]

    missing = [f for f in listed if not os.path.isfile(f)]
    if missing:
        print("用法错误：文件不存在 → " + ", ".join(missing[:5]) + ("" if len(missing) <= 5 else f" …共 {len(missing)} 个"), file=sys.stderr)
        return 2

    root = repo_root()
    targets = list(listed)
    if args.changed:
        got = changed_files()
        if got is None:
            print("用法错误：git 不可用，请显式传入文件路径", file=sys.stderr)
            return 2
        targets += got
    targets = [t for t in dedupe(targets) if not should_skip(t, root)]

    if not targets:
        print("无可校验目标（改动集为空或全部命中跳过清单）——这不等于'通过'", file=sys.stderr)
        return 2

    results = []
    for path in targets:
        results += check_file(path)

    errors = [r for r in results if r.level == "error"]
    warnings = [r for r in results if r.level == "warning"]
    infos = [r for r in results if r.level == "info"]

    if args.json:
        print(json.dumps({
            "files": len(targets), "passed": not errors and not (args.strict and warnings),
            "errors": [r.as_dict() for r in errors],
            "warnings": [r.as_dict() for r in warnings],
            "unverified": [r.as_dict() for r in infos],
        }, ensure_ascii=False, indent=2))
    else:
        for r in infos:
            print(f"  ℹ️ {r.path}: [{r.check}] {r.msg}")
        for r in warnings:
            print(f"  ⚠️ {r.path}: {r.msg} [{r.check}]")
        for r in errors:
            print(f"  ❌ {r.path}: {r.msg} [{r.check}]")
        verdict = "通过" if not errors else "不通过"
        print(f"T0 机械门禁：{len(targets)} 个文件 → {verdict}"
              f"（error {len(errors)} / warning {len(warnings)} / 未校验提示 {len(infos)}）")
        if errors:
            print("→ 机械项当场修完并重跑，无需进入语义审查（T0 全绿 ≠ 内容正确）")
        if warnings:
            print("→ warning 不阻塞交付（--strict 可收紧）")

    if errors:
        return 1
    if args.strict and warnings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
