# -*- coding: utf-8 -*-
"""skills/design-review/scripts/designgate.py 的契约测试。

只断言对外契约：退出码（0 / 1 / 2）、检查项名称、N/A 与 error 的区分——不依赖内部实现。
用例编号对应真实失效模式（防回归），不是 happy path 堆量。

运行：cd <repo root> && python3 -m pytest tests/design_review -q
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE = REPO_ROOT / "skills" / "design-craft" / "SUB_TEMPLATE.md"

PARENT = """# 设计：订单导出

## ★ 2. 关键环节一览图

```mermaid
flowchart LR
  S01["S-01 权限与入口"] --> S02["S-02 同步导出"]
  S02 --> S03["S-03 异步任务"]
```

## ★ 3. 总体方案设计

### 3.1 接口契约索引

| 接口名 | 完整签名 | 归属子需求 |
|---|---|---|
| `create_export_job` | `create_export_job(req: ExportRequest) -> JobDTO` | S-01 |
| `poll_export_status` | `poll_export_status(job_id: str) -> JobState` | S-03 |

## ★ 4. 全局风险 & 跨子需求依赖

- 共享术语速查：前置层
"""


def s01(extra=""):
    return """## 1. 术语
导出作业

## 2. 现状（AS-IS）
见 `src/api/orders.py:12`

## 3. 方案（TO-BE）
调用 `create_export_job(req: ExportRequest) -> JobDTO`

## 4a. 接口设计

### 4a.1 对外接口
`create_export_job(req: ExportRequest) -> JobDTO`
""" + extra


S02 = """## 1. 术语
同步导出

## 2. 现状（AS-IS）
见 `src/api/orders.py:20`

## 3. 方案（TO-BE）
复用 `create_export_job`

## 4b. 数据模型
| 字段 | 含义 |
|---|---|
| path | 产物路径 |
"""

S03 = """## 1. 术语
状态机

## 2. 现状（AS-IS）
无现有实现

## 3. 方案（TO-BE）
调用 `poll_export_status(job_id)`

## 4a. 接口设计

### 4a.1 对外接口
`poll_export_status(job_id: str) -> JobState`
"""

GOOD = {
    "design/order_DESIGN.md": PARENT,
    "design/order_S01_权限与入口_DESIGN.md": s01(),
    "design/order_S02_同步导出_DESIGN.md": S02,
    "design/order_S03_异步任务_DESIGN.md": S03,
}


@pytest.fixture
def gate(make_project, run_script):
    def _run(files=None, *args, baseline=str(BASELINE)):
        root = make_project(files if files is not None else GOOD)
        cmd = [str(root / "design")]
        if baseline:
            cmd += ["--baseline", baseline]
        return run_script("design-review/scripts/designgate.py", *cmd, *args)
    return _run


def out(proc):
    return proc.stdout + proc.stderr


# ① 合规集必须全绿——否则后面每条失败都可能是假阳性
def test_clean_set_passes(gate):
    proc = gate()
    assert proc.returncode == 0, out(proc)
    assert "error 0" in out(proc)


# ② 单文档场景：不适用的检查项记 N/A，不得记 error，也不得静默省略
def test_single_doc_reports_na_not_failure(gate):
    proc = gate({"design/DESIGN.md": PARENT})
    assert proc.returncode == 0, out(proc)
    assert "N/A 必含章节" in out(proc) and "单文档" in out(proc)
    assert "❌" not in out(proc)


# ③ 基线不可得 = 门禁没跑成，必须退出码 2 并显式说"未执行"（**不是通过**）
def test_missing_baseline_is_not_pass(gate):
    proc = gate(baseline=str(BASELINE.parent / "NOPE.md"))
    assert proc.returncode == 2
    assert "未执行" in out(proc)


def test_missing_target_is_not_pass(run_script, tmp_path):
    proc = run_script("design-review/scripts/designgate.py", str(tmp_path / "missing-dir"))
    assert proc.returncode == 2
    assert "未执行" in (proc.stdout + proc.stderr)


# ④ 子文档命名漂移：少了 <feature>_ 前缀会让 design-to-code 的 glob 误判成单文档
def test_naming_drift_detected(make_project, run_script):
    files = dict(GOOD)
    files["design/S02_同步导出_DESIGN.md"] = files.pop("design/order_S02_同步导出_DESIGN.md")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert proc.returncode == 1
    assert "命名模式" in out(proc)


# ⑤ 缺必含章节（历史上 design-review 靠人工清单查这一项）
def test_required_chapter_missing(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S02_同步导出_DESIGN.md"] = S02.replace(
        "## 1. 术语\n同步导出\n\n", "")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "必含章节" in out(proc) and proc.returncode == 1


# ⑥ 触发章节：正文出现"重构"却没有迁移策略章（旧版副本整行漏掉 `+8 测试方案` 的那类漂移）
def test_triggered_chapter_missing(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n## 9. 迁移策略占位\n本需求含重构：把旧导出脚本重构为服务。\n".replace(
            "## 9. 迁移策略占位", "## 3.9 说明"))
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    hits = [f for f in data["warnings"] if f["check"] == "触发章节"]
    assert hits, proc.stdout


# ⑦ 一览图节点有、子文档没有（切片漏建的典型）
def test_overview_node_without_doc(make_project, run_script):
    files = {k: v for k, v in GOOD.items() if "S02" not in k}
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "一览图对应" in out(proc) and proc.returncode == 1


# ⑧ 依赖成环——只靠 LLM 读图最常漏的一项
def test_cycle_detected(make_project, run_script):
    files = dict(GOOD)
    # 依赖边必须画在标题含"依赖 / 节点图"的图块里——脚本刻意不读一览图与流程图的边
    files["design/order_DESIGN.md"] = PARENT.replace(
        "## ★ 4. 全局风险 & 跨子需求依赖",
        '### 子需求依赖关系\n\n```mermaid\ngraph LR\n  S01 --> S02\n  S02 --> S03\n  S03 --> S01\n```\n\n## ★ 4. 全局风险 & 跨子需求依赖')
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "依赖成环" in out(proc) and proc.returncode == 1


# ⑨ 父文档缺接口契约索引 → 交叉引用**必须**记 N/A，不得写成"无孤儿接口"（通过）
def test_xref_without_anchor_is_na(make_project, run_script):
    files = dict(GOOD)
    head = PARENT.split("### 3.1 接口契约索引")[0]
    files["design/order_DESIGN.md"] = head + "### 3.1 总体说明\n\n- 接口清单见各子文档\n\n## ★ 4. 全局风险 & 跨子需求依赖\n\n- 共享术语速查：前置层\n"
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    assert any(s["check"] == "接口交叉引用" for s in data["skipped"]), proc.stdout
    assert not any(f["check"] == "接口交叉引用" for f in data["errors"] + data["warnings"])


# ⑩ strict：warning 也拦
def test_strict_turns_warnings_into_failure(make_project, run_script):
    """warning 默认不拦、--strict 拦——门禁的宽松度必须可收紧，但不能默认严格到误伤。"""
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        "| `poll_export_status` | `poll_export_status(job_id: str) -> JobState` | S-03 |",
        "| `poll_export_status` | `poll_export_status(job_id: str) -> JobState` | S-03 |\n"
        "| `unused_helper` | `unused_helper() -> None` | S-02 |")
    root = make_project(files)
    args = [str(root / "design"), "--baseline", str(BASELINE)]
    loose = run_script("design-review/scripts/designgate.py", *args)
    strict = run_script("design-review/scripts/designgate.py", *args, "--strict")
    assert "孤儿接口" in out(loose) and loose.returncode == 0, out(loose)
    assert strict.returncode == 1, out(strict)


# ⑪ 环画在「关键环节一览图」里必须被抓——旧版只认标题含"依赖/DAG"的块，
# 按 craft 自身模板（DAG 落第 2/4 章一览图）产出的文档成环检测恒 N/A（门禁假绿）
def test_cycle_in_overview_detected(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        "  S02 --> S03[", "  S02 --> S03[\"S-03 异步任务\"]\n  S03 --> S01[")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "依赖成环" in out(proc) and proc.returncode == 1, out(proc)


# ⑫ 子文档命名完全无编号（order_alpha_DESIGN.md）→ 不得静默降级成"单文档 N/A"
def test_unnumbered_subdoc_not_silently_single(make_project, run_script):
    files = {
        "design/DESIGN.md": PARENT,
        "design/order_alpha_DESIGN.md": s01(),
        "design/order_beta_DESIGN.md": S02,
    }
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    o = out(proc)
    assert "单文档场景：不适用" not in o, o
    assert "命名模式" in o and proc.returncode == 1, o


# ⑬ 父文档一览图缺图、子文档塞一个 sequenceDiagram → error 级检查不得被子文档块旁通
def test_subdoc_mermaid_not_bypass_parent_overview(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        '```mermaid\nflowchart LR\n  S01["S-01 权限与入口"] --> S02["S-02 同步导出"]\n'
        '  S02 --> S03["S-03 异步任务"]\n```', "（一览图写成了纯文字）")
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n```mermaid\nsequenceDiagram\n  A->>B: x\n```\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "父文档一览图无 mermaid 代码块" in out(proc) and proc.returncode == 1, out(proc)


# ⑭ 触发章节按真实措辞命中（"涉及复杂时序流程"）——旧版整串切词，正文写法永远匹配不上
def test_triggered_chapter_real_wording(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n## 3.9 补充\n本方案涉及复杂时序流程，建议参考时序图。\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    hits = [f for f in data["warnings"] if f["check"] == "触发章节" and "时序" in f["msg"]]
    assert hits, proc.stdout


# ⑮ 正文叙述 `sorted(rows)` / `dict()` 不得被误判成幽灵接口（旧版摊平行内代码全文扫）
def test_inline_narrative_not_ghost(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n## 3.9 说明\n先把数据 sorted(rows) 再 open(path)，用 dict() 缓存中间结果。\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    ghosts = [f for f in data["errors"] if "幽灵接口" in f["msg"]]
    assert not ghosts, proc.stdout


# ⑯ --strict 下摘要行不得仍打印"通过"（读输出者与读退出码者结论相反）
def test_strict_summary_matches_exit_code(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        "| `poll_export_status` | `poll_export_status(job_id: str) -> JobState` | S-03 |",
        "| `poll_export_status` | `poll_export_status(job_id: str) -> JobState` | S-03 |\n"
        "| `unused_helper` | `unused_helper() -> None` | S-02 |")
    root = make_project(files)
    strict = run_script("design-review/scripts/designgate.py", str(root / "design"),
                        "--baseline", str(BASELINE), "--strict")
    assert strict.returncode == 1 and "不通过" in strict.stdout, out(strict)


# ⑰ 代码围栏内的示例链接不是断链（与 mdgate 同口径；旧版逐行跳过围栏行但不跳过块内内容）
def test_links_inside_fence_ignored(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n```text\n[示例](missing.md)\n```\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "链接目标不存在" not in out(proc) and proc.returncode == 0, out(proc)


# ⑱ 接口设计章代码围栏内的示例代码不是幽灵接口（TypeScript / Python 片段被误报）
def test_fenced_code_not_ghost_interface(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n```typescript\nfunction newApi(req: Req) { return 1 }\n```\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    assert not [f for f in data["errors"] if "幽灵接口" in f["msg"]], proc.stdout


# ⑲ 带标签的虚线边（`A -. 软关联 .-> B`）不算依赖边，不得误判成环
def test_labeled_dashed_edge_is_soft(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        "  S02 --> S03[\"S-03 异步任务\"]",
        "  S02 --> S03[\"S-03 异步任务\"]\n  S03 -. 软关联 .-> S01")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "依赖成环" not in out(proc) and proc.returncode == 0, out(proc)


# ⑳ `ignore-file all` 对命名 / 链接 / 必含章同样生效（旧版只作用于触发章 / 交叉引用 / 成环）
def test_ignore_file_all_applies_to_every_check(make_project, run_script):
    files = dict(GOOD)
    files["design/S02_无前缀_DESIGN.md"] = "<!-- designgate:ignore-file all -->\n# 占位\n[断裂](no-such.md)\n"
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    o = out(proc)
    assert "命名模式" not in o and "链接目标不存在" not in o, o
    # 其他文件仍照常受检
    assert proc.returncode in (0, 1)


# ㉑ 父文档 `ignore-file all` 对「一览图对应」同样生效
def test_ignore_file_all_applies_to_graph_map(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = "<!-- designgate:ignore-file all -->\n" + PARENT.replace(
        '  S01["S-01 权限与入口"] --> S02["S-02 同步导出"]\n  S02 --> S03["S-03 异步任务"]',
        '  S01["S-01 权限与入口"] --> S02["S-02 同步导出"]\n  S02 --> S03["S-03 异步任务"]\n  S99["S-99 不存在"]')
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "无对应子文档" not in out(proc), out(proc)


# ㉒ H1 标题的文档同样被识别（旧版 HEAD_RE 只认 `##`~`####`，H1 子文档被误报「未解析到任何章节标题」）
def test_h1_headings_supported(make_project, run_script):
    h1 = s01().replace("## ", "# ").replace("### ", "## ")
    files = dict(GOOD)
    files["design/order_S02_同步导出_DESIGN.md"] = S02.replace("## ", "# ")
    files["design/order_S03_异步任务_DESIGN.md"] = S03.replace("## ", "# ")
    files["design/order_S01_权限与入口_DESIGN.md"] = h1
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "未解析到任何章节标题" not in out(proc), out(proc)


# ㉓ 多源边 `S01 & S02 --> S03` 与带标签边参与成环判定（旧版只取每段首个 S-NN）
def test_multi_source_edge_cycle_detected(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        "## ★ 4. 全局风险 & 跨子需求依赖",
        "## ★ 4. 全局风险 & 跨子需求依赖\n\n```mermaid\ngraph LR\n"
        "  S01 & S02 --> S03\n  S03 --> S01\n```\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "依赖成环" in out(proc) and proc.returncode == 1, out(proc)


# ㉔ 两份子文档都调用同一个未登记接口 → 不得互相豁免（旧版按全文子串彼此压制）
def test_ghost_interface_not_exempt_by_other_subdoc(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01()
    files["design/order_S03_异步任务_DESIGN.md"] = S03.replace(
        "`poll_export_status(job_id: str) -> JobState`",
        "`poll_export_status(job_id: str) -> JobState`\n调用 ghost_api(x)\n")
    files["design/order_S02_同步导出_DESIGN.md"] = S02.replace(
        "复用 `create_export_job`", "复用 `create_export_job`\n见 ghost_api(x)")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "幽灵接口" in out(proc), out(proc)


# ㉔b 同一行前段有其他行内代码时，后段的幽灵接口调用也不得借豁免放行
def test_ghost_interface_after_other_inline_code_not_exempt(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01()
    files["design/order_S03_异步任务_DESIGN.md"] = S03.replace(
        "`poll_export_status(job_id: str) -> JobState`",
        "`poll_export_status(job_id: str) -> JobState` 调用 ghost_api(x) 用 `ok_api()` 包装")
    files["design/order_S02_同步导出_DESIGN.md"] = S02.replace(
        "复用 `create_export_job`", "复用 `create_export_job` 调用 ghost_api(x) 用 `ok_api()` 包装")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "幽灵接口" in out(proc), out(proc)


# ㉕ 索引里写点号全名（OrderService.getOrder）时，子文档只写末段方法名不误报幽灵接口
def test_dotted_interface_name_accepted(make_project, run_script):
    files = dict(GOOD)
    files["design/order_DESIGN.md"] = PARENT.replace(
        "| `create_export_job` | `create_export_job(req: ExportRequest) -> JobDTO` | S-01 |",
        "| `OrderService.create_export_job` | `OrderService.create_export_job(req: ExportRequest) -> JobDTO` | S-01 |")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "幽灵接口" not in out(proc), out(proc)


# ㉖ 代码围栏内的触发词不算命中（旧版只剥行内代码，围栏里的词会假报缺章 warning）
def test_triggered_words_inside_fence_ignored(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n```text\n重构 异常 性能 测试\n```\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    assert not [f for f in data["warnings"] if f["check"] == "触发章节"], proc.stdout


# ㉖b 截断标题（`## 6. 异`）不得顶替「异常处理」章
def test_truncated_heading_not_match(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n## 6. 异\n本方案涉及异常路径。\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE), "--json")
    data = json.loads(proc.stdout)
    hits = [f for f in data["warnings"] if f["check"] == "触发章节" and "异常" in f["msg"]]
    assert hits, proc.stdout


# ㉖c 接口设计章按章级标题界定子树：`## 8. 接口测试方案` 下的调用不算，接口章内子节下的调用照算
def test_iface_subtree_bounded_by_heading_level(make_project, run_script):
    files = dict(GOOD)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n## 8. 接口测试方案\n无关调用 later_ghost(x)\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "later_ghost" not in out(proc), out(proc)
    files["design/order_S01_权限与入口_DESIGN.md"] = s01(
        "\n### 4a.2 错误码\n接口错误码调用 sub_ghost(x)\n")
    root = make_project(files)
    proc = run_script("design-review/scripts/designgate.py", str(root / "design"),
                      "--baseline", str(BASELINE))
    assert "sub_ghost" in out(proc), out(proc)
