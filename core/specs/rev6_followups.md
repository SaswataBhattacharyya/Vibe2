# Rev 6 · follow-ups (P2, from Astra's closing pass, 2026-12-15)

Rev 6 is merged into `main`. These are minor and were left out of the closing pass on purpose.

1. **Relocation scanner and git worktrees.** `scripts/check_relocation.py` should ignore git worktree pointer files (`.git` as a file). The check passed on an identical copy of all 200 tracked files.
2. **Studio port 0.** `scripts/studio.py --port 0` should report the port the system actually assigned.
3. **Production identity before step 01.** Renaming a production folder before the first direction approval should keep its identity.
