# -*- coding: utf-8 -*-
"""worktree-workspace 专属夹具：绑定被测 bash 脚本与临时 git 仓库。

被测对象：skills/worktree-workspace/scripts/worktree.sh
通用夹具（git_repo / make_project）见 tests/conftest.py。

断言只针对**对外契约**：退出码、stdout 关键行、树内文件形态（symlink/目录/自述文件）、
主区是否被写。不依赖脚本内部函数名。
"""
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "worktree-workspace" / "scripts" / "worktree.sh"


@pytest.fixture(scope="session")
def script_path():
    assert SCRIPT.exists(), f"worktree.sh 不存在: {SCRIPT}"
    return SCRIPT


@pytest.fixture
def wt(script_path):
    """跑 worktree.sh：wt("plan", "--main", str(repo)) → CompletedProcess。"""

    def _run(*args, cwd=None, timeout=60):
        cmd = ["bash", str(script_path), *[str(a) for a in args]]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              cwd=str(cwd) if cwd else None)

    return _run


@pytest.fixture
def main_repo(git_repo):
    """一个「主区正忙」的仓库：有 tracked 物料、ignored 物料、untracked 物料，且工作区脏。"""
    p = git_repo.path
    # tracked：docs/ 已随 init 提交之外补一份
    git_repo.write("rules/r1.md", "# rule\n")
    git_repo.git("add", "rules")
    git_repo.git("commit", "-qm", "add rules")
    # ignored 物料（模拟 AGENTS.md / 索引目录；软链接续规则不能带尾斜杠，否则不忽略同名软链）
    (p / ".gitignore").write_text("/AGENTS.md\n.web-index\n__pycache__/\n", encoding="utf-8")
    (p / "AGENTS.md").write_text("当前项目禁止使用 kisearch\n", encoding="utf-8")
    (p / ".web-index").mkdir()
    (p / ".web-index" / "site.md").write_text("idx\n", encoding="utf-8")
    # untracked 物料（任务态）
    (p / ".plans").mkdir()
    (p / ".plans" / "old-line.md").write_text("另一条线的台账\n", encoding="utf-8")
    (p / "ui-tools").mkdir()
    (p / "ui-tools" / "tool.js").write_text("//\n", encoding="utf-8")
    git_repo.git("add", ".gitignore")
    git_repo.git("commit", "-qm", "gitignore")
    # 主区脏：tracked 文件有未提交改动（另一条线的活）
    (p / "src" / "page.ts").write_text("export const page = 2\n", encoding="utf-8")
    return git_repo


@pytest.fixture
def tree_dir(tmp_path):
    return tmp_path / "wt" / "feat-x"
