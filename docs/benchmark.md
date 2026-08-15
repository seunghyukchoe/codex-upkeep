# Initial workload benchmark

This case study records the private workload that motivated Codex Upkeep. No transcript, thread ID, project path, or archive is published.

## Cohort

| Metric | Value |
|---|---:|
| SQLite threads | 1,173 |
| Existing rollout files | 1,134 |
| Already-missing rollouts represented by metadata | 39 |
| Primary tasks | 198 |
| Worker/subagent tasks | 885 |
| Automations | 60 |
| Internal tasks | 30 |
| Original rollout bytes | 11,000,190,084 |

## Recall result

| Metric | Value |
|---|---:|
| Final archive bytes | 14,897,013 |
| Reduction | 99.86457% |
| Primary requests preserved | 198 / 198 |
| Primary completed-turn outcomes preserved | 184 / 198 |
| Existing files re-hashed | 1,134 / 1,134 |
| SHA-256 mismatches | 0 |

The 14 primary tasks without a completed-turn outcome retained their request and SQLite metadata. The archive also preserved complete structured worker records while compressing worker listings in human-facing daily/project views.

## Cleanup accounting

The session cohort represented 11.000 GB of logical original bytes. A broader maintenance pass separately removed approximately 4.49 GB of regenerable inactive runtimes, old releases, corrupt databases, stale temporary files, and inactive package caches.

After explicit approval to empty the entire macOS Trash, observed data-volume free space increased by 33.109 GB. That number includes pre-existing Trash contents and APFS behavior and is therefore not attributed solely to Codex Upkeep. Directly attributable logical removal was approximately 15.49 GB across the two scoped passes.

## Interpretation

This is evidence that recall-level archives can be dramatically smaller for agent-heavy workloads. It is not a guaranteed compression ratio. Results vary with media, code blocks, tool output, completed-turn coverage, and how much verbatim context a user chooses to retain.
