# Installing the multi-terminal git tools

Requirements: Git 2.40 or later (`land-to-main.sh` uses `merge-tree --merge-base`), bash 4.4
or later for the pre-commit hook (macOS: `brew install bash`), Python 3.8 or later for the
git safety gate and its tests. The pre-commit hook also needs the
[pre-commit](https://pre-commit.com) framework (`pip install pre-commit`) and a
`.pre-commit-config.yaml` in your repo.

The commands below use two paths: `/path/to/this/repo` is where you downloaded this
collection, and `/path/to/your/repo` is the repo you are installing into.

## The scripts

Copy `bin/` anywhere on your PATH, or into your repo as `scripts/`:

```bash
mkdir -p /path/to/your/repo/scripts
cp /path/to/this/repo/multi-terminal-git/bin/*.sh /path/to/your/repo/scripts/
chmod +x /path/to/your/repo/scripts/*.sh
```

If your repo might be checked out on Linux or WSL, add `*.sh text eol=lf` to its
`.gitattributes`. A CRLF copy of these scripts runs in Git Bash but fails under Linux bash.

`land-to-main.sh` needs a remote (`origin` by default), and the PR branch name you give it
must be new. It pushes that branch; someone still merges the PR.

| Script | What it does | Touches the working tree? |
|---|---|---|
| `land-to-main.sh <pr-branch> <commit>...` | Rebuilds the named commits on the remote base and pushes them as a PR branch | No |
| `newwork.sh [<slug>] [--sparse]` | Drift report, fast-forwards local base, optionally a clean worktree beside the repo | Only the new worktree |
| `reap-worktrees.sh [--apply]` | Lists (or removes, with `--apply`) worktrees that are fully pushed, clean apart from churn, unlocked, idle, and hold no ignored files a tool can't rebuild | Only reaped worktrees |

## The pre-commit hook

This hook runs your `pre-commit` checks without stashing anyone's work. It needs the
framework and a `.pre-commit-config.yaml`. Without the framework it refuses every commit;
set `NOSTASH_ALLOW_NO_PRECOMMIT=1` to commit unchecked.

```bash
cp /path/to/this/repo/multi-terminal-git/hooks/pre-commit-nostash.sh /path/to/your/repo/.git/hooks/pre-commit
chmod +x /path/to/your/repo/.git/hooks/pre-commit
```

Do not run `pre-commit install` afterwards: it overwrites this hook with the stashing one.

## The git safety gate (Claude Code hook)

As a plugin, run in the project your sessions share (Claude Code 2.1.292 or later):

```bash
claude plugin install git-safety-gate --scope project --marketplace daharmattan1/claude-code-harness-patterns
```

This adds the plugin to the project's `.claude/settings.json`, so it leaves your other hooks alone.
Without `--scope project` it runs in every project you open. Use the plugin or the steps below,
not both, or the check runs twice.

By hand:

```bash
mkdir -p /path/to/your/repo/.claude/hooks
cp /path/to/this/repo/multi-terminal-git/hooks/git_safety_gate.py /path/to/your/repo/.claude/hooks/
```

Then register it in `.claude/settings.json`. If you also installed `../hooks/`, add this
entry to your existing `PreToolUse` array instead of pasting a second `hooks` block, which
would replace the first. The matcher needs both shell tools (git runs
from either) and the three tools that can create a worktree without a shell command:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell|EnterWorktree|Agent|Task",
        "hooks": [
          { "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/git_safety_gate.py\" 2>/dev/null || python \"$CLAUDE_PROJECT_DIR/.claude/hooks/git_safety_gate.py\"", "timeout": 10 }
        ]
      }
    ]
  }
}
```

The command tries `python3` and then `python`, because a machine often has only one of them.

### Settings

Set these in the `env` block of `.claude/settings.json`, or in the shell that starts Claude Code.

| Variable | Effect | Default |
|---|---|---|
| `GIT_GATE_STRICT=1` | Also refuses commands that throw away unsaved work: `git reset --hard`, `git clean -f`, `git stash`, `git checkout -f`, `git checkout -- .`, `git checkout <file>`, and `git restore` of the working tree | off, so all of these pass |
| `GIT_GATE_WORKTREE=ask` | Claude Code asks you about a new worktree instead of refusing it. An agent can't approve its own | refuse |
| `ALLOW_NEW_WORKTREE=1` | Lets worktrees be created without asking | off |

The likely cause of the March 20 loss was a forced checkout or a stash. `git checkout -f <branch>` is
refused either way, but a stash passes unless strict is on.

### What still gets past

- **Git run by something else.** A script, Makefile, alias, `eval` or `python -c` that runs git is not read.
- **A branch name piped into `xargs`.** The name isn't in the command, so there is nothing to check.
- **Everything in the strict list,** until you turn strict on.
- **Anything outside Claude Code.** Your own terminal, an editor's git panel and other agents don't run this hook.
- **A broken hook.** If the script crashes or Python is missing, the command goes ahead.
- **An agent that opts itself in.** `ALLOW_NEW_WORKTREE=1 git worktree add` works from inside a command. `GIT_GATE_WORKTREE=ask` closes that.

## Running the reaper on a schedule

A worktree with ignored files that a tool can't rebuild is kept and listed by name. `--drop-ignored`
removes those too, and the files with them. `REAP_REBUILDABLE` is the list of what counts as
rebuildable (`node_modules`, `.venv`, `dist` and so on). A folder git can't read is also kept.

The reaper is a dry run unless you pass `--apply`. Run it by hand first and read the report.

cron (Linux), every Monday at 08:30:

```cron
30 8 * * 1 cd /path/to/repo && bash scripts/reap-worktrees.sh --apply >> ~/reap-worktrees.log 2>&1
```

launchd (macOS): a `~/Library/LaunchAgents/local.reap-worktrees.plist` whose
`ProgramArguments` are `/bin/bash -c "cd /path/to/repo && scripts/reap-worktrees.sh --apply"`
and whose `StartCalendarInterval` is `Weekday 1, Hour 8, Minute 30`.

systemd (user timer): a `reap-worktrees.service` with
`ExecStart=/bin/bash -c 'cd /path/to/repo && scripts/reap-worktrees.sh --apply'` and a
matching `reap-worktrees.timer` with `OnCalendar=Mon 08:30`.

Windows Task Scheduler (a per-user task; no elevation needed):

```powershell
schtasks /Create /TN ReapWorktrees /SC WEEKLY /D MON /ST 08:30 /TR "\"C:\Program Files\Git\bin\bash.exe\" -lc 'cd /c/path/to/repo && scripts/reap-worktrees.sh --apply'"
```

## Running the tests

From the root of this repo (the tests are not copied into your repo):

```bash
bash multi-terminal-git/tests/run.sh          # the scripts, against throwaway repos
python -m pytest multi-terminal-git/tests     # the git safety gate
```

`run.sh` creates throwaway repos, bare origins and worktrees under `TMPDIR` (default
`/tmp`) and deletes them on exit. It never touches your own repos.
