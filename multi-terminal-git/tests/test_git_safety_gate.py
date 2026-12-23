"""Tests for git_safety_gate.py. Run: pytest multi-terminal-git/tests

Each case named `bug_*` is a bypass or over-block found in an earlier version of this gate.
Each `allow_*` case is a negative control: a command the gate must let through.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hooks"))
import git_safety_gate as gate  # noqa: E402

GATE = os.path.join(os.path.dirname(__file__), "..", "hooks", "git_safety_gate.py")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("ALLOW_NEW_WORKTREE", raising=False)
    monkeypatch.delenv("GIT_GATE_STRICT", raising=False)
    monkeypatch.delenv("GIT_GATE_WORKTREE", raising=False)


def bash(cmd):
    return gate.check({"tool_name": "Bash", "tool_input": {"command": cmd}})


def pwsh(cmd):
    return gate.check({"tool_name": "PowerShell", "tool_input": {"command": cmd}})


def denied(out):
    return bool(out) and out["hookSpecificOutput"]["permissionDecision"] == "deny"


# ---- bypasses found in earlier versions -------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "cd sub && git checkout main",             # bug: only commands starting with git were checked
    "git -C ../other checkout main",            # bug: -C hid the subcommand
    "git push -u origin main",                  # bug: regex missed flags before the remote
    "git push origin HEAD:main",                # bug: regex missed refspecs
    "git push origin +feature:refs/heads/main",
    'bash -c "git checkout main"',
    "FOO=1 git switch master",
    'git push origin main "oops',               # unbalanced quote must still be checked
])
def test_bug_bypasses_are_denied(cmd):
    assert denied(bash(cmd)), cmd


@pytest.mark.parametrize("cmd", [
    "git checkout main -- README.md",           # bug: file restore was treated as a switch
    "git checkout HEAD~1 -- src/app.py",
    "git commit -m 'never run git checkout main here'",   # bug: quoted text was matched
    "gh pr create --body 'step 1: git worktree add ../x'",
    "cat > note.md <<'EOF'\nrun git worktree add ../x, then git checkout main\nEOF",  # bug: heredoc body
    # A body line that IS a command in form must still be data: only stripping saves it.
    "cat > note.md <<'EOF'\ngit checkout main\ngit worktree add ../x\nEOF",
    "cat <<-EOF > note.md\n\tgit push origin main\n\tEOF",
])
def test_bug_over_blocks_are_allowed(cmd):
    assert bash(cmd) is None, cmd


# ---- worktrees -----------------------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "git worktree add ../wt -b work/x",
    "bash scripts/newwork.sh my-slug",          # bug: the gate looked for a flag newwork does not have
    "scripts/newwork.sh my-slug --sparse",
])
def test_worktree_creation_denied(cmd):
    assert denied(bash(cmd)), cmd


def test_newwork_without_slug_is_a_drift_report():
    assert bash("bash scripts/newwork.sh") is None


def test_allow_new_worktree_prefix():
    assert bash("ALLOW_NEW_WORKTREE=1 git worktree add ../wt") is None


def test_allow_new_worktree_env(monkeypatch):
    monkeypatch.setenv("ALLOW_NEW_WORKTREE", "1")
    assert bash("git worktree add ../wt") is None


def test_enter_worktree_tool_denied():
    assert denied(gate.check({"tool_name": "EnterWorktree", "tool_input": {}}))


def test_subagent_worktree_isolation_denied():
    assert denied(gate.check({"tool_name": "Agent", "tool_input": {"isolation": "worktree"}}))
    assert gate.check({"tool_name": "Agent", "tool_input": {"prompt": "x"}}) is None


# ---- PowerShell ----------------------------------------------------------------------

def test_powershell_switch_denied():
    assert denied(pwsh("Set-Location sub; git checkout main"))


def test_powershell_herestring_is_data():
    assert pwsh("$m = @'\ngit checkout main\n'@\ngit commit -m $m") is None


def test_powershell_windows_paths_survive():
    assert pwsh(r"git -C C:\repo\sub status") is None


# ---- strict mode -----------------------------------------------------------------------

STRICT = ["git reset --hard", "git clean -fd", "git stash", "git stash push -m wip",
          "git stash -m wip", "git stash --patch", "git stash --keep-index",
          "git restore src/a.py", "git restore --staged --worktree a.py", "git checkout -- .",
          "git checkout ."]


@pytest.mark.parametrize("cmd", STRICT)
def test_strict_off_by_default(cmd):
    assert bash(cmd) is None, cmd


@pytest.mark.parametrize("cmd", STRICT)
def test_strict_on_denies(monkeypatch, cmd):
    monkeypatch.setenv("GIT_GATE_STRICT", "1")
    assert denied(bash(cmd)), cmd


@pytest.mark.parametrize("cmd", ["git stash list", "git stash show -p", "git stash pop", "git restore --staged a.py",
                                 "git reset --soft HEAD~1", "git clean -n"])
def test_strict_allows_non_destructive(monkeypatch, cmd):
    monkeypatch.setenv("GIT_GATE_STRICT", "1")
    assert bash(cmd) is None, cmd


# ---- negative controls ---------------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    "git status", "git checkout -b feature/x", "git switch -c feature/x",
    "git push origin feature/x", "git log --oneline main",
    "git diff main...HEAD", "git commit -m 'msg' -- a.py b.py", "ls && git fetch origin",
])
def test_ordinary_commands_allowed(cmd):
    assert bash(cmd) is None, cmd


def test_other_tools_ignored():
    assert gate.check({"tool_name": "Read", "tool_input": {"file_path": "x"}}) is None


# ---- the real process ----------------------------------------------------------------

def run_gate(stdin):
    return subprocess.run([sys.executable, GATE], input=stdin, capture_output=True, text=True)


def test_subprocess_deny_shape():
    p = run_gate(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git checkout main"}}))
    assert p.returncode == 0
    assert json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("stdin", ["", "not json", "[1,2]"])
def test_subprocess_fails_open(stdin):
    p = run_gate(stdin)
    assert p.returncode == 0 and p.stdout == ""


# ---- pushes with no refspec push the CURRENT branch -------------------------------------

def git_repo(path, branch):
    subprocess.run(["git", "init", "-q", "-b", branch, str(path)], check=True)
    return str(path)


def bash_in(cmd, cwd):
    return gate.check({"tool_name": "Bash", "cwd": cwd, "tool_input": {"command": cmd}})


@pytest.mark.parametrize("cmd", ["git push", "git push origin", "git push -u origin HEAD", "git push origin @"])
def test_bare_push_from_main_denied(tmp_path, cmd):
    assert denied(bash_in(cmd, git_repo(tmp_path / "r", "main"))), cmd


@pytest.mark.parametrize("cmd", ["git push", "git push origin", "git push -u origin HEAD"])
def test_bare_push_from_feature_allowed(tmp_path, cmd):
    assert bash_in(cmd, git_repo(tmp_path / "r", "feature-x")) is None, cmd


@pytest.mark.parametrize("cmd", ["git push --all origin", "git push --mirror origin"])
def test_push_all_and_mirror_denied(tmp_path, cmd):
    assert denied(bash_in(cmd, git_repo(tmp_path / "r", "feature-x"))), cmd


def test_dash_c_points_the_branch_lookup(tmp_path):
    feature = git_repo(tmp_path / "f", "feature-x")
    main_repo = git_repo(tmp_path / "m", "main")
    assert denied(bash_in("git -C %s push" % main_repo.replace("\\", "/"), feature))


# ---- 2026-12: login shells, keywords, wrappers, gh ---------------------------------------

@pytest.mark.parametrize("cmd", [
    'bash -lc "git checkout main"',             # bug: only a bare -c was recognized
    'bash -o pipefail -ec "git push origin main"',
    "if true; then git checkout main; fi",       # bug: the keyword was read as the command
    "for i in 1 2; do git switch main; done",
    "if git checkout main; then ls; fi",
    "false || { git checkout main; }",
    "! git checkout main",
    "timeout 60 git push origin main",           # bug: the duration was read as the command
    "timeout -k 5 --signal=KILL 60 git push origin main",
    "sudo -u me git checkout main",
    "env -u X -i FOO=1 git checkout main",
    "nice -n 5 git checkout main",
    "/usr/bin/time -p git checkout main",
    "echo x | xargs -n 1 git push origin main",
    "gh pr checkout 12",                         # bug: gh switches the shared tree too
    "gh -R owner/repo pr checkout 12",
    "gh co 12",
])
def test_wrapped_commands_are_denied(cmd):
    assert denied(bash(cmd)), cmd


@pytest.mark.parametrize("cmd", [
    "timeout 60 git status", "if git diff --quiet; then echo clean; fi",
    'bash -lc "git status"', "command -v git", "bash scripts/check.sh -c main",
    "echo timeout 60 git push origin main", "gh pr view 12", "gh pr checkout --help",
    "git diff --name-only | xargs git checkout --",
])
def test_wrapped_ordinary_commands_are_allowed(cmd):
    assert bash(cmd) is None, cmd


def test_pwsh_command_without_quotes_is_denied():
    assert denied(pwsh("pwsh -NoProfile -Command git checkout main"))


# ---- restoring a file without `--` -------------------------------------------------------

@pytest.fixture
def repo_with_file(tmp_path):
    path = git_repo(tmp_path / "r", "work")
    for name in ("README.md", "both"):
        with open(os.path.join(path, name), "w") as f:
            f.write("x")
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "-C", path, "add", "."], check=True)
    subprocess.run(["git", "-C", path] + who + ["commit", "-qm", "x", "--no-verify"], check=True)
    subprocess.run(["git", "-C", path, "branch", "both"], check=True)
    os.mkdir(os.path.join(path, "sub"))
    return path


@pytest.mark.parametrize("cmd", ["git checkout README.md", "git checkout work README.md",
                                 "git checkout --theirs README.md"])
def test_file_restore_without_dashes_is_allowed(repo_with_file, cmd):   # bug: read as a branch
    assert bash_in(cmd, repo_with_file) is None


@pytest.mark.parametrize("cmd", [
    "git checkout both",                         # a file AND a branch: git takes the branch
    "git checkout work", "git checkout no-such-name",
    "git checkout --conflict merge work",
    "cd elsewhere && git checkout README.md",    # cannot see that folder, so do not guess
])
def test_anything_that_may_be_a_branch_is_still_denied(repo_with_file, cmd):
    assert denied(bash_in(cmd, repo_with_file)), cmd


def test_strict_still_denies_a_file_restore(monkeypatch, repo_with_file):
    monkeypatch.setenv("GIT_GATE_STRICT", "1")
    assert "discards uncommitted work" in str(bash_in("git checkout README.md", repo_with_file))


def test_cd_is_followed_for_a_bare_push(tmp_path):   # bug: checked the folder it started in
    feature = git_repo(tmp_path / "f", "feature-x")
    git_repo(tmp_path / "f" / "inner", "main")
    assert denied(bash_in("cd inner && git push", feature))
    assert bash_in("cd inner && ls", feature) is None


@pytest.mark.skipif(os.name != "nt", reason="Git Bash paths")
def test_git_bash_drive_paths_are_understood(tmp_path):
    main_repo = git_repo(tmp_path / "m", "main").replace("\\", "/")
    feature = git_repo(tmp_path / "f", "feature-x")
    assert denied(bash_in("git -C /%s%s push" % (main_repo[0].lower(), main_repo[2:]), feature))


# ---- GIT_GATE_WORKTREE=ask ---------------------------------------------------------------

def kind(out):
    return out["hookSpecificOutput"]["permissionDecision"] if out else None


def test_ask_mode_hands_worktrees_to_the_person(monkeypatch):
    monkeypatch.setenv("GIT_GATE_WORKTREE", "ask")
    assert kind(bash("git worktree add ../wt")) == "ask"
    assert kind(bash("ALLOW_NEW_WORKTREE=1 git worktree add ../wt")) == "ask"  # no opting itself in
    assert kind(gate.check({"tool_name": "EnterWorktree", "tool_input": {}})) == "ask"
    assert kind(gate.check({"tool_name": "Agent", "tool_input": {"isolation": "worktree"}})) == "ask"
    assert kind(bash("git worktree list")) is None


def test_ask_mode_never_softens_a_branch_switch(monkeypatch):
    monkeypatch.setenv("GIT_GATE_WORKTREE", "ask")
    assert kind(bash("git worktree add ../wt && git checkout main")) == "deny"


# ---- the plugin --------------------------------------------------------------------------

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PLUGIN = os.path.join(ROOT, "multi-terminal-git", "hooks")


def read_json(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return json.load(f)


def plugin_hook():
    entry, = read_json(PLUGIN, ".claude-plugin", "plugin.json")["hooks"]["PreToolUse"]
    return entry


def test_marketplace_points_at_the_plugin():
    entry, = read_json(ROOT, ".claude-plugin", "marketplace.json")["plugins"]
    assert os.path.samefile(os.path.join(ROOT, entry["source"]), PLUGIN)
    assert entry["name"] == read_json(PLUGIN, ".claude-plugin", "plugin.json")["name"]


def test_plugin_and_manual_install_watch_the_same_tools():
    with open(os.path.join(ROOT, "multi-terminal-git", "INSTALL.md"), encoding="utf-8") as f:
        assert '"matcher": "%s"' % plugin_hook()["matcher"] in f.read()


def find_sh():
    git = shutil.which("git")
    if os.name == "nt" and git:  # a bare "bash" can be the WSL launcher
        for rel in ("../bin/bash.exe", "../../bin/bash.exe"):
            cand = os.path.normpath(os.path.join(os.path.dirname(git), rel))
            if os.path.isfile(cand):
                return cand
    return shutil.which("sh")


@pytest.mark.parametrize("names", [("python3",), ("python",), ("python3", "python")])
def test_plugin_command_finds_python_under_either_name(tmp_path, names):
    """macOS and many Linux systems have only python3; Windows has python, plus a python3 that
    is a Microsoft Store stub exiting 49. Each case leaves a stub under the missing name."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("python3", "python"):
        real = '#!/bin/sh\nexec "%s" "$@"\n' % sys.executable.replace("\\", "/")
        stub = "#!/bin/sh\necho 'Python was not found' >&2\nexit 49\n"
        (bin_dir / name).write_text(real if name in names else stub, newline="\n")
        (bin_dir / name).chmod(0o755)
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=PLUGIN.replace("\\", "/"),
               PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git checkout main"}})
    p = subprocess.run([find_sh(), "-c", plugin_hook()["hooks"][0]["command"]],
                       input=payload, capture_output=True, text=True, env=env)
    assert p.returncode == 0, p.stderr
    assert denied(json.loads(p.stdout))
