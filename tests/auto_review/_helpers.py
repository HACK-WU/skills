# -*- coding: utf-8 -*-
"""mdgate 测试的断言助手（纯函数，无需夹具）。

放独立模块而不是塞进 conftest：测试文件用 `from ._helpers import ...` 显式引入。

只按**对外契约**解析输出行结构：
    error   → `  ❌ {path}: {msg} [{check}]`
    warning → `  ⚠️ {path}: {msg} [{check}]`
    info    → `  ℹ️ {path}: [{check}] {msg}`   （注意 info 的检查名在前）
"""
import json
import re

LEVEL_ICON = (("ℹ", "info"), ("⚠", "warning"), ("❌", "error"))

_TAIL_CHECK = re.compile(r"^(?P<msg>.*?)\s+\[(?P<check>[^\[\]]+)\]$")
_INFO_HEAD = re.compile(r"^\[(?P<check>[^\[\]]+)\]\s*(?P<msg>.*)$")
_FILES = re.compile(r"(\d+) 个文件")
_VERDICT = re.compile(r"T0 机械门禁：\d+ 个文件 → (通过|不通过)")


def parse_text(stdout):
    """把文本模式输出解析成 [{level, path, msg, check}]；非 findings 行（结论行等）忽略。"""
    out = []
    for raw in stdout.splitlines():
        line = raw.replace("\ufe0f", "").strip()  # 去掉 emoji 变体选择符，图标按基字符匹配
        for icon, level in LEVEL_ICON:
            if not line.startswith(icon):
                continue
            body = line[len(icon):].strip()
            path, sep, rest = body.partition(": ")
            if not sep:
                break
            if level == "info":
                m = _INFO_HEAD.match(rest)
            else:
                m = _TAIL_CHECK.match(rest)
            if m:
                out.append({"level": level, "path": path,
                            "msg": m.group("msg"), "check": m.group("check")})
            break
    return out


def payload(proc):
    """解析 --json 输出；无 JSON（用法错误走 stderr）时返回 None。"""
    text = proc.stdout.strip()
    return json.loads(text) if text else None


def checks(items, level):
    """某 level 命中的检查项名称集合。"""
    return {i["check"] for i in items if i["level"] == level}


def names(data, key):
    """--json 里某清单的检查项名称集合（key 取 errors / warnings / unverified）。"""
    return {e.get("check") for e in (data or {}).get(key, [])}


def files_count(stdout):
    """结论行里的文件数；没有结论行返回 None。"""
    m = _FILES.search(stdout)
    return int(m.group(1)) if m else None


def verdict(stdout):
    """结论行的判定词（通过 / 不通过）；无结论行返回 None。"""
    m = _VERDICT.search(stdout)
    return m.group(1) if m else None


def assert_findings(items, level, check, proc=None):
    """断言某 level 下命中了某检查项（失败时把原始输出带出来便于排查）。"""
    assert check in checks(items, level), \
        f"未找到 {level}/{check}，实际={sorted((i['level'], i['check']) for i in items)}\n" \
        f"{getattr(proc, 'stdout', '')}{getattr(proc, 'stderr', '')}"


def assert_no_finding(items, check):
    """断言任何 level 都没命中某检查项（防误报类回归）。"""
    hit = [i for i in items if i["check"] == check]
    assert not hit, f"不应报出 {check}：{hit}"
