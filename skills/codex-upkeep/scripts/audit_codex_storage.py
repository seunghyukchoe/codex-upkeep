#!/usr/bin/env python3
"""Read-only inventory of local Codex storage."""

from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from common import (
    classify_thread,
    connect_readonly,
    human_bytes,
    local_day,
    read_month_threads,
    resolve_codex_home,
    resolve_state_db,
    row_value,
    validate_month,
    walk_stats,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", help="Codex data directory; defaults to CODEX_HOME or ~/.codex")
    parser.add_argument("--month", help="Optional local-calendar month in YYYY-MM")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    parser.add_argument("--json", action="store_true", help="Print structured JSON")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    codex_home = resolve_codex_home(args.codex_home)
    state_db = resolve_state_db(codex_home)
    month = validate_month(args.month) if args.month else None

    storage = {}
    for label, relative in (
        ("sessions", "sessions"),
        ("archived_sessions", "archived_sessions"),
        ("attachments", "attachments"),
        ("generated_images", "generated_images"),
        ("plugins", "plugins"),
        ("skills", "skills"),
        ("cache", "cache"),
        ("logs", "log"),
    ):
        count, size = walk_stats(codex_home / relative)
        storage[label] = {"files": count, "bytes": size}

    connection = connect_readonly(state_db)
    if month:
        rows = read_month_threads(connection, month)
    else:
        rows = connection.execute("SELECT * FROM threads ORDER BY created_at, id").fetchall()

    categories: Counter[str] = Counter()
    month_totals: dict[str, dict[str, int]] = defaultdict(lambda: {"threads": 0, "rollout_bytes": 0})
    rollout_existing = 0
    rollout_missing = 0
    rollout_bytes = 0
    pinned = 0
    archived = 0
    for row in rows:
        categories[classify_thread(row)] += 1
        pinned += int(bool(row_value(row, "is_pinned", 0)))
        archived += int(bool(row_value(row, "archived", 0)))
        created = int(row_value(row, "created_at", 0))
        local_month = local_day(created)[:7]
        path = Path(str(row_value(row, "rollout_path")))
        size = 0
        try:
            size = path.stat().st_size
            rollout_existing += 1
            rollout_bytes += size
        except OSError:
            rollout_missing += 1
        month_totals[local_month]["threads"] += 1
        month_totals[local_month]["rollout_bytes"] += size
    connection.close()

    report = {
        "schema": "codex-upkeep-audit.v1",
        "codex_home": str(codex_home),
        "state_db": str(state_db),
        "filter_month": month,
        "thread_count": len(rows),
        "archived_count": archived,
        "pinned_count": pinned,
        "categories": dict(categories),
        "rollout_existing_count": rollout_existing,
        "rollout_missing_count": rollout_missing,
        "rollout_bytes": rollout_bytes,
        "months": dict(sorted(month_totals.items())),
        "storage": storage,
        "prune_backend": {
            "codex_sessions_manager": shutil.which("codex-sessions"),
            "available": shutil.which("codex-sessions") is not None,
        },
        "privacy": "Titles, prompts, and raw thread IDs are omitted from audit output by default.",
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, report)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        scope = month or "all local history"
        print(f"Codex Upkeep audit — {scope}")
        print(f"Threads: {len(rows):,} ({rollout_existing:,} rollout files, {rollout_missing:,} missing)")
        print(f"Rollout bytes: {human_bytes(rollout_bytes)}")
        print(f"Pinned: {pinned:,} · Archived: {archived:,}")
        print("Categories: " + ", ".join(f"{key}={value}" for key, value in sorted(categories.items())))
        print(
            f"Safe prune backend: {'available' if report['prune_backend']['available'] else 'not installed'}"
        )
        if args.output:
            print(f"Report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
