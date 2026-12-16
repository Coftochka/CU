"""Update a review checkout at the start of a session."""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path


def update_checkout(directory: Path) -> str:
    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(directory), *args],
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            capture_output=True, text=True, check=False,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"Ошибка git {args[0]}.")
        return result.stdout.strip()

    upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if not upstream.startswith("origin/"):
        raise ValueError(f"Ветка отслеживает {upstream!r}. Ожидается ветка origin.")
    git("fetch", "--prune", "origin")
    ahead, behind = map(int, git("rev-list", "--left-right", "--count", "HEAD...@{upstream}").split())
    if ahead and behind:
        raise RuntimeError(f"Ветка разошлась с {upstream}: локально +{ahead}, на сервере +{behind}.")
    if behind:
        if git("status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError("На сервере есть обновление. Сначала сохрани правки в отслеживаемых файлах.")
        git("merge", "--ff-only", "@{upstream}")
        return f"Ветка обновлена из {upstream} на {behind} коммитов."
    if ahead:
        return f"Ветка включает {upstream} и содержит {ahead} дополнительных локальных коммитов."
    return f"Ветка совпадает с {upstream}."


def cmd_sync(args: argparse.Namespace) -> None:
    print(update_checkout(Path.cwd()))
