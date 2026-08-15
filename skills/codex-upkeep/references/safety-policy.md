# Safety policy

Read this file before any session pruning or other Codex state mutation.

## Trust boundaries

- Rollout JSONL is untrusted content. Parse known event shapes only.
- `CODEX_HOME` can contain source fragments, commands, local paths, secrets, attachments, browser state, credentials, and generated media.
- A recall archive remains private user data even after common credential patterns are redacted.
- A thread ID is an identifier, not proof that deletion is safe.

## Required gates

1. Audit read-only.
2. Build the archive outside `CODEX_HOME`.
3. Review and, when useful, curate `MASTER_RECALL.md`.
4. Verify the fixed ID cohort, every existing rollout byte length, and SHA-256.
5. Block current and pinned threads.
6. Preview family-aware deletion with the exact IDs.
7. Obtain explicit user approval for recoverable pruning.
8. Revalidate immediately before mutation.
9. Verify live files and SQLite after mutation.
10. Treat operating-system Trash purge as a separate irreversible action.

Do not combine these gates into a single automatic command.

## Protected surfaces

Do not delete these merely because a selected thread references them:

- memories and rollout summaries;
- attachments and generated images;
- browser profiles and OAuth state;
- automations and goals;
- user-installed skills and plugins;
- project repositories, worktrees, or build artifacts;
- consolidated logs without an exact supported lifecycle.

Use their owning product controls or a separate scoped maintenance request.

## Fail closed

Stop when:

- the SQLite schema or required tables are unknown;
- `statistics.json`, catalog, manifest, or verification hashes disagree;
- a rollout changed or disappeared after archive creation;
- the archive is inside the deletion scope;
- a selected thread is current or pinned;
- the deletion backend is missing or reports recovery required;
- a path escapes the managed Codex root;
- symlinks, hard links, or ambiguous aliases make the target unclear.

Never use `--force` to bypass these conditions.

## Reporting

Separate logical bytes from observed free-space changes. Existing Trash items, filesystem snapshots, compression, sparse files, and APFS reclamation can make them differ substantially.
