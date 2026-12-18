#!/usr/bin/env python3
"""pmcheck.py — product-manager 报告机械门禁（出报告前硬检查 C1~C7 的机械列）。

用法:
    python3 scripts/pmcheck.py <报告.md> [--mode M1|M2|M3|M4] [--expect <产品预期.md>]

退出码: 0 = 通过（可有 warning）；1 = 有 error（报告不合格，当场修并重跑）。
判定口径与 SKILL.md「出报告前硬检查」表一致；本脚本只判机械项，
语义项（C8~C10：证据名实相符、Kano 未硬猜、两列不互抄）仍归人工/审查。
"""
from __future__ import annotations

import argparse
import re
import sys

OK, WARN, ERR = "PASS", "WARN", "FAIL"

FENCE = re.compile(r"^(\s{0,3})(`{3,}|~{3,})")


def fence_scan(lines: list[str]) -> list[bool]:
    """逐行标记是否在围栏外（True=正文）。围栏按 CommonMark 长度匹配闭合；
    未闭合的围栏视为不是围栏（回补为正文），避免静默吞掉后文。"""
    outside = [True] * len(lines)
    stack: list[str] = []  # 当前生效围栏的标记串
    fence_spans: list[tuple[int, int, str]] = []  # (start, end_or_-1, marker)
    for i, line in enumerate(lines):
        m = FENCE.match(line)
        if m:
            marker = m.group(2)
            if not stack:
                fence_spans.append((i, -1, marker))
                stack.append(marker)
            else:
                top = stack[-1]
                # 闭合需同字符且长度 ≥ 开栏
                if marker[0] == top[0] and len(marker) >= len(top):
                    fence_spans[-1] = (fence_spans[-1][0], i, top)
                    stack.pop()
                # 嵌套场景：栈非空时短围栏是内容不是闭栏
                elif len(marker) < len(top):
                    pass
                else:  # 不同字符且 ≥ 顶栏长 → 新层
                    fence_spans.append((i, -1, marker))
                    stack.append(marker)
    open_starts = {s for s, e, _ in fence_spans if e == -1}
    for s, e, _ in fence_spans:
        if e == -1:  # 未闭合 → 不当围栏处理
            continue
        for i in range(s, e + 1):
            outside[i] = False
    return outside


def parse_doc(text: str):
    lines = text.splitlines()
    outside = fence_scan(lines)
    body_lines = [l if o else "" for l, o in zip(lines, outside)]
    # 按围栏外标题切节
    sections: dict[str, list[str]] = {}
    order: list[str] = []
    cur = "_preamble"
    sections[cur] = []
    order.append(cur)
    for l, o in zip(lines, outside):
        m = re.match(r"^(#{1,4})\s+(.*)$", l)
        if m and o and len(m.group(1)) <= 3:
            cur = m.group(2).strip()
            if cur not in sections:
                sections[cur] = []
                order.append(cur)
        elif o:
            sections[cur].append(l)
    sec_map = {k: "\n".join(v) for k, v in sections.items()}
    return lines, outside, sec_map


def find_sections(sec_map: dict[str, str], pattern: str) -> list[tuple[str, str]]:
    return [(t, b) for t, b in sec_map.items() if re.search(pattern, t)]


def has_content(body: str) -> bool:
    return bool(re.sub(r"^\s*(\|[\s:|-]+\||-{3,}|#+.*)$", "", body).strip())


def detect_mode(text: str, forced: str | None) -> str:
    if forced:
        return forced.upper()
    lines, outside, sec_map = parse_doc(text)
    flat = "\n".join(l for l, o in zip(lines, outside) if o)
    m = re.search(r"^mode:\s*(M[1-4])\s*$", flat, re.M)
    if m:
        return m.group(1)
    titles = " ".join(sec_map.keys())
    if "预期对齐" in titles or "负向需求" in titles or "复用与抽象" in titles:
        return "M1"
    return "AUTO"


def check_report(path: str, mode: str) -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []
    text = open(path, encoding="utf-8").read()
    lines, outside, sec_map = parse_doc(text)
    plain = "\n".join(l if o else "" for l, o in zip(lines, outside))
    head_outside = "\n".join(l for l, o in zip(lines[:40], outside[:40]) if o)

    # C3 证据声明
    if "证据声明" in head_outside:
        rows.append(("C3", "证据声明（等级+取证方式+降级说明）", OK))
    else:
        rows.append(("C3", "证据声明", ERR, "报告前 40 行（围栏外）未出现「证据声明」（R8）"))

    # C1 摘要区无 🔴 + has_fc
    summaries = find_sections(sec_map, r"执行摘要")
    has_fc_line = False
    if not summaries:
        rows.append(("C1", "执行摘要区无 🔴", WARN, "未找到「执行摘要」节（轻量档并入他处时人工核对）"))
    else:
        summary = summaries[0][1]
        if "🔴" in summary:
            rows.append(("C1", "执行摘要区无 🔴", ERR, "🔴 出现在结论区，移到 §5 并配验证方法（R1）"))
        else:
            rows.append(("C1", "执行摘要区无 🔴", OK))
        has_fc_line = bool(re.search(r"可行性\s*/\s*复杂度", summary))

    # C4 §4.1 或摘要压缩行
    sec41_list = find_sections(sec_map, r"4\.1.*可行性|可行性与复杂度")
    sec41 = sec41_list[0][1] if sec41_list else None
    if sec41 is not None or has_fc_line:
        src = "§4.1 存在" if sec41 is not None else "摘要含压缩行"
        rows.append(("C4", "§4.1 存在（或摘要压缩行）", OK, src))
    else:
        rows.append(("C4", "§4.1 存在（或摘要压缩行）", ERR, "既无 §4.1 也无摘要「可行性 / 复杂度」行——结论不完整（R15）"))

    if sec41 is not None:
        need = ["可行性", "复杂度", "主导"]
        miss = [n for n in need if n not in sec41]
        if miss:
            rows.append(("C7", "§4.1 表头含 可行性/复杂度/主导维度", WARN, "缺列名：" + "、".join(miss)))
        else:
            rows.append(("C7", "§4.1 表头含 可行性/复杂度/主导维度", OK))
        blocked = [l for l in sec41.splitlines() if "⛔" in l]
        bad = [l for l in blocked if "解除" not in l and "决策" not in l]
        if blocked and bad:
            rows.append(("C7b", "⛔ 项均给解除路径/决策人", WARN, f"{len(bad)} 行 ⛔ 行内未见「解除/决策」（R15，上下文已给则忽略）"))
        elif blocked:
            rows.append(("C7b", "⛔ 项均给解除路径/决策人", OK))
        if "待定" in sec41:
            s5 = find_sections(sec_map, r"待确认")
            if not s5 or "待定" not in s5[0][1]:
                rows.append(("C7c", "待定项已同步 §5", WARN, "§4.1 有 `待定`，确认 §5 有对应条目（R15）"))
            else:
                rows.append(("C7c", "待定项已同步 §5", OK))

    # C2 记忆命中留痕
    scopes = find_sections(sec_map, r"现状与范围")
    if not scopes:
        rows.append(("C2", "§2 记忆命中留痕", WARN, "未找到「现状与范围」节（轻量档并入摘要时人工核对）"))
    else:
        scope = scopes[0][1]
        m = re.search(r"记忆命中[:：]?\s*(.*)", scope)
        if not m:
            rows.append(("C2", "§2 记忆命中留痕", ERR, "§2 无「记忆命中」行——视为未查（R7）"))
        else:
            line = m.group(1)
            if "不可用" in line:
                ok = bool(re.search(r"[（(].+?[）)]", line))
                rows.append(("C2", "§2 记忆命中留痕", OK if ok else ERR, "" if ok else "「不可用」未注原因（R7）"))
            elif "未命中" in line:
                ok = "关键词" in line
                rows.append(("C2", "§2 记忆命中留痕", OK if ok else ERR, "" if ok else "「未命中」未带检索关键词，无法与没查区分（R7）"))
            elif re.search(r"\d+\s*条\s*[（(].*关键词", line) or re.search(r"\d+\s*条\s*[（(].*[）)]", line):
                rows.append(("C2", "§2 记忆命中留痕", OK))
            elif re.search(r"\d+\s*条", line):
                rows.append(("C2", "§2 记忆命中留痕", WARN, "N 条未带关键词括号，核对格式（R7）"))
            else:
                rows.append(("C2", "§2 记忆命中留痕", WARN, f"留痕格式存疑：{line[:40]}"))

    # C5a M1 §0 预期对齐
    zeros = find_sections(sec_map, r"预期对齐")
    if mode in ("M1", "AUTO"):
        looks_like_m1 = mode == "M1" or re.search(r"REQ-\d", plain)
        if not zeros:
            if looks_like_m1:
                rows.append(("C5a", "M1 §0 预期对齐", ERR, "M1 形态报告缺 §0（R16）"))
            elif mode == "AUTO":
                rows.append(("C5a", "M1 §0 预期对齐", WARN, "未标注 mode 且无 §0——M1 报告必补；确为 M2/M4 请加 --mode"))
        else:
            zero = zeros[0][1]
            if "已跳过" in zero:
                seg = zero[zero.index("已跳过"):]
                ok = bool(re.search(r"已跳过\s*[（(][^）)]{2,}[）)]", seg))
                rows.append(("C5a", "M1 §0 预期对齐", OK if ok else ERR,
                             "" if ok else "「已跳过」未注明原因——跳过仅限两种情形且必留原因（R16）"))
            elif re.search(r"✅|⚠️", zero):
                rows.append(("C5a", "M1 §0 预期对齐", OK))
            else:
                rows.append(("C5a", "M1 §0 预期对齐", WARN, "确认状态未标 ✅/⚠️/⏭（R16）"))

    # C6a 影响面（有实质行，不只是表头）
    impacts = find_sections(sec_map, r"3\.0\s*影响面|^影响面")
    if mode in ("M1", "M2", "M3", "AUTO") and not impacts:
        rows.append(("C6a", "§3.0 影响面", ERR if mode != "AUTO" else WARN, "缺影响评估表（R11）；纯核验可写 `-` 并说明"))
    elif impacts:
        body = impacts[0][1]
        data_rows = [l for l in body.splitlines() if re.match(r"^\s*\|", l) and not re.match(r"^\s*\|[\s:|-]*\|?\s*$", l) and "受影响功能" not in l]
        if data_rows or re.search(r"^\s*[-`]\s*$|`-`|不适用", body, re.M):
            rows.append(("C6a", "§3.0 影响面", OK))
        else:
            rows.append(("C6a", "§3.0 影响面", WARN, "节存在但无数据行，确认不是留空（R11）"))

    # C1b/C1c 结论区 🔴 扫描（排除 §5 待确认与报告头证据声明行）
    if "🔴" in plain:
        s5 = find_sections(sec_map, r"待确认")
        if not s5:
            rows.append(("C1b", "🔴 有 §5 待确认承接", ERR, "正文出现 🔴 但无「待确认清单」节（R1）"))
        else:
            rows.append(("C1b", "🔴 有 §5 待确认承接", OK))
        concl_pat = r"发现清单|需求清单|^3\.1|优先级"
        polluted = [t for t, b in sec_map.items() if re.search(concl_pat, t) and "🔴" in b and "待确认" not in t]
        if polluted:
            rows.append(("C1c", "发现/优先级区无 🔴", WARN, f"🔴 出现在 {'、'.join(polluted[:3])}，确认是否为「需拍板」合法用法（R1）"))
        else:
            rows.append(("C1c", "发现/优先级区无 🔴", OK))

    # C6b 界面结论 → §3.4 直观视图
    views = find_sections(sec_map, r"直观视图")
    ui_conclusion = re.search(r"U-\d|界面类|改版|重设计", plain)
    if ui_conclusion and not views:
        rows.append(("C6b", "界面结论有 §3.4 直观视图", WARN, "疑似界面类结论但无直观视图节（R13）"))
    elif views:
        body = views[0][1]
        if not has_content(body):
            rows.append(("C6b", "§3.4 直观视图", WARN, "节存在但为空（R13）"))
        elif any(ch in body for ch in "┌└├│─") or "```" in body:
            rows.append(("C6b", "§3.4 直观视图", OK))
        elif ui_conclusion:
            rows.append(("C6b", "§3.4 直观视图", WARN, "有内容但未见 ASCII 图框线字符（R13，确认图已内嵌）"))
        else:
            rows.append(("C6b", "§3.4 直观视图", OK))

    return rows


def check_expect(path: str) -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []
    text = open(path, encoding="utf-8").read()
    lines, outside, _ = parse_doc(text)
    outside_text = "\n".join(l for l, o in zip(lines, outside) if o and l.strip())
    n = len([l for l in outside_text.splitlines() if l.strip()])
    if n <= 25:
        rows.append(("E1", f"预期 ≤25 非空行·不含图（实际 {n}）", OK))
    else:
        rows.append(("E1", f"预期 ≤25 非空行·不含图（实际 {n}）", ERR, "超量=已滑成报告精简版（R16）"))

    # E2 确认后内容越界——只锚定结构化形态，不裸匹配散文字
    forbidden = {
        "REQ 编号": r"REQ-\d",
        "优先级标记": r"(?<![\w-])P[0-3](?![\w-])",
        "Kano": r"Kano",
        "影响面表": r"受影响功能|影响类型\s*\|",
        "可行性档位结论": r"[✅⚠️🧪⛔]\s*(可实施|有条件|待验证|阻塞)|(可实施|有条件可实施|待验证|阻塞)\s*[|｜]",
        "复杂度四维结论": r"主导维度|复杂度\s*[|｜]\s*(低|中|高)",
    }
    hits = [name for name, pat in forbidden.items() if re.search(pat, text)]
    if hits:
        rows.append(("E2", "无确认后内容越界（REQ/优先级/Kano/影响表/档位结论）", ERR, "出现：" + "、".join(hits)))
    else:
        rows.append(("E2", "无确认后内容越界", OK))

    # 字段标记 = **名**（可带括注）+ 冒号；值域 = 到下一个字段标记前
    nxt_fld = r"\*{2}[^*|\n]{2,10}\*{2}(?:（[^）]*）)?\s*[:：]"
    for field, cid in (("我的取舍", "E3"), ("需你拍板", "E4")):
        m = re.search(r"\*\*%s\*\*(?:（[^）]*）|\([^)]*\))?\s*[:：]" % re.escape(field), text)
        if not m:
            rows.append((cid, f"「{field}」存在", ERR, "缺字段——无判断的预期等于没对齐（R16）"))
            continue
        rest = text[m.end():]
        nxt = re.search(nxt_fld, rest)
        seg = (rest[: nxt.start()] if nxt else rest).strip()
        seg = seg.strip("*—- \t\r\n")
        if seg:
            rows.append((cid, f"「{field}」非空", OK))
        else:
            rows.append((cid, f"「{field}」非空", ERR, "字段为空或紧接下一字段（R16）"))

    rows.append(("E5", "「我不确定的」", OK if "我不确定的" in text else WARN))

    has_fig = any(ch in text for ch in "┌└├│─▼") or re.search(r"```(mermaid|graph)", text)
    declared_skip = "未出图" in text
    if has_fig or declared_skip:
        rows.append(("E6", "图或省图声明", OK))
    else:
        rows.append(("E6", "图或省图声明", WARN, "既无图（含文字树框线/▼）也未写「本轮未出图（理由）」"))

    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", help="PM 报告 .md 文件")
    ap.add_argument("--mode", choices=["M1", "M2", "M3", "M4", "m1", "m2", "m3", "m4"])
    ap.add_argument("--expect", help="阶段 0 产品预期 .md（另跑闸门检查）")
    args = ap.parse_args()

    with open(args.report, encoding="utf-8") as f:
        mode = detect_mode(f.read(), args.mode)
    rows = check_report(args.report, mode)
    if args.expect:
        rows += check_expect(args.expect)

    errors = [r for r in rows if r[2] == ERR]
    warns = [r for r in rows if r[2] == WARN]
    icon = {OK: "✅", ERR: "❌", WARN: "⚠️ "}
    print(f"pmcheck: {args.report}  (mode={mode})")
    for row in rows:
        cid, check, status = row[0], row[1], row[2]
        detail = row[3] if len(row) > 3 else ""
        line = f"  {icon[status]} {cid:4s} {check}"
        if detail:
            line += f" — {detail}"
        print(line)
    print(f"\n结果：{len(errors)} error / {len(warns)} warning / {len(rows) - len(errors) - len(warns)} pass")
    if errors:
        print("→ error 项当场修并重跑；warning 项人工确认后放行（SKILL「出报告前硬检查」）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
