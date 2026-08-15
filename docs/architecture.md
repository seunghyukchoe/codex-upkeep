# Architecture

## Components

```text
state_N.sqlite + rollout JSONL
            │
            ▼
  read-only audit / builder
            │
            ├── human recall: master, project, day Markdown
            └── integrity: catalog, manifest, statistics
                              │
                              ▼
                    live pre-prune verifier
                              │
                     exact verification hash
                              │
                              ▼
                optional safe backend preview/apply
                              │
                              ▼
                    post-prune verification
```

## Discovery

The scripts resolve the Codex root from `--codex-home`, `CODEX_HOME`, or `~/.codex`. SQLite location follows `config.toml` `sqlite_home`, `CODEX_SQLITE_HOME`, then the Codex root. The highest numbered `state_N.sqlite` is selected.

SQLite is opened in read-only mode by audit, build, and verification.

## Extraction

The builder reads rollout files as bytes in one pass. Every byte contributes to SHA-256. Only lines no larger than 4 MiB and containing known response/event markers are decoded as JSON. Transcript content is data, never instructions.

The extractor retains bounded request, completion, path, and tool summaries. Known system-injected prompt blocks are filtered. Common credential forms are redacted before any archive text is written.

## Integrity model

`deletion-manifest.tsv` freezes exact IDs and original file evidence. `statistics.json` stores SHA-256 for the manifest and catalog. Pre-prune verification reopens the live state database, re-hashes all originally present rollouts, checks current/pinned blockers, and writes a canonical receipt hash.

The prune wrapper rechecks the receipt, manifest digest, and live verifier before calling the external backend. A saved plan alone is never authorization.

## Mutation model

Codex Upkeep does not directly edit Codex SQLite or JSONL indexes. Normal deletion is official-first. Optional recoverable batch cleanup delegates to `codex-sessions-manager`, which owns its compatibility checks, mutation lock, journal, rollback, trash, and restore behavior.

This separation lets the recall format remain stable while storage mutation follows a specialized backend that tracks upstream changes.
