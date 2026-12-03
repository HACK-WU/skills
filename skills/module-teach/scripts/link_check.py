#!/usr/bin/env python3
"""校验 module-teach 产物中的相对链接与锚点是否可达。

用法：python3 scripts/link_check.py .teach/{module-slug}
退出码：0 全部可达；1 存在死链。
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def slugify(text: str) -> str:
    """GitHub 风格锚点：小写、去标点与斜杠、空格转连字符、保留中文。"""
    text = re.sub(r"`", "", text).strip()
    text = re.sub(r"[：:，,。.！!？?、；;（）()\[\]【】\"'“”‘’/\\|]", "", text)
    text = text.replace(" ", "-")
    text = unicodedata.normalize("NFKC", text)
    return text.lower().strip("-")


def anchors_of(path: Path) -> set[str]:
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        m = HEADING.match(line)
        if m:
            out.add(slugify(m.group(2)))
    return out


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    files = list(root.glob("*.md")) + list(root.glob("_work/*.md"))
    if not files:
        print(f"无 md 文件：{root}", file=sys.stderr)
        return 2

    cache: dict[Path, set[str]] = {}
    bad = []
    checked = 0

    for f in files:
        # 跳过代码块内的内容：模板 / 示例里的链接是示意，不是真链接
        # 用 Markdown 的围栏规则：记录开启时的反引号个数，只有 >= 该数才闭合，
        # 这样 ```` 内嵌 ``` 不会被误判为闭合（否则内层示例链接会被当成真链接）
        fence_len = 0
        for lineno, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            m = re.match(r"^(`{3,})\s*[^`]*$", stripped)
            if m:
                n = len(m.group(1))
                if fence_len == 0:
                    fence_len = n            # 开围栏
                elif n >= fence_len:
                    fence_len = 0            # 闭围栏
                continue
            if fence_len:
                continue
            # 跳过行内代码里的示意链接（`[x](./x.md#yyy)` 这类是写法示范，不是真链接）
            scan_line = re.sub(r"`[^`]*`", "", line)
            for _, target in LINK.findall(scan_line):
                if target.startswith(("http://", "https://", "file://", "mailto:")):
                    continue
                checked += 1
                path_part, _, anchor = target.partition("#")
                tgt = (f.parent / path_part).resolve() if path_part else f.resolve()
                if path_part and not tgt.exists():
                    bad.append((f, lineno, target, "文件不存在"))
                    continue
                if anchor:
                    if tgt not in cache:
                        cache[tgt] = anchors_of(tgt)
                    if anchor not in cache[tgt]:
                        bad.append((f, lineno, target, "锚点不存在"))
                        bad[-1] = (f, lineno, target, f"锚点不存在；该文件现有锚点样例: "
                                   f"{sorted(cache[tgt])[:3]}")

    print(f"检查 {len(files)} 个文件、{checked} 条内部链接")
    if bad:
        print(f"死链 {len(bad)} 条：")
        for f, lineno, target, why in bad:
            print(f"  {f.name}:{lineno}  {target}  -> {why}")
        return 1
    print("通过：全部可达")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())