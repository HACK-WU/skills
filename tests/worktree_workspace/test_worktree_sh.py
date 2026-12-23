# -*- coding: utf-8 -*-
"""worktree.sh 对外契约测试：plan / new / status / check / clean 与负向路径（含防误入库链路）。"""
import subprocess
from pathlib import Path


def out(r):
    return r.stdout + r.stderr


def git_in(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], check=True,
                          capture_output=True, text=True).stdout


def meta_md(tree_dir):
    """新版自述所在路径：本树私有 gitdir/WORKTREE.md。"""
    gd = git_in(tree_dir, "rev-parse", "--path-format=absolute", "--git-dir").strip()
    return Path(gd) / "WORKTREE.md"


def commit_all(repo, msg="test commit"):
    git_in(repo, "add", "-A")
    git_in(repo, "-c", "user.name=t", "-c", "user.email=t@e", "-c", "commit.gpgsign=false",
           "commit", "-qm", msg)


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
    # 自述在私有 gitdir，不进工作区；status --porcelain 完全看不见
    assert meta_md(tree_dir).is_file()
    assert not (tree_dir / "WORKTREE.md").exists()
    assert str(meta_md(tree_dir)) in out(r)
    assert git_in(tree_dir, "status", "--porcelain") == ""
    # 只读物料且已被忽略 = symlink 指向主区
    link = tree_dir / "AGENTS.md"
    assert link.is_symlink() and Path(link.resolve()).parent == main_repo.path
    assert (tree_dir / ".web-index").is_symlink()
    # 只读物料但未被 .gitignore 忽略（fixture 的 ui-tools）→ 拒绝造未忽略软链
    assert not (tree_dir / "ui-tools").is_symlink()
    assert "ui-tools" in meta_md(tree_dir).read_text(encoding="utf-8")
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
    body = meta_md(tree_dir).read_text(encoding="utf-8")
    for kw in ["工作区锚定", "REQ-42", "不代为提交", "git add -A", "git -C"]:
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
    body = meta_md(tree_dir).read_text(encoding="utf-8")
    assert "无需合流" in body  # 探针树不给 merge 伪命令


# ---------- status ----------

def test_status_reports_both_sides(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    r = wt("status", tree_dir)
    assert r.returncode == 0, out(r)
    t = out(r)
    assert "本树" in t and "主区" in t and "别动它" in t
    assert "自述文件" in t and str(meta_md(tree_dir)) in t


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
    md_file = meta_md(tree_dir)
    r = wt("clean", tree_dir, "--delete-branch")
    assert r.returncode == 0, out(r)
    assert not tree_dir.exists()
    assert not md_file.exists()  # 私有 gitdir 内自述随 worktree remove 一并清除
    assert "已移除" in out(r)
    # 主区仓库完好：worktree list 只剩主区
    lst = subprocess.run(["git", "worktree", "list"], cwd=str(main_repo.path),
                         capture_output=True, text=True)
    assert str(tree_dir) not in lst.stdout


def test_clean_force_skips_check(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "wip.md").write_text("x\n", encoding="utf-8")
    r = wt("clean", tree_dir, "--force")
    assert r.returncode == 0 and "--force" in out(r)
    assert not tree_dir.exists()


# ---------- 防误入库链路（P0-1 / P0-2 / P0-3 / P1-1 回归） ----------

def commit_staged(repo, msg):
    git_in(repo, "-c", "user.name=t", "-c", "user.email=t@e", "-c", "commit.gpgsign=false",
           "commit", "-qm", msg)


def test_new_skips_unignored_symlink_with_trailing_slash_rule(wt, main_repo, tree_dir):
    """复刻事故前提：.gitignore 写 CodeWikiHub/（尾斜杠只挡目录）时，禁止建同名软链；改成无尾斜杠后可接。"""
    p = main_repo.path
    (p / "CodeWikiHub").mkdir()
    (p / "CodeWikiHub" / "doc.md").write_text("wiki\n", encoding="utf-8")
    gi = (p / ".gitignore").read_text(encoding="utf-8") + "\nCodeWikiHub/\n"
    (p / ".gitignore").write_text(gi, encoding="utf-8")
    (p / ".worktree-materials.md").write_text("CodeWikiHub\treadonly\n", encoding="utf-8")
    git_in(p, "add", ".gitignore", ".worktree-materials.md")
    commit_staged(p, "manifest + trailing-slash ignore")

    t1 = tree_dir.parent / "hub1"
    r1 = wt("new", "hub1", "--main", p, "--path", t1)
    assert r1.returncode == 0, out(r1)
    assert not (t1 / "CodeWikiHub").is_symlink()
    assert "已跳过 symlink" in meta_md(t1).read_text(encoding="utf-8")

    (p / ".gitignore").write_text(gi.replace("CodeWikiHub/", "CodeWikiHub"), encoding="utf-8")
    git_in(p, "add", ".gitignore")
    commit_staged(p, "ignore symlink too")
    t2 = tree_dir.parent / "hub2"
    r2 = wt("new", "hub2", "--main", p, "--path", t2, "--base", "HEAD")
    assert r2.returncode == 0, out(r2)
    assert (t2 / "CodeWikiHub").is_symlink()
    assert (t2 / "CodeWikiHub").resolve() == p / "CodeWikiHub"
    assert git_in(t2, "status", "--porcelain") == ""
    assert wt("check", t2).returncode == 0


def test_check_rejects_untracked_nonignored_symlink_and_worktree_md(wt, main_repo, tree_dir):
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    # 非悬空软链（[2] 不会报），只因未跟踪且未忽略就必须被 [1] 拦下
    (tree_dir / "rogue-link").symlink_to(main_repo.path / "AGENTS.md")
    r1 = wt("check", tree_dir)
    assert r1.returncode == 1 and "rogue-link" in out(r1)
    (tree_dir / "rogue-link").unlink()

    (tree_dir / "WORKTREE.md").write_text("legacy or planted\n", encoding="utf-8")
    r2 = wt("check", tree_dir)
    assert r2.returncode == 1 and "WORKTREE.md" in out(r2)


def test_check_blocks_merge_on_committed_pollution(wt, main_repo, tree_dir):
    """复刻 c3458661：git add -A 把 dist 软链和根 WORKTREE.md 提交后，check 必须拦截且不输出 merge 命令。"""
    p = main_repo.path
    (p / "dist").mkdir()
    assert wt("new", "feat-x", "--main", p, "--path", tree_dir).returncode == 0
    (tree_dir / "dist").symlink_to(p / "dist")
    (tree_dir / "WORKTREE.md").write_text("copied self-doc\n", encoding="utf-8")
    git_in(tree_dir, "add", "-A")
    commit_staged(tree_dir, "feat: accidental pollution")
    tracked = git_in(tree_dir, "ls-files", "-s")
    assert "120000" in tracked and "WORKTREE.md" in tracked

    r = wt("check", tree_dir)
    assert r.returncode == 1, out(r)
    assert "已拦截合流命令" in out(r)
    assert "dist" in out(r) and "WORKTREE.md" in out(r)
    assert "merge feat/" not in out(r) and f'git -C "{p}" merge' not in out(r)
    c = wt("clean", tree_dir)
    assert c.returncode == 1 and tree_dir.exists()


def test_check_allows_base_inherited_symlink_and_worktree_md_dir(wt, main_repo, tree_dir):
    """基线继承的特殊字符软链、以及分支新增 WORKTREE.md/ 目录，都不应被误报为污染。"""
    p = main_repo.path
    for name in ("keep-link", 'has"quote', "tab\tname"):
        (p / name).symlink_to("rules/r1.md")
    git_in(p, "add", "keep-link", 'has"quote', "tab\tname")
    commit_staged(p, "base symlinks with special chars")
    assert wt("new", "feat-x", "--main", p, "--path", tree_dir, "--base", "HEAD").returncode == 0
    (tree_dir / "WORKTREE.md").mkdir()
    (tree_dir / "WORKTREE.md" / "readme.txt").write_text("dir not file\n", encoding="utf-8")
    (tree_dir / "feature.py").write_text("x = 1\n", encoding="utf-8")
    git_in(tree_dir, "add", "-A")
    commit_staged(tree_dir, "real feature")

    r = wt("check", tree_dir)
    assert r.returncode == 1  # 仅因分支未合流
    assert "误入库审计已过" in out(r) and "已拦截合流命令" not in out(r)


def test_new_ignores_untracked_manifest_draft(wt, main_repo, tree_dir):
    """P1-1：主区未提交清单草稿/未提交修改不生效（告警）；提交入库后树内已入库版本才生效。"""
    p = main_repo.path
    (p / "custom-hub").mkdir()
    (p / ".gitignore").write_text(
        (p / ".gitignore").read_text(encoding="utf-8") + "\ncustom-hub\n", encoding="utf-8")
    git_in(p, "add", ".gitignore")
    commit_staged(p, "ignore custom-hub")

    (p / ".worktree-materials.md").write_text("custom-hub\treadonly\n", encoding="utf-8")
    t1 = tree_dir.parent / "draft-a"
    r1 = wt("new", "draft-a", "--main", p, "--path", t1)
    assert r1.returncode == 0, out(r1)
    assert "忽略该草稿" in out(r1)
    assert not (t1 / "custom-hub").is_symlink()

    git_in(p, "add", ".worktree-materials.md")
    commit_staged(p, "track manifest")
    t2 = tree_dir.parent / "draft-b"
    r2 = wt("new", "draft-b", "--main", p, "--path", t2, "--base", "HEAD")
    assert r2.returncode == 0, out(r2)
    assert (t2 / "custom-hub").is_symlink()
    assert (t2 / "custom-hub").resolve() == p / "custom-hub"

    # 已入库清单在主区被改脏未提交 → 告警 + 仍用树内已提交版本
    (p / ".worktree-materials.md").write_text("custom-hub\ttask\n", encoding="utf-8")
    t3 = tree_dir.parent / "draft-c"
    r3 = wt("new", "draft-c", "--main", p, "--path", t3, "--base", "HEAD")
    assert r3.returncode == 0, out(r3)
    assert "有未提交修改" in out(r3) and (t3 / "custom-hub").is_symlink()


def test_clean_migrates_unignored_legacy_worktree_md(wt, main_repo, tree_dir):
    """旧树根未忽略的合法 WORKTREE.md 由 clean 自动迁入私有 gitdir 再清理，不陷入删文件后身份拒绝的死路。"""
    subprocess.run(["git", "-C", str(main_repo.path), "worktree", "add", "-q", "-b",
                    "legacy-tree", str(tree_dir), "HEAD"], check=True)
    legacy_body = f"# WORKTREE.md（工作树自述）\n\n| 项 | 值 |\n|---|---|\n| 本树路径 | `{tree_dir}` |\n"
    (tree_dir / "WORKTREE.md").write_text(legacy_body, encoding="utf-8")
    assert not meta_md(tree_dir).exists()
    expected_meta = meta_md(tree_dir)

    r = wt("clean", tree_dir, "--delete-branch")
    assert r.returncode == 0, out(r)
    assert "迁入本树私有 git 目录" in out(r)
    assert not tree_dir.exists()
    assert not expected_meta.exists()


def test_clean_force_does_not_follow_symlinks_to_main(wt, main_repo, tree_dir):
    """实证回答：clean --force 只删树目录，不顺着软链删主区目标内容。"""
    target = main_repo.path / "CodeWikiHub"
    target.mkdir(exist_ok=True)
    (target / "kb.json").write_text('{"kb": 1}\n', encoding="utf-8")
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "CodeWikiHub").rmdir()  # task 类默认新建了空目录，先移除再放测试软链
    (tree_dir / "CodeWikiHub").symlink_to(target)
    (tree_dir / "uncommitted.txt").write_text("tree-only wip\n", encoding="utf-8")

    r = wt("clean", tree_dir, "--force")
    assert r.returncode == 0, out(r)
    assert not tree_dir.exists()
    assert (target / "kb.json").read_text(encoding="utf-8") == '{"kb": 1}\n'


def test_clean_blocks_tracked_modification_in_plans(wt, main_repo, tree_dir):
    """任务态目录只豁免未跟踪项；已跟踪文件的未提交修改不得被豁免后被 --force 强删。"""
    p = main_repo.path
    (p / ".plans").mkdir(exist_ok=True)
    (p / ".plans" / "tracked-note.md").write_text("base\n", encoding="utf-8")
    git_in(p, "add", ".plans/tracked-note.md")
    commit_staged(p, "tracked file in .plans")
    assert wt("new", "feat-x", "--main", p, "--path", tree_dir, "--base", "HEAD").returncode == 0
    (tree_dir / ".plans" / "tracked-note.md").write_text("uncommitted edit\n", encoding="utf-8")

    r = wt("clean", tree_dir, "--delete-branch")
    assert r.returncode == 1 and "拒绝清理" in out(r)
    assert "tracked-note.md" in out(r)
    assert (tree_dir / ".plans" / "tracked-note.md").read_text(encoding="utf-8") == "uncommitted edit\n"


def test_worktree_md_has_no_static_merge_and_branch_injection_blocked(wt, main_repo, tree_dir, tmp_path):
    """自述代码块不预印可执行 merge 命令；含 shell 元字符的 --branch 在建树前拒绝。"""
    marker = tmp_path / "pwned"
    bad_branch = f"feat/$(touch${{IFS}}{marker})"
    rb = wt("new", "inj", "--main", main_repo.path, "--path", tree_dir, "--branch", bad_branch)
    assert rb.returncode == 2 and not marker.exists()
    assert not tree_dir.exists()

    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    body = meta_md(tree_dir).read_text(encoding="utf-8")
    assert "\ngit -C" not in body and "merge feat/feat-x" not in body
    assert "误入库审计已过" in body


def test_worktree_git_dir_ignores_external_git_dir_env(script_path, main_repo, tree_dir, tmp_path):
    """环境注入 GIT_DIR 指向主区时，脚本仍解析本树私有 gitdir，且 clean 不误认其他手工树。"""
    import os
    env = dict(os.environ, GIT_DIR=str(main_repo.path / ".git"))
    cmd = ["bash", str(script_path)]

    def run_env(*args):
        return subprocess.run(cmd + [str(a) for a in args], env=env,
                              capture_output=True, text=True, timeout=60)

    r1 = run_env("new", "env-t", "--main", main_repo.path, "--path", tree_dir)
    assert r1.returncode == 0, out(r1)
    real_meta = meta_md(tree_dir)
    assert real_meta.is_file() and not (main_repo.path / ".git" / "WORKTREE.md").exists()

    manual = tmp_path / "manual-tree"
    git_in(main_repo.path, "worktree", "add", "-q", "--detach", str(manual), "HEAD")
    rc_manual = run_env("clean", manual, "--force")
    assert rc_manual.returncode == 1 and manual.exists()  # 不因共享 .git/WORKTREE.md 误判而放行

    rc_clean = run_env("clean", tree_dir, "--delete-branch")
    assert rc_clean.returncode == 0, out(rc_clean)
    assert not real_meta.exists()


def test_check_cherry_picked_branch_reports_no_merge_needed(wt, main_repo, tree_dir):
    """提交被 cherry-pick 进主区（SHA 不同但补丁等价）时，[4] 不再建议重复 merge。"""
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "cherry-only.txt").write_text("x\n", encoding="utf-8")
    git_in(tree_dir, "add", "cherry-only.txt")
    commit_staged(tree_dir, "feat: cherry target")
    # 主区先推进一笔使 cherry-pick 后的 commit SHA 不同，但 patch-id 等价
    (main_repo.path / "main-advance.txt").write_text("advance\n", encoding="utf-8")
    git_in(main_repo.path, "add", "main-advance.txt")
    commit_staged(main_repo.path, "main side advance")
    git_in(main_repo.path, "-c", "user.name=t", "-c", "user.email=t@e",
           "-c", "commit.gpgsign=false", "cherry-pick", "feat/feat-x")

    r = wt("check", tree_dir)
    assert "无需 merge" in out(r) and "merge feat/feat-x" not in out(r)
    c = wt("clean", tree_dir)
    assert c.returncode == 0, out(c)  # 非 force 体检通过可清树，未 -D 的分支保留


def test_check_git_subcommand_failures_are_fail_closed(wt, script_path, main_repo, tree_dir, tmp_path):
    """git cherry / git diff 返回非零时不得被管道或 || true 吞成「等价已合入/无问题」，check 与 clean 都拒绝放行。"""
    import os
    import shutil
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    (tree_dir / "ahead.txt").write_text("x\n", encoding="utf-8")
    git_in(tree_dir, "add", "ahead.txt")
    commit_staged(tree_dir, "feat: ahead commit")
    real_git = shutil.which("git")

    for subcmd, marker in (("cherry", "无法执行 git cherry"), ("diff", "误入库审计执行失败")):
        fakebin = tmp_path / f"fakebin-{subcmd}"
        fakebin.mkdir()
        wrapper = fakebin / "git"
        wrapper.write_text(
            f'#!/usr/bin/env bash\nfor a in "$@"; do [ "$a" = "{subcmd}" ] && exit 128; done\n'
            f'exec "{real_git}" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        env = dict(os.environ, PATH=f"{fakebin}:{os.environ['PATH']}")

        r = subprocess.run(["bash", str(script_path), "check", str(tree_dir)],
                           env=env, capture_output=True, text=True)
        assert r.returncode == 1, out(r)
        assert marker in out(r)
        assert "体检通过" not in out(r) and "merge feat/feat-x" not in out(r) and "无需 merge" not in out(r)

        c = subprocess.run(["bash", str(script_path), "clean", str(tree_dir)],
                           env=env, capture_output=True, text=True)
        assert c.returncode == 1 and tree_dir.exists()


def test_corrupted_git_index_blocks_nonforce_clean_preserving_untracked(wt, main_repo, tree_dir):
    """真实损坏树 index 使 git status 退非零：check 与非 force clean 必须 fail-closed，未跟踪未回流文件原样保留。"""
    assert wt("new", "feat-x", "--main", main_repo.path, "--path", tree_dir).returncode == 0
    wip = tree_dir / "wip-untracked.txt"
    wip.write_text("not yet回流的重要产物\n", encoding="utf-8")
    git_dir = Path(git_in(tree_dir, "rev-parse", "--path-format=absolute", "--git-dir").strip())
    (git_dir / "index").write_bytes(b"broken-index")

    r = wt("check", tree_dir)
    assert r.returncode == 1 and "git status 执行失败" in out(r)
    assert "✅ [1]" not in out(r) and "🟢 体检通过" not in out(r)

    c = wt("clean", tree_dir)
    assert c.returncode == 1 and tree_dir.exists()
    assert wip.read_text(encoding="utf-8") == "not yet回流的重要产物\n"
