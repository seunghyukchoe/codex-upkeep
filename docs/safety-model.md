# Safety model

Codex Upkeep treats continuity and deletion as separate products.

## Five independent approvals

| Gate | Default | Evidence |
|---|---|---|
| Audit | Read-only | Counts and bytes without prompt bodies |
| Recall | Writes outside Codex state | Catalog, Markdown, SHA manifest |
| Verify | Read-only against live originals | `verification.json` |
| Prune preview | Read-only backend plan | Exact IDs and family warnings |
| Prune apply | Disabled | `--apply --trash --yes` plus exact receipt hash |

Operating-system Trash purge is not part of the apply gate.

## Why age is not authorization

Old sessions can be pinned, active project handoffs, parents of newer work, or the only record of an operational decision. Month selection creates a candidate cohort only. The manifest and verification receipt make that cohort reviewable; the explicit apply invocation authorizes it.

## Why archives remain private

Recall files can contain project names, paths, requirements, commands, error descriptions, and decisions. Redaction reduces accidental credential exposure but does not anonymize the archive.

## Why deletion is delegated

Codex storage spans rollout files, indexes, history, SQLite tables, parent/child edges, logs, global state, and recovery records. That layout changes. A specialized backend with versioned compatibility tests and recovery semantics is safer than duplicating mutation logic inside a summarization skill.

## Recovery

Apply uses backend trash. Keep it until post-prune checks pass. If a batch fails, stop and inspect `codex-sessions recovery-status`; do not retry, purge, or manually edit state first.
