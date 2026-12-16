# Git, Command Line, and Linux Basics

## Git concepts
A repository stores project history. The working tree contains current files, the index (staging area) selects the next commit, and commits form a history graph. A branch is a movable reference to a commit. A remote is another repository location.

## Everyday Git workflow
```bash
git status
git switch -c feature/add-search
# edit files
git add path/to/changed-file
git commit -m "Add search feature"
git log --oneline --decorate -10
```

Use `git diff` before staging and `git diff --staged` before committing. Use `.gitignore` for generated files, secrets, caches, and local environments. Never commit `.env` or private credentials.

## Merge and rebase
Merge combines histories and can preserve branch structure. Rebase replays commits onto a new base and rewrites commit identifiers. Avoid rebasing commits that other people have already based work on unless the team explicitly coordinates it.

## Shell basics
The shell executes commands and connects them through pipes and redirection. Quote paths containing spaces. Prefer explicit paths for destructive operations. Use `&&` to run a second command only after success and inspect output before using recursive deletion or overwriting files.

## Common commands
- `pwd`: show current directory.
- `ls -la`: list files, including hidden files.
- `cd path`: change directory.
- `mkdir -p path`: create a directory tree.
- `cp source destination`: copy.
- `mv source destination`: move or rename.
- `grep -R pattern path`: search text recursively.
- `find path -type f`: find files.
- `cat file`: print a file.
- `less file`: page through a file.
- `curl -I URL`: inspect HTTP headers; only access destinations you are authorized to use.

## Linux process and permissions
Processes have IDs and users. `ps` lists processes; `top` or `htop` shows activity. File permissions control read, write, and execute access for owner, group, and others. Use the least permission required; avoid running every command as root.

## Environment and reproducibility
Use virtual environments for Python, lock dependencies where appropriate, and document setup commands. Keep runtime data and secrets outside source control. A README should explain prerequisites, install, test, run, configuration, and troubleshooting.
