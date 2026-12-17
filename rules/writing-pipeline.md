---
description: 文件写入后自动跑 T0 机械门禁（脚本，0 LLM），语义审查在交付边界触发，由 auto-review skill 按「错误代价 × 可逆性」定档 T1–T3 买证据（按路由分流 code-review / 专项 / 通用审查 + 独立视角 + challenger + 收敛判据）。
alwaysApply: true
enabled: true
updatedAt: 2026-12-17T00:00:00.000Z
provider:
---

# Writing Pipeline

## 规则

两层时机，**不要在每次写入后跑语义审查**（那审的是中间态草稿）：

| 层 | 何时 | 动作 |
|----|------|------|
| **T0 机械门禁** | 每次写入 / 修改下列文件之后，立即 | 跑 `{auto-review skill 目录}/scripts/mdgate.py`（`--changed` 或传文件路径；路径以本 skill 安装目录为基准，勿写死仓库相对路径）；error 当场修并重跑。**设计文档目录另加一道** `{design-review skill 目录}/scripts/designgate.py`（检查项与 N/A 口径见 auto-review reference §0.1；脚本缺失时人工核对并声明"未执行"，不阻塞语义评审） |
| **语义审查** | 交付边界取先到者（**判据见 auto-review §一**，本规则不复制） | `use_skill("auto-review")` → 定档 T1–T3 → 买证据 → 修复 → 复验 → 收口 |

**适用文件类型**：`.md` `.mdc`、代码（`.py` `.sh` `.bash` `.ps1` `.js` `.ts` `.tsx` `.jsx` `.vue` `.css` `.c` `.cpp` `.h` `.java` `.go` `.rs`）、配置（`.toml` `.yaml` `.yml` `.json`）。

## 单一事实源

以下内容**全部以 `auto-review` skill 为准**，本规则不复述（复述即双源，改一处必漏一处）：定档判据、批的粒度、各档买什么证据、独立视角规范、challenger 介入点、收敛判据、输出契约、降级口径、**不触发与例外清单**。

其他落点：T0 检查项清单以 `skills/auto-review/reference.md` §0 为准；代码检查项以 `code-review` skill 为准；非代码审查标准以 `skills/auto-review/reference.md` §1–§3 为准。

## 例外

跳过语义审查的条件（含"哪些文件不触发"、"用户怎么说算跳过"、T0 是否仍跑）**见 `auto-review` §一 与 §十二**，本规则不维护副本。退出码 `2`（门禁没跑成）**不等于通过**，须显式声明原因。
