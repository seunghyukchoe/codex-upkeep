# Recall archive format

Codex Upkeep produces `codex-recall-archive.v1`.

## Human retrieval files

- `README.md`: scope, privacy warning, and entry points.
- `MASTER_RECALL.md`: deterministic primary-work summary intended for optional human or agent curation.
- `PROJECT_INDEX.md`: working-directory to project-recall mapping.
- `days/YYYY-MM-DD.md`: primary and automation work by local day; worker sessions are compressed.
- `projects/*.md`: primary and automation details by original working directory.

Editing the human retrieval files after generation is allowed. Do not represent edited prose as an exact transcript.

## Integrity files

### `thread-catalog.jsonl`

One JSON object per selected SQLite thread. Important fields include:

- `id`, `created_at`, `updated_at`, `cwd`, `title`;
- `category`: `primary`, `automation`, `subagent`, or `internal`;
- `parent_id` and agent metadata when observed;
- `requests`, `outcomes`, `paths`, and tool counts extracted from known event shapes;
- `rollout_path`, existence, byte length, and SHA-256;
- parse completeness diagnostics.

### `deletion-manifest.tsv`

The frozen deletion cohort. One row per thread with:

`thread_id`, local day, category, archive status, rollout existence at build time, byte length, SHA-256, and original path.

The writer forces LF line endings on every platform so the manifest digest is reproducible.

### `statistics.json`

Coverage totals and SHA-256 values for the catalog and manifest. It does not hash curated Markdown.

### `verification.json`

Pre-prune receipt containing live validation results and `verification_hash`. The hash covers the canonical receipt excluding the hash field itself.

### `prune-receipt.json` and `verification-post-prune.json`

Written only after a requested apply. They record completed batches and whether original file/SQLite surfaces remain.

## Completeness limits

- Lines larger than 4 MiB are hashed but not JSON-parsed.
- Unknown or invalid event shapes remain represented by parse counters rather than guessed content.
- Missing rollouts retain SQLite metadata but cannot yield transcript-derived requests or outcomes.
- Redaction covers common credential patterns but is not a substitute for a privacy review.
- A completed worker result may not have been integrated into its parent repository. Verify current Git and project state before continuing old work.
