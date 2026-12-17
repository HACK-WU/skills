# -*- coding: utf-8 -*-
"""auto-review 专属夹具：加载待测模块、绑定 mdgate CLI 运行器。

被测对象：skills/auto-review/scripts/mdgate.py
通用夹具（make_project / git_repo / run_script）见 tests/conftest.py。

`toolless` 用「PATH 指向空目录」确定性复现"本机无 git / node / bash / pwsh"的降级路径，
使依赖外部工具的断言不随宿主机器漂移。
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
MG_PATH = REPO_ROOT / "skills" / "auto-review" / "scripts" / "mdgate.py"
SCRIPT_REL = "auto-review/scripts/mdgate.py"


@pytest.fixture(scope="session")
def mg():
    """待测脚本（作为模块加载，用于纯函数级断言）。"""
    assert MG_PATH.exists(), f"mdgate.py 不存在: {MG_PATH}"
    spec = importlib.util.spec_from_file_location("mdgate_under_test", MG_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sample(tmp_path):
    """在临时项目里写样例：sample("docs/a.md", text) → Path（自动 dedent）。"""

    def _write(rel, content):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")
        return target

    return _write


@pytest.fixture
def sample_bytes(tmp_path):
    """按原始字节写样例（BOM / GBK 等编码用例）。"""

    def _write(rel, data):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    return _write


@pytest.fixture
def gate(tmp_path, run_script):
    """跑 mdgate CLI：gate(md_path, strict=True) / gate(changed=True, cwd=repo)。

    默认 cwd = 临时目录（非 git 仓库），传相对路径时也是相对它。
    """

    def _run(*files, strict=False, as_json=False, changed=False, cwd=None, timeout=60):
        args = [str(f) for f in files]
        if changed:
            args.append("--changed")
        if strict:
            args.append("--strict")
        if as_json:
            args.append("--json")
        return run_script(SCRIPT_REL, *args, cwd=str(cwd or tmp_path), timeout=timeout)

    return _run


@pytest.fixture
def bare_repo(tmp_path):
    """只 init、不 commit 的仓库（**无 HEAD**）：验证改动集仍能取到。"""
    if not shutil.which("git"):
        pytest.skip("本机无 git")
    repo = tmp_path / "barehead"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=str(repo), capture_output=True, check=True)
    return repo


@pytest.fixture
def toolless(tmp_path):
    """PATH 置空后跑 CLI：外部工具一律不可用，降级路径可确定性断言。"""
    empty = tmp_path / "emptybin"
    empty.mkdir(exist_ok=True)

    def _run(*files, changed=False, as_json=False, cwd=None):
        args = [sys.executable, str(MG_PATH)] + [str(f) for f in files]
        if changed:
            args.append("--changed")
        if as_json:
            args.append("--json")
        here = str(cwd or tmp_path)
        env = dict(os.environ, PATH=str(empty),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                   GIT_CEILING_DIRECTORIES=here)
        return subprocess.run(args, capture_output=True, text=True, env=env,
                              cwd=here, timeout=60)

    return _run
