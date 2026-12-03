#!/usr/bin/env python3
"""跨篇去重校验：按 5-gram 有效字符重合度检测 module-teach 产物的跨篇重复。

用法：
    python3 scripts/dedup_check.py .teach/{module-slug} [--threshold 0.10] [--verbose]

> **只对教学产物目录跑，不要对 skill 自身目录跑**：`SKILL.md` / `reference.md` /
> `review-dimensions.md` 之间刻意共享规则文本与模板（单一事实源要重复引用），
> 跑出来必然超标；那是规范文件的特点，不是重复缺陷。

退出码：
    0  全部篇对低于阈值
    1  存在超过阈值的篇对
    2  目录不存在或不足两篇可比

判定口径（与 reference.md §10.1 一致）：
    1. 去掉 YAML frontmatter
    2. 去掉 Markdown 链接语法，保留链接文字
    3. 去掉行内代码
    4. 去掉 Markdown 标记字符与所有空白
    5. 取连续 5 个有效字符的片段集合，计算重合比例
"""
from __future__ import annotations

import argparse
import itertools
import re
import sys
from pathlib import Path

NGRAM = 5


def effective_text(raw: str) -> str:
    # 去掉围栏代码块：代码片段重复（如两篇引用同一段源码）不算"教学文字重复"
    t = re.sub(r"^[ \t]*(`{3,4}).*?^[ \t]*\1[^\n]*$", "", raw, flags=re.S | re.M)
    t = re.sub(r"^---.*?---", "", t, flags=re.S)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"`[^`]*`", "", t)
    t = re.sub(r"[#|>*\-\s]", "", t)
    return t


def shingles(text: str, n: int = NGRAM) -> set[str]:
    if len(text) < n:
        return {text} if text else set()
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def literal_lines(raw: str) -> set[str]:
    """逐字重复率的辅助口径：整行去空白后完全相同。"""
    return {
        line.strip()
        for line in raw.splitlines()
        if len(line.strip()) >= 20 and not line.strip().startswith("|")
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="module-teach 跨篇去重校验")
    ap.add_argument("target", help="讲解档案目录，如 .teach/order")
    ap.add_argument("--threshold", type=float, default=0.10, help="语义重合阈值，默认 0.10")
    ap.add_argument("--verbose", action="store_true", help="打印每一对的逐字重复率")
    args = ap.parse_args()

    root = Path(args.target)
    if not root.is_dir():
        print(f"目录不存在：{root}", file=sys.stderr)
        return 2

    files = sorted(p for p in root.glob("*.md") if p.name != "README.md")
    if len(files) < 2:
        print(f"可比的篇不足 2 个（找到 {len(files)} 个），跳过校验", file=sys.stderr)
        return 2

    grams: dict[str, set[str]] = {}
    lines: dict[str, set[str]] = {}
    for p in files:
        raw = p.read_text(encoding="utf-8")
        grams[p.name] = shingles(effective_text(raw))
        lines[p.name] = literal_lines(raw)

    rows = []
    over = []
    for a, b in itertools.combinations(grams, 2):
        inter = len(grams[a] & grams[b])
        base = max(min(len(grams[a]), len(grams[b])), 1)
        ratio = inter / base
        lit = len(lines[a] & lines[b])
        rows.append((ratio, a, b, lit))
        if ratio >= args.threshold:
            over.append((ratio, a, b))

    print(f"篇数：{len(files)}｜阈值：{args.threshold:.0%}｜ngram：{NGRAM}")
    print("-" * 68)
    for ratio, a, b, lit in sorted(rows, reverse=True):
        flag = "  <== 超阈值" if ratio >= args.threshold else ""
        extra = f"｜逐字同 {lit} 行" if args.verbose and lit else ""
        print(f"{a:22s} x {b:22s} {ratio:6.1%}{extra}{flag}")

    print("-" * 68)
    if over:
        print(f"未通过：{len(over)} 对超过 {args.threshold:.0%}，按 reference.md §10.3 处置")
        for ratio, a, b in sorted(over, reverse=True):
            print(f"  - {a} x {b}: {ratio:.1%}")
        return 1
    print("通过：全部篇对低于阈值")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())