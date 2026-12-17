#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设计文档机械门禁（designgate）。

对象：`design-craft` 产出的设计文档（父文档 + 子需求文档，或单文档）。
定位：**T0 层，0 LLM**——只判"从文档结构本身就能算"的事实；语义质量、技术挑战、
体验判断一律不在此（归 `design-review` 的 LLM 侧）。

检查项与 N/A 口径的登记处：`skills/auto-review/reference.md` §0.1。
基线（必含章 / 触发追加章）**运行时解析** `design-craft/SUB_TEMPLATE.md`，
本脚本不内置副本——内置副本正是历史上"手工同步"漂移的根源。

退出码：0 全绿 / 1 有 error（--strict 下 warning 也算）/ 2 未跑成（无目标、
目录不存在、**基线不可得**）。**2 不是通过**，调用方必须声明"门禁未执行 + 原因"。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

REQUIRED = "必含章节"
TRIGGERED = "触发章节"
NAMING = "命名模式"
XREF = "接口交叉引用"
MAP = "一览图对应"
CYCLE = "依赖成环"
LINK = "链接存在性"

# 触发词白名单之外的泛词：这些词在设计文档正文里是普通措辞（"统一口径""简化流程"），
# 拿它们判"缺迁移策略章"会大面积假报——真实历史文档实测过，5 条 warning 全是噪声
GENERIC_TRIGGERS = {"含", "存在", "涉及", "需", "有", "多个", "不论", "接口", "服务", "工具",
                    "组件", "统一", "简化", "替换", "合并", "优化", "调整", "改造"}
# 触发条件列是散文（"含性能敏感路径""存在未决事项（自动追踪）"），整串当关键词永远匹配不上
# 正文；这里按语义词归一：命中键所在分词 → 展开为一组真实会出现在正文里的词
TRIGGER_ALIASES = {
    "时序": ["时序", "泳道"],
    "异常": ["异常"],
    "性能": ["性能", "敏感路径"],
    "测试": ["测试"],
    "重构": ["重构"],
    "未决": ["未决", "待确认", "待拍板", "未定事项"],
    "文件改动": ["文件改动", "影响文件", "改动文件"],
}
NON_SUBDOC = {"DESIGN.md", "IMPL_PLAN.md", "design-review.md", "INDEX.md", "README.md",
              "scenario-rehearsal.md", "data-flow.md", "interaction-design.md"}
HEAD_RE = re.compile(r"^(#{1,4})\s+(.*)$")
NUM_RE = re.compile(r"^[★+\s]*(\d+[ab]?)\.?\s*(.*)$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
LINK_RE = re.compile(
    r"\[[^\]]*\]\(\s*(?:<([^>]*)>|([^()\s]*(?:\([^()\s]*\)[^()\s]*)*))(?:\s+[\"'][^\"']*[\"'])?\s*\)")
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
IGNORE_FILE_RE = re.compile(r"<!--\s*designgate:ignore-file\s+([\w\u4e00-\u9fff]+)\s*-->")
SUB_SHAPE_RE = re.compile(r"(_S\d|_DESIGN\.md$)|(^S\d)")
DESIGN_SUFFIX_RE = re.compile(r"^.+_DESIGN\.md$")
DASHED_EDGE_RE = re.compile(r"-\.(?:[^>\n]*?\.)?->")  # mermaid 虚线 = 非依赖关系（软关联/注释，含带标签写法）


def fence_states(lines):
    """逐行代码围栏状态（围栏起止行本身也算在内）。链接 / 接口扫描都应跳过围栏内容，
    否则文档里示范 mermaid / 代码块中的 `[示例](x.md)` 会被误报成断链。"""
    states, inside, out = [], False, False
    for line in lines:
        if FENCE_RE.match(line):
            inside = not inside
            out = True
        else:
            out = inside
        states.append(out)
    return states


def heading_key(text):
    """把 `★ 3. 方案（TO-BE）` / `+5. 时序图（含复杂时序流程时追加）` 归一为 (编号, 标题)。"""
    m = NUM_RE.match(text.strip())
    if not m:
        return None, text.strip()
    return m.group(1), m.group(2).split("（")[0].split("(")[0].strip()


def read(path):
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def parse_baseline(path):
    """从 SUB_TEMPLATE.md 解析：必含章、触发追加章、触发关键词、4a/4b 二选一关系。"""
    required, triggered = [], []
    pending = {}
    lines = read(path)
    in_trigger_table = False
    for line in lines:
        m = HEAD_RE.match(line)
        if m:
            body = m.group(2)
            num, title = heading_key(body.lstrip("★+ "))
            if body.lstrip().startswith("★") and num:
                required.append((num, title))
            elif body.lstrip().startswith("+") and num:
                triggered.append((num, title, []))
            in_trigger_table = "触发章节" in body
            continue
        if in_trigger_table and line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2 or set(cells[0]) <= set("-: ") or cells[0] in ("触发条件",):
                continue
            # 只认「+N. 章名」形式的章级追加；"+10 内追加「10.1 复用结论」" 属子节，
            # 按章 10 判会让任何提到"接口 / 组件"的文档被假报缺影响范围
            nums = re.findall(r"\+\s*(\d+[ab]?)(?!\.\d)\.", cells[1])
            if not nums:
                continue
            # 触发条件是散文（"含复杂时序流程"），整串当关键词永远匹配不上正文真实措辞
            # （"涉及复杂时序"）。按 TRIGGER_ALIASES 的语义词归一展开；无别名命中才保留原词。
            raw = re.split(r'[，,、/（）()\s"\'“”‘’]+|等关键词|需说明|时追加|按需追加|自动追踪', cells[0])
            words = []
            for x in raw:
                w = x.strip('*"“”\'’').strip()
                if len(w) < 2 or re.search(r"[≥<>\d]", w) or w in GENERIC_TRIGGERS:
                    continue
                hits = [alt for key, alts in TRIGGER_ALIASES.items() if key in w for alt in alts]
                words.extend(hits if hits else [w])
            words = [w for w in words if w not in GENERIC_TRIGGERS and len(w) >= 2]
            for n in nums:
                if n:
                    pending[n] = sorted(set(pending.get(n, []) + words))
    triggered = [(n, title, pending.get(n, [])) for n, title, _ in triggered]
    return required, triggered


def doc_headings(lines):
    out = []
    fence = False
    for i, line in enumerate(lines, 1):
        if FENCE_RE.match(line):
            fence = not fence
            continue
        if fence:
            continue
        m = HEAD_RE.match(line)
        if m:
            out.append((i, len(m.group(1)), m.group(2)))
    return out


def has_chapter(headings, num, title, max_level=2):
    """章级标题（level ≤ max_level）里标题对上即命中：历史文档常省略某章导致编号顺延，
    如 `## 5. 异常处理` 顶基线 +6；编号只用来防"顶替"——编号对上而标题完全无关
    （`## 3. 随便写的名字`）不算命中。子节标题（`### 3.1 异常处理说明`）不算数，
    否则三级小节能顶掉「+6 异常处理」这类章级检查。"""
    clean = re.sub(r"[★+\s\dab\.、（）()]", "", title)
    if not clean:
        return any(level <= max_level and heading_key(t.lstrip("★+ "))[0] == num
                   for _, level, t in headings)
    for _, level, text in headings:
        if level > max_level:
            continue
        n, t = heading_key(text.lstrip("★+ "))
        bare = re.sub(r"[（）()\s\d.、★+]", "", t)
        # 前缀匹配而非全文子串：`## 2. 现状与方案` 不得顶掉「方案」、
        # `## 7. 安全` 不得满足「性能 & 安全」；反向匹配要求 bare 至少 2 字
        # （`## 6. 异` 这类模板截断词不得顶「异常处理」）。
        if not bare or len(bare) < 2 and not bare.startswith(clean):
            continue
        if bare.startswith(clean) or (len(bare) >= 2 and clean.startswith(bare)):
            return True
    return False


def collect(paths):
    docs = []
    for p in paths:
        q = Path(p)
        if q.is_dir():
            docs.extend(sorted(q.rglob("*.md")))
        elif q.is_file():
            docs.append(q)
        else:
            return None, "目标不存在：%s" % q
    return docs, None


def check_naming(docs, parent, add, ignores):
    """子文档形状判定：名字带 `_DESIGN.md` 后缀或 `S\\d` 前缀/中缀的都算子文档候选，
    不再只认含 `S\\d` 的名字——`order_alpha_DESIGN.md` 这类**完全无编号**的命名此前
    既不入选也不报命名，整套多文档检查被静默降级成"单文档 N/A"（假绿）。"""
    for p in docs:
        if parent is not None and p == parent or p.name in NON_SUBDOC:
            continue
        if _ignored(ignores, p, NAMING):
            continue
        if not (DESIGN_SUFFIX_RE.match(p.name) or SUB_SHAPE_RE.search(p.name)):
            continue
        if not re.search(r".+_S\d{2}_.+_DESIGN\.md$", p.name):
            add("error", NAMING, "%s：子文档命名应为 <feature>_S{NN}_<名称>_DESIGN.md" % p.name)


def check_chapters(subs, required, triggered, add, ignores):
    for p in subs:
        heads = doc_headings(read(p))
        ign_req = _ignored(ignores, p, REQUIRED)
        if not heads:
            if not ign_req:
                add("error", REQUIRED, "%s：未解析到任何章节标题" % p.name)
            continue
        if not ign_req:
            for num, title in required:
                if num in ("4a", "4b"):
                    continue
                if not has_chapter(heads, num, title):
                    add("error", REQUIRED, "%s：缺必含章「%s %s」" % (p.name, num, title))
            if not any(has_chapter(heads, n, t) for n, t in [("4a", "接口设计"), ("4b", "数据模型")]):
                add("error", REQUIRED, "%s：接口设计(4a) 与 数据模型(4b) 至少存在一个" % p.name)
        lines = read(p)
        fstates = fence_states(lines)
        body = INLINE_CODE_RE.sub("", "\n".join(l for i, l in enumerate(lines) if not fstates[i]))
        if _ignored(ignores, p, TRIGGERED):
            continue
        for num, title, words in triggered:
            if not words or has_chapter(heads, num, title):
                continue
            hit = [w for w in words if w in body]
            if hit:
                add("warning", TRIGGERED,
                    "%s：命中触发词 %s 但未追加「%s %s」" % (p.name, "/".join(hit[:3]), num, title))


def extract_signatures(lines):
    """父文档「接口契约索引」表第一列的接口名（含反引号包裹）。"""
    out, in_idx, in_tbl = set(), False, False
    for line in lines:
        if HEAD_RE.match(line):
            text = HEAD_RE.match(line).group(2)
            in_idx = "接口契约索引" in text or "契约索引" in text
            in_tbl = False
            continue
        if not in_idx:
            continue
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            if not in_tbl:
                in_tbl = True
                continue
            # 只取「接口名」列的首个标识符——从签名整串里抓会把返回类型 / 参数类型
            # （JobState、str）误当成接口名，制造一批假孤儿
            first = cells[0].strip("`").strip()
            m = re.match(r"([A-Za-z_][A-Za-z0-9_.]*)", first)
            if m:
                out.add(m.group(1))
        elif in_tbl and not line.strip():
            in_tbl = False
    return out


def _iface_section(p):
    """子文档「接口设计」章子树（跳过代码围栏），供声明/引用比对复用。
    按章级标题进入（只认「接口设计」章，`## 8. 接口测试方案` 不算）、遇到同级
    或更高级标题退出；子节（`### 4a.2`）仍在子树内。旧版每逢任何标题就重算
    `"接口" in title`，两类误判都会出现。"""
    lines = read(p)
    fstates = fence_states(lines)
    in_iface, seg = False, []
    for idx, line in enumerate(lines):
        if fstates[idx]:
            continue
        hm = HEAD_RE.match(line)
        if hm:
            if len(hm.group(1)) <= 2:
                in_iface = "接口设计" in hm.group(2)
            continue
        if in_iface:
            seg.append(line)
    return "\n".join(seg)


def check_xref(parent, subs, add, skipped, ignores):
    if parent is None:
        skipped.append((XREF, "父文档未找到（目录内无 DESIGN.md 或 <feature>_DESIGN.md）"))
        return
    declared = extract_signatures(read(parent))
    if not declared:
        skipped.append((XREF, "父文档缺「接口契约索引」小节，无比对锚点"))
        return
    referenced = {}
    for p in subs:
        body = "\n".join(read(p))
        for name in declared:
            if name in body:
                referenced.setdefault(name, []).append(p.name)
    if not _ignored(ignores, parent, XREF):
        for name in sorted(declared - set(referenced)):
            add("warning", XREF, "孤儿接口：父文档声明 %s 但无子文档引用" % name)
    call_re = re.compile(r"([A-Za-z_][A-Za-z0-9_]{3,})\s*\(")
    builtin = {"return", "print", "super", "init", "range", "len", "str", "int", "float",
               "list", "dict", "set", "open", "format", "append", "extend", "main", "run",
               "if", "for", "while", "catch", "except", "require", "import", "class"}
    # 索引里可能写成点号全名（`OrderService.getOrder`），子文档常只写末段方法名 `getOrder()`
    declared_short = {n.rsplit(".", 1)[-1] for n in declared}
    for p in subs:
        if _ignored(ignores, p, XREF):
            continue
        # 只在「接口设计」章标题子树内扫调用式。旧版摊平行内代码后**全文**扫，
        # 正文叙述里的 sorted(rows) / dict() 一律被误判成幽灵接口（假阳性诱发
        # 作者改写正常描述绕检查）。接口章才是"定义/引用对外接口"的位置。
        # 代码围栏内是示例代码（TypeScript / Python 片段），不是文档声明的引用，跳过。
        body_txt = _iface_section(p)
        for name in set(call_re.findall(body_txt)):
            if name in declared or name in declared_short or name.lower() in builtin:
                continue
            # 只有**别的子文档在自己的接口设计章里以成对反引号声明了**该接口才豁免
            # （各子文档共用的内部协作函数）；仅"另一子文档正文里出现过该词"不算——
            # 那样两份子文档互相调用同一个幽灵接口就能彼此压制、全部放行。
            # 正则要求完整的行内代码片段（`...name(...)...`），否则同一行前段有别的
            # 反引号时会把行尾的调用也吞进豁免区。
            declared_elsewhere = any(
                re.search(r"`[^`\n]*\b%s\s*\([^`\n]*`" % re.escape(name), _iface_section(q))
                for q in subs if q != p)
            if declared_elsewhere:
                continue
            add("error", XREF, "%s：接口设计章引用 %s(...) 但父文档接口契约索引无此条目（幽灵接口）" % (p.name, name))


def mermaid_blocks(lines):
    """返回 [(所属标题, 块内容)]。块必须带出处——一览图 / 时序图 / 依赖 DAG 混判会造假环。"""
    out, buf, inside, head = [], [], False, ""
    for line in lines:
        m = FENCE_RE.match(line)
        if m and not inside and "mermaid" in line.lower():
            inside, buf = True, []
            continue
        if inside:
            if m:
                out.append((head, "\n".join(buf)))
                inside = False
            else:
                buf.append(line)
            continue
        h = HEAD_RE.match(line)
        if h:
            head = h.group(2)
    return out


DEP_HEAD_RE = re.compile(r"依赖|DAG|节点图", re.I)
OVERVIEW_HEAD_RE = re.compile(r"关键环节一览图|一览图")


def overview_blocks(parent):
    """父文档「关键环节一览图」标题下的 mermaid 块。只看父文档、只看该标题——
    此前图块集混取父+子的全部 mermaid，子文档塞一个 sequenceDiagram 就能顶掉
    「父文档一览图无 mermaid」的 error（error 级检查被旁通）。"""
    if parent is None:
        return []
    return [b for h, b in mermaid_blocks(read(parent)) if OVERVIEW_HEAD_RE.search(h)]


def parse_edges(blocks):
    """从图块解析 S-NN 有向边；跳过虚线边（`-.->` = 软关联，不是依赖）。
    支持多源 / 多目标（`S01 & S02 --> S03`、`S01 --> S02 & S03`）与带标签边
    （`S01 -->|标签| S02`）——只取每段首个 S-NN 会漏判环。"""
    edges = {}
    for b in blocks:
        for line in b.splitlines():
            if "-->" not in line or DASHED_EDGE_RE.search(line):
                continue
            segs = []
            for frag in line.split("-->"):
                ids = ["S%02d" % int(m) for m in re.findall(r"\bS[-_]?(\d{1,2})\b", frag)]
                segs.append(ids)
            for left, right in zip(segs, segs[1:]):
                for a in left:
                    for c in right:
                        edges.setdefault(a, set()).add(c)
    return edges


def check_graph(parent, subs, add, skipped, ignores):
    files = {re.match(r"^.*?_?(S\d{2})_", p.name).group(1) for p in subs
             if re.match(r"^.*?_?(S\d{2})_", p.name)}
    ov_blocks = overview_blocks(parent)
    ign_map = _ignored(ignores, parent, MAP)
    if not parent or not any("关键环节一览图" in t for _, _, t in doc_headings(read(parent))):
        skipped.append((MAP, "父文档缺「关键环节一览图」章"))
    elif not ov_blocks:
        if not ign_map:
            add("error", MAP, "父文档一览图无 mermaid 代码块")
    else:
        nodes = set()
        for b in ov_blocks:
            nodes |= {"S%02d" % int(n) for n in re.findall(r"\bS[-_]?(\d{1,2})\b", b)}
        for n in sorted(nodes - files):
            if not ign_map:
                add("error", MAP, "一览图节点 %s 无对应子文档" % n)
        for n in sorted(files - nodes):
            if not ign_map:
                add("warning", MAP, "子文档 %s 未出现在一览图" % n)
    all_blocks = [(h, b) for p in ([parent] if parent else []) + subs
                  for h, b in mermaid_blocks(read(p))]
    dep_blocks = [b for h, b in all_blocks if DEP_HEAD_RE.search(h)]
    if not dep_blocks:
        # 回退：文档没有独立依赖图块时，一览图的实线边是唯一落盘的 S-NN 关系，
        # 必须参与成环判定——否则"环画在一览图里"恒记 N/A 返回 0（门禁假绿）。
        # 独立图块优先是为防运行时流程图的边造假环，一览图实线边不受此限。
        dep_blocks = ov_blocks
    edges = parse_edges(dep_blocks)
    if not edges:
        skipped.append((CYCLE, "未解析到 S-NN 之间的依赖边（DAG 可能只存在于对话里）"))
        return
    if _ignored(ignores, parent, CYCLE):
        return
    state = {}

    def walk(node):
        state[node] = 1
        for nxt in edges.get(node, ()):
            if state.get(nxt) == 1:
                return "%s → %s" % (node, nxt)
            if state.get(nxt) is None or state.get(nxt) == 0:
                found = walk(nxt)
                if found:
                    return found
        state[node] = 2
        return None

    for n in list(edges):
        if state.get(n, 0) == 0:
            loop = walk(n)
            if loop:
                add("error", CYCLE, "依赖 DAG 成环：%s" % loop)
                break


def check_links(docs, add, ignores):
    for p in docs:
        if _ignored(ignores, p, LINK):
            continue
        lines = read(p)
        fstates = fence_states(lines)
        for i, line in enumerate(lines, 1):
            if fstates[i - 1]:
                continue
            stripped = INLINE_CODE_RE.sub("", line)
            for angle, plain in LINK_RE.findall(stripped):
                target = (angle or plain).strip()
                if re.match(r"^(https?:|#|mailto:|/)", target) or "{" in target or "}" in target:
                    continue
                rel = target.split("#")[0].strip()
                if not rel:
                    continue
                rel = unquote(rel)
                if not (p.parent / rel).exists():
                    add("error", LINK, "%s 第 %d 行链接目标不存在：%s" % (p.name, i, target))


def collect_ignores(docs):
    """`<!-- designgate:ignore-file 检查名 -->`（写 `all` 表示全部）——与 mdgate 同风格的
    误报出口：确有理由不适用时标注，而不是删文档内容或整体关门禁。"""
    out = {}
    for p in docs:
        try:
            hits = set(IGNORE_FILE_RE.findall("\n".join(read(p))))
        except OSError:
            continue
        if hits:
            out[str(p)] = hits
    return out


def _ignored(ignores, p, check):
    if p is None:
        return False
    s = ignores.get(str(p), set())
    return check in s or "all" in s or "全部" in s


def main(argv=None):
    ap = argparse.ArgumentParser(description="设计文档机械门禁（T0 层）")
    ap.add_argument("paths", nargs="*", help="设计文档或目录")
    ap.add_argument("--baseline", help="SUB_TEMPLATE.md 路径（默认按 skill 目录同级查找）")
    ap.add_argument("--strict", action="store_true", help="warning 也算不通过")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    docs, err = collect(args.paths)
    if err or not docs:
        print("门禁未执行：%s" % (err or "无可校验目标"), file=sys.stderr)
        return 2
    md = [p for p in docs if p.suffix == ".md"]
    if not md:
        print("门禁未执行：目标内无 Markdown 文档", file=sys.stderr)
        return 2

    here = Path(__file__).resolve().parent
    cand = [Path(args.baseline)] if args.baseline else [here / ".." / ".." / "design-craft" / "SUB_TEMPLATE.md"]
    baseline = next((c for c in cand if c.is_file()), None)
    if baseline is None:
        print("门禁未执行：基线不可得（%s）——请传 --baseline；**未执行不等于通过**"
              % (args.baseline or cand[0]), file=sys.stderr)
        return 2

    required, triggered = parse_baseline(baseline)
    if not required:
        print("门禁未执行：基线未解析到 ★ 必含章节（文件形状不符）", file=sys.stderr)
        return 2

    subs = [p for p in md if p.name not in NON_SUBDOC
            and (re.search(r"_S\d{2}_.+_DESIGN\.md$", p.name) or re.match(r"^S\d{2}_", p.name))]
    numbered = bool(subs) or any(re.search(r"_S\d|(^|/)S\d", p.name) for p in md)
    parent = next((p for p in md if p.name == "DESIGN.md"), None)
    if parent is None:
        # 父文档也可能按 <feature>_DESIGN.md 命名；取非编号形、非规范子文档形的第一个
        parent = next((p for p in md if DESIGN_SUFFIX_RE.match(p.name) and p not in subs
                       and not re.search(r"_S\d{2}_", p.name) and not re.match(r"^S\d{2}_", p.name)), None)
    if not numbered:
        # 无任何 S\d 形文件时，把带编号缺失的 *_DESIGN.md 也拉进子文档判定，
        # 防止无编号命名整套静默降级为"单文档 N/A"（假绿）。
        subs = [p for p in md if DESIGN_SUFFIX_RE.match(p.name) and p != parent
                and p.name not in NON_SUBDOC]
    findings, skipped = [], []
    ignores = collect_ignores(md)
    add = lambda level, check, msg: findings.append({"file": "", "level": level, "check": check, "msg": msg})

    check_naming(md, parent, add, ignores)
    check_links(md, add, ignores)
    if subs:
        check_chapters(subs, required, triggered, add, ignores)
        check_xref(parent, subs, add, skipped, ignores)
        check_graph(parent, subs, add, skipped, ignores)
    else:
        for name in (REQUIRED, TRIGGERED, XREF, MAP, CYCLE):
            skipped.append((name, "单文档场景：不适用"))

    errors = [f for f in findings if f["level"] == "error"]
    warns = [f for f in findings if f["level"] == "warning"]
    if args.json:
        print(json.dumps({"files": len(md), "baseline": str(baseline), "errors": errors,
                          "warnings": warns, "skipped": [{"check": c, "reason": r} for c, r in skipped]},
                         ensure_ascii=False, indent=2))
    else:
        for f in errors:
            print("  ❌ %s [%s]" % (f["msg"], f["check"]))
        for f in warns:
            print("  ⚠️ %s [%s]" % (f["msg"], f["check"]))
        for c, r in skipped:
            print("  N/A %s（%s）" % (c, r))
        # 摘要行与实际退出码一致：--strict 下 warning 拦截时不得仍打印"通过"
        if errors:
            verdict = "不通过"
        elif args.strict and warns:
            verdict = "不通过（--strict：warning 拦截）"
        else:
            verdict = "通过"
        print("设计文档门禁：%d 个文件 → %s（error %d / warning %d / 不适用 %d）"
              % (len(md), verdict, len(errors), len(warns), len(skipped)))
    return 1 if errors or (args.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
