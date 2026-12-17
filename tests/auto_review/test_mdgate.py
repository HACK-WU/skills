# -*- coding: utf-8 -*-
"""skills/auto-review/scripts/mdgate.py 的单元测试。

按 tests/README.md 的约定只断言**对外契约**：CLI 退出码（0 / 1 / 2）、输出行结构、
检查项名称、CLI 参数语义，以及模块纯函数的返回值结构；不依赖内部实现细节。

分节编号 ① ~ ⑫ 对应真实审查中发现过的失效模式（防回归用例，非 happy path）。
运行：cd <repo root> && python3 -m pytest tests/auto_review -q
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import pathlib
import subprocess
import sys

import pytest

from ._helpers import (assert_findings, assert_no_finding, checks, files_count,
                       names, parse_text, payload, verdict)

# ---------------------------------------------------------------- 样本文本

# ① 外层四反引号，块内放三反引号代码块 + 列数不齐的表格 + 断链：全都不该被校验到
NESTED_OK = """
# 外层四反引号

````markdown
下面整段是示例，不参与机械校验：

```python
def f():
    return 1
```

| 列A | 列B |
|------|------|
| 1 | 2 | 3 |

断链也不该报：[gone](docs/missing.md)
````

外面这句正常。
"""

# ④ 折叠 / 裸 description 的写法（SKILL.md frontmatter 里禁止）
FOLDED_DESCS = {
    "literal-block": "description: |-",
    "literal-plain": "description: |",
    "folded-strip": "description: >-",
    "folded-indent": "description: |2-",
    "literal-keep": "description: |+",
    "bare": "description:",
}


def skill_md(desc_line, name="demo-skill"):
    return "---\nname: %s\n%s\n  折叠块里的正文\n---\n\n# 标题\n" % (name, desc_line)


def rule_md(fields, body="| A | B |\n|---|---|\n| 1 | 2 |\n"):
    lines = ["---"] + ["%s: %s" % (k, v) for k, v in fields.items()] + ["---", "", body]
    return "\n".join(lines)


def collector():
    """纯函数级用的 add 收集器：返回 (items, add)。"""
    items = []
    return items, (lambda level, check, msg: items.append({"level": level, "check": check,
                                                           "msg": msg}))


# ================================================================ ① 代码围栏

def test_nested_fence_in_four_backtick_block_is_silent(gate, sample):
    """① 四反引号块内嵌三反引号 + 块内表格/断链 → 不得报表格列数与围栏错误。"""
    path = sample("nested.md", NESTED_OK)
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert items == [], items
    assert verdict(proc.stdout) == "通过"


def test_truly_unclosed_fence_is_error(gate, sample):
    """② 真未闭合围栏必须报（曾有实现漏报）。"""
    path = sample("unclosed.md", "# T\n\n```python\nx = 1\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 1, proc.stdout
    assert_findings(items, "error", "围栏配对", proc)
    assert "第 3 行" in [i for i in items if i["check"] == "围栏配对"][0]["msg"]


def test_unclosed_tilde_fence_is_error(gate, sample):
    path = sample("tilde.md", "# T\n\n~~~bash\nls\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "围栏配对", proc)


def test_equal_length_nested_fence_is_warning_only(gate, sample):
    """等长嵌套围栏（外层被后续裸围栏提前断开）只告警，不判失败。"""
    path = sample("nest.md", "# T\n\n```python\na = 1\n```js\nb = 2\n```\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 0, proc.stdout
    assert_findings(items, "warning", "围栏嵌套", proc)
    assert_no_finding(items, "围栏配对")


def test_indented_fence_marker_is_not_a_fence(gate, sample):
    """缩进 4 空格的 ``` 是缩进代码，不该被当成开启的围栏。"""
    path = sample("indent-fence.md", "# T\n\n    ```\n    x = 1\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


# ================================================================ ② 表格

def test_column_count_mismatch_is_error(gate, sample):
    path = sample("cols.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 1
    assert_findings(items, "error", "表格列数", proc)
    assert "第 5 行" in [i for i in items if i["check"] == "表格列数"][0]["msg"]


def test_missing_delimiter_row_is_warning(gate, sample):
    path = sample("nodesc.md", "# T\n\n| A | B |\n| 1 | 2 |\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 0, proc.stdout
    assert_findings(items, "warning", "表格结构", proc)


def test_indented_pseudo_table_is_not_validated(gate, sample):
    """⑨ 4 空格缩进的伪表格（缩进代码块）不该当表格校验。"""
    path = sample("pseudo.md", "# T\n\n    | A | B |\n    |---|---|\n    | 1 |\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_escaped_pipe_in_cell_is_not_a_column_break(gate, sample):
    path = sample("esc.md", "# T\n\n| A | B |\n|---|---|\n| a \\| b | c |\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


# ================================================================ ③ 链接存在性

def test_broken_link_inside_table_cell(gate, sample):
    """③ 表格单元格内的相对断链要报。"""
    path = sample("cell.md", "# T\n\n| A | 链接 |\n|---|---|\n| 1 | [x](docs/nope.md) |\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 1
    assert_findings(items, "error", "链接存在性", proc)
    msg = [i for i in items if i["check"] == "链接存在性"][0]["msg"]
    assert "第 5 行" in msg and "docs/nope.md" in msg


def test_link_inside_inline_code_is_not_checked(gate, sample):
    """③ 行内代码里的 `[x](y)` 是示例，不该报断链。"""
    path = sample("inline.md", "# T\n\n写法：`[x](docs/nope.md)` 表示相对链接。\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_non_local_links_are_skipped(gate, sample):
    """③ file:// / #锚点 / 含 {} 占位 / 协议链接一律不校验。"""
    text = ("# T\n\n"
            "[a](file:///tmp/x.md)\n\n"
            "[b](#some-anchor)\n\n"
            "[c](docs/{name}.md)\n\n"
            "[d](mailto:x@y.z)\n\n"
            "[e](https://example.com/nope)\n\n"
            "[f](/abs/path/nope.md)\n")
    path = sample("skip-links.md", text)
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_angle_bracket_link_with_space_resolves(gate, sample):
    """③ `[a](<docs/real file.md>)` 尖括号带空格要能解析到真实文件。"""
    sample("docs/real file.md", "# ok\n")
    path = sample("angle.md", "# T\n\n[a](<docs/real file.md>)\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_percent_encoded_link_resolves(gate, sample):
    """③ `%20` 需解码后再判断存在性。"""
    sample("docs/real file.md", "# ok\n")
    path = sample("pct.md", "# T\n\n[a](docs/real%20file.md)\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_link_path_containing_parenthesis(gate, sample):
    """③ 路径含括号 `img/a(1).png` 不能被正则截断成 `img/a(1`。"""
    sample("img/a(1).png", "binary-ish\n")
    path = sample("paren.md", "# T\n\n![alt](img/a(1).png)\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_relative_link_resolves_against_file_directory(gate, sample):
    """链接按**文件所在目录**解析，而不是进程 cwd。"""
    sample("docs/b.md", "# ok\n")
    path = sample("docs/a.md", "# T\n\n[b](b.md)\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


# ================================================================ ④ frontmatter 与描述

def test_valid_skill_file_is_clean(gate, sample):
    path = sample("skills/good/SKILL.md", "---\nname: demo\ndescription: 正常描述。\n---\n\n# X\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_skill_missing_fields(gate, sample):
    path = sample("skills/a/SKILL.md", "---\nname: a\n---\n\n# X\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 1
    msgs = " ".join(i["msg"] for i in items if i["check"] == "frontmatter")
    assert "description" in msgs, msgs


def test_skill_name_format(gate, sample):
    path = sample("skills/b/SKILL.md", "---\nname: Bad_Name\ndescription: 描述。\n---\n\n# X\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "name 格式", proc)


def test_skill_without_frontmatter(gate, sample):
    path = sample("skills/c/SKILL.md", "# 只有正文\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "frontmatter", proc)


@pytest.mark.parametrize("label", sorted(FOLDED_DESCS))
def test_folded_or_bare_description_is_error(gate, sample, label):
    """④ `|-` / `>-` / `|2-` / 裸 `description:` 一律报 description 格式。"""
    path = sample("skills/%s/SKILL.md" % label, skill_md(FOLDED_DESCS[label]))
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "description 格式", proc)


@pytest.mark.parametrize("length,expect", [
    (300, None),          # 恰好 300 → 不报
    (301, "warning"),     # >300 → warning
    (1024, "warning"),    # 恰好 1024 → 仍是 warning
    (1025, "error"),      # >1024 → error
])
def test_description_length_thresholds(gate, sample, length, expect):
    path = sample("skills/len/SKILL.md",
                  "---\nname: len\ndescription: %s\n---\n\n# X\n" % ("d" * length))
    proc = gate(path)
    items = parse_text(proc.stdout)
    got = [i for i in items if i["check"] == "description 长度"]
    if expect is None:
        assert not got, got
        assert proc.returncode == 0
    else:
        assert got, items
        assert got[0]["level"] == expect
        assert proc.returncode == (1 if expect == "error" else 0)


def test_plain_md_outside_skill_scope_skips_frontmatter(gate, sample):
    """非 SKILL / 非 rules 的 .md 不该被套上 frontmatter 要求。"""
    path = sample("notes/README.md", "# 无 frontmatter 的普通文档\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


# ================================================================ ⑤ .mdc 与 rules 适用面

def test_mdc_goes_through_markdown_checks(gate, sample):
    """⑪ .mdc 走 markdown 检查（表格列数照样报）。"""
    path = sample("notes.mdc", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "表格列数", proc)


def test_skill_mdc_frontmatter_checked(gate, sample):
    path = sample("skills/d/SKILL.mdc", "# 缺 frontmatter\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "frontmatter", proc)


def test_rules_dir_triggers_field_checks_with_relative_path(gate, sample):
    """⑪ 在 rules/ 目录下用**相对路径**调用也要触发 rules 字段检查（曾按路径判定失效）。"""
    sample("rules/e.md", "# 无 frontmatter\n")
    proc = gate("rules/e.md")
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "frontmatter", proc)


def test_nested_rules_dir_is_detected(gate, sample):
    sample("pkg/sub/rules/f.md", "---\nname: f\ndescription: 描述。\n---\n\n# X\n")
    proc = gate("pkg/sub/rules/f.md")
    items = parse_text(proc.stdout)
    assert proc.returncode == 1
    msgs = " ".join(i["msg"] for i in items if i["level"] == "error")
    for field in ("alwaysApply", "enabled", "updatedAt"):
        assert field in msgs, msgs


def test_always_apply_invalid_value_is_error(gate, sample):
    """⑫ `alwaysApply: 随便` → error。"""
    path = sample("rules/g.md", rule_md({"description": "规则", "alwaysApply": "随便",
                                         "enabled": "true", "updatedAt": "2026-01-01"}))
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "字段取值", proc)


def test_always_apply_false_is_warning_only(gate, sample):
    """⑫ `alwaysApply: false` → warning（--strict 才拦）。"""
    path = sample("rules/h.md", rule_md({"description": "规则", "alwaysApply": "false",
                                         "enabled": "true", "updatedAt": "2026-01-01"}))
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 0, proc.stdout
    assert_findings(items, "warning", "字段取值", proc)
    assert checks(items, "error") == set(), items          # 只该是 warning，不得升格
    assert_no_finding(items, "frontmatter")
    assert gate(path, strict=True).returncode == 1


def test_rule_detected_by_frontmatter_outside_rules_dir(gate, sample):
    """兜底：frontmatter 出现 alwaysApply 即按规则文件校验，与路径无关。"""
    path = sample("docs/i.md", rule_md({"description": "规则", "alwaysApply": "yes"}))
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "字段取值", proc)


# ================================================================ ⑥ 冲突标记

def test_conflict_markers_in_markdown(gate, sample):
    path = sample("conf.md", "# T\n\n<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> main\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 1
    hits = [i for i in items if i["check"] == "冲突标记"]
    assert len(hits) == 3, hits


def test_conflict_markers_in_python(gate, sample):
    """⑦ .py 里的冲突标记同样要报（曾只覆盖 md）。"""
    path = sample("conf.py", "def f():\n<<<<<<< HEAD\n    return 1\n=======\n    return 2\n"
                             ">>>>>>> b\n    pass\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 1
    assert_findings(items, "error", "冲突标记", proc)
    assert_findings(items, "error", "语法编译", proc)


def test_conflict_markers_in_data_file(gate, sample):
    path = sample("c.json", "{\n<<<<<<< HEAD\n\"a\": 1\n=======\n\"a\": 2\n>>>>>>> t\n}\n")
    proc = gate(path)
    assert_findings(parse_text(proc.stdout), "error", "冲突标记", proc)


# ================================================================ ⑦ 编码

def test_bom_file_is_not_missing_frontmatter(gate, sample_bytes):
    """⑧ 带 BOM 的 SKILL.md 不该被误判"缺 frontmatter"。"""
    body = "---\nname: bom-skill\ndescription: 带 BOM 的描述。\n---\n\n# X\n"
    path = sample_bytes("skills/bom/SKILL.md", b"\xef\xbb\xbf" + body.encode("utf-8"))
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_non_utf8_reports_encoding_warning(gate, sample_bytes):
    """⑧ GBK 文件报 编码 warning（内容校验降级为「可能不准」）。"""
    text = "# 中文标题\n\n| A | B |\n|---|---|\n| 甲 | 乙 |\n"
    path = sample_bytes("gbk.md", text.encode("gbk"))
    proc = gate(path)
    assert_findings(parse_text(proc.stdout), "warning", "编码", proc)


# ================================================================ ⑧ 忽略指令

def test_ignore_same_line(gate, sample):
    """⑧ 同行有正文 → 作用于本行。"""
    text = ("# T\n\n"
            "see [bad1](nope1.md) here <!-- mdgate:ignore 链接存在性 -->\n"
            "see [bad2](nope2.md) here\n")
    path = sample("ign-same.md", text)
    items = parse_text(gate(path).stdout)
    msgs = " ".join(i["msg"] for i in items)
    assert "nope1.md" not in msgs, msgs
    assert "nope2.md" in msgs, msgs


def test_ignore_next_non_empty_line(gate, sample):
    """⑧ 独占一行 → 作用于下一非空行（中间可有空行）。"""
    text = ("# T\n\n<!-- mdgate:ignore 链接存在性 -->\n\n"
            "see [bad3](nope3.md) here\nsee [bad4](nope4.md) here\n")
    path = sample("ign-next.md", text)
    items = parse_text(gate(path).stdout)
    msgs = " ".join(i["msg"] for i in items)
    assert "nope3.md" not in msgs, msgs
    assert "nope4.md" in msgs, msgs


def test_ignore_file_scope_only_that_check(gate, sample):
    """⑧ ignore-file 只关一项，其他检查仍生效。"""
    text = ("<!-- mdgate:ignore-file 链接存在性 -->\n# T\n\nsee [x](nope5.md)\n\n"
            "<<<<<<< HEAD\n")
    path = sample("ign-file.md", text)
    items = parse_text(gate(path).stdout)
    assert_no_finding(items, "链接存在性")
    assert_findings(items, "error", "冲突标记", proc=None)


def test_ignore_file_all(gate, sample):
    path = sample("ign-all.md", "<!-- mdgate:ignore-file all -->\n# T\n\nsee [x](nope6.md)\n\n"
                                "<<<<<<< HEAD\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_directive_inside_code_fence_is_inert(gate, sample):
    """写代码块里的是**语法示例**，不得真的关掉门禁（介绍 mdgate 的文档会自废武功）。"""
    text = ("# 文档\n\n```md\n<!-- mdgate:ignore-file all -->\n```\n\n"
            "see [bad](nope7.md)\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    path = sample("ign-in-fence.md", text)
    items = parse_text(gate(path).stdout)
    assert_findings(items, "error", "链接存在性", proc=None)
    assert_findings(items, "error", "表格列数", proc=None)


def test_directive_in_inline_code_is_inert(gate, sample):
    text = ("# 文档\n\n- 用 `<!-- mdgate:ignore-file all -->` 可关掉整文件\n\n"
            "see [bad](nope8.md)\n")
    path = sample("ign-in-code.md", text)
    items = parse_text(gate(path).stdout)
    assert_findings(items, "error", "链接存在性", proc=None)


# ================================================================ ⑨ 代码与数据文件

def test_python_syntax_error(gate, sample):
    path = sample("bad.py", "x = (1 +\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "语法编译", proc)


def test_python_null_byte_is_reported_not_crash(gate, sample_bytes):
    path = sample_bytes("nul.py", b"x = 1\x00\n")
    proc = gate(path)
    assert_findings(parse_text(proc.stdout), "error", "语法编译", proc)


def test_python_valid_is_clean(gate, sample):
    path = sample("ok.py", "def f(a):\n    return a + 1\n")
    proc = gate(path)
    assert proc.returncode == 0, proc.stdout
    assert parse_text(proc.stdout) == []


def test_shell_syntax_error_when_bash_available(gate, sample):
    if not shutil.which("bash"):
        pytest.skip("本机无 bash，跳过 shell 语法用例")
    path = sample("bad.sh", "#!/bin/bash\nif [ 1 -eq 1 ]; then\n  echo hi\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "语法检查", proc)


def test_js_broken_is_error_or_unverified(gate, sample):
    """有 node 就报语法错；没 node 则只能记「未校验」，不得静默当通过、也不得报 error。"""
    path = sample("bad.js", "const a = 1;\nfunction broken( {\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    if shutil.which("node"):
        assert_findings(items, "error", "语法检查", proc)
    else:
        assert proc.returncode == 0, proc.stdout
        assert_findings(items, "info", "语法检查", proc)
        assert "node" in " ".join(i["msg"] for i in items if i["check"] == "语法检查")


def test_json_duplicate_key_warning(gate, sample):
    path = sample("dup.json", '{\n  "a": 1,\n  "a": 2\n}\n')
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 0, proc.stdout
    assert_findings(items, "warning", "重复键", proc)
    assert gate(path, strict=True).returncode == 1


def test_json_invalid_is_error(gate, sample):
    path = sample("bad.json", "{ broken, }\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "可解析性", proc)


def test_yaml_invalid(gate, sample):
    path = sample("bad.yaml", "key: [1, 2\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    if importlib.util.find_spec("yaml") is None:
        assert proc.returncode == 0, proc.stdout
        assert_findings(items, "info", "可解析性", proc)
    else:
        assert proc.returncode == 1
        assert_findings(items, "error", "可解析性", proc)


def test_toml_invalid(gate, sample):
    if importlib.util.find_spec("tomllib") is None:
        pytest.skip("本机无 tomllib（Python < 3.11）")
    path = sample("bad.toml", 'x = "y\n')
    proc = gate(path)
    assert proc.returncode == 1
    assert_findings(parse_text(proc.stdout), "error", "可解析性", proc)


def test_unknown_extension_records_routing_info(gate, sample):
    """无机械校验手段的扩展名 → info「路由」，且不算失败也不算已校验。"""
    path = sample("main.go", "package main\n")
    proc = gate(path)
    items = parse_text(proc.stdout)
    assert proc.returncode == 0, proc.stdout
    assert_findings(items, "info", "路由", proc)


@pytest.mark.parametrize("rel", ["a.txt", "b.csv", "c.png", "d.bak", "e.log", "f.lock",
                                 ".skill-lock.json"])
def test_skipped_extensions_yield_exit_2(gate, sample, rel):
    """SKIP_EXT / lock 命中后没有目标 → 退出码 2（不是 0），且不给"通过"判定。"""
    path = sample(rel, "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    proc = gate(path)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert verdict(proc.stdout) is None


@pytest.mark.parametrize("rel", ["out/x.md", "demo/y.md", "downloads/z.md", "ui-tools/w.md",
                                 ".ui-review/v.md", "node_modules/p/i.md"])
def test_skipped_dirs_are_absent_from_change_set(git_repo, gate, rel):
    """跳过目录前缀：自动发现的改动一律不进目标集 → 全命中时按「没有目标」判 2。"""
    (git_repo.path / rel).parent.mkdir(parents=True, exist_ok=True)
    (git_repo.path / rel).write_text("# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n",
                                     encoding="utf-8")
    proc = gate(changed=True, cwd=git_repo)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert rel.rsplit("/", 1)[-1] not in proc.stdout


# ================================================================ ⑩ CLI 退出码与输出结构

def test_no_arguments_is_usage_error(gate):
    proc = gate()
    assert proc.returncode == 2
    assert "用法错误" in proc.stderr
    assert verdict(proc.stdout) is None


def test_missing_file_is_usage_error(gate):
    proc = gate("不存在.md")
    assert proc.returncode == 2
    assert "文件不存在" in proc.stderr


def test_directory_argument_is_usage_error(gate, sample):
    """目录不是文件 → 按"文件不存在"处理，退成 2。"""
    sample("d/a.md", "# T\n")
    proc = gate("d")
    assert proc.returncode == 2
    assert "文件不存在" in proc.stderr


def test_empty_change_set_is_exit_2_not_pass(git_repo, gate):
    """⑥ 没有目标必须返回 2，且**不得给出"通过"判定**。"""
    proc = gate(changed=True, cwd=git_repo)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert verdict(proc.stdout) is None
    assert "T0 机械门禁" not in proc.stdout
    assert "不等于" in proc.stderr


def test_empty_change_set_json_emits_no_payload(git_repo, gate):
    proc = gate(changed=True, as_json=True, cwd=git_repo)
    assert proc.returncode == 2
    assert payload(proc) is None


def test_strict_promotes_warning_to_failure(gate, sample):
    """⑥ --strict 把 warning 判为不通过。"""
    path = sample("warn-only.md", "# T\n\n| A | B |\n| 1 | 2 |\n")
    assert gate(path).returncode == 0
    strict = gate(path, strict=True)
    assert strict.returncode == 1
    data = gate(path, strict=True, as_json=True)
    parsed = payload(data)
    assert parsed["passed"] is False
    assert parsed["errors"] == []
    assert names(parsed, "warnings") == {"表格结构"}
    assert payload(gate(path, as_json=True))["passed"] is True


def test_json_output_shape(gate, sample):
    path = sample("shape.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    data = payload(gate(path, as_json=True))
    assert set(data) == {"files", "passed", "errors", "warnings", "unverified"}
    assert data["files"] == 1 and data["passed"] is False
    for key in ("file", "level", "check", "msg"):
        assert key in data["errors"][0], data["errors"][0]
    assert data["errors"][0]["check"] == "表格列数"


def test_text_output_line_structure(toolless, sample):
    """⑩ 输出行结构：error 的检查名在行尾 `[x]`，info 的检查名紧跟 path。"""
    sample("e.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    sample("s.sh", "echo ok\n")
    proc = toolless("e.md", "s.sh")
    lines = [l.replace("\ufe0f", "") for l in proc.stdout.splitlines()]
    err = [l for l in lines if "❌" in l]
    info = [l for l in lines if "ℹ" in l]
    assert err and info, proc.stdout
    assert re.match(r"^\s*❌ .+: .+ \[[^\]]+\]$", err[0]), err[0]
    assert re.match(r"^\s*ℹ.+?: \[[^\]]+\] .+$", info[0]), info[0]
    assert proc.returncode == 1
    assert files_count(proc.stdout) == 2


def test_unverified_is_visible_in_json_without_external_tools(toolless, sample):
    """⑥ 本机无 node / bash / pwsh 时，--json 的 unverified 要写明「未校验」。"""
    sample("x.js", "const a = 1;\n")
    sample("x.sh", "echo ok\n")
    sample("x.ps1", "Write-Host ok\n")
    proc = toolless("x.js", "x.sh", "x.ps1", as_json=True)
    data = payload(proc)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert data["errors"] == [] and data["warnings"] == []
    assert data["passed"] is True
    msgs = " ".join(e["msg"] for e in data["unverified"])
    assert all(e["check"] in {"语法检查"} for e in data["unverified"]), data
    for tool in ("node", "bash", "pwsh"):
        assert tool in msgs, msgs
    assert "未做可执行校验" in msgs or "未校验" in msgs


def test_explicit_files_still_checked_without_git(toolless, sample):
    """没装 git 时显式传文件必须照常校验（曾因 repo_root 抛栈退成 1）。"""
    sample("plain.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    proc = toolless("plain.md")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr
    assert_findings(parse_text(proc.stdout), "error", "表格列数", proc)


def test_changed_without_git_is_usage_error(toolless, sample):
    sample("plain.md", "# T\n")
    proc = toolless(changed=True)
    assert proc.returncode == 2
    assert "git 不可用" in proc.stderr


def test_same_file_passed_twice_is_counted_once(gate, sample):
    """显式相对路径与 --changed 的绝对路径指向同一文件时不得重复校验。"""
    sample("dup.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    rel = gate("dup.md", "./dup.md")
    assert files_count(rel.stdout) == 1, rel.stdout
    assert len([i for i in parse_text(rel.stdout) if i["check"] == "表格列数"]) == 1


def test_multiple_files_aggregate_findings(gate, sample):
    a = sample("m1.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    b = sample("m2.md", "# T\n\n| C | D |\n|---|---|\n| 1 | 2 |\n")
    proc = gate(a, b)
    data = payload(gate(a, b, as_json=True))
    assert files_count(proc.stdout) == 2
    assert data["files"] == 2
    assert {e["file"] for e in data["errors"]} == {str(a)}


# ================================================================ ⑪ --changed 改动集

def test_changed_includes_non_ascii_and_space_names(git_repo, gate):
    """⑤ 含非 ASCII 与空格的未跟踪文件必须进入校验集（曾被 core.quotePath 静默丢弃）。"""
    name = "文档 带空格.md"
    (git_repo.path / name).write_text("# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n",
                                      encoding="utf-8")
    proc = gate(changed=True, cwd=git_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert name in proc.stdout, proc.stdout


def test_changed_works_without_head(bare_repo, gate):
    """⑤ 已 git add 但仓库无 HEAD 时仍能取到改动集。"""
    target = bare_repo / "新文件.md"
    target.write_text("# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(bare_repo), check=True, capture_output=True)
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(bare_repo),
                          capture_output=True).returncode != 0, "夹具仓库不该有 HEAD"
    proc = gate(changed=True, cwd=bare_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "新文件.md" in proc.stdout


def test_changed_detects_modified_tracked_file(git_repo, gate):
    git_repo.write("broken.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    proc = gate(changed=True, cwd=git_repo)
    assert proc.returncode == 1, proc.stdout
    assert "broken.md" in proc.stdout


def test_changed_includes_git_detected_rename(git_repo, gate):
    """重命名条目须收**新路径**：曾误取原路径（已不存在）→ 整篇文件静默漏检。"""
    git_repo.write("old-name.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    git_repo.git("add", "old-name.md")
    git_repo.git("commit", "-qm", "add old")
    git_repo.git("mv", "old-name.md", "new-name.md")
    proc = gate(changed=True, cwd=git_repo)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "new-name.md" in proc.stdout, proc.stdout
    assert "old-name.md" not in proc.stdout, proc.stdout


def test_changed_in_repo_when_no_git_anywhere(toolless, tmp_path):
    """git 整个不可用 → --changed 返回 2，不得退化成"全绿"。"""
    proc = toolless(changed=True, cwd=tmp_path)
    assert proc.returncode == 2


def test_changed_skips_untracked_binaries(git_repo, gate):
    """改动集里的跳过清单命中项不产生目标 → 仍按「没有目标」判 2。"""
    (git_repo.path / "shot.png").write_bytes(b"\x89PNG\r\n")
    (git_repo.path / "note.txt").write_text("hello\n", encoding="utf-8")
    proc = gate(changed=True, cwd=git_repo)
    assert proc.returncode == 2, proc.stdout + proc.stderr


# ================================================================ ⑫ 纯函数级

def test_fence_scan_nested_and_unclosed(mg):
    lines = NESTED_OK.strip("\n").splitlines()
    state, unclosed, nesting = mg.fence_scan(lines)
    assert unclosed is None and not nesting            # 四反引号外层不被内层三反引号断开
    assert [i for i, s in enumerate(state) if s], "块内行应标记为围栏内"

    state, unclosed, nesting = mg.fence_scan(["# T", "", "```python", "x = 1"])
    assert unclosed == 3, (state, unclosed, nesting)
    assert not nesting


def test_split_row_handles_escaped_pipes(mg):
    assert mg.split_row("| a \\| b | c |") == ["a | b", "c"]
    assert mg.split_row("| A | B |") == ["A", "B"]
    assert mg.split_row("| 1 | 2 \\|") == ["1", "2 |"]


def test_strip_inline_code(mg):
    assert mg.strip_inline_code("a `[x](y.md)` b") == "a  b"


def test_is_skill_and_rule_file(mg):
    assert mg.is_skill_file("skills/x/SKILL.md")
    assert mg.is_skill_file("skills/x/SKILL.mdc")
    assert not mg.is_skill_file("skills/x/reference.md")
    assert mg.is_rule_file("rules/a.md")
    assert mg.is_rule_file("pkg/sub/rules/b.mdc")
    assert mg.is_rule_file("docs/c.md", {"alwaysApply": "true"})   # frontmatter 兜底
    assert not mg.is_rule_file("docs/c.md", {"description": "x"})


def test_split_and_parse_frontmatter(mg):
    data, start = mg.split_frontmatter(["---", "name: a", "description: b", "---", "# 正文"])
    assert data == {"name": "a", "description": "b"} and start == 4
    assert mg.split_frontmatter(["# 无 fm"]) == (None, 0)
    assert mg.split_frontmatter(["---", "name: a"]) == (None, 0)      # 未闭合
    folded = mg.parse_frontmatter(["name: a", "description: |-", "  正文行"])
    assert folded["name"] == "a"


def test_collect_ignores_forms(mg):
    file_lvl, line_lvl = mg.collect_ignores(["<!-- mdgate:ignore-file 链接存在性 -->"])
    assert file_lvl == {"链接存在性"} and line_lvl == {}

    _, line_lvl = mg.collect_ignores(["x [a](b.md) <!-- mdgate:ignore 表格列数 -->"])
    assert line_lvl == {1: {"表格列数"}}

    _, line_lvl = mg.collect_ignores(["<!-- mdgate:ignore 链接存在性 -->", "", "正文 [a](b.md)"])
    assert line_lvl == {3: {"链接存在性"}}

    file_lvl, _ = mg.collect_ignores(["<!-- mdgate:ignore-file all -->"])
    assert file_lvl == {"*"}

    file_lvl, _ = mg.collect_ignores(["```md", "<!-- mdgate:ignore-file all -->", "```"])
    assert file_lvl == set(), "代码块内的示例不得注册为指令"

    file_lvl, _ = mg.collect_ignores(["见 `<!-- mdgate:ignore-file all -->` 说明"])
    assert file_lvl == set(), "行内代码里的示例不得注册为指令"


def test_apply_ignores(mg):
    it = lambda check, msg: mg.Item("a.md", "error", check, msg)  # noqa: E731
    kept = mg.apply_ignores([it("链接存在性", "第 5 行链接目标不存在：x.md"),
                             it("表格列数", "第 5 行列数 3 与表头 2 不一致")],
                            set(), {5: {"表格列数"}})
    assert [i.check for i in kept] == ["链接存在性"]
    assert mg.apply_ignores([it("表格列数", "第 5 行 x")], {"*"}, {}) == []
    assert len(mg.apply_ignores([it("冲突标记", "残留标记")], set(), {1: {"冲突标记"}})) == 1


def test_should_skip(mg):
    assert mg.should_skip("/p/a.png", "/p") and mg.should_skip("/p/a.txt", "/p")
    assert mg.should_skip("/p/.skill-lock.json", "/p")
    assert mg.should_skip("/p/out/x.md", "/p")                    # 仓库根前缀
    assert mg.should_skip("/p/x/node_modules/y.md", "/p")          # 任意层级
    assert not mg.should_skip("/p/a.md", "/p") and not mg.should_skip("/p/skills/x/SKILL.md", "/p")
    # 深层同名目录不该被静默跳过（"漏检却报通过"是最危险的失效模式）
    assert not mg.should_skip("/p/skills/demo/a.md", "/p")


def test_find_duplicate_json_keys(mg):
    assert mg.find_duplicate_json_keys('{"a": 1, "a": 2, "b": 3}') == ["a"]
    assert mg.find_duplicate_json_keys('{"a": {"b": 1, "b": 2}}') == ["b"]
    assert mg.find_duplicate_json_keys("{ broken") == []


def test_read_text_bom_and_encoding(mg, sample_bytes):
    path = sample_bytes("bom.md", b"\xef\xbb\xbf" + "# 标题\n".encode("utf-8"))
    lines, warn = mg.read_text(str(path))
    assert lines == ["# 标题"] and warn is None

    path = sample_bytes("g.md", "# 中文\n".encode("gbk"))
    lines, warn = mg.read_text(str(path))
    assert warn and "UTF-8" in warn


def test_check_code_without_tools_records_info_not_error(mg, monkeypatch, sample):
    """外部工具缺失一律 info「未校验」——不得报 error，也不得静默算通过。"""
    monkeypatch.setattr(mg, "which", lambda exe: None)
    for lang in ("node", "shell", "powershell"):
        items, add = collector()
        mg.check_code("x", ["a = 1"], add, lang)
        assert [i["level"] for i in items] == ["info"], (lang, items)
        assert items[0]["check"] == "语法检查"


def test_check_data_toml_without_tomllib_is_info(mg, monkeypatch, sample):
    monkeypatch.setitem(sys.modules, "tomllib", None)
    items, add = collector()
    mg.check_data("x.toml", ['x = "y'], add, "toml")
    assert [i["level"] for i in items] == ["info"], items
    assert "tomllib" in items[0]["msg"]


def test_check_file_routes_by_extension(mg, sample):
    md = sample("r.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    assert {i.check for i in mg.check_file(str(md))} == {"表格列数"}
    py = sample("r.py", "x = (1 +\n")
    assert "语法编译" in {i.check for i in mg.check_file(str(py))}
    go = sample("r.go", "package main\n")
    assert {i.check for i in mg.check_file(str(go))} == {"路由"}


def test_changed_files_unit_with_unicode_and_rename(git_repo, mg, monkeypatch):
    """⑤ 单元级：`-z` 让非 ASCII、含空格、重命名条目都能取到（重命名只收新路径）。"""
    git_repo.write("renamed.md", "# T\n")
    git_repo.git("add", "renamed.md")
    git_repo.git("commit", "-qm", "add md")
    (git_repo.path / "中文 空格.md").write_text("# T\n", encoding="utf-8")
    git_repo.git("mv", "renamed.md", "moved.md")
    monkeypatch.chdir(git_repo.path)
    got = [f.rsplit("/", 1)[-1] for f in (mg.changed_files() or [])]
    assert "中文 空格.md" in got, got
    assert "moved.md" in got and "renamed.md" not in got, got


def test_changed_files_returns_none_outside_repo(mg, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert mg.changed_files() is None


def test_main_exit_codes_via_module(mg, monkeypatch, capsys, sample):
    monkeypatch.setattr(sys, "argv", ["mdgate.py"])
    assert mg.main() == 2                                        # 无参数
    capsys.readouterr()
    bad = sample("z.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n")
    monkeypatch.setattr(sys, "argv", ["mdgate.py", str(bad)])
    assert mg.main() == 1
    capsys.readouterr()
    ok = sample("z2.md", "# T\n\n| A | B |\n|---|---|\n| 1 | 2 |\n")
    monkeypatch.setattr(sys, "argv", ["mdgate.py", str(ok)])
    assert mg.main() == 0


def test_cli_matches_module_level_verdict(gate, sample):
    """CLI 与直接 import 的判定必须一致（同一文件同一结论）。"""
    path = sample("sync.md", "# T\n\nsee [x](nope9.md)\n")
    proc = gate(path)
    assert proc.returncode == 1
    assert {i["check"] for i in parse_text(proc.stdout)} == {"链接存在性"}


# ── 补充：--from-file 批量入口 与 无行号告警的 ignore 口径 ──────────────


SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "skills" / "auto-review" / "scripts" / "mdgate.py"


def _raw(*args, cwd):
    proc = subprocess.run([sys.executable, str(SCRIPT), *[str(a) for a in args]],
                          capture_output=True, text=True, timeout=60, cwd=str(cwd))
    return proc, payload(proc)


def test_from_file_nul_and_newline(sample, tmp_path):
    """NUL 与换行两种分隔都要能吃进目标集（批量入口不该只能靠 shell 展开）。"""
    sample("bad.md", "```\nunclosed\n")
    (tmp_path / "list_nul.txt").write_bytes(b"bad.md\x00")
    (tmp_path / "list_nl.txt").write_text("bad.md\n", encoding="utf-8")
    for lst in ("list_nul.txt", "list_nl.txt"):
        proc, data = _raw("--from-file", lst, "--json", cwd=tmp_path)
        assert proc.returncode == 1, (lst, proc.stdout)
        assert data["files"] == 1 and "围栏配对" in names(data, "errors")


def test_from_file_one_byte_path_not_dropped(sample, tmp_path):
    """单字节文件名不得被 NUL 探测当成终止符静默丢弃（进了目标集就该出现在结果里）。"""
    sample("a", "```\nunclosed\n")
    (tmp_path / "list.txt").write_bytes(b"a\x00")
    proc, data = _raw("--from-file", "list.txt", "--json", cwd=tmp_path)
    assert proc.returncode == 0 and data["files"] == 1, data
    assert "a" in json.dumps(data, ensure_ascii=False)     # 未校验也要看得见，不能静默消失


def test_from_file_missing_is_usage_error(tmp_path):
    proc, _ = _raw("--from-file", "nope.txt", cwd=tmp_path)
    assert proc.returncode == 2 and "用法错误" in proc.stderr


def test_ignore_file_covers_unanchored_warnings(gate, sample):
    """无行号的告警（围栏嵌套 / 编码）行级 ignore 打不到，只能 ignore-file——文档按此声明。"""
    body = "```markdown\n\n```python\nx\n```\n\n正文\n"
    proc = gate(sample("a.md", body), as_json=True)
    assert "围栏嵌套" in names(payload(proc), "warnings")
    proc2 = gate(sample("b.md", "<!-- mdgate:ignore-file 围栏嵌套 -->\n\n" + body), as_json=True)
    assert proc2.returncode == 0 and not payload(proc2)["warnings"], payload(proc2)
