# Run many Claude Code sessions on one git branch without losing work

On March 20, 2026, one session switched branches and every other session's unsaved work was gone, fourteen phases of a newsletter rebuild included. I wrote down a rule telling every session not to do that, and the next day it happened again anyway. So I turned the rule into code that blocks the command before it runs.

I run dozens of Claude Code sessions at once on one copy of a project and one git branch. When that many AI sessions share one copy, a single git command from one of them can wipe out everyone else's unsaved work. This is the code that keeps them out of each other's way.

## Install the git check

Run this in the project your sessions share:

```bash
claude plugin install git-safety-gate --scope project --marketplace daharmattan1/claude-code-harness-patterns
```

It needs Claude Code 2.1.292 or later and Python 3.8 or later. `--scope project` keeps it to this one project. Without it, the check runs in every project you open, including the ones where you work alone and want to switch branches. For an older Claude Code, or to read the file before you use it, [install it by hand](multi-terminal-git/INSTALL.md#the-git-safety-gate-claude-code-hook).

| A session tries to | What happens |
|---|---|
| Switch to a branch that already exists (`git checkout main`, `gh pr checkout 12`) | Refused |
| Push to main or master | Refused |
| Create a worktree | Refused, or you get asked if you set `GIT_GATE_WORKTREE=ask` |
| Throw away unsaved work (`git reset --hard`, `git stash`, `git clean -f`) | **Allowed** until you set `GIT_GATE_STRICT=1` |
| Start a new branch, restore a file, commit, or push another branch | Allowed |

It can't see git commands hidden inside other scripts. [What still gets past](multi-terminal-git/INSTALL.md#what-still-gets-past) has the full list.

## The rest of the git folder

[multi-terminal-git/](multi-terminal-git/) also has:

- A commit check that only looks at the files being committed and never hides anyone else's work.
- A script that puts finished work onto main without touching anyone's files.
- A cleanup script for the extra project copies (git calls them worktrees) that were filling my disk, 119 of them at about 23 GB.
- [The rules I give every session](multi-terminal-git/AGENT_RULES.md), and [every incident behind them](multi-terminal-git/INCIDENTS.md), with its date.

## Also here

These are for a different problem: agents are confident about their own work in a way that isn't earned. One graded its own essays 84 to 89 out of 100, and a real review gave them 71.

- **[hooks/](hooks/)** checks an agent's work before it ships. The agent that writes a draft can't run commands, so a different step publishes it, and that step can hold back a long draft nobody else has reviewed.
- **[specialist-memory/](specialist-memory/)** gives a subagent a memory you can check. A lesson only counts as used if the subagent can quote the work it shaped. In October mine claimed it had used its lessons 351 times and could show me 66.
- **[prd-loop/](prd-loop/)** is a plan file an agent can pick back up after it forgets everything. It comes with templates and a review step that sends a big plan to two other AI models before it runs.

The hooks here only log until you turn them on, and I still run the two publishing checks that way.

## What Claude Code now does itself

Checked against the Claude Code docs on December 23, 2026.

| Claude Code has | What this repo adds |
|---|---|
| [Worktrees](https://code.claude.com/docs/en/worktrees) that give each session its own copy. If yours can work that way, you may not need this repo. | Sessions that stay together in one copy, on one branch. |
| [Cleanup](https://code.claude.com/docs/en/worktrees#clean-up-worktrees) of the worktrees it made. It doesn't count ignored files such as `.env`, so those can be lost. | Cleanup of worktrees you made by hand, which keeps any that hold ignored files and names them. |
| [`memory`](https://code.claude.com/docs/en/sub-agents#enable-persistent-memory) for subagents, which the subagent edits itself. | A separate session saves the notes, and a rule needs a quote to count as used. |
| [`/goal`](https://code.claude.com/docs/en/goal), where a second model decides from the conversation whether the work is done. It doesn't open files itself. | A plan file that outlives the session, with checks on what is on disk. |
| [`onFailure: "block"`](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails), which refuses a command when its hook crashes. | The Claude Code hooks here let the command through if they break. If you install by hand, you can set this to refuse when a hook can't start. |

## Requirements and license

You need Claude Code and Python 3.8+ (pytest to run the tests). The git scripts also need git 2.40+ and bash 4.4+, and the plan review needs the Codex and Gemini command-line tools.

Code is MIT ([LICENSE](LICENSE)) and docs are CC BY 4.0 ([LICENSE-docs](LICENSE-docs)).

---

Built by Victor Sowers.
