#!/usr/bin/env python3
"""Build a local, recall-oriented archive for one Codex calendar month."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from common import (
    ARCHIVE_VERSION,
    classify_thread,
    connect_readonly,
    extract_rollout,
    local_day,
    parent_edges,
    project_label,
    read_month_threads,
    redact_text,
    resolve_codex_home,
    resolve_state_db,
    row_value,
    safe_slug,
    sha256_file,
    validate_month,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, help="Local-calendar month in YYYY-MM")
    parser.add_argument("--output", type=Path, required=True, help="New or empty archive directory")
    parser.add_argument("--codex-home", help="Codex data directory; defaults to CODEX_HOME or ~/.codex")
    parser.add_argument(
        "--force-empty-output", action="store_true", help="Allow an existing but empty output directory"
    )
    return parser.parse_args()


def short(value: object, limit: int = 260) -> str:
    return redact_text(value, limit)


def md_escape(value: str) -> str:
    return value.replace("|", "\\|")


def write_entry(handle, item: dict) -> None:
    title = short(item["title"] or item["first_user_message"] or "Untitled session", 300)
    handle.write(f"### {title}\n\n")
    handle.write(
        f"- Date: {item['day']}\n"
        f"- Project: `{item['cwd']}`\n"
        f"- Category: `{item['category']}`\n"
        f"- Original size: {item['size_bytes']:,} bytes\n"
        f"- Thread ID: `{item['id']}`\n"
    )
    if item.get("parent_id"):
        handle.write(f"- Parent task: `{item['parent_id']}`\n")
    if item.get("requests"):
        handle.write("- Request flow:\n")
        for value in item["requests"]:
            handle.write(f"  - {value}\n")
    elif item.get("first_user_message"):
        handle.write(f"- Initial request: {short(item['first_user_message'], 1200)}\n")
    if item.get("outcomes"):
        handle.write("- Recalled outcomes:\n")
        for value in item["outcomes"]:
            handle.write(f"  - {value}\n")
    if item.get("paths"):
        handle.write("- Key paths:\n")
        for value in item["paths"]:
            handle.write(f"  - `{value}`\n")
    if item.get("tools"):
        rendered = ", ".join(f"`{name}` ×{count}" for name, count in item["tools"].items())
        handle.write(f"- Tool trace: {rendered}\n")
    handle.write("\n")


def prepare_output(path: Path, allow_empty: bool) -> None:
    if path.exists():
        if not path.is_dir():
            raise ValueError(f"output is not a directory: {path}")
        if any(path.iterdir()):
            raise ValueError(f"output directory must be empty: {path}")
        if not allow_empty:
            raise ValueError("existing output directory requires --force-empty-output")
    else:
        path.mkdir(parents=True)


def main() -> int:
    args = parse_args()
    month = validate_month(args.month)
    output = args.output.expanduser().resolve()
    codex_home = resolve_codex_home(args.codex_home)
    state_db = resolve_state_db(codex_home)
    if output == codex_home or codex_home in output.parents:
        raise ValueError("archive output must be outside CODEX_HOME")
    prepare_output(output, args.force_empty_output)
    days_dir = output / "days"
    projects_dir = output / "projects"
    days_dir.mkdir()
    projects_dir.mkdir()

    connection = connect_readonly(state_db)
    rows = read_month_threads(connection, month)
    parents = parent_edges(connection)
    connection.close()
    if not rows:
        raise ValueError(f"no Codex threads found for local month {month}")

    items = []
    total_bytes = 0
    for index, row in enumerate(rows, 1):
        rollout = Path(str(row_value(row, "rollout_path")))
        exists = rollout.is_file()
        size = rollout.stat().st_size if exists else 0
        extracted = {
            "requests": [],
            "outcomes": [],
            "paths": [],
            "tools": {},
            "sha256": "",
            "parsed_lines": 0,
            "skipped_large_lines": 0,
            "invalid_lines": 0,
        }
        if exists:
            total_bytes += size
            extracted = extract_rollout(rollout)
        item = {
            "id": str(row_value(row, "id")),
            "day": local_day(int(row_value(row, "created_at", 0))),
            "created_at": int(row_value(row, "created_at", 0)),
            "updated_at": int(row_value(row, "updated_at", 0)),
            "cwd": str(row_value(row, "cwd")),
            "project": project_label(str(row_value(row, "cwd"))),
            "title": redact_text(row_value(row, "title"), 1000),
            "first_user_message": redact_text(row_value(row, "first_user_message"), 1600),
            "preview": redact_text(row_value(row, "preview"), 1200),
            "tokens_used": int(row_value(row, "tokens_used", 0)),
            "archived": bool(row_value(row, "archived", 0)),
            "is_pinned": bool(row_value(row, "is_pinned", 0)),
            "source": redact_text(row_value(row, "source"), 500),
            "thread_source": str(row_value(row, "thread_source")),
            "category": classify_thread(row),
            "agent_nickname": str(row_value(row, "agent_nickname")),
            "agent_role": str(row_value(row, "agent_role")),
            "agent_path": str(row_value(row, "agent_path")),
            "parent_id": parents.get(str(row_value(row, "id")), ""),
            "rollout_path": str(rollout),
            "rollout_exists": exists,
            "size_bytes": size,
            **extracted,
        }
        items.append(item)
        if index % 50 == 0 or index == len(rows):
            print(f"processed {index}/{len(rows)}", flush=True)

    catalog = output / "thread-catalog.jsonl"
    with catalog.open("w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")

    manifest = output / "deletion-manifest.tsv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "thread_id",
                "day",
                "category",
                "archived",
                "rollout_exists",
                "size_bytes",
                "sha256",
                "rollout_path",
            ]
        )
        for item in items:
            writer.writerow(
                [
                    item["id"],
                    item["day"],
                    item["category"],
                    int(item["archived"]),
                    int(item["rollout_exists"]),
                    item["size_bytes"],
                    item["sha256"],
                    item["rollout_path"],
                ]
            )

    by_day: dict[str, list[dict]] = defaultdict(list)
    by_cwd: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        by_day[item["day"]].append(item)
        by_cwd[item["cwd"]].append(item)

    for day, day_items in sorted(by_day.items()):
        counts = Counter(item["category"] for item in day_items)
        with (days_dir / f"{day}.md").open("w", encoding="utf-8") as handle:
            handle.write(f"# {day} Codex recall\n\n")
            handle.write(
                f"Total {len(day_items)} · primary {counts['primary']} · automation {counts['automation']} "
                f"· subagent {counts['subagent']} · internal {counts['internal']}\n\n"
            )
            for item in day_items:
                if item["category"] in {"primary", "automation"}:
                    write_entry(handle, item)
            workers = [item for item in day_items if item["category"] in {"subagent", "internal"}]
            if workers:
                handle.write("## Compressed worker/internal sessions\n\n")
                groups = Counter((item["cwd"], item["agent_path"] or item["project"]) for item in workers)
                for (cwd, lane), count in groups.most_common():
                    handle.write(f"- `{cwd}` · `{short(lane, 240)}` · {count} session(s)\n")

    used_slugs: set[str] = set()
    project_index = []
    for cwd, cwd_items in sorted(by_cwd.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        base = safe_slug(Path(cwd).name or "root")
        slug = base
        suffix = 2
        while slug in used_slugs:
            slug = f"{base}-{suffix}"
            suffix += 1
        used_slugs.add(slug)
        project_index.append((cwd, slug, len(cwd_items)))
        counts = Counter(item["category"] for item in cwd_items)
        with (projects_dir / f"{slug}.md").open("w", encoding="utf-8") as handle:
            handle.write(f"# {project_label(cwd)}\n\nOriginal working directory: `{cwd}`\n\n")
            handle.write(
                f"Total {len(cwd_items)} · primary {counts['primary']} · automation {counts['automation']} "
                f"· subagent {counts['subagent']} · internal {counts['internal']}\n\n"
            )
            for item in cwd_items:
                if item["category"] in {"primary", "automation"}:
                    write_entry(handle, item)
            workers = [item for item in cwd_items if item["category"] in {"subagent", "internal"}]
            if workers:
                handle.write("## Worker/internal lanes\n\n")
                lanes = Counter(item["agent_path"] or item["title"] or item["category"] for item in workers)
                for lane, count in lanes.most_common(100):
                    handle.write(f"- {short(lane, 240)} · {count} session(s)\n")

    with (output / "PROJECT_INDEX.md").open("w", encoding="utf-8") as handle:
        handle.write(f"# {month} project recall index\n\n")
        handle.write("| Sessions | Working directory | Recall file |\n|---:|---|---|\n")
        for cwd, slug, count in project_index:
            handle.write(f"| {count} | `{md_escape(cwd)}` | [open](projects/{slug}.md) |\n")

    with (output / "MASTER_RECALL.md").open("w", encoding="utf-8") as handle:
        handle.write(f"# {month} Codex master recall\n\n")
        handle.write("This is a deterministic starting summary. Review and curate it before pruning.\n\n")
        handle.write("## Largest project groups\n\n")
        for cwd, slug, count in project_index[:20]:
            handle.write(f"- [{project_label(cwd)}](projects/{slug}.md) · {count} session(s) · `{cwd}`\n")
        handle.write("\n## Primary work\n\n")
        for item in (value for value in items if value["category"] == "primary"):
            title = short(item["title"] or item["first_user_message"] or "Untitled", 220)
            outcome = short((item["outcomes"] or [""])[-1], 360)
            handle.write(f"- **{item['day']} · {title}**")
            if outcome:
                handle.write(f" — {outcome}")
            handle.write("\n")

    counts = Counter(item["category"] for item in items)
    stats = {
        "schema": ARCHIVE_VERSION,
        "month": month,
        "thread_count": len(items),
        "existing_rollout_count": sum(item["rollout_exists"] for item in items),
        "missing_rollout_count": sum(not item["rollout_exists"] for item in items),
        "original_bytes": total_bytes,
        "category_counts": dict(counts),
        "archived_count": sum(item["archived"] for item in items),
        "pinned_count": sum(item["is_pinned"] for item in items),
        "primary_with_requests": sum(
            item["category"] == "primary" and bool(item["requests"]) for item in items
        ),
        "primary_with_outcomes": sum(
            item["category"] == "primary" and bool(item["outcomes"]) for item in items
        ),
        "manifest_sha256": sha256_file(manifest),
        "catalog_sha256": sha256_file(catalog),
    }
    write_json(output / "statistics.json", stats)
    with (output / "README.md").open("w", encoding="utf-8") as handle:
        handle.write(f"# {month} Codex recall archive\n\n")
        handle.write(
            "Generated locally by Codex Upkeep. Treat this archive as private "
            "because it contains project context.\n\n"
        )
        handle.write("## Coverage\n\n")
        handle.write(f"- Threads: {len(items)}\n- Existing rollouts: {stats['existing_rollout_count']}\n")
        handle.write(
            f"- Missing rollouts represented from SQLite metadata: {stats['missing_rollout_count']}\n"
        )
        handle.write(f"- Original bytes represented: {total_bytes}\n- Categories: {dict(counts)}\n\n")
        handle.write("## Retrieval\n\nStart with `MASTER_RECALL.md`, then `PROJECT_INDEX.md` or `days/`. ")
        handle.write(
            "Use `thread-catalog.jsonl` for exact structured retrieval and "
            "`deletion-manifest.tsv` for integrity checks.\n"
        )

    print(json.dumps(stats, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
