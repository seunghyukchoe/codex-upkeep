# Prune backend

Codex Upkeep keeps destructive state handling out of its own archive parser.

## Official-first policy

Use official Codex controls for normal individual task deletion. Product behavior and storage schemas evolve; official deletion should own the common case.

## Recoverable batch and residue handling

Codex Upkeep optionally delegates to [`codex-sessions-manager`](https://github.com/1939869736luosi/codex-sessions-manager):

```bash
npm install -g codex-sessions-manager
codex-sessions --version
```

The backend provides exact-ID preview, family and source metadata, mutation locks, durable journals, recoverable trash, restore conflict checks, and verification over the storage surfaces supported by its installed version.

Codex Upkeep invokes:

- `plan-delete <ids> --json` for read-only batch preview;
- `delete <ids> --root <CODEX_HOME> --trash --yes` only after all local gates pass.

It intentionally does not pass `--allow-active`, request permanent deletion, recurse into relatives, execute a saved plan, or purge backend trash.

## Operational guidance

- Review the backend version and release notes before a large prune.
- Prefer closing Codex during large mutations, even when the backend can acquire its lock.
- If a command reports `recovery_required`, stop and run `codex-sessions recovery-status`.
- Keep backend trash until post-prune verification and user acceptance are complete.
- Restore by exact backend trash ID when needed.
- Treat memory databases as observation-only unless official APIs provide a supported lifecycle.

Codex Upkeep's post-prune verification checks original rollout paths and state-DB thread rows. The backend remains authoritative for its broader index, history, log, global-state, journal, and restore checks.
