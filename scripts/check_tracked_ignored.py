"""Fail if Git tracks a file that .gitignore says must never be committed.

Catches .venv/, __pycache__/, local databases and similar files that reached the
repository through `git add -f` or a GitHub web upload (web uploads ignore .gitignore).
Used by the pre-commit hook `no-tracked-ignored-files` and therefore by CI.
"""

from __future__ import annotations

import subprocess
import sys

MAX_LISTED = 20


def main() -> int:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--ignored", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    )
    files = result.stdout.splitlines()
    if not files:
        return 0
    print(f"{len(files)} tracked file(s) match .gitignore and must not be committed:")
    for name in files[:MAX_LISTED]:
        print(f"  {name}")
    if len(files) > MAX_LISTED:
        print(f"  ... and {len(files) - MAX_LISTED} more")
    print("Untrack them (the files stay on disk): git rm -r --cached <path>")
    return 1


if __name__ == "__main__":
    sys.exit(main())
