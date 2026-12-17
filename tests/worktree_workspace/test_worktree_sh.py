# -*- coding: utf-8 -*-
"""worktree.sh 对外契约测试：plan / new / status / check / clean 与四条负向路径。"""
from pathlib import Path


def out(r):
    return r.stdout + r.stderr


# ---------- plan ----------

def test_plan_classifies_materials(wt, main_repo):
    r = wt("plan", "--main", main_repo.path)
    assert r.returncode == 0, out(r)
    lines = out(r)
    # ignored 只读类与 untracked 任务类都出现，tracked 不给出处置
    assert "AGENTS.md" in lines and "readonly" in lines
    assert ".plans" in lines and "task" in lines
    assert "rules" in lines.split("路径")[0] or "rules" in lines  # tracked 行存在
    assert "13 项" not in lines  # 计数随夹具走，不断言绝对值


def test_plan_save_writes_manifest_draft(wt, main_repo, tmp_path):
    r = wt("plan", "--main", main_repo.path, "--save")
    assert r.returncode == 0, out(r)
    manifest = main_repo.path / ".worktree-materials.md"
    assert manifest.exists()
    body = manifest.read_text(encoding="utf-8")
    assert "AGENTS.md\treadonly" in body
    assert "\ttask" in body


# ---------- new ----------

def test_new_creates_tree_with_symlinks_and_worktree_md(wt, main_repo, tree_dir):
    before = {p.name for p in main_repo.path.iterdir()}
    r = wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir, "--req", "REQ-1")
    assert r.returncode == 0, out(r)
    # 树存在且带自述文件
    assert (tree_dir / "WORKTREE.md").is_file()
    # 只读物料 = symlink 指向主区
    link = tree_dir / "AGENTS.md"
    assert link.is_symlink() and Path(link.resolve()).parent == main_repo.path
    assert (tree_dir / ".web-index").is_symlink()
    # 任务态物料 = 树内新建目录，不是 symlink
    assert (tree_dir / ".plans").is_dir() and not (tree_dir / ".plans").is_symlink()
    assert (tree_dir / ".plans" / "feat-x").is_dir()
    # 主区不被 new 写
    after = {p.name for p in main_repo.path.iterdir()}
    assert after == before
    # 分支默认 feat/<slug>，基线 = 主区 HEAD
    assert "feat/feat-x" in out(r) or "分支: feat/feat-x" in out(r)


def test_new_worktree_md_contains_constraints_and_identity(wt, main_repo, tree_dir):
    r = wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir, "--req", "REQ-42")
    assert r.returncode == 0, out(r)
    body = (tree_dir / "WORKTREE.md").read_text(encoding="utf-8")
    for kw in ["工作区锚定", "REQ-42", "不代为提交", "git -C"]:
        assert kw in body, f"WORKTREE.md 缺: {kw}"
    # tracked 的 .requirements 有"树内只读"例外说明
    if (tree_dir / ".requirements").exists():
        assert "树内只读" in body


def test_new_refuses_existing_branch(wt, main_repo, tree_dir):
    r1 = wt("new", "dup", "--main", main_repo.path, "--path", tree_dir / "a")
    assert r1.returncode == 0, out(r1)
    r2 = wt("new", "dup", "--main", main_repo.path, "--path", tree_dir / "b")
    assert r2.returncode == 1 and "分支已存在" in out(r2)


def test_new_refuses_nonempty_dir(wt, main_repo, tree_dir):
    tree_dir.mkdir(parents=True)
    (tree_dir / "junk.txt").write_text("x", encoding="utf-8")
    r = wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir)
    assert r.returncode == 1 and "非空" in out(r)


def test_new_detach_no_branch(wt, main_repo, tree_dir):
    r = wt("new", "probe", "--main", main_repo.path, "--path", tree_dir, "--detach")
    assert r.returncode == 0, out(r)
    assert "(detached)" in out(r)
    body = (tree_dir / "WORKTREE.md").read_text(encoding="utf-8")
    assert "无需合流" in body  # 探针树不给 merge 伪命令


# ---------- status ----------

def test_status_reports_both_sides(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    r = wt("status", tree_dir)
    assert r.returncode == 0, out(r)
    t = out(r)
    assert "本树" in t and "主区" in t and "别动它" in t


# ---------- check ----------

def test_check_passes_on_fresh_tree(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    r = wt("check", tree_dir)
    assert r.returncode == 0, out(r)
    assert "体检通过" in out(r)


def test_check_flags_dirty_dangling_and_append(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "untracked-product.py").write_text("x\n", encoding="utf-8")
    Path(tree_dir / "dangling").symlink_to(main_repo.path / "nope")
    append = tree_dir / ".plans" / "feat-x" / "agents-append.md"
    append.write_text("- 新结论\n", encoding="utf-8")
    r = wt("check", tree_dir)
    assert r.returncode == 1
    t = out(r)
    assert "untracked-product.py" in t        # [1] 未提交点名
    assert "dangling" in t                    # [2] 悬空 symlink
    assert "agents-append.md" in t            # [3] 记忆未回流


def test_check_flags_unmerged_branch(wt, main_repo, tree_dir):
    import subprocess
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "feature.py").write_text("done\n", encoding="utf-8")
    subprocess.run(["git", "add", "feature.py"], cwd=str(tree_dir), check=True)
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "user.name=t", "-c", "user.email=t@e",
                    "commit", "-qm", "feat: done"], cwd=str(tree_dir), check=True)
    r = wt("check", tree_dir)
    assert r.returncode == 1  # 树干净但分支未合流 → [4] 拦截
    t = out(r)
    assert "未进" in t and "git -C" in t and "merge feat/feat-x" in t  # 合流命令交用户


def test_check_blocks_when_main_detached(wt, main_repo, tree_dir):
    """主区 detached HEAD（cherry-pick/bisect 中途）→ [4] 不得静默放行。"""
    import subprocess
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    subprocess.run(["git", "checkout", "-q", "--detach"], cwd=str(main_repo.path), check=True)
    r = wt("check", tree_dir)
    assert r.returncode == 1
    assert "detached" in out(r)


def test_check_nonascii_planned_dirs_not_flagged(wt, main_repo, tree_dir):
    """中文文件名落在预期产物目录（.debug/）内，不应被误报为未提交。"""
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / ".debug" / "中文取证.md").parent.mkdir(exist_ok=True)
    (tree_dir / ".debug" / "中文取证.md").write_text("证据\n", encoding="utf-8")
    r = wt("check", tree_dir)
    assert r.returncode == 0, out(r)


def test_clean_refuses_main_workspace(wt, main_repo):
    """防呆：把主区路径当树传给 clean/check → 用法错误拒绝，不动主区。"""
    r = wt("clean", main_repo.path)
    assert r.returncode == 2 and "主区" in out(r)
    assert main_repo.path.exists()


def test_new_add_failure_leaves_no_orphan_branch(wt, main_repo, tmp_path):
    """add 失败（路径父级是文件）→ prune 且不留孤儿分支。"""
    blocker = tmp_path / "afile"
    blocker.write_text("x", encoding="utf-8")
    r = wt("new", "half", "--main", main_repo.path, "--path", blocker / "sub" / "t")
    assert r.returncode == 1
    import subprocess
    lst = subprocess.run(["git", "branch", "--list", "feat/half"], cwd=str(main_repo.path),
                         capture_output=True, text=True)
    assert lst.stdout.strip() == ""  # 无残留分支


def test_check_not_fooled_by_arrow_filename(wt, main_repo, tree_dir):
    """文件名自带 " -> " 的未跟踪产物不得被重命名解析吞掉（假通过→删数据链）。"""
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "notes -> WORKTREE.md").write_text("wip\n", encoding="utf-8")
    r = wt("check", tree_dir)
    assert r.returncode == 1, out(r)
    assert "-> WORKTREE.md" in out(r)  # 点名该行


def test_check_rejects_invalid_or_foreign_tree(wt, main_repo, tree_dir, tmp_path):
    """树路径不存在 / 属别的仓库 → 环境错误拒绝，不空转报"体检通过"。"""
    r = wt("check", tmp_path / "nope", "--main", main_repo.path)
    assert r.returncode == 2 and "有效工作树" in out(r)
    # 另建一个无关仓库
    import subprocess
    other = tmp_path / "other-repo"
    other.mkdir()
    for args in (["init", "-q"], ["-c", "commit.gpgsign=false", "-c", "user.name=t",
                                  "-c", "user.email=t@e", "commit", "--allow-empty", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=str(other), check=True)
    r2 = wt("check", main_repo.path, "--main", other)
    assert r2.returncode == 2 and "同一仓库" in out(r2)


def test_clean_refuses_tree_without_worktree_md(wt, main_repo, tree_dir):
    """红线 4：非本 skill 建的树（无 WORKTREE.md）拒绝清理。"""
    import subprocess
    subprocess.run(["git", "-c", "commit.gpgsign=false", "worktree", "add", "--detach",
                    str(tree_dir), "HEAD"], cwd=str(main_repo.path), check=True)
    r = wt("clean", tree_dir, "--main", main_repo.path)
    assert r.returncode == 1 and "WORKTREE.md" in out(r)
    assert tree_dir.exists()  # 没被删


# ---------- clean ----------

def test_clean_refuses_dirty_tree(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "wip.md").write_text("half done\n", encoding="utf-8")
    r = wt("clean", tree_dir)
    assert r.returncode == 1 and "拒绝清理" in out(r)
    assert tree_dir.exists()  # 树没被动


def test_clean_removes_after_check_passes(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    r = wt("clean", tree_dir, "--delete-branch")
    assert r.returncode == 0, out(r)
    assert not tree_dir.exists()
    assert "已移除" in out(r)
    # 主区仓库完好：worktree list 只剩主区
    import subprocess
    lst = subprocess.run(["git", "worktree", "list"], cwd=str(main_repo.path),
                         capture_output=True, text=True)
    assert str(tree_dir) not in lst.stdout


def test_clean_force_skips_check(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "wip.md").write_text("x\n", encoding="utf-8")
    r = wt("clean", tree_dir, "--force")
    assert r.returncode == 0 and "--force" in out(r)
    assert not tree_dir.exists()
