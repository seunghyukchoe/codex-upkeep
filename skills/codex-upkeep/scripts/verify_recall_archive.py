#!/usr/bin/env python3
"""Verify a Codex recall archive before or after pruning."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from common import (
    ARCHIVE_VERSION,
    canonical_json,
    connect_readonly,
    load_manifest,
    read_month_threads,
    resolve_codex_home,
    resolve_state_db,
    row_value,
    sha256_bytes,
    sha256_file,
    validate_month,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--phase", choices=("pre-prune", "post-prune"), default="pre-prune")
    parser.add_argument("--codex-home", help="Codex data directory; defaults to CODEX_HOME or ~/.codex")
    parser.add_argument("--output", type=Path, help="Verification receipt path")
    parser.add_argument("--no-write", action="store_true", help="Print only; do not write a receipt")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    archive = args.archive.expanduser().resolve()
    codex_home = resolve_codex_home(args.codex_home)
    state_db = resolve_state_db(codex_home)
    errors: list[str] = []
    warnings: list[str] = []

    required = [
        "README.md",
        "MASTER_RECALL.md",
        "PROJECT_INDEX.md",
        "thread-catalog.jsonl",
        "deletion-manifest.tsv",
        "statistics.json",
    ]
    missing_required = [name for name in required if not (archive / name).is_file()]
    if missing_required:
        errors.append("missing required archive files: " + ", ".join(missing_required))
        stats = {}
        rows = []
        catalog_items = []
    else:
        stats = json.loads((archive / "statistics.json").read_text(encoding="utf-8"))
        rows = load_manifest(archive / "deletion-manifest.tsv")
        catalog_items = [
            json.loads(line)
            for line in (archive / "thread-catalog.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    if stats.get("schema") != ARCHIVE_VERSION:
        errors.append(f"unsupported archive schema: {stats.get('schema')!r}")
    try:
        month = validate_month(str(stats.get("month", "")))
    except ValueError as exc:
        errors.append(str(exc))
        month = "1970-01"

    manifest_ids = {row["thread_id"] for row in rows}
    catalog_ids = {str(item.get("id", "")) for item in catalog_items}
    if len(rows) != int(stats.get("thread_count", -1)):
        errors.append("manifest row count does not match statistics")
    if len(catalog_items) != int(stats.get("thread_count", -1)):
        errors.append("catalog row count does not match statistics")
    if manifest_ids != catalog_ids:
        errors.append("catalog and manifest thread IDs differ")
    if rows and sha256_file(archive / "deletion-manifest.tsv") != stats.get("manifest_sha256"):
        errors.append("manifest SHA-256 differs from statistics")
    if catalog_items and sha256_file(archive / "thread-catalog.jsonl") != stats.get("catalog_sha256"):
        errors.append("catalog SHA-256 differs from statistics")
    if (archive / "MASTER_RECALL.md").is_file() and (archive / "MASTER_RECALL.md").stat().st_size < 64:
        errors.append("MASTER_RECALL.md is unexpectedly small")

    checked_files = 0
    checked_bytes = 0
    missing_after_build = []
    changed_files = []
    if args.phase == "pre-prune":
        for row in rows:
            if row["rollout_exists"] != "1":
                continue
            path = Path(row["rollout_path"])
            if not path.is_file():
                missing_after_build.append(row["thread_id"])
                continue
            actual_size = path.stat().st_size
            if actual_size != int(row["size_bytes"]) or sha256_file(path) != row["sha256"]:
                changed_files.append(row["thread_id"])
            checked_files += 1
            checked_bytes += actual_size
        if missing_after_build:
            errors.append(f"{len(missing_after_build)} rollout file(s) disappeared after archive build")
        if changed_files:
            errors.append(f"{len(changed_files)} rollout file(s) changed after archive build")
    else:
        remaining_files = [row["thread_id"] for row in rows if Path(row["rollout_path"]).exists()]
        if remaining_files:
            errors.append(f"{len(remaining_files)} original rollout path(s) remain after prune")

    connection = connect_readonly(state_db)
    db_month_rows = read_month_threads(connection, month)
    db_month_ids = {row["id"] for row in db_month_rows}
    live_pinned_ids = {
        row["id"]
        for row in db_month_rows
        if row["id"] in manifest_ids and bool(row_value(row, "is_pinned", 0))
    }
    connection.close()
    selected_in_db = manifest_ids & db_month_ids
    if args.phase == "pre-prune" and selected_in_db != manifest_ids:
        errors.append(
            f"{len(manifest_ids - selected_in_db)} selected thread row(s) are missing from state DB"
        )
    if args.phase == "post-prune" and selected_in_db:
        errors.append(f"{len(selected_in_db)} selected thread row(s) remain in state DB")

    current_id = os.environ.get("CODEX_THREAD_ID", "")
    archived_pinned_ids = {str(item.get("id")) for item in catalog_items if item.get("is_pinned")}
    pinned_ids = archived_pinned_ids | live_pinned_ids
    blockers = []
    if current_id and current_id in manifest_ids:
        blockers.append("archive includes the current Codex thread")
    if pinned_ids:
        blockers.append(f"archive includes {len(pinned_ids)} pinned thread(s)")
    if int(stats.get("missing_rollout_count", 0)):
        warnings.append(
            f"{stats['missing_rollout_count']} thread(s) were already missing rollout files when archived"
        )

    result = {
        "schema": "codex-upkeep-verification.v1",
        "phase": args.phase,
        "archive": str(archive),
        "codex_home": str(codex_home),
        "month": month,
        "thread_count": len(rows),
        "manifest_sha256": stats.get("manifest_sha256"),
        "catalog_sha256": stats.get("catalog_sha256"),
        "checked_rollout_files": checked_files,
        "checked_rollout_bytes": checked_bytes,
        "errors": errors,
        "warnings": warnings,
        "blockers": blockers,
        "verified": not errors,
        "prune_eligible": args.phase == "pre-prune" and not errors and not blockers,
    }
    result["verification_hash"] = sha256_bytes(canonical_json(result))
    output = args.output or archive / (
        "verification.json" if args.phase == "pre-prune" else "verification-post-prune.json"
    )
    if not args.no_write:
        write_json(output, result)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["verified"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
